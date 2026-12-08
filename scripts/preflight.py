#!/usr/bin/env python3
"""paper-referee · preflight.py

模式准入检查：在跑任何环节之前，先确认这个模式**能不能进**。
把 routing.yaml 里 pipelines.<mode>.stop_if 的硬条件做成可执行判定，
避免"跑了一半才发现缺 baseline"。

用法：
    python scripts/preflight.py --skill-root . --mode revision \
        --baseline runs/a/review-round-1.json --letter response.txt --paper revision.pdf
    python scripts/preflight.py --skill-root . --mode simulate

退出码：0 = 可进；3 = 拒绝（并说明退回哪个模式）
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve()
SKILL_ROOT = HERE.parent.parent


def _common_scripts() -> Path:
    """兼容两种布局：
       a) 开发态：<workspace>/paperskills-common/scripts（与本 skill 同级）
       b) 发行包：common 的脚本已并进本 skill 的 scripts/（自包含）
    """
    local = HERE.parent
    if (local / "_paths.py").exists():
        return local
    for cand in (SKILL_ROOT.parent / "paperskills-common" / "scripts",
                 SKILL_ROOT / "_deps" / "paperskills-common" / "scripts"):
        if (cand / "_paths.py").exists():
            return cand
    import os
    alt = os.environ.get("PAPER_SKILLS_HOME")
    if alt:
        cand = Path(alt) / "paperskills-common" / "scripts"
        if (cand / "_paths.py").exists():
            return cand
    return local


sys.path.insert(0, str(_common_scripts()))

STAGE_OF = {"#4": "ref", "#5": "logic", "#6": "method", "#8": "lang", "#11": "venue", "#12": "logic"}
MODE_NEEDS = {"precheck": [], "simulate": ["#5"], "revision": ["#12"]}


def refuse(msg: str, back_to: str = "precheck") -> int:
    print(f"拒绝进入：{msg}")
    print(f"→ 退回 {back_to}。不许自造轮次结构硬跑。")
    return 3


def main(argv=None):
    ap = argparse.ArgumentParser(description="审稿模式准入检查")
    ap.add_argument("--skill-root", default=str(SKILL_ROOT))
    ap.add_argument("--mode", required=True, choices=["precheck", "simulate", "revision"])
    ap.add_argument("--baseline", default="", help="revision 必需：上一轮 review-round-N.json")
    ap.add_argument("--letter", default="", help="revision 必需：作者 response letter")
    ap.add_argument("--paper", default="", help="revision 必需：修订稿 PDF")
    args = ap.parse_args(argv)

    root = Path(args.skill_root).resolve()
    print(f"模式 {args.mode} · {root}")

    try:
        import _paths
        cfg = _paths.load_config(root)
        roots = _paths.resolve_all(cfg, root)
    except Exception as exc:                     # noqa: BLE001
        print(f"FATAL: 读不到 paths.yaml：{exc}")
        return 3

    # 缺失依赖只报警，不在这里拒绝（check_env 负责阻塞）；只有 mode 硬条件才拒绝
    missing = [k for k in MODE_NEEDS[args.mode] if k not in roots]
    if missing:
        return refuse(f"{args.mode} 模式必需的 {', '.join(missing)} 未解析到")

    if args.mode == "revision":
        problems = []
        if not args.baseline:
            problems.append("缺 --baseline（上一轮 review-round-N.json）")
        else:
            bp = Path(args.baseline)
            if not bp.exists():
                problems.append(f"baseline 不存在：{bp}")
            else:
                try:
                    data = json.loads(bp.read_text(encoding="utf-8"))
                    if not (data.get("findings") or []):
                        problems.append("baseline 里没有 findings")
                    if not (data.get("run") or {}).get("paper"):
                        problems.append("baseline 缺 run.paper（无法对齐轮次）")
                except Exception as exc:         # noqa: BLE001
                    problems.append(f"baseline 不是合法 JSON：{exc}")
        if not args.letter or not Path(args.letter).exists():
            problems.append("缺 response letter 原文")
        if not args.paper or not Path(args.paper).exists():
            problems.append("缺修订稿 PDF")
        if problems:
            for p in problems:
                print(f"  - {p}")
            return refuse("revision 三重输入不全（baseline + letter + 修订稿，缺一不可）")

    print("  ✅ 准入通过。可以按 routing.yaml 的 pipelines 往下走。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
