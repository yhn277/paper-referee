#!/usr/bin/env python3
"""paperskills-common · extract.py

取料层：PDF → 文本 + 按页图 + 图元清单。纯技术，零领域语义。

用法：
    python extract.py paper.pdf --out runs/<id>/extracted
    python extract.py paper.pdf --out out --pages 1-6 --dpi 200
    python extract.py draft.docx --out out          # 不处理 docx，只提示转换
    python extract.py paper.txt --out out           # 纯文本直通（记为 passthrough）

产出（--out 目录内）：
    paper.txt            正文（pdftotext -layout）
    paper.raw.txt        pdftotext -raw（双栏易错，仅备查）
    pages/page-001.png   按页位图（默认 300 dpi，可关）
    images.json          图元清单（pdfimages -list，按宽过滤）
    meta.json            页数、字符数、命令、耗时、警告

退出码：0 成功；2 部分失败（可继续）；3 输入不存在/类型不支持；4 poppler 缺失
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

VERSION = "1.0.0"


def run(cmd: list[str], timeout: int = 300) -> tuple[int, str, str]:
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                          encoding="utf-8", errors="replace")
    return proc.returncode, proc.stdout or "", proc.stderr or ""


def parse_pages(spec: str | None) -> tuple[int | None, int | None]:
    if not spec:
        return None, None
    m = re.fullmatch(r"\s*(\d+)\s*(?:-\s*(\d+))?\s*", spec)
    if not m:
        raise SystemExit(f"FATAL: --pages 只接受 '3' 或 '1-6'，收到 {spec!r}")
    first = int(m.group(1))
    last = int(m.group(2)) if m.group(2) else first
    if last < first:
        raise SystemExit("FATAL: --pages 区间反了")
    return first, last


def pdfimages_inventory(pdf: Path, min_width: int) -> tuple[list[dict], str]:
    """pdfimages -list 的表格 → 结构化清单。列：page num type width height ..."""
    code, out, err = run(["pdfimages", "-list", str(pdf)])
    if code != 0:
        return [], err.strip()
    rows: list[dict] = []
    for line in out.splitlines():
        line = line.strip()
        if not line or line.startswith("page") or line.startswith("-"):
            continue
        parts = line.split()
        if len(parts) < 5:
            continue
        try:
            rec = {"page": int(parts[0]), "num": int(parts[1]), "type": parts[2],
                   "width": int(parts[3]), "height": int(parts[4])}
        except ValueError:
            continue
        rec["usable"] = rec["width"] >= min_width
        rows.append(rec)
    return rows, ""


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="paperskills-common 取料")
    ap.add_argument("input", help="PDF（或 .txt/.md 直通）")
    ap.add_argument("--out", required=True, help="输出目录")
    ap.add_argument("--pages", help="只取这些页，如 1-6；默认全部")
    ap.add_argument("--dpi", type=int, default=300, help="按页图分辨率，默认 300")
    ap.add_argument("--no-images", action="store_true", help="不生成按页位图")
    ap.add_argument("--min-image-width", type=int, default=500,
                    help="pdfimages 清单里视为可用的最小宽度，默认 500")
    args = ap.parse_args(argv)

    src = Path(args.input)
    if not src.exists():
        print(f"FATAL: 输入不存在：{src}", file=sys.stderr)
        return 3
    suffix = src.suffix.lower()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    started = time.time()
    commands: list[str] = []
    warnings: list[str] = []
    meta: dict = {
        "tool": "paperskills-common/extract.py",
        "version": VERSION,
        "input": str(src.resolve()),
        "out": str(out.resolve()),
        "generated_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "commands": commands,
        "warnings": warnings,
        "pages": None,
        "text_chars": 0,
        "images": {"total": 0, "usable": 0, "min_width": args.min_image_width},
        "mode": "pdf",
    }

    # ---------- 直通模式 ----------
    if suffix in {".txt", ".md", ".markdown", ".tex"}:
        dst = out / "paper.txt"
        shutil.copyfile(src, dst)
        text = dst.read_text(encoding="utf-8", errors="replace")
        meta.update(mode="passthrough", text_chars=len(text),
                    pages=text.count("\f") + 1 if "\f" in text else None)
        warnings.append("非 PDF 输入：未做分页与图元抽取，图相关环节应标 UNAVAILABLE")
        (out / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2),
                                       encoding="utf-8")
        print(f"OK  passthrough  {dst}  chars={len(text)}")
        return 0

    if suffix != ".pdf":
        print(f"FATAL: 不支持的类型 {suffix}。docx 请先另存为 PDF："
              f"Word → 文件 → 导出 → PDF", file=sys.stderr)
        return 3

    if not shutil.which("pdftotext") or not shutil.which("pdftoppm"):
        print("FATAL: 缺 poppler（pdftotext/pdftoppm）。"
              "装法：conda install -c conda-forge poppler", file=sys.stderr)
        return 4

    first, last = parse_pages(args.pages)
    page_args = ["-f", str(first), "-l", str(last)] if first else []

    # ---------- 文本 ----------
    txt = out / "paper.txt"
    cmd = ["pdftotext", "-layout", *page_args, str(src), str(txt)]
    commands.append(" ".join(cmd))
    code, _, err = run(cmd)
    if code != 0:
        print(f"FATAL: pdftotext 失败：{err.strip()}", file=sys.stderr)
        return 2
    text = txt.read_text(encoding="utf-8", errors="replace")
    meta["text_chars"] = len(text)
    if len(text.strip()) < 200:
        warnings.append("正文少于 200 字符：可能是扫描件（无文字层），需 OCR，本工具不提供")

    raw = out / "paper.raw.txt"
    cmd = ["pdftotext", "-raw", *page_args, str(src), str(raw)]
    commands.append(" ".join(cmd))
    run(cmd)

    # ---------- 页数 ----------
    code, out_pdfinfo, _ = run(["pdfinfo", str(src)])
    m = re.search(r"^Pages:\s+(\d+)", out_pdfinfo, re.M) if code == 0 else None
    meta["pages"] = int(m.group(1)) if m else None
    if meta["pages"] is None:
        warnings.append("pdfinfo 未取到页数")

    # ---------- 图元清单 ----------
    inv, err = pdfimages_inventory(src, args.min_image_width)
    if err:
        warnings.append(f"pdfimages -list 失败：{err}")
    else:
        usable = [r for r in inv if r["usable"]]
        meta["images"] = {"total": len(inv), "usable": len(usable),
                          "min_width": args.min_image_width,
                          "by_page": {str(p): sum(1 for r in usable if r["page"] == p)
                                      for p in sorted({r["page"] for r in usable})}}
        (out / "images.json").write_text(json.dumps(inv, ensure_ascii=False, indent=2),
                                         encoding="utf-8")
        if len(inv) > 200 and len(usable) < 20:
            warnings.append("图元碎片过多（>200）且可用图 <20：PDF 可能是矢量/嵌入重编码，"
                            "按页位图更可靠")

    # ---------- 按页位图 ----------
    if not args.no_images:
        pages_dir = out / "pages"
        pages_dir.mkdir(exist_ok=True)
        stem = pages_dir / "page"
        cmd = ["pdftoppm", "-r", str(args.dpi), "-png", *page_args, str(src), str(stem)]
        commands.append(" ".join(cmd))
        code, _, err = run(cmd, timeout=900)
        if code != 0:
            warnings.append(f"pdftoppm 失败：{err.strip()}")
        else:
            made = sorted(pages_dir.glob("page-*.png"))
            meta["page_images"] = len(made)
            if made:
                meta["page_image_example"] = str(made[0])

    meta["elapsed_s"] = round(time.time() - started, 1)
    (out / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2),
                                   encoding="utf-8")

    print(f"OK  {src.name}  pages={meta['pages']}  chars={meta['text_chars']}  "
          f"images usable={meta['images']['usable']}/{meta['images']['total']}  "
          f"page_png={meta.get('page_images', 0)}  {meta['elapsed_s']}s")
    for w in warnings:
        print(f"  WARN  {w}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
