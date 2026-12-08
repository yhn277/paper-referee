---
name: paper-referee
version: 2.0.0
includes: paperskills-common@1.0.0
display_name: "论文审稿总则"
display_name_en: "Paper Referee"
description_zh: "给一篇稿子做审稿：按 7 个环节调度 6 个既有 skill，把输出归一化成 P0/P1/P2，渲染成作者能照着改的单文件 HTML（三视图）。三种模式：precheck 体检 / simulate 模拟审稿 / revision 返修核对。只调度不执行，不出录用结论。"
description_en: "Manuscript review orchestrator: dispatch six existing review skills across seven stages, normalize into P0/P1/P2, render a three-view self-contained HTML. Modes: precheck, simulate, revision. Orchestration only; no acceptance recommendation."
description: "论文审稿总则。按 7 个环节调度 peer-review / Academic-paper-reviewer / Paper-review / pre-submission-reviewer / submission-audit / fact-checker，归一化成 P0/P1/P2 与三视图 HTML。只调度不执行；不出接收/拒稿/大修小修结论。"
---

# paper-referee · 审稿总则

**只调度，不执行。** 不写评审意见、不判断"论证有没有漏洞"、不判"创新性够不够"。
发现自己在写「该研究创新性不足」——停，那是 #5 / #8 的活。

**另一条边界：不出接收 / 拒稿 / 大修小修结论。** 只出「改哪、为什么、怎么改」。

## 一、什么时候用

| 用 | 不用 |
|---|---|
| 投稿前体检、模拟审稿、返修逐条核对 | 发表后打假 / 图片复用（走 `paper-forensics`） |
| 要一份"作者能照着改"的意见清单 | 要录用判断（本 skill 不给） |
| 已有上一轮 findings，要验"作者到底改了没" | 代写论文、润色成稿（只给方向） |

## 二、启动顺序（不可跳步）

```
0. 环境自检（六层）：python scripts/check_env.py --skill-root . --out <run>/env.json
   → exit 2 = 阻塞，停。环境不全就调度，等于假装在工作。
1. 依赖缺失先拉：python scripts/fetch_deps.py        （默认 dry-run，--yes 才执行）
2. 装包（仅解释器层）：python scripts/install_deps.py   （默认 dry-run）
3. 路径确认：python scripts/setup_paths.py --skill-root . --yes   （写 paths.local.yaml）
4. 读 references/routing.yaml（只读它，不要把 references/ 全塞进上下文）
5. 准入 + 定模式：`python scripts/preflight.py --mode <m>` → 只走 pipelines.<mode>；路径 stat 不到标 UNAVAILABLE
6. 取料 → 归一化 → lint → 三视图 HTML
```

## 三、三种模式

| 模式 | 场景 | 产出 | 路由特征 |
|---|---|---|---|
| `precheck` | 投稿前体检 | findings + HTML | 七环节全扫，先硬错后判断；**不走 #12** |
| `simulate` | 模拟审稿 | `review-round-N.json` + HTML + 决策摘要 | #5 五座位（主）+ #12 分学科（辅）+ #6 骨架 |
| `revision` | 返修逐条核对 | 核对表 + 修改说明 + 未闭合清单 | **方向相反**：对齐上一轮，不重新体检 |

## 四、七个环节 → 六个 skill

| 环节 | 主 | 辅 |
|---|---|---|
| `lang` | #8 | #11（术语一致性） |
| `logic` | #5（论证链） | #12（跨轮回归，仅 simulate/revision） |
| `method` | #6 | #5（领域适当性） |
| `format` | #8 | #11（图注同步） |
| `venue` | #11 | #5（Journal-Fit） |
| `ref` | #4（存在性） | #5（支持度）、#6（格式） |
| `ethics` | #6 | #11 |

**#5 与 #12 的合并规则**写死在 `routing.yaml: merge_rules.logic.*`：同一问题只出一条，
`source_skill` 记 `#5`，其余进 `details.also_raised_by[]`；结论相反时以 #5 为准。

## 五、分级：只有 P0 / P1 / P2

判定轴只有一个词：**可核对性**（能否稿内一次核出二元真值，且不需领域权衡）。

- **P0**：可核对 + 二元为假 + 影响结论成立或违反硬性合规
- **P1**：需判断但判断收敛 + 影响可信度
- **P2**：不动结论，只动可读性/规范性

**不沿用 L0–L3。** 上游标签一律逐条重判；六行映射、五陷阱与反例见 `references/severity.md`。
特别提醒：#12 的 **S0 最轻、S4 最重**（不是 S0 最重）；R1–R4 是轮次不是严重度。

## 六、防退化：schema 闸门

`findings.schema.json` 里 `source_skill` 必填且限枚举 `["#4","#5","#6","#8","#11","#12"]`。
缺失、越界、或写成 `"self"` / `"综合判断"` / `"AI"` → **lint 失败，拒绝渲染**。
每条还需 `evidence_ref`（页/节/图/行至少一项）。这是闸门，不是提醒。

## 七、两处必须承认的代价

1. **自审清单没了**（#9 已 pass）：用 `templates/self-audit-checklist.md`（24 项）或 #6 的骨架补。
2. **放弃"换模型挑毛病"**（#10 已 pass）：稿件外泄风险 > 收益；该角色由 #5 的 Devil's Advocate 覆盖。

## 八、`revision`：三重输入 + 两个坑

输入缺一不可：**上一轮 `review-round-N.json`（主）+ response letter 原文 + 修订稿 PDF**。只吃"审稿意见原文"会立刻退化成 #5。

1. **把"作者说已改"当成已改**：没有页/行/图号定位，一律判 **未解决**。
2. **顺手提新问题**：本轮新问题只能进 **P2 且标 `round+1`**，不阻塞本轮结案。

## 九、环境与降级

**9.1 六层自检**（`check_env.py`，阻塞项 exit 2）：L1 解释器 → L2 poppler≥23 → L3 Python 包（缺则 DEGRADED）→ L4 skill 资产 → L5 脚本 `--help` → L6 路径 stat。每条输出 `{layer,name,expected,actual,status,blocking,fix_cmd}`，`status ∈ {OK,MISSING,DEGRADED,OPTIONAL_MISSING}`。

**9.2 自动安装**（`install_deps.py`，默认 dry-run）：先列计划 → 只在解释器层装 → 源默认/pypi 切换 → 一律 `python -m pip` → **import 复验**（不认 pip 退出码）→ 写 `install.log` → 失败显式降级。禁止：系统级安装 / 管理员权限 / token / 上传数据 / 替换系统二进制（poppler 只给 conda 命令）。

**9.3 自动拉取与可移植性**（`scripts/fetch_deps.py`，默认 dry-run）：只知道要拉 #8/#11/#12，走 GitHub contents API。`paths.yaml` 三层解析：**env → sibling（同级目录）→ search**，结果缓存进 `paths.local.yaml`；**不许写死绝对路径**。

**9.4 降级**：

| 情形 | 动作 |
|---|---|
| #8 未到位 | `lang`/`format` 标 UNAVAILABLE，顶部红横幅，**不出任何语言/图表意见** |
| #11 未到位 | `venue` 标 UNAVAILABLE；`ethics` 的声明部分降为 #6 |
| #4 未到位或离线 | `ref.existence` 标 UNAVAILABLE |
| **#12 未到位** | `revision` **拒绝进入**，退回 precheck；不许自造轮次结构 |
| 未指定期刊 | `venue` 标 UNAVAILABLE（没有尺子，不判合规） |

**9.5 空环节兜底**：见 `references/gaps.md` 四个缺口 + "你可以这样看"人工清单。
**不许**凭"我知道该看什么"顶上——那就是变成第二个 #8。

## 十、报告（三视图）

单文件自包含、CSS 内联、**零 JS、零外链**。
三视图共用同一批条目，只换 group-by：**按优先级 / 按环节 / 按证据形态（文本·图·表）**。
「文本/图/表」是证据形态，**不是顶层分节**——当分节会把同一问题劈成三处。

页头之后先放**稿件概要六节**（研究问题 / 方法与数据 / 主要结果 / 结果解读 / 局限 / **本轮修改优先级**），
这一区是客观复述，**不许出现任何意见**；第 6 节不许写成"下一步谁测什么"。

单条固定七项：位置 → 原始材料（三选一）→ 使用的 skill → skill 做了什么 → 为什么算问题 → 建议怎么改 → 【依据】折叠。
折叠标题动态：脚本产出写【实测】，判断得出写【依据】。图片标注永远是叠加层，不烧进原图。

## 十一、文件地图

| 文件 | 作用 | 何时读 |
|---|---|---|
| `references/routing.yaml` | 12 条 route + 三模式流水线 + 合并规则 | **每次必读** |
| `references/paths.yaml` | 三层解析 + 资产登记 | 解析路径时 |
| `references/severity.md` | P 三档 + 六行映射 + 五陷阱 + 反例 | 定级时 |
| `references/report-spec.md` | 三视图骨架、单条结构、打印 | 渲染前 |
| `references/tone-spec.md` | R1–R5 + 六节概要 + 口吻档 + 套话黑名单 | 写任何文字前 |
| `references/redlines.md` | 14 条红线 + 16 条 lint | 出报告前 |
| `references/gaps.md` | 四个空环节的人工兜底 | 遇到 UNAVAILABLE |
| `references/reuse-boundary.md` | 与 common / paper-forensics 的边界与许可 | 改脚本前 |
| `templates/findings.schema.json` | 数据格式合同 | 组装 findings |
| `templates/report.html` | 三视图样例（5 条假数据） | 看效果 |
| `templates/revision-table.md` / `self-audit-checklist.md` / `issue-card.md` | 三种表 | 对应模式 |
| `scripts/fetch_deps.py` | 拉 #8/#11/#12 | 依赖缺失 |

## 十二、红线（违反即停）

1 只调度不执行。2 不出录用结论。3 不用 L0–L3。4 不 vendor 打假代码。
5 不 import/exec `paper-forensics`。6 `source_skill` 越界即失败。7 拉不到标 UNAVAILABLE，不许凭知识顶上。
8 每条 finding 必须有 `evidence_ref`。9 revision 无 baseline 或 #12 未到位不许进。
10 HTML 不许外链。11 #5 与 #12 不许各出一条同源意见。
12 **装环境/拉依赖必须先 dry-run**。13 **`paths.yaml` 不许写死绝对路径**。14 **「稿件概要」区不许出现任何意见**。

完整判定式见 `references/redlines.md`。
