#!/usr/bin/env python3
"""paperskills-common · check_env.py（六层版）

环境自检。**必须是启动第一件事，跑在路由之前**——环境不全就调度，等于假装在工作。

六层：
  L1 解释器      sys.executable + Python >= 3.11          阻塞
  L2 取料二进制  pdftotext / pdftoppm（poppler >= 23）     阻塞
  L3 Python 包   numpy / openpyxl（+ 可选 scipy）          DEGRADED
  L4 skill 资产  #4 #5 #6 本地；#8 #11 #12 已拉取          阻塞
  L5 脚本可跑    #6 的 7 个 CLI 都能 --help                阻塞
  L6 路径解析    paths.yaml 每条能 stat 到                  阻塞

每条输出固定七字段：
  {"layer","name","expected","actual","status","blocking","fix_cmd"}
  status ∈ {OK, MISSING, DEGRADED, OPTIONAL_MISSING}

用法：
    python check_env.py --skill-root <skill_dir> --out <run_dir>/env.json
    python check_env.py --skill-root <skill_dir> --degrade "#8,#11"
    python check_env.py --skill-root <skill_dir> --layers L1,L2 --quiet

退出码：0 = READY/DEGRADED；2 = BLOCKED（有阻塞项，停，不许"先跑起来再说"）；3 = 配置或依赖缺失

────────────────────────────────────────────────────────────
本机三个真实陷阱（写在这里，是因为不写第一次跑就失败）：

1. 双 Python：`python` 是 WorkBuddy 自带的 3.13.12，但 `pip` 指向 conda。
   裸 `pip install numpy` 会装到 conda 那边，`python` import 不到。
   → 一律用 `python -m pip`。

2. pypi 清华源在这台机器上是坏的（报 no matching distribution）。
   → 装包必须带 `--index-url https://pypi.org/simple`。

3. GitHub release 直连被代理阻断（release-assets 返回 502）。
   → 二进制依赖走 conda-forge，不要指望 release 下载。
────────────────────────────────────────────────────────────
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import platform
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _paths  # noqa: E402

VERSION = "2.0.0"
MIN_PY = (3, 11)
POPPLER_MIN_MAJOR = 23
MAX_TIMEOUT = 30

# skill 缺失时，报告里要挂的环节（一个 skill 可能覆盖多节）
SKILL_STAGES = {
    "#4": [("ref", "引用存在性")],
    "#5": [("logic", "结构与逻辑")],
    "#6": [("method", "方法与统计、伦理")],
    "#8": [("lang", "语言与表达"), ("format", "图表与格式")],
    "#11": [("venue", "期刊匹配与投稿合规")],
    "#12": [("logic", "跨轮回归（revision 骨架）")],
}

FIX = {
    "poppler": "conda install -c conda-forge poppler",
    "numpy": "python -m pip install numpy --index-url https://pypi.org/simple",
    "openpyxl": "python -m pip install openpyxl --index-url https://pypi.org/simple",
    "scipy": "python -m pip install scipy --index-url https://pypi.org/simple",
    "pyyaml": "python -m pip install pyyaml --index-url https://pypi.org/simple",
    "skill": "python scripts/fetch_deps.py --yes   # 或把该 skill 目录放到本 skill 同级",
    "paths": "python <common>/setup_paths.py",
}


def rec(layer, name, expected, actual, status, blocking, fix_cmd="", note=""):
    out = {"layer": layer, "name": name, "expected": expected, "actual": actual,
           "status": status, "blocking": bool(blocking), "fix_cmd": fix_cmd}
    if note:
        out["note"] = note
    return out


# ---------------------------------------------------------------- L1

def layer1():
    v = platform.python_version()
    ok = sys.version_info[:2] >= MIN_PY
    return [
        rec("L1", "python.version", f">={MIN_PY[0]}.{MIN_PY[1]}", v,
            "OK" if ok else "MISSING", True,
            "" if ok else f"安装 Python {MIN_PY[0]}.{MIN_PY[1]}+，并确保 python 指向它"),
        rec("L1", "sys.executable", "有效路径", sys.executable,
            "OK" if Path(sys.executable).exists() else "MISSING", True, ""),
    ]


# ---------------------------------------------------------------- L2

def _bin_version(exe: str):
    try:
        p = subprocess.run([exe, "-v"], capture_output=True, text=True, timeout=MAX_TIMEOUT)
        txt = (p.stderr or "") + (p.stdout or "")
        m = re.search(r"(\d+)\.(\d+)\.(\d+)", txt)
        return m.group(0) if m else None
    except Exception:                                  # noqa: BLE001
        return None


def layer2():
    items = []
    for exe, required in (("pdftotext", True), ("pdftoppm", True), ("pdfimages", False)):
        path = shutil.which(exe)
        if not path:
            items.append(rec("L2", exe, f"poppler>={POPPLER_MIN_MAJOR}", None,
                             "MISSING" if required else "OPTIONAL_MISSING", required,
                             FIX["poppler"],
                             "缺它读不了 PDF" if required else "仅图元清单用，可关"))
            continue
        ver = _bin_version(exe)
        major = int(ver.split(".")[0]) if ver else None
        ok = major is not None and major >= POPPLER_MIN_MAJOR
        items.append(rec("L2", exe, f"poppler>={POPPLER_MIN_MAJOR}", ver,
                         "OK" if ok else "DEGRADED", required,
                         "" if ok else FIX["poppler"],
                         "" if ok else "版本偏低，分页/双栏可能出错"))
    return items


# ---------------------------------------------------------------- L3

def _pkg(name: str):
    try:
        spec = importlib.util.find_spec(name)
        if spec is None:
            return None
        mod = __import__(name)
        return getattr(mod, "__version__", "unknown")
    except Exception:                                  # noqa: BLE001
        return None


def layer3():
    items = []
    for name, miss_status in (("yaml", "MISSING"), ("numpy", "DEGRADED"),
                              ("openpyxl", "DEGRADED"), ("scipy", "OPTIONAL_MISSING")):
        ver = _pkg(name)
        if ver:
            items.append(rec("L3", name, "已安装", ver, "OK", False))
            continue
        items.append(rec("L3", name, "已安装", None, miss_status,
                         miss_status == "MISSING",
                         FIX.get("pyyaml" if name == "yaml" else name, ""),
                         "paths.yaml 解析依赖它" if name == "yaml" else
                         ("表格/数值核对降级" if miss_status == "DEGRADED" else "可选，装不上不影响主流程")))
    return items


# ---------------------------------------------------------------- L4

def layer4(cfg, roots, degrade):
    items = []
    for key, spec in _paths.skill_specs(cfg).items():
        root = roots.get(key)
        found = bool(root and (root / "SKILL.md").exists())
        lic = (cfg.get("skills", {}).get(key, {}) or {}).get("license", "")
        if found:
            items.append(rec("L4", f"skill:{key}", "本地存在", str(root), "OK", False,
                             note=str(lic or spec.get("name") or "")))
        elif key in degrade:
            items.append(rec("L4", f"skill:{key}", "本地存在", None, "MISSING", False,
                             FIX["skill"], "按 --degrade 处理：该环节标 UNAVAILABLE + 红横幅"))
        else:
            items.append(rec("L4", f"skill:{key}", "本地存在", None, "MISSING", True,
                             FIX["skill"], str(lic)))
    return items


# ---------------------------------------------------------------- L5

def layer5(cfg, roots, skip=False):
    if skip:
        return []
    items = []
    for a in cfg.get("assets") or []:
        if a.get("kind") != "python":
            continue
        key = str(a.get("skill") or a.get("root") or "")
        if key and key not in roots:
            items.append(rec("L5", f"cli:{a['id']}", "存在且 --help=0", None,
                             "DEGRADED", False, FIX["skill"], "所属 skill 未解析，跳过"))
            continue
        p = _paths.asset_path(cfg, a, roots)
        if not p or not p.exists():
            items.append(rec("L5", f"cli:{a['id']}", "存在且 --help=0", None,
                             "MISSING", True, FIX["skill"]))
            continue
        try:
            proc = subprocess.run([sys.executable, str(p), "--help"],
                                  capture_output=True, text=True, timeout=MAX_TIMEOUT,
                                  encoding="utf-8", errors="replace")
            ok = proc.returncode == 0
            items.append(rec("L5", f"cli:{a['id']}", "--help=0", f"exit={proc.returncode}",
                             "OK" if ok else "MISSING", True,
                             "" if ok else f"检查 {p.name} 的依赖与入口"))
        except subprocess.TimeoutExpired:
            items.append(rec("L5", f"cli:{a['id']}", "--help=0", "timeout", "MISSING", True,
                             "脚本卡住，先手动跑一次"))
        except Exception as exc:                       # noqa: BLE001
            items.append(rec("L5", f"cli:{a['id']}", "--help=0", type(exc).__name__,
                             "MISSING", True, "见 install.log"))
    return items


# ---------------------------------------------------------------- L6

def layer6(cfg, roots):
    items = []
    for a in cfg.get("assets") or []:
        p = _paths.asset_path(cfg, a, roots)
        if p and p.exists():
            items.append(rec("L6", f"asset:{a['id']}", a.get("rel"), "found", "OK", False))
            continue
        key = str(a.get("skill") or a.get("root") or "")
        orphan = key not in roots          # 所属 skill 根本没解析到 → 已由 L4 报过
        items.append(rec("L6", f"asset:{a['id']}", a.get("rel"), None,
                         "DEGRADED" if orphan else "MISSING", not orphan,
                         FIX["paths"], "" if not orphan else "所属 skill 未解析，跳过"))
    return items


# ---------------------------------------------------------------- 汇总

def build_unavailable(cfg, items, roots):
    out, seen = [], set()
    asset_skill = {str(a.get("id")): str(a.get("skill") or a.get("root") or "")
                   for a in (cfg.get("assets") or [])}

    def push(stage, reason, impact):
        if stage in seen:
            return
        seen.add(stage)
        out.append({"stage": stage, "reason": reason, "impact": impact,
                    "manual_checklist": "references/gaps.md"})

    for it in items:
        if it["status"] == "OK":
            continue
        name = it["name"]
        if name.startswith("skill:"):
            key = name.split(":", 1)[1]
            for stage, label in SKILL_STAGES.get(key, [("logic", key)]):
                push(stage, f"{key} 未就位", label)
        elif name in ("pdftotext", "pdftoppm"):
            push("format", f"{name} 不可用", "PDF 取料与脚本轨")
        elif name.startswith("cli:"):
            key = asset_skill.get(name.split(":", 1)[1], "")
            # 所属 skill 已经报过的，不再重复挂一条
            if key and key in roots:
                for stage, label in SKILL_STAGES.get(key, []):
                    push(stage, f"{key} 的脚本不可用", label)
        elif name in ("numpy", "openpyxl"):
            push("method", f"{name} 未安装", "表格与数值核对降级")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="paperskills-common 环境自检（六层）")
    ap.add_argument("--skill-root", help="skill 根目录（含 references/paths.yaml）")
    ap.add_argument("--paths", help="直接指定 paths.yaml")
    ap.add_argument("--out", help="JSON 快照输出路径")
    ap.add_argument("--degrade", default="", help='允许缺失的 skill，如 "#8,#11" 或 PR8,PR11')
    ap.add_argument("--layers", default="", help="只跑指定层，如 L1,L2")
    ap.add_argument("--no-cli", action="store_true", help="跳过 L5")
    ap.add_argument("--no-cache", action="store_true", help="忽略 paths.local.yaml")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    if args.paths:
        paths_file = Path(args.paths).resolve()
        skill_root = paths_file.parent.parent
    else:
        skill_root = Path(args.skill_root).resolve() if args.skill_root else Path.cwd()
        paths_file = skill_root / "references" / "paths.yaml"

    if not paths_file.exists():
        print(f"FATAL: 找不到 {paths_file}", file=sys.stderr)
        return 3
    try:
        cfg = _paths.load_yaml(paths_file)
    except RuntimeError as exc:
        print(f"FATAL: {exc}", file=sys.stderr)
        return 3
    cfg["_file"] = str(paths_file)

    roots = _paths.resolve_all(cfg, skill_root, use_cache=not args.no_cache)
    raw = args.degrade.replace("PR", "#")
    degrade = {s.strip() for s in raw.split(",") if s.strip()}
    only = {s.strip().upper() for s in args.layers.split(",") if s.strip()}

    items = []
    if not only or "L1" in only:
        items += layer1()
    if not only or "L2" in only:
        items += layer2()
    if not only or "L3" in only:
        items += layer3()
    if not only or "L4" in only:
        items += layer4(cfg, roots, degrade)
    if not only or "L5" in only:
        items += layer5(cfg, roots, args.no_cli)
    if not only or "L6" in only:
        items += layer6(cfg, roots)

    blocking = [i for i in items if i["blocking"] and i["status"] != "OK"]
    degraded = [i for i in items if i["status"] in ("DEGRADED", "OPTIONAL_MISSING") and not i["blocking"]]
    status = "BLOCKED" if blocking else ("DEGRADED" if degraded else "READY")

    snapshot = {
        "tool": "paperskills-common/check_env.py",
        "version": VERSION,
        "schema": 2,
        "generated_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "paths_file": str(paths_file),
        "platform": {"system": platform.system(), "release": platform.release()},
        "status": status,
        "counts": {"total": len(items),
                   "ok": sum(1 for i in items if i["status"] == "OK"),
                   "blocking": len(blocking), "degraded": len(degraded)},
        "layers": {f"L{n}": [i for i in items if i["layer"] == f"L{n}"] for n in range(1, 7)},
        "items": items,
        "resolved_skills": {k: str(v) for k, v in roots.items()},
        "unavailable": build_unavailable(cfg, items, roots),
        "blocking": blocking,
    }

    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")

    if not args.quiet:
        for n in range(1, 7):
            rows = snapshot["layers"][f"L{n}"]
            if not rows:
                continue
            ok = sum(1 for r in rows if r["status"] == "OK")
            print(f"L{n}  {ok}/{len(rows)} OK")
            for r in rows:
                if r["status"] != "OK":
                    print(f"    {r['status']:<16} {r['name']:<26} {r['actual'] or '-'}  {r.get('note', '')}")
        print(f"\nstatus={status}  ok={snapshot['counts']['ok']}/{snapshot['counts']['total']}"
              f"  blocking={len(blocking)}  degraded={len(degraded)}")
        for b in blocking:
            print(f"  BLOCK {b['layer']} {b['name']}: {b['fix_cmd']}")

    return 2 if blocking else 0


if __name__ == "__main__":
    raise SystemExit(main())
