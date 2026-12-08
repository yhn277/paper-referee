#!/usr/bin/env python3
"""paperskills-common · setup_paths.py

三层解析的"人确认"环节：把探测结果摆出来，确认后写 paths.local.yaml（缓存）。
下次 check_env / fetch_deps 直接读缓存，省掉探测。

用法：
    python setup_paths.py --skill-root ../paper-referee            # 只看探测结果
    python setup_paths.py --skill-root ../paper-referee --yes      # 写入缓存
    python setup_paths.py --skill-root ../paper-referee --clean    # 删缓存重新探测

为什么不自动写：
    探测可能命中"名字像但不是那个"的目录。写死之前要让人看一眼，
    否则后面所有 MISSING 都会指向错的地方，比不解析更难查。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _paths  # noqa: E402

VERSION = "1.0.0"


def main(argv=None):
    ap = argparse.ArgumentParser(description="paths.yaml 三层探测与缓存")
    ap.add_argument("--skill-root", required=True)
    ap.add_argument("--yes", action="store_true", help="确认并写入 paths.local.yaml")
    ap.add_argument("--clean", action="store_true", help="删除缓存后重新探测")
    args = ap.parse_args(argv)

    root = Path(args.skill_root).resolve()
    cfg = _paths.load_config(root)
    cache = _paths.cache_path(cfg, root)

    if args.clean and cache.exists():
        cache.unlink()
        print(f"已删除缓存：{cache}")

    detail = _paths.resolve_all_detailed(cfg, root, use_cache=not args.clean)
    specs = _paths.skill_specs(cfg)

    print("=" * 76)
    print(f"paths 探测（{cfg.get('_file')}）")
    print("=" * 76)
    print(f"{'skill':<6} {'state':<8} {'source':<12} path")
    print("-" * 76)

    ok, missing = 0, []
    resolved = {}
    for key in sorted(specs):
        info = detail.get(key)
        if info and (info["path"] / "SKILL.md").exists():
            ok += 1
            resolved[key] = info["path"]
            src = info["source"]
            if ":" in src:
                kind, _, where = src.partition(":")
                where = Path(where).name if "/" in where or "\\" in where else where
                src = f"{kind}:{where[:12]}"
            print(f"{key:<6} {'OK':<8} {src:<16} {info['path']}")
        else:
            missing.append(key)
            hint = specs[key]["hint"]
            print(f"{key:<6} {'MISSING':<8} {'-':<16} 期望位置：{hint}")

    print("-" * 76)
    print(f"命中 {ok}/{len(specs)}；缺失：{', '.join(missing) if missing else '无'}")

    if missing:
        print("\n缺失的可以：")
        print("  a) 放到本 skill 的同级目录（第二层，最省事）：", root.parent)
        print("  b) 设置环境变量 PAPER_SKILLS_HOME 指向它们的父目录（第一层）")
        print("  c) python scripts/fetch_deps.py --yes  （只对本 skill 的 3 个待拉取项有效）")

    if not args.yes:
        print(f"\n未写入缓存。确认无误后加 --yes（将写入 {cache.name}）。")
        return 0

    if missing:
        print("\n拒绝写入：还有 MISSING。先补齐或显式接受缺失（--allow-missing）。")
        return 2

    p = _paths.write_cache(cfg, root, resolved)
    print(f"\n已写入缓存：{p}")
    print("下次 check_env.py 会直接读它；改目录后跑 --clean 重探。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
