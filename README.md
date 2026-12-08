# paper-referee · 论文审稿总则

给一篇稿子做审稿：按 7 个环节调度 6 个既有 skill，把结果归一化成 P0/P1/P2，
渲染成一份**作者能照着改**的单文件 HTML。三种模式：投稿前体检 / 模拟审稿 / 返修核对。

**只调度不执行；不出接收、拒稿、大修小修结论。**

## 简介

paper-referee 是一个**审稿调度器**，不是审稿模型。它把稿件拆成语言、结构、方法统计、
图表格式、期刊合规、引用、伦理七个环节，派给 6 个现成的开源 skill 去查；
自己只做三件事——**定级**（P0/P1/P2，判据是"能不能在稿内一次核对出真假"）、
**去重合并**（同一问题只出一条，来源留痕）、**渲染**（按优先级 / 按环节 / 按证据形态三视图）。

它的价值不在"能评多深"，而在**每条意见都能指回位置和来源**：一句话说清问题，附页/行/图号，
写清来自哪个 skill、命中哪条规则、为什么是这个档位。查不到的环节显式标 `UNAVAILABLE`
并给出人工清单，绝不凭印象补一条"我觉得这里不太好"。

**不做什么**：不给录用建议，不替作者改稿，不做发表后打假（那是 `paper-forensics` 的活）。

---

## 前置依赖

| 依赖 | 作用 | 必需? | 安装方式 |
|---|---|---|---|
| Python ≥3.11 | 运行时 | 是 | — |
| poppler ≥23（`pdftotext` / `pdftoppm`） | PDF 取料 | 是 | `conda install -c conda-forge poppler` |
| PyYAML | 解析 `paths.yaml` | 是 | `python -m pip install pyyaml --index-url https://pypi.org/simple` |
| numpy / openpyxl | 表格与数值核对 | 否 | 同上；缺了标 DEGRADED |
| #4 fact-checker-skill | 引用存在性 | 是 | 见下 |
| #5 academic-paper-reviewer | 五座位评审 | 是 | 见下 |
| #6 peer-review (K-Dense) | audit 底座 + 7 个 CLI | 是 | 见下 |
| #8 pre-submission-reviewer | 语言与格式 | 是 | **CC-BY-NC-SA-4.0** |
| #11 submission-audit | 期刊合规 + 图号脚本 | 是 | 见下 |
| #12 paper-review | 分轮次 memo（revision 骨架） | 是 | 见下 |
| R + statcheck | p 值批量复核 | 否 | — |

一条命令补齐：

```bash
python scripts/fetch_deps.py --check     # 只看缺什么
python scripts/fetch_deps.py             # dry-run，列计划
python scripts/fetch_deps.py --yes       # 执行（GitHub contents API 逐文件下载）
```

**"放一起就能跑"**：把 6 个依赖目录与本 skill 放在**同一层**，路径会被第二层解析自动命中，
不需要配环境变量。这是最推荐的做法；做不到时按顺序退到：
① `PAPER_SKILLS_HOME` 环境变量 → ② 同级目录 → ③ 常见安装位置探测。

---

## 快速开始

```bash
# 0. 环境自检（六层，必须跑在路由之前）
python scripts/check_env.py --skill-root . --out runs/<id>/env.json
#    exit 2 = 有阻塞项，停

# 1. 路径确认（第一次用跑一次，写缓存）
python scripts/setup_paths.py --skill-root . --yes

# 2. 取料
python scripts/extract.py paper.pdf --out runs/<id>/extracted

# 3. 按 references/routing.yaml 定模式、派单、收结果 → findings.json

# 4. 出报告（先 lint 16 条，不通过不写文件）
python scripts/render_report.py --findings runs/<id>/findings.json \
  --out-dir runs/<id> --common-css <common>/assets/style.css --skill-css assets/style.css
```

`scripts/` 是包内自带的共用层（check_env / extract / render_report / ref 相关）。

---

## 三种模式

| 模式 | 场景 | 产出 | 路由特征 |
|---|---|---|---|
| `precheck` | 投稿前体检 | findings + 三视图 HTML | 七环节全扫，先硬错后判断；**不走 #12** |
| `simulate` | 模拟审稿 | `review-round-N.json` + HTML + 决策摘要 | #5 五座位（主）+ #12 分学科（辅）+ #6 骨架 |
| `revision` | 返修逐条核对 | 核对表 + 未解决清单 | 对齐上一轮 findings，**不重新体检** |

---

## 目录

```
paper-referee/
├── SKILL.md                     # 说明书（≤150 行）
├── README.md                    # 本文件
├── scripts/fetch_deps.py        # 本 skill 专属：知道要拉哪 3 个
├── references/
│   ├── routing.yaml             # 12 条 route + 三模式流水线 + 合并规则
│   ├── paths.yaml               # 三层解析（env / sibling / search）
│   ├── severity.md              # P0/P1/P2 + 六行映射 + 五陷阱 + 反例
│   ├── reuse-boundary.md        # 与 common / paper-forensics 的边界
│   ├── report-spec.md           # 三视图报告规范
│   ├── tone-spec.md             # R1–R5 + 第二人称口吻档 + 套话黑名单
│   ├── redlines.md              # 14 条红线 + 16 条 lint
│   └── gaps.md                  # 四个空环节的人工兜底
├── templates/
│   ├── report.html              # 三视图样例（带 5 条假数据，双击可开）
│   ├── sample/                  # 样例数据与图片
│   ├── findings.schema.json     # 数据格式合同（source_skill 是闸门）
│   ├── revision-table.md
│   ├── self-audit-checklist.md
│   └── issue-card.md
└── assets/style.css             # 视图层样式
```

---

## 许可证

| 依赖 | 许可 | 注意 |
|---|---|---|
| #8 pre-submission-reviewer | **CC-BY-NC-SA-4.0** | 自用/自检无义务；分发原件须署名+非商业；**改后分发**才传染。本 skill 只按路径调用、不复制正文 |
| #11 / #12 / #6 | MIT | 保留版权声明 |
| #4 | 上游未见 LICENSE | 仅本地调用，不随本 skill 分发 |

---

## 本机三个陷阱（不写会失败）

1. **双 Python**：`python` 是 WorkBuddy 自带 3.13，`pip` 指向 conda。一律 `python -m pip`。
2. **pypi 清华源在这台机器坏了**：装包必须带 `--index-url https://pypi.org/simple`。
3. **GitHub 直连 clone 会被拖死**（实测 6 分钟未完成）：`fetch_deps.py` 走 contents API，
   不依赖 git。
