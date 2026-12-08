# 复用边界（与 paperskills-common / paper-forensics 的关系）

> 一句话：**审稿总则与打假总则是两个独立 skill，共用一层技术底座，彼此不 import、不 vendor。**
> 判断某段东西该放哪：**换掉领域，这段还成立吗？** 成立 → 下沉 `paperskills-common/`；不成立 → 留在本 skill。

---

## 1. 必须共用（放 `paperskills-common/`，6 项）

| 项 | 为什么必须共用 | 现状 |
|---|---|---|
| `extract.py`（PDF → 文本 / 图，poppler） | 纯技术，零领域语义；两边都要取料 | ✅ v1.0 |
| `check_env.py` | 同上；两边都要 stat 资产、试跑脚本 | ✅ v1.0 |
| `render_report.py` | **只允许一个 HTML 渲染器**；视图配置由各 skill 传入 | ⏳ 待实装 |
| `assets/style.css` | 米黄折叠条、锚点、打印样式；视觉同源 | ⏳ 待实装 |
| tone 的 **R1–R5 规则引擎** | 规则同构，只有口吻不同 | ⏳ 待实装 |
| `ref_exists.py` | 02-审稿卷 说这是两边唯一的共用 slot，**只此一份实现** | ⏳ 待实装 |

## 2. 必须独立（各写各的，6 项）

| 项 | 为什么不能共用 |
|---|---|
| `routing.yaml` | 携带各自主张模型：这边是 7 环节 × P 轴，那边是 14 slot × L 轴 |
| `severity.md` / `evidence-grading.md` | **P 轴 vs L 轴，混用即废**（02-审稿卷 第 13 行专门警告） |
| `redlines.md` / `gaps.md` | 门禁语义不同：这边禁"出录用结论"，那边禁"L1 进 findings" |
| `report-spec.md` | 分节维度不同：P 轴 + 环节轴 vs 疑点类型轴 |
| `findings.schema.json` / `ledger.schema.json` | 字段不同：`source_skill` / `round` vs `evidence.quant` / `kp` |
| tone 的**口吻档** | 共用规则、独立配置：审稿是**第二人称写给作者**，打假是第三人称备忘录；不共用成品文件 |

## 3. 三条边界红线

1. **可以用 common，不得 import / exec `paper-forensics` 的 scripts 与 references。**
   （打假侧"不读 02-审稿卷"约束的是知识摄入，不是脚本调用，两者不冲突——但审稿侧同样不反向调它。）
2. **引用存在性只调 `common/ref_exists.py`**，不许在本 skill 里再写一份。
3. **两 skill 结论冲突时，以打假为准。** 审稿侧遇到与 `01-打假卷` 冲突的条目，
   标 `defer:forensics` 并降为「待定」，**不自行改判**，写进 `details.defer_to`。

## 4. 冲突时的具体写法

```json
{
  "id": "F-021",
  "severity": "P1",
  "defer": "forensics",
  "details": {
    "defer_to": "01-打假卷 R-IMG-01",
    "defer_reason": "该图疑点属发表后取证范围，本 skill 不判；此处仅记录作者需说明",
    "status": "待定"
  }
}
```

`defer: forensics` 的条目**照常渲染**，但标题后挂「待打假轨复核」，且不计入 P0 计数。

## 5. 一个反例（防止"顺手复制"）

> 需要判断引用是否存在 → 去 `paper-forensics/scripts/` 找有没有现成的 →
> 找不到，就从 `#4` 的 SKILL.md 复制一段检索流程进本 skill。

**错。** 正确做法：调 `common/ref_exists.py`；它没有就补它，而不是在两边各长一份。
同一段逻辑长两份，第一次改动就会语义漂移——这正是本节存在的理由。

---

## 6. #8 的许可证边界（CC-BY-NC-SA-4.0）

> 这一节是给人看的判断口径，不是法律意见。真要商用，读原协议全文。

四个字母拆开看：**BY** = 署名；**NC** = 非商业；**SA** = 改后分发必须同协议。

| 情形 | 有没有义务 | 为什么 |
|---|---|---|
| 自己用 #8 查自己的稿子 | **无** | 私人使用不受 CC 限制——CC 协议只"授予"分发权，不约束私下使用 |
| 用它查完，把结果写进自己论文的修改 | **无**（就许可证而言） | 协议的标的是 #8 的**文字与代码**，不是它帮你产生的科研内容 |
| 把 #8 原样随自己的 skill 包分发（免费） | 有：署名 + 附协议 + 保留版权声明 | 属"分发原件"，不是改编 |
| 把 #8 改一改再分发（翻译/删改/合并进自己正文） | 有：**改动后的那部分必须 CC-BY-NC-SA** | 这才是 SA 的传染面 |
| 拿它做收费服务（付费审稿、付费产品内嵌） | 不允许 | NC 直接禁止 |
| 只在 `paths.yaml` 里按路径调用、不复制正文 | **无传染** | 调用不是改编，也不是分发 |

**本项目的实际做法**：`_deps/` 里保留 #8 完整目录与 LICENSE，`paths.yaml` 只登记路径，
正文一个字都不搬进 `paper-referee/`。所以 `paper-referee` 自身的授权不受 #8 影响。
