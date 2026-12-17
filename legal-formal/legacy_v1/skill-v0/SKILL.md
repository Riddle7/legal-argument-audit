---
name: legal-argument-audit
description: 审中国法学论文的论证严谨性——前提链、没写出来的推理规则、对手理论是否被真正回应、结论在论辩中是否站得住，并产出法学审稿版报告。当用户说「审这篇论文的论证/逻辑」「查对手处理」「结论站不站得住」「出法学审稿版」，或 legal-paper-studio / legal-paper-eval 在成稿或精评后需要论证层体检时使用。不用于引注/数字事实核查（那是 paper-eval S1–S2），不用于文风润色。
---

# Legal Argument Audit

审一篇中国法学论文的**论证严谨性**。不查引注、不查数字、不查文风；查四件事：

1. 作者的主张有没有前提撑着；
2. 哪一步的推理规则原文没写出来；
3. 对手理论有没有被真正回应，还是只有一句断言；
4. 结论在论辩中站不站得住。

核心原则：**LLM 只填编码，脚本做判定。** 不要由模型直接下「这篇论文逻辑有问题」的结论；结论必须来自 `checker.py` 的检查结果。

## 何时用 / 何时不用

**用**：
- 用户说「审这篇论文的论证 / 逻辑 / 自洽性」「查它有没有循环论证、偷换概念、承重前提没论证」。
- 用户说「查对手处理」「它有没有真正回应某某说」「结论站不站得住」。
- 用户要「法学审稿版」而不是技术报告。
- `legal-paper-studio` 到 P5（成稿前）或 `legal-paper-eval` 完成 S4 后，需要论证层体检。

**不用**：
- 引注/条号/数字/时效的事实核查 → `paper-eval` S1–S2 或 `legal-argument-audit` 之外的检查。
- 文风、结构、标题、术语润色 → `legal-paper-studio` 的 P3/P5 门控。
- 没有全文、只有摘要的论文 → 先补全文。

## 输入 / 输出

**输入**：citekey 或已有编码 JSON。全文在 `Obsidian-Vault/03-Sources/<citekey>.fulltext.md`。

**输出**：
- `legal-formal/papers/<citekey>.json`：论证编码（schema 见 `references/encoding-protocol.md`）。
- `legal-formal/reports/论证体检/<citekey>.md`：法学审稿版（给法学研究者看）。
- `legal-formal/reports/论证体检/<citekey>.tech.md`：技术版（给复核者看）。

## 五段协议

| 段 | 谁做 | 产出 | 门控 |
|---|---|---|---|
| **S1 正面链** | LLM | 3–6 条前提、2–5 个推导步、1 个结论 | 每条引文 verbatim；每步有 `warrant_formula` |
| **S2 候选矩阵** | LLM | 2–4 条合格标准、2–5 个候选、1 条选择规则 | 每格 `meets/support`；排除有原文；胜出者合规有标签 |
| **S3 论辩图** | LLM | 每个对手 `D→C`、攻击 `A`；每条反驳 `~D` | 每个对手有反驳；每条反驳有 `support` |
| **S4 检查** | 脚本 | 技术报告 + 审稿版 | `validate` 0 issue；原子 ≤24；引文 100% |
| **S5 复核** | 人 | 编码范围、未编码模块、置信度 | 低置信度不得出 verdict |

S1–S3 是抽取，S4 是判定，S5 是人的责任。**不要跳过 S4 直接写审稿版。**

粒度（一条前提 / 一步 / 一个对手的边界）是独立编码最容易分歧的地方；S1–S3 一律按
`references/encoding-protocol.md` 的「粒度规则」执行。

## 六道硬门控

1. **引文**：去空白后必须是全文子串；跨页眉/页码/脚注直接 fail。引文是命门，宁可短，不可改写。
2. **前提**：每条必须有 `boundary`（`formal` / `boundary` / `mixed`）+ `boundary_reason` + `boundary_authority`。
   - `formal` = 核验型（法条、数字、定义、可逐条核对的事实）；
   - `boundary` = 论证型（价值/目的/理论立场，须作者自己论证）；
   - `mixed` = 一半可核一半要论证。
3. **步骤**：每条必须有 `warrant_formula`（这一步的推理规则）；`warrant_declared=false` 时必须写清「原文没有把这条规则写成一般性表述」。
4. **矩阵**：每个 `meets=false` 必须有原文；胜出者的每个 `meets=true` 必须标 `support`（`argued` / `asserted`）。
5. **论辩**：每个对手必须有一条 `~D` 反驳；每条反驳必须标 `support`。对手按最强版本处理（steel-man）；`asserted` 的反驳不能击败强对手。
6. **范围**：必须写 `not_encoded`（哪些论证模块没编、为什么）；未编码模块不得静默。

第 6 条是这套 skill 与「AI 直接下结论」的分界线：**报告只对编码后的论证负责。**

## 运行

```bash
cd /path/to/legal-argument-audit   # 仓库根目录
PYTHONDONTWRITEBYTECODE=1 python -B -X utf8 .agents/skills/legal-argument-audit/scripts/argument_audit.py <citekey>
```

脚本会依次跑 `validate` → `checker --mutate --verify-quotes` → `plain_report`，写出审稿版与技术版。
**validate 不过就不出报告**：先修编码，不要手改报告。

如果只想看技术版：

```bash
PYTHONDONTWRITEBYTECODE=1 python -B -X utf8 legal-formal/checker.py legal-formal/papers/<citekey>.json --mutate --verify-quotes
```

## 编码顺序（照做）

1. **读全文**。先读摘要、引言、核心论证节、结论；把 pdfminer 断行拼起来再理解。
2. **S1 正面链**：抽 3–6 条论证真正依赖的前提，2–5 个推导步，1 个中心结论。每条前提带 verbatim 引文、`kind`、`boundary` 三态；每步带 `warrant_formula`、`warrant_quote`、`warrant_declared`、`camp`。
3. **S2 候选矩阵**：找出论文比较的候选理论（含作者方案）、它用的合格标准、每个候选在每个标准上的 `meets` 与 `support`（有专门段落论证 = `argued`；只有一句断言 = `asserted`），以及选择规则。
4. **S3 论辩图**：每个对手建 `R`（前提 `D` → 主张 `C`，攻击作者 `A`）；每条反驳建 `O`（结论 `~D`，不硬碰 `C`）。反驳的 `support` 要与矩阵一致。
5. **S4 跑脚本**。validate 报错就修；修完再跑。
6. **S5 写 `not_encoded`**，标 `confidence`，把审稿版交给用户。

## 蓝学友 worked example

`legal-formal/papers/蓝学友论法定犯的保护法益2024.json` 是标准样例：

- 正面链：3 步，2 条未声明规则；
- 矩阵：3 个对手（复杂客体观、个人法益还原论、法益阙如说）× 2 条标准；
- 论辩：R1/R2/R3 各攻击作者 A；O1/O2 有论证，O3 只有断言；
- 结果：O3 不能击败按最强版本处理的 R3，A 不在接地扩展 → 审稿版写「结论没有完全站住：对法益阙如说的回应只有断言」。

读这个 JSON，再读 `legal-formal/reports/论证体检/蓝学友论法定犯的保护法益2024.md`，就能看到编码与报告的一一对应。

## 失败模式

- **非候选比较型**： `candidates: []`、`debate: null`，在 `notes` 写明「非候选比较型，矩阵未编码」。不要编造对手。
- **低置信度**： `confidence: "low"` 的编码只能当假设；审稿版开头必须写「本报告只作假设，不作定论」。
- **引文不命中**：回原文找连续片段，宁可短；不要改标点、不要拼接、不要补字。
- **矩阵稀疏**：只淘汰不逐格审是合法的；未评估格由 checker 报告，不要强行填「满足/不满足」。
- **对手按最强版本**：这是反稻草人的选择；如果作者对某个对手只有一句断言，就如实标 `asserted`，不要替作者补论证。

## 验收标准

一个新编码至少过四关：

- 引文命中 **100%**；
- `validate` **0 issue**；
- 3 篇金标上，前提/步骤 F1 ≥ **0.8**、对手/反驳 F1 ≥ **0.7**、boundary 标签 Cohen's κ ≥ **0.6**；
- 审稿版里每个「对手被击败 / 未被击败」都能在 JSON 的 `support` 与 AF 结果里找到依据。

## 参考文件

- `references/encoding-protocol.md`：完整 JSON schema、三态判据、矩阵/论辩语义、门控清单。
- `scripts/argument_audit.py`：validate → checker → plain report 的 CLI 包装。
