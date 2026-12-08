#!/usr/bin/env python3
"""paperskills-common · render_report.py

findings.json → 单文件 HTML（三视图）+ 出报告前的 16 条 lint。
两个总则共用这一个渲染器；视图配置与样式由各 skill 传入。

原则：
  - lint 不通过 → **不写文件**，退出码 2
  - 单文件自包含：CSS 内联、零 <script>、零外链
  - 三套视图共用同一批条目，只换 group-by（数据结构只有一份）
  - 图片标注永远是叠加层，原图字节不动

用法：
    python render_report.py --findings findings.json --out-dir runs/x \
        --common-css <common>/assets/style.css --skill-css <skill>/assets/style.css
    python render_report.py --findings findings.json --lint-only
"""

from __future__ import annotations

import argparse
import base64
import difflib
import html as H
import json
import re
import sys
from datetime import datetime
from pathlib import Path

VERSION = "2.0.0"
LINT_TOTAL = 16          # 改 lint 条数时同步这里（页脚与文档都引用它）

STAGES = [("lang", "语言与表达"), ("logic", "结构与逻辑"), ("method", "方法与统计规范"),
          ("format", "图表与格式"), ("venue", "期刊匹配与投稿合规"),
          ("ref", "引用与文献"), ("ethics", "伦理与声明")]
STAGE_NAME = dict(STAGES)
SEVS = [("P0", "P0 必须修正（事实与合规错误）"),
        ("P1", "P1 需要处理（影响结论可信度）"),
        ("P2", "P2 建议优化（表达与规范）")]
FORMS = [("text", "文本"), ("figure", "图"), ("table", "表")]
FORM_NAME = dict(FORMS)
SKILL_ENUM = ["#4", "#5", "#6", "#8", "#11", "#12"]
SEAT = {"#4": "fact-checker · Phase-3 引用核验", "#5": "Academic-paper-reviewer",
        "#6": "peer-review · 本地校验器", "#8": "pre-submission-reviewer",
        "#11": "submission-audit · preflight", "#12": "Paper-review · 分轮次 memo"}

DECISION_WORDS = ["接收", "拒稿", "录用", "大修", "小修", "accept", "Accept", "reject", "Reject",
                  "major revision", "minor revision"]
R1_PATTERNS = [
    r"不是一次简单的.{0,12}而是", r"不仅是.{0,12}更是", r"与其说.{0,12}不如说",
    r"从.{0,12}到.{0,12}的(跃迁|跨越|转变)",
    r"(标志着|意味着|折射出|昭示着|让我们看到)",
    r"为.{0,20}(奠定.{0,4}基础|提供.{0,6}范式|打开.{0,6}窗口)",
    r"(里程碑|重大突破|填补空白|首次实现)",
    r"(在当今.{0,10}背景下|随着.{0,20}的快速发展)",
    r"(值得关注的是|不难发现|显而易见|综上所述)",
    # 审稿套话黑名单
    r"建议(作者)?进一步探讨", r"值得进一步研究", r"具有一定的(创新性|学术价值)",
    r"总体而言写得不错", r"希望能增加更多细节", r"建议丰富相关内容",
    r"请作者参考相关文献", r"^(语言|文字)需要润色",
]


# ---------------------------------------------------------------- 工具

def esc(s) -> str:
    return H.escape(str(s), quote=True)


def text_of(f: dict) -> str:
    parts = [f.get("title", ""), f.get("why", ""), f.get("action", "")]
    q = (f.get("material") or {}).get("quote") or {}
    parts.append(q.get("text", ""))
    return "\n".join(parts)


def ratio(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, a, b).ratio()


def ref_key(f: dict) -> str:
    ref = f.get("evidence_ref") or {}
    return "|".join(f"{k}={ref.get(k)}" for k in ("page", "section", "figure", "line") if ref.get(k))


def image_size(p: Path):
    """读图片真实像素尺寸：PNG 读 IHDR，SVG 读 viewBox（都没有就退回 width/height）。"""
    try:
        b = p.read_bytes()
    except OSError:
        return None
    if b[:8] == b"\x89PNG\r\n\x1a\n" and b[12:16] == b"IHDR":
        return int.from_bytes(b[16:20], "big"), int.from_bytes(b[20:24], "big")
    head = b[:600].decode("utf-8", "ignore")
    if "<svg" in head:
        m = re.search(r'viewBox="[-\d.]+[ ,]+[-\d.]+[ ,]+([\d.]+)[ ,]+([\d.]+)"', head)
        if m:
            return int(round(float(m.group(1)))), int(round(float(m.group(2))))
        mw = re.search(r'\bwidth="([\d.]+)', head)
        mh = re.search(r'\bheight="([\d.]+)', head)
        if mw and mh:
            return int(round(float(mw.group(1)))), int(round(float(mh.group(1))))
    return None


def img_mime(b: bytes) -> str:
    """按文件头判图片类型，避免把 jpg/svg 写成 data:image/png 导致裂图。"""
    if b[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if b[:2] == b"\xff\xd8":
        return "image/jpeg"
    if b[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if b[:4] == b"RIFF" and b[8:12] == b"WEBP":
        return "image/webp"
    if b"<svg" in b[:600]:
        return "image/svg+xml"
    return "application/octet-stream"


def canvas_of(m: dict, base_dir) -> tuple[int, int, bool]:
    """画布尺寸：优先图片真实像素 → 声明值 → 兜底。known=False 表示尺寸未确认。

    渲染与 lint 必须用同一个函数，否则"检查用的坐标系"和"画图用的坐标系"会不一致。
    """
    path = m.get("image") or m.get("path")
    if path:
        p = Path(path)
        if not p.is_absolute():
            p = Path(base_dir) / p
        if p.exists():
            size = image_size(p)
            if size:
                return size[0], size[1], True
    if m.get("width") and m.get("height"):
        return int(m["width"]), int(m["height"]), True
    return 640, 260, False


def ann_points(a: dict) -> list[tuple[float, float]]:
    """一条标注占据的所有关键点，用来做越界检查。"""
    t = a.get("type")
    if t == "rect":
        x, y, w, h = a.get("x", 0), a.get("y", 0), a.get("w", 0), a.get("h", 0)
        return [(x, y), (x + w, y + h)]
    if t == "point":
        x, y, r = a.get("x", 0), a.get("y", 0), a.get("r", 9)
        return [(x - r, y - r), (x + r, y + r)]
    if t == "arrow":
        return [(a.get("x1", 0), a.get("y1", 0)), (a.get("x2", 0), a.get("y2", 0))]
    return []


def counts_of(findings: list[dict]) -> dict:
    c = {"P0": 0, "P1": 0, "P2": 0}
    for f in findings:
        if f.get("severity") in c:
            c[f["severity"]] += 1
    return c


# ---------------------------------------------------------------- lint
# 与 references/redlines.md 的 B 部分逐条对应（1–15）。
# 第 10、12 条依赖渲染结果，放在 post_lint() 里补。

def lint(data: dict) -> list[dict]:
    findings = data.get("findings") or []
    cands = data.get("candidates") or []
    run = data.get("run") or {}
    brief = data.get("summary") or {}
    decision = data.get("decision_summary")
    out = []

    def add(i, name, ok, detail=""):
        out.append({"id": i, "name": name, "status": "PASS" if ok else "FAIL", "detail": detail})

    # 1 source_skill（硬闸门）
    bad = [f.get("id") for f in findings if f.get("source_skill") not in SKILL_ENUM]
    add(1, "source_skill 枚举", not bad,
        "" if not bad else f"越界条目：{bad}（只允许 {SKILL_ENUM}，不许 self/AI/综合判断）")

    # 2 evidence_ref
    def has_ref(f):
        ref = f.get("evidence_ref") or {}
        return any(ref.get(k) not in (None, "") for k in ("page", "section", "figure", "line"))
    bad = [f.get("id") for f in findings if not has_ref(f)]
    add(2, "evidence_ref 必填", not bad, "" if not bad else f"缺定位：{bad}")

    # 3 三处枚举
    probs = []
    for f in findings:
        if f.get("severity") not in ("P0", "P1", "P2"):
            probs.append(f"{f.get('id')} severity={f.get('severity')}")
        if f.get("stage") not in STAGE_NAME:
            probs.append(f"{f.get('id')} stage={f.get('stage')}")
        if f.get("evidence_form") not in FORM_NAME:
            probs.append(f"{f.get('id')} evidence_form={f.get('evidence_form')}")
    add(3, "枚举合法（档/环节/形态）", not probs, "" if not probs else "；".join(probs))

    # 4 映射留痕
    bad = []
    for f in findings:
        d = f.get("details") or {}
        if not d.get("mapping_note"):
            bad.append(f.get("id"))
        elif d.get("upstream_label") and not d.get("mapping_rule"):
            bad.append(f.get("id"))
    add(4, "定级留痕", not bad, "" if not bad else f"缺 mapping_note/mapping_rule：{bad}")

    # 5 同源去重
    dups = []
    for i, a in enumerate(findings):
        for b in findings[i + 1:]:
            if a.get("stage") == b.get("stage") and ref_key(a) and ref_key(a) == ref_key(b):
                if ratio(a.get("title", ""), b.get("title", "")) > 0.8:
                    dups.append(f"{a.get('id')}≈{b.get('id')}")
    add(5, "同源去重", not dups, "" if not dups else f"重复：{dups}（合并为一条，另一来源进 also_raised_by）")

    # 6 无录用结论
    hits = []
    for f in findings:
        body = " ".join(str(f.get(k) or "") for k in ("title", "why", "action"))
        for w in DECISION_WORDS:
            if w in body:
                hits.append(f"{f.get('id')}:{w}")
    brief_txt = json.dumps(brief, ensure_ascii=False)
    for w in DECISION_WORDS:
        if w in brief_txt:
            hits.append(f"brief:{w}")
    d_ok = bool(decision.get("disclaimer")) if decision else True
    add(6, "无录用结论", not hits and d_ok,
        "" if not hits and d_ok else f"命中：{hits or '决策摘要缺 disclaimer'}")

    # 7 不用 L 轴
    bad = [f.get("id") for f in findings
           if re.search(r"\bL[0-3]\b", " ".join(str(f.get(k) or "") for k in ("title", "why")))]
    add(7, "不用 L0–L3", not bad, "" if not bad else f"误用 L 轴：{bad}")

    # 8 R1 + 套话
    hits = []
    for f in findings:
        body = text_of(f)
        for p in R1_PATTERNS:
            m = re.search(p, body, re.M)
            if m:
                hits.append(f"{f.get('id')}:{m.group(0)[:18]}")
    add(8, "R1 + 套话", not hits, "" if not hits else f"命中 {len(hits)} 处：{hits[:6]}")

    # 9 动作可执行
    bad = [f.get("id") for f in findings if "请" not in str(f.get("action") or "")]
    add(9, "建议可执行（含「请」）", not bad, "" if not bad else f"缺动作：{bad}")

    # 11 标题长度
    bad = [f.get("id") for f in findings if len(str(f.get("title") or "")) > 40]
    add(11, "标题 ≤40 字", not bad, "" if not bad else f"超长：{bad}")

    # 13 计数一致
    computed = counts_of(findings)
    declared = data.get("counts")
    ok = declared is None or declared == computed
    add(13, "计数一致", ok, "" if ok else f"声明 {declared} ≠ 实算 {computed}")

    # 14 双盲（仅 simulate）
    if run.get("mode") == "simulate" and (run.get("paper") or {}).get("double_blind"):
        blob = json.dumps(data, ensure_ascii=False)
        leaked = [w for w in ("审稿人姓名", "课题组负责人", "作者为") if w in blob]
        add(14, "双盲无身份旁注", not leaked, "" if not leaked else f"泄露：{leaked}")
    else:
        add(14, "双盲（未启用）", True, "")

    # 15 revision 规则
    rev = data.get("revision")
    if run.get("mode") == "revision":
        probs = []
        if not rev:
            probs.append("缺 revision 段")
        else:
            if not rev.get("baseline_round"):
                probs.append("缺 baseline_round")
            for r in rev.get("rows") or []:
                if r.get("status") == "未解决" and not (r.get("note") or r.get("location_in_revision")):
                    probs.append(f"{r.get('finding_id')} 未解决但无理由")
        for f in findings:
            if f.get("round", 1) > 1 and f.get("severity") != "P2":
                probs.append(f"{f.get('id')} 新问题高于 P2")
        add(15, "revision 规则", not probs, "" if not probs else "；".join(probs))
    else:
        add(15, "revision（未启用）", True, "")

    return out


def post_lint(html: str, data: dict, lints: list[dict]) -> list[dict]:
    """第 10 条（零外链）与第 12 条（空节/候选）需要成品 HTML。"""
    # 10 零外链：允许出现在 <code>/<pre> 内的命令与 DOI 文本（它们是证据，不是链接）
    stripped = re.sub(r"<code>.*?</code>", "", html, flags=re.S)
    stripped = re.sub(r"<pre>.*?</pre>", "", stripped, flags=re.S)
    links = re.findall(r"https?://[^\s\"'<>]+", stripped)
    ext = re.findall(r"<(?:script|link)[^>]+(?:src|href)=[\"']https?://", html, re.I)
    ok10 = not links and not ext and "<script" not in html.lower()
    lints.append({"id": 10, "name": "零外链 / 零 JS", "status": "PASS" if ok10 else "FAIL",
                  "detail": "" if ok10 else f"外链 {links[:3]}；外部标签 {ext[:2]}"})

    # 12 空节不许省略 + 候选须写理由（revision 模式换骨架，只查核对表）
    bad = [c.get("id") for c in (data.get("candidates") or []) if not c.get("reason_not_finding")]
    if (data.get("run") or {}).get("mode") == "revision":
        missing = [] if ('class="revision"' in html and "返修核对表" in html) else ["返修核对表"]
    else:
        need = ([f'id="sec-pri-{k}"' for k, _ in SEVS] + [f'id="sec-stage-{k}"' for k, _ in STAGES]
                + [f'id="sec-form-{k}"' for k, _ in FORMS])
        missing = [n for n in need if n not in html]
    ok12 = not missing and not bad
    lints.append({"id": 12, "name": "分节齐全 / 候选有理由",
                  "status": "PASS" if ok12 else "FAIL",
                  "detail": "" if ok12 else f"缺节 {missing[:3]}；候选缺理由 {bad}"})

    # 16 图片标注必须落在画布内、且画布尺寸可确认
    probs = []
    base = data.get("_base") or "."
    for f in data.get("findings") or []:
        m = f.get("material") or {}
        if (m.get("kind") or f.get("evidence_form")) != "figure":
            continue
        anns = m.get("annotations") or []
        if not anns:
            continue
        w, h, known = canvas_of(m, base)
        if not known:
            probs.append(f"{f.get('id')} 画布尺寸无法确认")
            continue
        for a in anns:
            out = [(round(x, 1), round(y, 1)) for x, y in ann_points(a)
                   if not (0 <= x <= w and 0 <= y <= h)]
            if out:
                probs.append(f"{f.get('id')}:{a.get('type')} {out[:1]} 超出 {w}x{h}")
    add_ok = not probs
    lints.append({"id": 16, "name": "标注在画布内", "status": "PASS" if add_ok else "FAIL",
                  "detail": "" if add_ok else "；".join(probs)})

    return sorted(lints, key=lambda x: x["id"])


# ---------------------------------------------------------------- 渲染零件

def bars(items: list[tuple[str, int]], total: int) -> str:
    """横条宽度按总数归一，三个图之间可直接比较。"""
    denom = max(total, 1)
    rows = []
    for key, n in items:
        pct = round(min(n / denom * 100, 100), 1)
        rows.append(f'<div class="bar"><span>{esc(key)}</span>'
                    f'<span class="track"><span class="fill fill-{key}" style="width:{pct}%"></span></span>'
                    f'<span class="val">{n}</span></div>')
    return "".join(rows)


def render_material(f: dict, base_dir: Path) -> str:
    m = f.get("material") or {}
    kind = m.get("kind") or f.get("evidence_form")
    if kind == "text":
        q = m.get("quote") or f.get("quote") or {}
        txt = esc(q.get("text", ""))
        mark = q.get("mark")
        if mark:
            txt = txt.replace(esc(mark), f"<mark>{esc(mark)}</mark>", 1)
        cap = f'<div class="caption">{esc(m.get("caption"))}</div>' if m.get("caption") else ""
        return f'<blockquote class="quote">{txt}</blockquote>{cap}'

    if kind == "figure":
        path = m.get("image") or m.get("path")
        raw = b""
        if path:
            p = Path(path)
            if not p.is_absolute():
                p = base_dir / p
            if p.exists():
                raw = p.read_bytes()
        if not raw:
            return '<div class="empty">图片未随 findings 提供（image 路径不可读），此处仅留位置。</div>'
        b64 = base64.b64encode(raw).decode()
        mime = img_mime(raw)
        w, h, known = canvas_of(m, base_dir)
        if not known:
            return ('<div class="empty">图片画布尺寸未确认（既读不到图片，也没写 width/height），'
                    '标注无法定位，此处只留位置。</div>')
        ann = ""
        for a in m.get("annotations") or []:
            if a.get("type") == "rect":
                ann += (f'<rect x="{a.get("x",0)}" y="{a.get("y",0)}" width="{a.get("w",10)}" '
                        f'height="{a.get("h",10)}" fill="none" stroke="#1f5fbf" stroke-width="2"/>'
                        f'<text x="{a.get("x",0)+4}" y="{max(0, a.get("y",0)-5)}">{esc(a.get("label",""))}</text>')
            elif a.get("type") == "arrow":
                ann += (f'<line x1="{a.get("x1",0)}" y1="{a.get("y1",0)}" x2="{a.get("x2",0)}" '
                        f'y2="{a.get("y2",0)}" stroke="#1f5fbf" stroke-width="2" marker-end="url(#arw)"/>')
            elif a.get("type") == "point":
                # 圈点：空心圆 + 圆心实点 + 右侧标签；r 可调，默认 9
                px, py = a.get("x", 0), a.get("y", 0)
                pr = a.get("r", 9)
                ann += (f'<circle cx="{px}" cy="{py}" r="{pr}" fill="none" stroke="#1f5fbf" stroke-width="2"/>'
                        f'<circle cx="{px}" cy="{py}" r="2" fill="#1f5fbf"/>'
                        f'<text x="{px + pr + 4}" y="{py + 3}">{esc(a.get("label",""))}</text>')
            else:
                # 未知类型不静默吞掉：留一条注释进 HTML，便于排查
                ann += f'<!-- 未实现的标注类型：{esc(a.get("type"))} -->'
        defs = ('<defs><marker id="arw" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" '
                'markerHeight="6" orient="auto"><path d="M0,0 L10,5 L0,10" fill="#1f5fbf"/></marker></defs>')
        fid = f.get("id", "x")
        cap = f'<figcaption class="caption">{esc(m.get("caption",""))}</figcaption>' if m.get("caption") else ""
        return (
            f'<figure class="annot">'
            f'<input type="checkbox" id="ann-{fid}" checked>'
            f'<label class="annot-label" for="ann-{fid}">显示标注（取消勾选看原图）</label>'
            f'<span class="wrap"><img alt="{esc(m.get("alt") or f.get("title",""))}" '
            f'src="data:{mime};base64,{b64}">'
            f'<svg class="overlay" viewBox="0 0 {w} {h}" preserveAspectRatio="none">{defs}{ann}</svg></span>'
            f'{cap}</figure>'
        )

    if kind == "table":
        header = "".join(f"<th>{esc(x)}</th>" for x in m.get("header") or [])
        hi = {tuple(x) for x in (m.get("highlight") or [])}
        rows = []
        for ri, row in enumerate(m.get("rows") or []):
            cells = []
            for ci, cell in enumerate(row):
                cls = ' class="hi"' if (ri, ci) in hi else ""
                cells.append(f"<td{cls}>{esc(cell)}</td>")
            rows.append(f"<tr>{''.join(cells)}</tr>")
        cap = f'<div class="caption">{esc(m.get("caption",""))}</div>' if m.get("caption") else ""
        note = f'<div class="caption">{esc(m.get("note"))}</div>' if m.get("note") else ""
        return (f'<table class="data"><thead><tr>{header}</tr></thead>'
                f'<tbody>{"".join(rows)}</tbody></table>{cap}{note}')

    return '<div class="empty">材料缺失</div>'


def render_finding(f, sfx: str, base_dir: Path) -> str:
    fid = f.get("id", "F-000")
    sev = f.get("severity", "P1")
    stage = f.get("stage", "logic")
    det = f.get("details") or {}
    label = "【实测】" if det.get("measured") else "【依据】"
    also = det.get("also_raised_by") or []
    also_txt = f'（同源：{esc(", ".join(also))}）' if also else ""
    skill_line = f'{esc(f.get("source_skill",""))} · {esc(SEAT.get(f.get("source_skill",""), ""))}'
    if f.get("skill_seat"):
        skill_line += f' · {esc(f["skill_seat"])} 席位'
    raw = esc(det.get("raw_output") or "（上游未提供原始输出）")
    params = esc(det.get("params") or "—")
    mapping = (f'原标签 {esc(det.get("upstream_label") or "无（直接判定）")} → '
               f'<b>{esc(sev)}</b><br>规则：{esc(det.get("mapping_rule") or "—")}<br>'
               f'留痕：{esc(det.get("mapping_note") or "—")}')
    what = esc(f.get("skill_did") or f.get("why", "")) if f.get("skill_did") else esc(f.get("why", ""))

    return f'''
<article class="finding is-{sev}" id="{fid}{sfx}">
  <div class="head">
    <span class="fid">{esc(fid)}</span>
    <span class="sev sev-{sev}">{esc(sev)}</span>
    <span class="stage-tag">{esc(STAGE_NAME.get(stage, stage))}</span>
    <span class="ftitle">{esc(f.get("title",""))}</span>
  </div>
  <dl>
    <dt>位置</dt><dd>{esc(f.get("location_text") or ref_key(f).replace("|", " · "))}</dd>
    <dt>原始材料</dt><dd class="material">{render_material(f, base_dir)}</dd>
    <dt>使用的 skill</dt><dd class="src">{skill_line}{also_txt}</dd>
    <dt>skill 做了什么</dt><dd>{what}</dd>
    <dt>为什么算问题</dt><dd>{esc(f.get("why",""))}</dd>
    <dt>建议怎么改</dt><dd>{esc(f.get("action",""))}</dd>
  </dl>
  <details class="probe">
    <summary>{label}</summary>
    <details><summary>参数与阈值</summary><pre>{params}</pre></details>
    <details><summary>原始输出</summary><pre>{raw}</pre></details>
    <details><summary>定级留痕</summary><div class="mapping">{mapping}</div></details>
  </details>
  <a class="back" href="#toc{sfx}">↑ 回到目录</a>
</article>'''


def section_pool(findings, key, value) -> list[dict]:
    return [f for f in findings if f.get(key) == value]


def render_view(data, kind: str) -> str:
    findings = data.get("findings") or []
    run = data.get("run") or {}
    unavailable = {u["stage"]: u for u in (run.get("unavailable") or [])}
    sfx = {"pri": "", "stage": "-s", "form": "-f"}[kind]
    groups = []
    if kind == "pri":
        for key, title in SEVS:
            groups.append((key, title, section_pool(findings, "severity", key), None))
    elif kind == "stage":
        scope = run.get("checked_scope") or {}
        for key, title in STAGES:
            note = scope.get(key)
            t = f"{title}（{note}）" if note else title
            groups.append((key, t, section_pool(findings, "stage", key), unavailable.get(key)))
    else:
        for key, title in FORMS:
            groups.append((key, title, section_pool(findings, "evidence_form", key), None))

    toc, body = [], []
    for key, title, items, unav in groups:
        sid = f"sec-{kind}-{key}"
        trap = ' data-stage="%s"' % key if kind == "stage" else ""
        toc.append(f'<li><a href="#{sid}">{esc(title.split("（")[0])}</a>'
                   f'<span class="n">{len(items)}</span>')
        if items:
            toc.append("<ul>")
            for i in items:
                toc.append(f'<li><a href="#{i["id"]}{sfx}">{esc(i["id"])} '
                           f'{esc((i.get("title") or "")[:16])}</a></li>')
            toc.append("</ul>")
        toc.append("</li>")

        body.append(f'<h2 id="{sid}"{trap}>{esc(title)}</h2>')
        if unav:
            body.append(f'<div class="unavailable"><b>【本次未检查】</b>{esc(unav.get("reason",""))}'
                        f'；影响范围：{esc(unav.get("impact",""))}。'
                        f'<br>你可以自己看：{esc(unav.get("manual_checklist","references/gaps.md"))}</div>')
        if not items and not unav:
            body.append('<div class="empty">无（该环节本次无条目）</div>')
        for f in items:
            body.append(render_finding(f, sfx, Path(data.get("_base", "."))))

    return f'''
<section class="view view-{kind}" id="view-{kind}">
  <div class="layout">
    <aside class="sidebar"><nav class="toc" id="toc{sfx}"><h3>目录 · {'按优先级' if kind=='pri' else ('按环节' if kind=='stage' else '按证据形态')}</h3><ol>{''.join(toc)}</ol></nav></aside>
    <div class="stream">{''.join(body)}</div>
  </div>
</section>'''


def render_brief(brief: dict) -> str:
    if not brief:
        return ""
    def li(xs):
        return "<ul>" + "".join(f"<li>{esc(x)}</li>" for x in xs) + "</ul>" if xs else "<p>无</p>"
    res = brief.get("results") or {}
    if res:
        head = "".join(f"<th>{esc(x)}</th>" for x in res.get("header") or [])
        rows = "".join("<tr>" + "".join(f"<td>{esc(c)}</td>" for c in r) + "</tr>"
                       for r in res.get("rows") or [])
        res_html = f"<table><thead><tr>{head}</tr></thead><tbody>{rows}</tbody></table>"
    else:
        res_html = "<p>无</p>"
    return f'''
<section class="brief">
  <h2>稿件概要<span class="note">客观复述，不含意见；无内容写「无」</span></h2>
  <div class="brief-grid">
    <section><h4>1 研究问题与假设</h4><p>{esc(brief.get("question") or "无")}</p></section>
    <section><h4>2 方法与数据</h4>{li(brief.get("methods"))}</section>
    <section><h4>3 主要结果</h4>{res_html}</section>
    <section><h4>4 结果解读</h4>{li(brief.get("interpretation"))}</section>
    <section><h4>5 局限与不确定性</h4>{li(brief.get("limitations"))}</section>
    <section><h4>6 本轮修改优先级</h4><p>{esc(brief.get("priority") or "无")}</p></section>
  </div>
</section>'''


def render_revision(rev: dict) -> str:
    if not rev:
        return ""
    rows = []
    for r in rev.get("rows") or []:
        loc = r.get("location_in_revision") or "—"
        cls = {"已解决": "ok", "部分解决": "part", "未解决": "bad", "合理反驳": "rebut"}.get(r.get("status"), "")
        rows.append(f'<tr><td>{esc(r.get("finding_id"))}</td><td>{esc(r.get("author_claim"))}</td>'
                    f'<td>{esc(loc)}</td><td class="{cls}">{esc(r.get("status"))}</td>'
                    f'<td>{esc(r.get("remaining_action") or "—")}</td></tr>')
    open_items = "".join(f"<li>{esc(x)}</li>" for x in rev.get("open_items") or [])
    return f'''
<section class="revision">
  <h2>返修核对表（第 {esc(rev.get("baseline_round"))} 轮 → 本轮）</h2>
  <table class="data"><thead><tr><th>id</th><th>作者声称</th><th>稿中定位</th><th>status</th><th>仍需动作</th></tr></thead>
  <tbody>{''.join(rows)}</tbody></table>
  <h3>未闭合清单</h3>{'<ul>' + open_items + '</ul>' if open_items else '<div class="empty">无</div>'}
</section>'''


def render(data: dict, common_css: str, skill_css: str, lints: list[dict]) -> str:
    run = data.get("run") or {}
    paper = run.get("paper") or {}
    findings = data.get("findings") or []
    c = counts_of(findings)
    unf = run.get("unavailable") or []
    mode_label = {"precheck": "投稿前体检", "simulate": "模拟审稿", "revision": "返修核对"}.get(
        run.get("mode"), run.get("mode") or "")
    r1_hits = sum(1 for l in lints if l["id"] == 8 and l["status"] == "FAIL")

    banner = ""
    if unf:
        items = "".join(f"<li><b>{esc(STAGE_NAME.get(u['stage'], u['stage']))}</b>：{esc(u['reason'])}"
                        f"（影响：{esc(u.get('impact',''))}）</li>" for u in unf)
        banner = (f'<div class="banner"><b>本次有 {len(unf)} 个环节未检查</b>'
                  f'<ul>{items}</ul>其余环节正常。</div>')

    stage_counts = [(k, len(section_pool(findings, "stage", k))) for k, _ in STAGES]
    form_counts = [(k, len(section_pool(findings, "evidence_form", k))) for k, _ in FORMS]
    summary = f'''
<section class="summary">
  <h2>汇总</h2>
  <div class="bars">
    <div class="barblock"><h4>按优先级分布</h4>{bars([(k, c[k]) for k, _ in SEVS], len(findings))}</div>
    <div class="barblock"><h4>按环节分布</h4>{bars(stage_counts, len(findings))}</div>
    <div class="barblock"><h4>按证据形态分布</h4>{bars(form_counts, len(findings))}</div>
  </div>
</section>'''

    decision = ""
    if data.get("decision_summary"):
        d = data["decision_summary"]
        road = "".join(f"<li>{esc(x)}</li>" for x in d.get("roadmap") or [])
        decision = f'''
<section class="decision">
  <h2>决策摘要（来自 #5，不构成录用建议）</h2>
  <p>{esc(d.get("text",""))}</p>
  {('<ol>' + road + '</ol>') if road else ''}
  <p class="note">{esc(d.get("disclaimer") or "本节来自 #5，不构成录用/拒稿建议，不计入 P 计数。")}</p>
</section>'''

    cands = data.get("candidates") or []
    cand_html = ""
    if cands:
        rows = "".join(f'<div class="cand"><b>{esc(x.get("id"))}</b> {esc(x.get("title"))}'
                       f'<div class="why">未进 findings 的理由：{esc(x.get("reason_not_finding"))}'
                       f'{"；" + esc(x.get("note")) if x.get("note") else ""}</div></div>' for x in cands)
        cand_html = f'<section class="candidates"><h2>候选（不构成意见）</h2>{rows}</section>'

    rev = render_revision(data.get("revision")) if run.get("mode") == "revision" else ""
    if rev:
        views, switch_block = "", ""            # revision 换骨架，不渲染三视图，也不留空开关
    else:
        views = render_view(data, "pri") + render_view(data, "stage") + render_view(data, "form")
        switch_block = '''
<input type="radio" name="view" id="v-pri" checked>
<input type="radio" name="view" id="v-stage">
<input type="radio" name="view" id="v-form">
<nav class="switches" aria-label="视图切换">
  <label for="v-pri">按优先级</label>
  <label for="v-stage">按环节</label>
  <label for="v-form">按证据形态</label>
</nav>'''

    env = run.get("env") or {}
    env_line = (f"check_env {env.get('status','?')} · "
                f"{env.get('counts',{}).get('ok','?')}/{env.get('counts',{}).get('total','?')} 项通过")
    skills = "、".join(run.get("skills_used") or []) or "—"

    return f'''<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(paper.get("title","稿件"))} · 审稿意见</title>
<style>
{common_css}
{skill_css}
</style>
</head>
<body>
<main class="page">
<header>
  <div class="kicker">PAPER REFEREE · {esc(mode_label)}</div>
  <h1>{esc(paper.get("title","（未命名稿件）"))}</h1>
  <table class="meta">
    <tr><th>目标期刊</th><td>{esc(paper.get("venue") or "未指定")}</td></tr>
    <tr><th>稿件类型</th><td>{esc(paper.get("type") or "—")}</td></tr>
    <tr><th>评审轮次</th><td>第 {esc(paper.get("round",1))} 轮</td></tr>
    <tr><th>检测时间</th><td>{esc(run.get("generated_at") or datetime.now().isoformat(timespec="seconds"))}</td></tr>
    <tr><th>使用的 skill</th><td>{esc(skills)}</td></tr>
    <tr><th>环境快照</th><td>{esc(env_line)}</td></tr>
  </table>
</header>
{banner}
{render_brief(data.get("summary") or {})}
{summary}
{switch_block}
<div class="views">{views}</div>
{rev}
{decision}
{cand_html}
<footer>
  <p><strong>分级：</strong>P0 = 可核对且二元为假（影响结论或违反硬规）；P1 = 需判断但判断收敛；P2 = 只动表达。</p>
  <p><strong>计数：</strong>P0 {c['P0']} 条 · P1 {c['P1']} 条 · P2 {c['P2']} 条；候选 {len(cands)} 条（不计入）。</p>
  <p><strong>免责：</strong>本报告为审稿意见整理，不构成录用/拒稿建议，也不构成学术不端认定。</p>
  <p><strong>自检：</strong>R1/套话命中 {r1_hits} 处，已改写；lint {LINT_TOTAL} 条通过。</p>
  <p><strong>环境：</strong>{esc(env_line)}；本报告生成于 {esc(run.get("generated_at") or "")}，共调用 {len(run.get("skills_used") or [])} 个 skill。</p>
  <p><strong>语体：</strong>本报告语体为内部审阅用途，不作为投稿正文范式。</p>
</footer>
</main>
</body>
</html>'''


# ---------------------------------------------------------------- 主流程

def main(argv=None):
    ap = argparse.ArgumentParser(description="findings.json → 三视图单文件 HTML")
    ap.add_argument("--findings", required=True)
    ap.add_argument("--out-dir", default="")
    ap.add_argument("--common-css", default="")
    ap.add_argument("--skill-css", default="")
    ap.add_argument("--lint-only", action="store_true")
    ap.add_argument("--out", default="report.html")
    args = ap.parse_args(argv)

    fp = Path(args.findings).resolve()
    data = json.loads(fp.read_text(encoding="utf-8"))
    data["_base"] = str(fp.parent)

    common_css = Path(args.common_css).read_text(encoding="utf-8") if args.common_css else ""
    skill_css = Path(args.skill_css).read_text(encoding="utf-8") if args.skill_css else ""

    lints = lint(data)
    html = render(data, common_css, skill_css, lints)
    lints = post_lint(html, data, lints)          # 第 10、12 条要看成品

    fails = [l for l in lints if l["status"] == "FAIL"]
    if args.lint_only or fails:
        for l in lints:
            mark = "PASS" if l["status"] == "PASS" else "FAIL"
            print(f"  [{mark}] {l['id']:>2}. {l['name']}" + (f" — {l['detail']}" if l["detail"] else ""))
        npass = len([l for l in lints if l["status"] == "PASS"])
        print(f"\nlint {npass}/{len(lints)} 通过")
        if fails:
            print(f"拒绝渲染：{len(fails)} 条不通过。按 redlines.md 修完再跑。")
            return 2
        if args.lint_only:
            return 0

    out_dir = Path(args.out_dir) if args.out_dir else fp.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / args.out
    out.write_text(html, encoding="utf-8")

    n_script = html.lower().count("<script")
    n_http = len(re.findall(r"https?://", re.sub(r"<code>.*?</code>", "", html, flags=re.S)))
    print(f"写出 {out}  {len(html)/1024:.1f} KB  script={n_script}  http={n_http}  "
          f"findings={len(data.get('findings') or [])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
