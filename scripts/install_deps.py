#!/usr/bin/env python3
"""paperskills-common · install_deps.py

环境自动安装。**默认 dry-run**，只有显式 --yes 才执行。
两个总则共用这一份，不要在各自 skill 里再写一份（改一处漏一处）。

七条护栏（缺一条就退回 v1 失败现场）：
  1. 先 dry-run：列包装什么、版本、来源、体积、装到哪个解释器
  2. 只在解释器层装：需要管理员权限 / 需要重启的系统级安装一律不做，只给指引
  3. 源可切换：默认源 → pypi.org/simple → 再失败给手动命令
  4. 一律 `python -m pip`，永不用裸 pip（本机 pip 指向 conda，装了也 import 不到）
  5. 装完必须 import 复验，不认 pip 的退出码
  6. 写 install.log：时间 / 命令原文 / 来源 / 结果 / 耗时
  7. 失败必须显式降级，不许静默继续

禁止自动装：需管理员权限 / 需 license 或 token / 需上传用户数据 / 会替换系统二进制
（poppler 属最后一条：只打印 conda 命令，绝不代跑）。

用法：
    python install_deps.py                      # dry-run，列计划
    python install_deps.py --check              # 只看缺什么
    python install_deps.py --yes                # 执行
    python install_deps.py --pkgs numpy --yes   # 只装一个
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

VERSION = "1.0.0"

# 包名 → (pip 名, import 名, 说明, 预估体积)
PKG_SPECS = {
    "numpy":    ("numpy", "numpy", "数值核对与表格解析", "约 18 MB"),
    "openpyxl": ("openpyxl", "openpyxl", "xlsx 读取（表格轨）", "约 0.3 MB"),
    "scipy":    ("scipy", "scipy", "统计复算（可选）", "约 40 MB"),
    "pyyaml":   ("pyyaml", "yaml", "paths.yaml 解析（必需）", "约 0.8 MB"),
}

DEFAULT_PKGS = ["pyyaml", "numpy", "openpyxl"]

# 源序列：None = 不指定（用 pip 默认），失败后换显式源
SOURCES = [None, "https://pypi.org/simple"]

MANUAL_ONLY = {
    "poppler": "conda install -c conda-forge poppler",
    "R/statcheck": "conda install -c conda-forge r-base 然后 Rscript -e 'install.packages(\"statcheck\")'",
    "git": "conda install -c conda-forge git",
}


def installed(pip_name: str, import_name: str) -> str | None:
    if importlib.util.find_spec(import_name) is None:
        return None
    try:
        mod = __import__(import_name)
        return str(getattr(mod, "__version__", "unknown"))
    except Exception:                                  # noqa: BLE001
        return "unknown"


def log(log_path: Path, entry: dict) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")


def cmd_for(pkgs: list[str], index: str | None) -> list[str]:
    cmd = [sys.executable, "-m", "pip", "install", *pkgs,
           "--disable-pip-version-check", "--no-input"]
    if index:
        cmd += ["--index-url", index]
    return cmd


def main(argv=None):
    ap = argparse.ArgumentParser(description="paperskills-common 依赖安装（默认 dry-run）")
    ap.add_argument("--pkgs", default="", help="逗号分隔；默认 pyyaml,numpy,openpyxl")
    ap.add_argument("--yes", action="store_true", help="真正执行（不加则只列计划）")
    ap.add_argument("--check", action="store_true", help="只报告缺什么，不列命令")
    ap.add_argument("--log", default="", help="install.log 路径，默认 ./install.log")
    ap.add_argument("--index", default="", help="强制指定源（跳过源切换）")
    args = ap.parse_args(argv)

    wanted = [p.strip() for p in args.pkgs.split(",") if p.strip()] or DEFAULT_PKGS
    log_path = Path(args.log).resolve() if args.log else Path.cwd() / "install.log"

    missing = []
    rows = []
    for p in wanted:
        if p not in PKG_SPECS:
            print(f"SKIP  {p}: 不在可自动安装清单内（见 MANUAL_ONLY）")
            continue
        pip_name, import_name, why, size = PKG_SPECS[p]
        ver = installed(pip_name, import_name)
        rows.append((p, ver, why, size))
        if not ver:
            missing.append(pip_name)

    if args.check:
        print(f"解释器: {sys.executable}  ({sys.version.split()[0]})")
        for p, ver, why, size in rows:
            print(f"  {'OK  ' if ver else 'MISS'}  {p:<9} {ver or '-':<12} {why}")
        print(f"\n缺 {len(missing)} 个" + ("" if not missing else "：" + ", ".join(missing)))
        return 0

    sources = [args.index] if args.index else SOURCES

    print("=" * 68)
    print("依赖安装计划（dry-run）")
    print("=" * 68)
    print(f"解释器 : {sys.executable}")
    print(f"版本   : {sys.version.split()[0]}")
    print(f"目标   : 当前解释器的 site-packages（不做系统级安装，不需要管理员权限）")
    print()
    for p, ver, why, size in rows:
        print(f"  {'已装' if ver else '待装'}  {p:<9} {ver or '(未装)':<12} {size:<10} {why}")
    print()
    if not missing:
        print("结论：无需安装。")
        return 0

    print(f"将执行：")
    for idx in sources:
        print("  " + " ".join(cmd_for(missing, idx)))
    print()
    print("不会做：系统级安装 / 需要管理员权限 / 需要 token / 上传任何数据 / 替换系统二进制")
    print("二进制类依赖只能手动：")
    for k, v in MANUAL_ONLY.items():
        print(f"  {k:<12} {v}")
    print()

    if not args.yes:
        print("这是 dry-run。确认无误后加 --yes 执行。")
        return 0

    for idx in sources:
        cmd = cmd_for(missing, idx)
        print(f"→ 源: {idx or 'pip 默认'} ...", flush=True)
        started = time.time()
        proc = subprocess.run(cmd, capture_output=True, text=True,
                              encoding="utf-8", errors="replace")
        elapsed = round(time.time() - started, 1)
        ok = proc.returncode == 0
        log(log_path, {"ts": datetime.now().isoformat(timespec="seconds"),
                       "cmd": " ".join(cmd), "source": idx or "default",
                       "exit": proc.returncode, "elapsed_s": elapsed, "ok": ok,
                       "tail": (proc.stdout or proc.stderr or "").strip().splitlines()[-3:]})
        if not ok:
            print(f"  失败（exit={proc.returncode}），换下一个源")
            continue
        # 护栏 5：import 复验，不认 pip 退出码
        still = [p for p in missing if not installed(p, p)]
        if still:
            print(f"  pip 报成功但 import 失败：{still}（可能装到了别的解释器）")
            continue
        print(f"  成功，耗时 {elapsed}s，已 import 复验")
        return 0

    print()
    print("全部源失败。显式降级：")
    print("  - numpy 缺失   → 表格与数值核对标 UNAVAILABLE，报告顶部挂横幅")
    print("  - openpyxl 缺失 → 表格轨标 UNAVAILABLE")
    print("  - pyyaml 缺失  → 本 skill 无法解析 paths.yaml，阻塞")
    print("手动命令：")
    for p in missing:
        print(f"  {sys.executable} -m pip install {p} --index-url https://pypi.org/simple")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
