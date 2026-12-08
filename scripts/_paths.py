#!/usr/bin/env python3
"""paperskills-common · _paths.py

paths.yaml 的三层解析器（env → sibling → search），带 paths.local.yaml 缓存。
被 check_env.py / setup_paths.py / fetch_deps.py 共用，保证三处解析结果一致。

解析顺序（先命中先用）：
  0. references/paths.local.yaml 的 cache（上次确认过的结果）
  1. 环境变量（PAPER_SKILLS_HOME / PR_SKILLS_ROOT 等）
  2. 同级目录：<SKILL_ROOT>/../*/SKILL.md，按 frontmatter `name:` 匹配
  3. 常见安装位置探测

本机三个真实陷阱（照做，不然第一次跑就失败）：
  1. 双 Python：`python` 是 WorkBuddy 自带 3.13.12，`pip` 指向 conda。
     裸 `pip install` 装到 conda 那边，`python` import 不到 → 一律 `python -m pip`。
  2. pypi 清华源在这台机器上是坏的（no matching distribution）→
     必须带 `--index-url https://pypi.org/simple`。
  3. GitHub release 直连被代理阻断（release-assets 502）→ 二进制走 conda-forge。
"""

from __future__ import annotations

import os
import re
from pathlib import Path

try:
    import yaml
except ImportError:                                   # pragma: no cover
    yaml = None

FM_NAME = re.compile(r"^name:\s*[\"']?([^\"'\n]+)[\"']?\s*$", re.M)


def load_yaml(path: Path):
    if yaml is None:
        raise RuntimeError("需要 PyYAML：python -m pip install pyyaml "
                           "--index-url https://pypi.org/simple")
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except Exception:
        return {}


def frontmatter_name(skill_md: Path) -> str | None:
    try:
        head = skill_md.read_text(encoding="utf-8", errors="replace")[:800]
    except OSError:
        return None
    if not head.startswith("---"):
        return None
    m = FM_NAME.search(head)
    return m.group(1).strip() if m else None


def expand(p: str, skill_root: Path) -> Path:
    p = p.replace("${SKILL_ROOT}", str(skill_root)).replace("<skill_root>", str(skill_root))
    p = os.path.expandvars(os.path.expanduser(p))
    return Path(p)


def expand_globbed(p: str, skill_root: Path) -> list[Path]:
    """支持 search_roots 里写通配，如 ~/WorkBuddy/*/skills-src。

    这样就不必为了"本机能找到"而写死某台机器的绝对路径（红线 13）。
    """
    base = expand(p, skill_root)
    txt = str(base)
    if "*" not in txt and "?" not in txt:
        return [base]
    # 逐段展开：只处理最后一段含通配的常见写法，避免递归爆炸
    import glob as _glob
    return [Path(x) for x in sorted(_glob.glob(txt))]


def _candidate_hits(base: Path, hint: str, canon: str | None) -> Path | None:
    """在一个根下面找某个 skill：先按 hint 拼，再按末段名找同级目录。"""
    if not base or not base.exists():
        return None
    direct = base / hint
    if (direct / "SKILL.md").exists():
        return direct
    leaf = hint.rstrip("/").split("/")[-1]
    direct2 = base / leaf
    if (direct2 / "SKILL.md").exists():
        return direct2
    # 子目录里扫 name：只扫两层，够用且不慢
    for depth in (1, 2, 3):
        glob = "/".join(["*"] * depth) + "/SKILL.md"
        for md in base.glob(glob):
            d = md.parent
            if canon and frontmatter_name(md) == canon:
                return d
            if d.name == leaf:
                return d
    return None


def load_config(skill_root: Path) -> dict:
    cfg_path = skill_root / "references" / "paths.yaml"
    if not cfg_path.exists():
        raise FileNotFoundError(f"找不到 {cfg_path}")
    cfg = load_yaml(cfg_path)
    cfg["_file"] = str(cfg_path)
    cfg["_root"] = str(skill_root)
    return cfg


def cache_path(cfg: dict, skill_root: Path) -> Path:
    name = cfg.get("cache") or cfg.get("local_override") or "paths.local.yaml"
    return skill_root / "references" / name


def read_cache(cfg: dict, skill_root: Path) -> dict[str, Path]:
    p = cache_path(cfg, skill_root)
    data = load_yaml(p) if p.exists() else {}
    out: dict[str, Path] = {}
    for k, v in (data.get("resolved") or {}).items():
        cand = Path(str(v))
        if (cand / "SKILL.md").exists():
            out[str(k)] = cand
    return out


def write_cache(cfg: dict, skill_root: Path, resolved: dict[str, Path]) -> Path:
    p = cache_path(cfg, skill_root)
    lines = [
        "# 自动生成，可删除。下次解析直接读这里（省掉探测）。",
        "# 由 scripts/setup_paths.py 写入。",
        "generated_at: " + __import__("datetime").datetime.now().isoformat(timespec="seconds"),
        "resolved:",
    ]
    for k, v in sorted(resolved.items()):
        lines.append(f'  "{k}": "{v.as_posix()}"')
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return p


def skill_specs(cfg: dict) -> dict[str, dict]:
    """统一出 {'#4': {hint, name}}；兼容老格式（只有 layout）。"""
    specs: dict[str, dict] = {}
    for k, v in (cfg.get("skills") or {}).items():
        specs[str(k)] = {"hint": str(v.get("hint") or k), "name": v.get("name")}
    for k, v in (cfg.get("layout") or {}).items():
        specs.setdefault(str(k), {"hint": str(v), "name": None})
    return specs


def resolve_all(cfg: dict, skill_root: Path, use_cache: bool = True) -> dict[str, Path]:
    return {k: v["path"] for k, v in resolve_all_detailed(cfg, skill_root, use_cache).items()}


def resolve_all_detailed(cfg: dict, skill_root: Path, use_cache: bool = True) -> dict[str, dict]:
    """返回 {key: {"path": Path, "source": "cache|env:<name>|sibling|search:<root>"}}"""
    specs = skill_specs(cfg)
    cached = read_cache(cfg, skill_root) if use_cache else {}
    detail: dict[str, dict] = {k: {"path": v, "source": "cache"} for k, v in cached.items()}

    res = cfg.get("resolution") or []
    env_roots: list[tuple[str, Path]] = []
    env_names = [r.get("var") for r in res if r.get("kind") == "env" and r.get("var")]
    if not env_names and cfg.get("skills_root_env"):
        env_names = [cfg["skills_root_env"]]
    for name in env_names:
        if not name:
            continue
        val = os.environ.get(name)
        if val:
            env_roots.append((name, Path(os.path.expanduser(os.path.expandvars(val)))))

    search_roots: list[Path] = []
    for r in res:
        if r.get("kind") == "search":
            for x in (r.get("roots") or []):
                search_roots.extend(expand_globbed(str(x), skill_root))
    for x in cfg.get("search_roots") or []:
        search_roots.extend(expand_globbed(str(x), skill_root))

    sibling_bases = [skill_root.parent]
    for r in res:
        if r.get("kind") == "sibling":
            pat = str(r.get("pattern") or "${SKILL_ROOT}/../*/SKILL.md")
            base = Path(pat.split("*")[0].replace("${SKILL_ROOT}", str(skill_root))).resolve()
            if base.exists():
                sibling_bases.insert(0, base)

    for key, spec in specs.items():
        if key in detail:
            continue
        found = None
        for name, base in env_roots:
            found = _candidate_hits(base, spec["hint"], spec["name"])
            if found:
                detail[key] = {"path": found.resolve(), "source": f"env:{name}"}
                break
        if found:
            continue
        for base in sibling_bases:
            found = _candidate_hits(base, spec["hint"], spec["name"])
            if found:
                detail[key] = {"path": found.resolve(), "source": "sibling"}
                break
        if found:
            continue
        for base in search_roots:
            found = _candidate_hits(base, spec["hint"], spec["name"])
            if found:
                detail[key] = {"path": found.resolve(), "source": f"search:{base}"}
                break
    return detail


def asset_path(cfg: dict, asset: dict, roots: dict[str, Path]) -> Path | None:
    key = asset.get("skill") or asset.get("root")
    rel = asset.get("rel")
    if not key or not rel:
        return None
    root = roots.get(str(key))
    return (root / rel) if root else None
