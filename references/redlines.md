# 红线与输出自检 lint

> **A 部分**是"做之前不许做的事"，**B 部分是"出报告前必须跑过的检查"**。
> B 部分由 `scripts/render_report.py --lint-only` 执行；
> **lint 不通过不写文件**，退出码 2。写在文档里给人看的检查等于没检查，所以每条都给判定式与修复动作。

---

## A · 十一条红线（违反即停手，不是"注意一下"）

| # | 红线 | 判定式 | 违反后怎么办 |
|---|---|---|---|
| 1 | **只调度不执行** | 报告里是否出现本 skill 自己下的判断（"该研究创新性不足""论证存在漏洞"），而 `source_skill` 指向不存在的 skill？ | 停。删掉该条，改调 #5 / #8；或把 `source_skill` 改成真实来源 |
| 2 | **不出接收/拒稿/大修小修结论** | 全文是否出现 `接收 / 拒稿 / 录用 / 大修 / 小修 / accept / reject / major revision`？ | 停。删句。#8 的 `Submission recommendation` 只能改写为「投稿就绪度」 |
| 3 | **不沿用 L0–L3** | 是否用 `L0/L1/L2/L3` 描述审稿 finding 的等级？ | 停。改 P0/P1/P2；打假侧证据等级只能出现在 `details.defer_to` |
| 4 | **不 vendor 打假总则的代码** | 本 skill 的 `scripts/` 里是否有从 `paper-forensics/` 复制的实现？ | 停。下沉到 `paperskills-common/`，两边都改为调用 |
| 5 | **不 import/exec `paper-forensics`** | 是否 `import` 或 `subprocess` 调了它的 scripts / references？ | 停。改调 common；无法替代就标 UNAVAILABLE |
| 6 | **`source_skill` 越界即失败** | 是否出现 `"self"` / `"综合判断"` / `"AI"` / 空值 / 枚举外值？ | **拒绝渲染**（lint 第 1 条），补真实来源或删除该条 |
| 7 | **拉不到的 skill 标 UNAVAILABLE，不许凭知识顶上** | #8 缺失时是否仍给出了语言/图表意见？ | 整份作废。删掉该环节全部条目，改挂红横幅 + 人工清单 |
| 8 | **每条 finding 必须有 `evidence_ref`** | 页 / 节 / 图号 / 行号是否至少有一项？ | 该条移入 `candidates[]`，补齐后才许进 findings |
| 9 | **`revision` 无 baseline 或 #12 未到位，不许进** | 是否在缺 `review-round-N.json` 或缺 #12 时仍跑 revision？ | 停。退回 precheck 并说明原因；**不许自造轮次结构** |
| 10 | **HTML 不许外链** | 输出是否含 `http(s)://`、`//cdn`、外链字体/脚本？ | 改内联；lint 第 10 条会拦 |
| 11 | **#5 与 #12 不许各出一条同源意见** | 同一 stage + 同一 evidence_ref 是否出现两条，且 source 分别为 #5 与 #12？ | 合并为一条（source=#5），另一条进 `details.also_raised_by[]` |
| 12 | **装环境、拉依赖必须先 dry-run** | 是否不带 `--yes` 就直接装了 / 直接拉了？ | 停。`install_deps.py` / `fetch_deps.py` 默认 dry-run，先给人看计划 |
| 13 | **`paths.yaml` 不许写死绝对路径** | 是否出现 `C:/` / `/home/` 一类硬编码根？ | 改成三层解析（env / sibling / search）；本机兜底只能留在注释里且标注"可删" |
| 14 | **「稿件概要」区不许出现任何意见** | 六节里是否有"建议""不足""应改为"？ | 删掉，移进 findings；该区只复述，不是评审 |

**一条总口径（不属于上面十一条，但同样不许违反）**：
**"查不了"只能写成"查不了"。** 没能力的环节一律写 `【本次未检查】+ 原因 + 人工清单`，
不许写"未见异常""未发现明显问题"。判断权交给作者，是这份材料唯一站得住的立场。

---

## B · lint 检查表（`render_report.py --lint-only` 逐条执行）

输入：`findings.json`（含 `run / findings / candidates / decision_summary`）；
输出：`lint.json` + 通过/不通过。

| # | 检查名 | 判定式 | 不通过的动作 |
|---|---|---|---|
| 1 | `source_skill` 枚举 | `all(f.source_skill in ["#4","#5","#6","#8","#11","#12"])` | **FAIL 终止**，拒绝渲染（闸门，不是警告） |
| 2 | `evidence_ref` 必填 | 每条至少含 `page / section / figure / line` 之一且值非空 | FAIL：该条移入 candidates |
| 3 | 枚举合法 | `severity ∈ {P0,P1,P2}`、`stage ∈ 7 环节`、`evidence_form ∈ {text,figure,table}` | FAIL：拒绝渲染（枚举外值一律视为未定级） |
| 4 | 映射留痕 | 有 `upstream_label` 时必须同时有 `mapping_rule` 与 `mapping_note`；无 label 时可只写 `mapping_note: "本 skill 直接判定"` | FAIL：补写三行 |
| 5 | 同源去重 | 不存在两条满足 `stage 相同` 且 `evidence_ref 相同` 且 `标题相似度 > 0.8` | FAIL：合并，另一来源进 `also_raised_by[]` |
| 6 | 无录用结论 | 全文（含 decision_summary 之外的所有文本）不含 `接收/拒稿/录用/大修/小修/accept/reject` | FAIL：删句；`decision_summary` 内 #5 原文命中时只允许出现"编辑决策"四字以下的引用并加免责句 |
| 7 | 不用 L 轴 | findings 中不出现 `L0–L3` 作为等级；仅允许 `details.defer_to` 里出现 | FAIL：改写 |
| 8 | R1 + 套话黑名单 | 扫 `tone-spec.md` §2 R1 与 §4 套话；命中数必须写进页脚 | 命中即改写；页脚缺命中数 = FAIL |
| 9 | 动作可执行 | 每条 `action` 非空，且含「请」或明确动词；不得与 `quote` 重复率 > 0.9 | FAIL：改写为「位置 + 动作」 |
| 10 | 零外链 | 渲染后 HTML 不含 `https?://`（`<code>` 内命令与 DOI 文本除外）、不含 `//cdn`、无外链 `<link>`/`<script src>` | FAIL：改内联，重渲染 |
| 11 | 标题长度 | `len(f.title) <= 40` | FAIL：截断或改写 |
| 12 | 空节与候选 | 三视图的 13 个分节（3 P + 7 环节 + 3 形态）全部存在；`candidates[]` 每条的 `reason_not_finding` 非空 | FAIL：补节 / 补理由 |
| 13 | 计数一致 | 页脚 P0/P1/P2 计数 = findings 实际计数；`decision_summary` 不计入 | FAIL：重算 |
| 14 | 双盲（仅 simulate） | 全文不含作者/审稿人身份旁注；`review-round-N.json` 同样不含 | FAIL：整份作废（P0 流程错） |
| 15 | revision 专用 | `status ∈ {已解决, 部分解决, 未解决, 合理反驳}`；`未解决` 必带 `reason`；新增问题 `severity == "P2"` 且 `round == baseline_round + 1` | FAIL：改判或移出本轮 |
| 16 | 标注在画布内 | 每条 `annotations[]` 的关键点（rect 两角 / point 圆心±r / arrow 两端）都满足 `0 ≤ x ≤ 画布宽`、`0 ≤ y ≤ 画布高`；画布尺寸优先取图片真实像素（PNG IHDR），取不到再看 `width/height` | FAIL：拒绝渲染（标注被裁掉 = 该条证据看不见，不能出版） |

**执行顺序**：1 → 3 → 2 → 5 → 4 → 6 → 7 → 9 → 11 → 13 → 14 → 15 → 16 → 8 → **渲染** → 10、12（这两条要看成品 HTML）。
第 1、3 条 FAIL 直接终止，不进入渲染（后面的检查没有意义）。

### 第 1 条为什么是闸门

本 skill 最大的风险不是"判错档"，而是**退化成第二个 #5 或 #8**——自己写意见而不派单。
`source_skill` 是唯一能用结构拦住这件事的字段：写成 `"self"` 就说明这条意见没有来源。
所以它不是"提醒补一下"，而是**拒绝渲染**。

### 第 5 条的实现细节（同源判定）

```python
def same_issue(a, b):
    if a["stage"] != b["stage"]:
        return False
    if a["evidence_ref"] != b["evidence_ref"]:
        return False
    return difflib.SequenceMatcher(None, a["title"], b["title"]).ratio() > 0.8
```

命中后保留 `source_skill` 优先级高的那条（`#5 > #12 > #6 > #8 > #11 > #4`），
另一条写进 `details.also_raised_by[]`，**不保留正文**。

### 第 9 条的判定细则

"可执行"不是"有字"。以下**不算**可执行：

- 「请完善相关内容」（没有对象）
- 「请参考相关文献」（没有文献）
- 「请注意语言问题」（没有规则号）

合格写法：「请在 §3.2 补一句样本剔除标准」——位置 + 动作，作者照做即可。

---

## C · 页脚必须出现的四行

缺一行 lint FAIL：

```
分级：P0 = 可核对且二元为假（影响结论或违反硬规）；P1 = 需判断但判断收敛；P2 = 只动表达。
免责：本报告为审稿意见整理，不构成录用/拒稿建议，也不构成学术不端认定。
自检：命中 N 处 R1/套话，已改写；lint 16 条通过。
环境：check_env 快照见页头；本报告生成于 <时间>，共调用 <k> 个 skill。
```
