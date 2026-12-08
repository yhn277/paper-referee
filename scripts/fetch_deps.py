#!/usr/bin/env python3
"""paper-referee · fetch_deps.py

本 skill 专属的依赖拉取器：**它只知道审稿要拉的这 3 个**（#8 / #11 / #12）。
通用能力（环境自检、装包、路径探测）在 paperskills-common，不重复实现。

为什么不用 git clone：
    本机 GitHub 直连被代理拖到 6 分钟未完成，clone 大仓库基本不可用；
    走 GitHub contents API 逐文件取，只下这个 skill 的子目录（#8 6 个文件、
    #11 2 个、#12 13 个），快且不受仓库体积影响。

用法：
    python scripts/fetch_deps.py --check     # 只看缺什么
    python scripts/fetch_deps.py             # dry-run，列计划（默认）
    python scripts/fetch_deps.py --yes       # 执行

拉不到怎么办（写死）：该环节标 UNAVAILABLE + 报告顶部红横幅，不许凭知识顶上。
#12 拉不到的后果更重：revision 模式直接拒绝进入，退回 precheck。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

VERSION = "1.0.0"
API = "https://api.github.com/repos/{repo}/contents/{path}?ref={ref}"
UA = {"User-Agent": "paper-referee-fetch-deps/1.0",
      "Accept": "application/vnd.github+json"}

DEPS = [
    {
        "key": "#8",
        "repo": "HKUSTDial/Supervisor-Skills",
        "path": "skills/pre-submission-reviewer",
        "local": "Supervisor-Skills/skills/pre-submission-reviewer",
        "name": "pre-submission-reviewer",
        "license": "CC-BY-NC-SA-4.0",
        "files": 6,
        "size": "约 40 KB",
    },
    {
        "key": "#11",
        "repo": "Boom5426/Nature-Paper-Skills",
        "path": "skills/core/submission-audit",
        "local": "Nature-Paper-Skills/skills/core/submission-audit",
        "name": "submission-audit",
        "license": "MIT",
        "files": 2,
        "size": "约 15 KB",
    },
    {
        "key": "#12",
        "repo": "WenyuChiou/academic-writing-skills",
        "path": "skills/paper-review",
        "local": "academic-writing-skills/skills/paper-review",
        "name": "paper-review",
        "license": "MIT",
        "files": 13,
        "size": "约 80 KB",
    },
]


# ---------------------------------------------------------------- 本地探测

def _cache_root(skill_root: Path) -> Path:
    return skill_root / "_deps"


def _candidates(skill_root: Path, dep: dict) -> list[Path]:
    out = [_cache_root(skill_root) / dep["local"]]
    # 工作区级 _deps（作者本机：<workspace>/_deps/<repo>/...）
    out.append(skill_root.parent / "_deps" / dep["local"])
    out.append(skill_root.parent.parent / "_deps" / dep["local"])
    # 同级目录（把 skill 放一起的最自然用法）
    parent = skill_root.parent
    out.append(parent / dep["local"].split("/")[-1])
    out.append(parent / dep["local"])
    # 常见安装位置
    for base in (Path.home() / ".workbuddy" / "skills", Path.home() / ".codex" / "skills"):
        if base.exists():
            for d in base.glob("*/" + dep["name"]):
                out.append(d)
            for d in base.glob(dep["name"]):
                out.append(d)
    return out


def find_local(skill_root: Path, dep: dict) -> Path | None:
    for c in _candidates(skill_root, dep):
        if (c / "SKILL.md").exists():
            return c
    return None


# ---------------------------------------------------------------- HTTP

def _get(url: str, raw: bool = False) -> bytes:
    headers = dict(UA)
    if raw:
        headers["Accept"] = "application/vnd.github.raw"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.read()


def list_dir(repo: str, path: str, ref: str = "main") -> list[dict]:
    data = json.loads(_get(API.format(repo=repo, path=path, ref=ref)).decode("utf-8"))
    if isinstance(data, dict):                      # 单文件
        return [data]
    return data


def download_tree(repo: str, remote: str, target: Path, ref: str = "main") -> int:
    """递归下载 remote 目录到 target，返回文件数。"""
    count = 0
    entries = list_dir(repo, remote, ref)
    target.mkdir(parents=True, exist_ok=True)
    for e in entries:
        name, kind = e["name"], e["type"]
        if kind == "dir":
            count += download_tree(repo, f"{remote}/{name}", target / name, ref)
        elif kind == "file":
            dst = target / name
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(_get(API.format(repo=repo, path=f"{remote}/{name}", ref=ref), raw=True))
            count += 1
    return count


def fetch_license(repo: str, target_root: Path, ref: str = "main") -> bool:
    try:
        data = _get(API.format(repo=repo, path="LICENSE", ref=ref), raw=True)
        (target_root / "LICENSE").write_bytes(data)
        return True
    except Exception:                               # noqa: BLE001
        return False


# ---------------------------------------------------------------- 主流程

def main(argv=None):
    ap = argparse.ArgumentParser(description="paper-referee 依赖拉取（默认 dry-run）")
    ap.add_argument("--skill-root", default=str(Path(__file__).resolve().parent.parent))
    ap.add_argument("--check", action="store_true", help="只看缺什么")
    ap.add_argument("--yes", action="store_true", help="真正下载")
    ap.add_argument("--only", default="", help="只拉某一个，如 #12")
    args = ap.parse_args(argv)

    root = Path(args.skill_root).resolve()
    wanted = [d for d in DEPS if not args.only or d["key"] in args.only.split(",")]

    print("=" * 72)
    print("paper-referee 依赖清单（3 个待拉取）")
    print("=" * 72)
    missing = []
    for d in wanted:
        found = find_local(root, d)
        state = f"已存在  {found}" if found else "缺失"
        if not found:
            missing.append(d)
        print(f"  {d['key']:<4} {d['name']:<24} {d['license']:<14} {state}")

    if args.check:
        print(f"\n缺 {len(missing)} 个" + ("" if not missing else "：" + ", ".join(d["key"] for d in missing)))
        if any(d["key"] == "#12" for d in missing):
            print("注意：#12 缺失时 revision 模式必须拒绝进入（退回 precheck），不许自造轮次结构。")
        return 0

    if not missing:
        print("\n结论：无需拉取。")
        return 0

    print("\n计划（dry-run）：")
    for d in missing:
        print(f"  {d['key']}  {d['repo']} :: {d['path']}")
        print(f"        → {_cache_root(root) / d['local']}")
        print(f"        {d['files']} 个文件，{d['size']}，许可证 {d['license']}")
    print("\n方式：GitHub contents API 逐文件下载（不做 git clone——本机直连被代理拖死）")
    print("不会做：写系统目录 / 改 PATH / 装包 / 上传任何数据")

    if not args.yes:
        print("\n这是 dry-run。确认无误后加 --yes 执行。")
        return 0

    failed = []
    for d in missing:
        target = _cache_root(root) / d["local"]
        started = time.time()
        print(f"\n→ 拉取 {d['key']} {d['repo']} :: {d['path']}")
        try:
            n = download_tree(d["repo"], d["path"], target)
            lic = fetch_license(d["repo"], target.parents[len(d["local"].split('/')) - 1])
        except urllib.error.HTTPError as exc:
            print(f"  失败 HTTP {exc.code}（403 多为未认证限流，60 次/小时）")
            failed.append(d)
            continue
        except Exception as exc:                    # noqa: BLE001
            print(f"  失败 {type(exc).__name__}: {exc}")
            failed.append(d)
            continue
        if not (target / "SKILL.md").exists():
            print("  下载完成但没有 SKILL.md —— 目标路径可能不对")
            failed.append(d)
            continue
        print(f"  完成 {n} 个文件，{round(time.time() - started, 1)}s，LICENSE={'有' if lic else '无'}")

    if failed:
        print("\n失败项与后果（写死，不许静默）：")
        for d in failed:
            if d["key"] == "#12":
                print("  #12 未到位 → revision 拒绝进入，退回 precheck")
            else:
                stage = {"#8": "语言与图表", "#11": "期刊合规"}[d["key"]]
                print(f"  {d['key']} 未到位 → {stage} 标 UNAVAILABLE + 报告顶部红横幅")
        return 2

    print("\n全部到位。跑一次 check_env.py 复核。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
