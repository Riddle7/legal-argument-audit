# legal-argument-audit 内核重设计：证明承载论证（PCA）

> 日期：2026-12-12　范围：`.agents/skills/legal-argument-audit/` + `legal-formal/`
> 目标（用户原话）：「法学研究的类似于 lean 的形式化验证工具」。
> 本文数字的来源：§1 全部由 `legal-formal/` 下脚本现场产出（命令随表给出）；§3 的文献与仓库
> 条目标注了核实渠道——`[gh]` = 2026-12-12 经 GitHub API 读到该仓库 README/文件；
> `[模型知识]` = 未经联网核实的教材级常识，引用前须复核。

---

## 0. 一句话结论

v0 的「检查」对不透明原子做真值表枚举，`warrant_formula` 实际是把该步「前提→结论」原样重抄，
任何一步只要没被编码者抄成前提就报「未声明规则」——结论基本是编码选择的产物。
v1 换成 **证明承载论证（Proof-Carrying Argumentation）**：LLM 只产出「证明项」，一个很小的
可信内核按**具名推理规则**逐项核验；缺的东西必须显式写成 `sorry` 式缺口；另有一条独立的
「陈述审计」检查编码是否忠于原文。这正是 Lean 的「内核 / 证明项 / sorry / 陈述审计」四件套。

---

## 1. v0 现状体检（2026-12-12 现场复跑）

| 项 | 命令 | 结果 |
|---|---|---|
| 单测 | `python -B -X utf8 -m unittest discover -s legal-formal -p "test_*.py"` | 16 项全过 |
| 编码体检 | `python -B -X utf8 legal-formal/validate.py` | 10/10 OK，引文全命中 |
| 金标一致性 | `python -B -X utf8 legal-formal/eval_agreement.py --all` | 前提 F1 **0.00 / 0.00 / 0.17**；步骤 F1 **0.00 / 0.33 / 0.29**；对手 F1 **0.00 / 1.00 / 0.00** |

skill 自订验收线是前提/步骤 F1 ≥ 0.8、对手/反驳 ≥ 0.7、κ ≥ 0.6，**全部未达**。

### 1.1 逐条对照 `legal-formal/legacy_v1/papers` 与 `legacy_v1/eval` 后的归因

1. **不是全盘分歧，是粒度分歧 + 度量缺陷**。蓝学友篇两次独立编码：结论引文逐字相同、
   3 个对手同名、3 条反驳的 `support` 标签相同；不同的是前提选哪几句、对手拆几份
   （张峰铭篇 gold 1 个对手，pred 拆成 3 个）。旧匹配器按「引文字符串相似度 ≥ 0.70」配对，
   对独立选取的句子几乎必然落空。
2. **内核的「未声明规则」近乎同义反复**。`checker.check_paper` 判定的是
   `前提集 ⊨ 步骤结论`；原子不透明时，唯一能让它成立的方式是有人把 `(前提) -> 结论`
   写进前提集。所以「必要未声明规则 N 条」数的是编码者的抄写行为。
3. **反驳类型用错了术语**。协议把「否定对手前提 `~D`」叫 undercut；按 ASPIC+/Pollock 的
   用语，攻击前提是 **undermining**，undercutting 攻击的是「前提支持结论」这条推论链本身
   （`[gh]` alexjackson1/pickaxe README 的 attack 类型；`[模型知识]` Pollock 1987、
   Modgil & Prakken 2013，DOI 10.1016/j.artint.2012.10.008）。
4. **命名空间不设防**。独立编码里原子 ID 与前提 ID 都叫 `P1`，`validate` 未拦
   （`eval/蓝学友…json`）。
5. **文档三处上限不一**：README 写原子上限 14、协议写 24、`checker.py` 抛错阈值是 14。

---

## 2. 设计目标与「Lean 类比」逐项对应

| Lean | 本工具 v1 | 落点 |
|---|---|---|
| 可信内核只做类型检查 | `kernel.py`：不读全文、不搜索，只核验每个推导节点是否合法引用规则库 | §4.2 |
| `theorem … := by …` | `theorem`（陈述）+ `steps`（证明项） | §4.1 |
| `axiom` | `premises[]`，每条必须归入一个来源档，**多出的前提直接 fail** | §4.3 |
| `def` / 定义展开 | `identity` 原子 + `subst` / `trans_eq` / `sym_eq` | §4.4 |
| Mathlib 引理库 | `rules.json`：演绎规则 + 法学可废止图式 + 冲突元规则 | §5 |
| `sorry` | `gaps[]`：编码者承认、论文未写出的桥接；逐条追踪 | §4.5 |
| 类型 | 排序 `F/N/V/D/E` + 「是—应当」类型检查 | §4.3 |
| 错误信息（type mismatch / unsolved goals） | 逐步报错 + 「最近的可用规则」提示 + 机器证明建议 | §4.6 |
| `decide` / 反例 | 真值表反模型（作为分析工具，不在可信基内） | §4.6 |
| `#print axioms` | 公理闭包：结论到底压在哪些前提上 | §4.6 |
| 陈述审计 | 独立复核「公式是否忠实于引文」；无审计表不得标「已核」 | §6 |
| CI 禁止 `sorry` 合并 | 证明状态五档；未评估 ≠ 通过 | §4.7 |

### 2.1 为什么要「术语层」

蓝学友篇 v0 报「S1 用了一条未声明规则 `(A4 & A5) -> A7`」。实际推理是：
法定犯法益 **=** 秩序法益；秩序法益 **=** 可持续展开的主体间互动；互动兼具地方性与普世性
⇒ 法定犯法益兼具地方性与普世性。这是「等值替代」，不需要任何未声明规则——但它依赖一条
被藏起来的恒等前提（法定犯法益 = 秩序法益）。原子不透明时看不见这一层；给原子标
`identity` / `predication` 后，内核可以**结构化地**核验这步推理，并把被藏起来的前提
逼成一条需要引文的 `stated` 前提或一个 `gap`。对作者更公平，对读者信息更多。

---

## 3. 可复用的成熟方案（GitHub 盘点，2026-12-12）

原则：**搬思路、搬评估方法、搬测试套路；不引入运行时依赖**（本项目管线一律纯 stdlib，
且 Lean 的要点恰恰是内核足够小）。许可一并列出，便于日后决定是否直接复用代码。

| 仓库 | 许可 | 可复用处 | 本设计的采纳方式 |
|---|---|---|---|
| basakkurtuldu/walton-argumentation-schemes-for-carneades-4 | MPL-2.0 | Walton 106 个论证图式的机读 YAML：`variables / premises / exceptions / assumptions` + 出处 `[gh]` | 借 schema（角色 / 例外 / 批判性问题）；条目自写，不抄 YAML 文本 |
| carneades/caes2-formalization | MPL-2.0 | Carneades 评估结构在 Isabelle/HOL 的机器检查形式化 `[gh]` | 借三值结论 `proved / disproved / undetermined` |
| alexjackson1/pickaxe | MIT | ASPIC+ 引擎：undermining / undercutting / rebutting；last-link / weakest-link `[gh]` | 修正 v0 的反驳类型术语 |
| gvdgdo/Defeasible-Deontic-Logic | — | 严格规则 `->`、可废止规则 `=>`、击败者 `~>`、优越关系；`O/P` `[gh]` | 借三种规则类型的区分；道义冲突不爆炸、转冲突裁决 |
| skagankose/deontic_language_models | — | Ulizko et al. 2026（BDCC 10:295）的复现：LLM 只编码、求解器判定、证明图 + 独立检查器；其报告称抽取+求解器 97.9% vs 直接问 LLM 78.8%（240 个合成场景）`[gh]` | 架构同构，作为「LLM 只填编码、脚本判定」的先例；借「证明图 + 独立检查器」与「一次定向重抽」 |
| DasElias/LLM-DDL-NLP | CC-BY-SA-4.0 | Horner, Mateis, Governatori, Ciabattoni (2025) arXiv:2506.08899：LLM 形式化对人工金标评估 `[gh]` | 借「先冻结符号表、再形式化」的两段式编码与金标评估 |
| scottnarmstrong/LeanAutoformalizationSkills | CC-BY-4.0 | 陈述审计：五档前提分类，**EXCESS 即 fail**；「证了 B→A 不等于证了 A」；审计者须独立于作者 `[gh]` | 直接采纳为前提来源档与独立审计协议（§4.3、§6） |
| daviromero/nadia | MIT | 自然演绎检查器：报错或给反模型 `[gh]` | 借「报错 / 反模型」的报告形态 |
| gaoyixu/CAIL2020-Argument-Mining | — | 中文裁判文书论点对数据集 `[gh]` | 暂不用；记为日后对手/反驳识别的外部验证集 |

未找到可用的纯 stdlib Python 的 Dung 框架实现，故 AF 语义沿用 v0 `checker.py` 已测过的
`af_grounded / af_preferred / af_cycles`。

---

## 4. 设计

### 4.1 编码（`schema: "lfa/2"`，落 `legal-formal/papers/<citekey>.json`）

```json
{
  "schema": "lfa/2",
  "citekey": "…", "title": "…", "source_file": "Obsidian-Vault/03-Sources/….fulltext.md",
  "theorem": {"formula": "A9", "sort": "V", "quote": "…", "section": "…"},
  "declared_stance": {"label": "…", "quote": "…", "section": "…"},
  "atoms": [
    {"id": "A1", "label": "刑罚正当化须解释", "sort": "V", "terms": ["刑罚正当化"]},
    {"id": "A4", "label": "秩序法益=可持续展开的主体间互动", "sort": "D",
     "identity": ["秩序法益", "可持续展开的主体间互动"]},
    {"id": "A5", "label": "互动兼具地方性与普世性", "sort": "E",
     "predication": {"subject": "可持续展开的主体间互动", "predicate": "兼具地方性与普世性"}}
  ],
  "premises": [{"id": "P1", "formula": "A1", "sort": "V", "bin": "stated",
                "source": {"type": "self", "ref": ""}, "quote": "…", "section": "…",
                "boundary": "boundary", "boundary_reason": "…", "boundary_authority": "学说"}],
  "gaps": [{"id": "G1", "formula": "(A2 & A7 & A8) -> A9", "sort": "V", "kind": "rule",
            "reason": "原文未把该桥接写成一般性表述"}],
  "steps": [{"id": "S1", "rule": "subst", "from": ["P4", "P5"], "conclusion": "A7",
             "quote": "…", "section": "…",
             "cq": {"relevance": {"status": "answered", "ref": "P6"}}}],
  "rivals": [{"id": "R1", "label": "复杂客体观", "conclusion": "C1", "premises": ["D1"],
              "attacks": [{"target": "T", "type": "rebuts"}],
              "steel_man": "最强版本：…", "quote": "…"}],
  "objections": [{"id": "O1", "target": "R1", "type": "undermine", "conclusion": "~D1",
                  "premises": ["P7"], "rule": "mp", "support": "argued", "quote": "…"}],
  "criteria": [{"id": "K1", "label": "…", "quote": "…"}],
  "candidates": [{"id": "C1", "label": "…", "thesis_quote": "…",
                  "cells": {"K1": {"meets": false, "support": "argued", "quote": "…", "reason": "…"}}}],
  "selection": {"winner": "C4", "rule": "…", "quote": "", "declared": false},
  "not_encoded": ["…"], "confidence": "medium", "notes": "…"
}
```

- ID 命名空间硬性分离：原子 `A*`、对手前提原子 `D*`、对手主张 `C*`、前提 `P*`、缺口 `G*`、
  步骤 `S*`、对手 `R*`、反驳 `O*`、标准 `K*`、定理 `T`。跨命名空间撞名直接 fail。
- 公式语法沿用 v0（`~ & | -> <->` 与括号），新增道义前缀 `O(φ)` 应当 / `F(φ)` 禁止 / `P(φ)` 允许。
- 原子数上限 24（文档、validate、kernel 三处同值，单测锁定）。

### 4.2 可信内核 `kernel.py`

不读全文、不搜索、不做语义判定。输入一份编码 + 规则库，输出 `errors[] / warnings[] /
proof_status / goals[]`。核验顺序：

1. **结构**：必填字段、ID 命名空间、公式可解析、原子表完整（用到必声明）、原子 `sort` 合法。
2. **前提来源档**（借陈述审计的五档思路）：每条前提只能落在
   `stated`（论文明述，须引文）/ `standing`（外在权威渊源：法条、司法解释、指导案例，须 `source.ref`）/
   `definitional`（论文的术语界定，须引文）/ `gap`（须 `reason`、不得有引文）四档之一；
   其余一律 fail（EXCESS）。**没有来源档的前提不得进入证明。**
3. **类型**：
   - 排序 `F` 事实 / `N` 规范 / `V` 价值 / `D` 定义 / `E` 经验概括。裸原子前提的 `sort` 必须等于
     其原子的 `sort`。
   - **是—应当**：结论排序为 `N` 或 `V` 的一步，其直接输入至少有一条排序为 `N` 或 `V`
     （定义恒等式不授予规范性）；否则报 `IS_OUGHT_GAP`。
   - **应当—是**（warn）：事实/经验结论只由规范/价值前提推出，报 `OUGHT_IS_GAP`。
   - **道义冲突不爆炸**：同时得到 `O(φ)` 与 `F(φ)`（或 `O(~φ)`）报 `DEONTIC_CONFLICT`，
     交元规则裁决，不得当作矛盾推出任意结论。
4. **逐步核验**：每步 `rule` 必须是规则库 ID；`from` 只能引用更早的前提/步骤/缺口；
   把 `from` 的公式按各种排列去匹配规则的前提模式（元变量 `φ ψ χ`），用所得替换实例化
   结论模式，与该步 `conclusion` 做 AST 等值比较。不匹配即报错，并给出「最近的可用规则」
   与谬误提示（肯定后件、否定前件等）。
5. **可废止图式**：规则 `kind=defeasible` 的步骤必须逐条标注批判性问题的状态
   `answered / open / na`；`hard` 的批判性问题未回应即报错（例：不利于被告的类比）。
6. **循环论证**：支撑闭包里出现与结论语法等值的**前提**（非步骤）→ warn `PETITIO`。

内核不知道引文是否命中——引文核验由 `audit_validate.py` 完成，二者都过才允许标「已核」。

### 4.3 规则库 `rules.json`（§5 详列）

每条规则：`id / name / aka / family / kind / pattern{premises, conclusion} / roles /
role_sorts / split_antecedent / cqs / hints / source / corpus_moves / markers`。
`kind ∈ {strict, defeasible, meta}`。规则库由 `corpus_ground.py` 用本地语料锚定后，
再由 `gen_rule_doc.py` 生成人读文档，保证单一事实源。

### 4.4 术语层（可选，只服务三种规则）

- `identity`：`["秩序法益", "可持续展开的主体间互动"]`，排序必须是 `D`。
- `predication`：`{"subject": …, "predicate": …}`。
- `subst`（等值替代）：恒等式 `x = y` + 以 `x` 为主词的述谓 ⇒ 以 `y` 为主词、谓词相同的述谓。
  内核按字符串相等核验主词与谓词；术语对不上就报错——这是把 Lean 的 unify 错误搬到法学编码上，
  **逼编码者把「哪两个词指同一个东西」写成需要引文的前提**。

### 4.5 缺口（`gaps[]`）

一个缺口 = 该步用到的、论文没有写出来的一条前提或规则。缺口可参与证明，但：

- 证明状态降为 `PROVED_WITH_GAPS`，报告逐条列出「第几步用了什么缺口」；
- `engine` 计算哪些缺口是**必要**的（单独移除后结论不再可导）；
- 缺口带 `sort`；规范/价值缺口单独计数。

### 4.6 分析引擎 `engine.py`（不在可信基内）

- **机器证明搜索**：对 `stated / standing / definitional` 前提做严格规则饱和，找到结论则
  生成一份证明项并交内核复核；编码者的证明有误时给出「机器可证，建议步骤」。
- **反模型**：未证时给一个满足前提而不满足结论的赋值，用原子标签写成中文。
- **公理闭包**：从定理沿证明反向追踪，列出结论实际依赖的前提，按来源档 / 排序 / 边界分类。
- **变异**：逐条否定前提，看证明状态是否翻转（承重）。
- **稳定性**：原子改名、前提换序、合并等值前提后，证明状态必须不变（蜕变测试）。
- **论辩层**：`rivals` / `objections` 进 Dung AF（沿用 v0 的 grounded / preferred / cycles），
  攻击类型三分；`asserted` 的反驳是弱论证，不能击败强对手。矩阵检查沿用 v0。

### 4.7 证明状态

| 状态 | 含义 | 退出码 |
|---|---|---|
| `INVALID` | 内核报错，编码或证明项不合法——必须先修 | 1 |
| `UNDETERMINED` | 无法评估（全文缺失、引文未核验） | 2 |
| `PROVED` | 仅凭论文自述前提与明示规则即证出，无缺口、不依赖可废止图式 | 0 |
| `PROVED_WITH_GAPS` | 证出，但依赖 n 条缺口（m 条必要） | 0 |
| `DEFENSIBLE` | 证出且无缺口，但依赖可废止图式 | 0 |
| `UNPROVED` | 现有前提证不出 | 0 |

`DISPROVED` 是叠加标志：论文自述前提能推出结论的否定。

---

## 5. 规则库清单（初版 44 条，条目以 `legal-formal/rules.json` 为准）

**演绎（strict，16）**：`mp` 假言推理、`mt` 否定后件、`hs` 假言连锁、`and_i` 联言合成、
`and_e` 联言分解、`or_i` 选言附加、`or_e` 选言穷尽、`ds` 排除法、`cd` 二难推理、
`raa` 归谬、`contrap` 逆否、`iff_mp` / `iff_mt` 充要条件推理、`iff_intro` 充要证明、
`iff_trans` 等值传递、`subst` 等值替代（+ `trans_eq` / `sym_eq` 共用术语层检查）。

**涵摄与解释方法（deductive-law，5）**：`subs` 涵摄（大前提排序必须为 `N`）、`subs_emp` 经验概括适用
（defeasible：个案是否落在概括之内）、`literal` 文义射程、`a_contrario` 反对解释（缺封闭性前提即否定前件谬误）、
`subs_chain` 多级涵摄。

**可废止图式（defeasible，12）**：`teleo` 目的论证、`systematic` 体系论证、`analogy` 类比、
`a_fortiori` 当然解释、`precedent` 先例、`authority` 权威/通说、`consensus` 众意、
`consequence` 后果论证、`empirical` 实证归纳、`causal` 因果、`abductive` 最佳解释、`gap_fill` 漏洞填补。

**道义（deontic，6）**：`dmp` 道义假言推理、`dmt`、`perm_intro`、`forb_elim`、`forb_obl`、`perm_forb`。

**元规则（meta，5）**：`lex_superior`、`lex_specialis`、`lex_posterior`、`pro_reo`、`legalidade`。

**批判性问题**：每条可废止图式 2–3 问；`legalidade` 对 `analogy` / `a_fortiori` 的不利方向是 `hard`。

---

## 6. 可靠性与验收

### 6.1 一致性度量重做（`agreement.py`）

- **单元匹配按原文跨度**：引文先定位到去空白全文的字符区间，两份编码的单元按区间重叠（IoU ≥ 0.5
  或包含）配对，不再比字符串相似度。
- **分层报告**：对手 / 反驳 / 结论层与前提 / 步骤层分开报。
- **结论级一致性**（主指标）：两份编码各自过内核后，比较证明状态、未被击败的对手集合、
  论证型承重前提数分档、必要缺口数分档，报 Cohen's κ。

理由：前提/步骤的自由切分本来就是论证挖掘里公认的难点，本工具对读者真正承诺的是
「**结论级判断不随编码者的切分而变**」，就应当度量这一条。前提/步骤 F1 仍报，作为参考。

### 6.2 独立重编

3 篇金标各由一个**未参与本设计**的新代理按 SKILL.md 独立编码，落 `legal-formal/eval/v2/`，
再跑 `agreement.py`。数字由脚本产出，不手抄。

### 6.3 验收标准（v1）

1. 全部单测过；内核对伪造证明项（改规则名、换前提、补 EXCESS 前提、删 CQ）一律拒绝。
2. 10 篇试点迁移后内核零 error；引文命中 100%。
3. 稳定性检查：10 篇 × 改名/换序/合并，证明状态零变化。
4. 独立重编：结论级 κ 达标线 ≥ 0.6；对手层 F1 ≥ 0.7。达不到如实写进报告，不调阈值。
5. 审稿版里每个判断都能在技术版找到内核依据。
6. 三篇金标有未参与编码的评审者写的独立审计记录（`audits/<citekey>.json`），逐项覆盖定理、前提、缺口、
   步骤、对手与反驳；审出 `unfaithful` 的条目修正后复审，不得以放宽记录放行。

---

## 7. 明确不做

- 不做谓词逻辑/量词/模态的完整实现；术语层只服务三种等值规则。
- 不判断前提**真不真**（那是 §4.3 的 `boundary_authority` 该由谁定的问题），只核验
  「结论是否由论文自己提供的前提经规则库推出」。
- 不引入第三方运行时依赖，不调外部模型 API。
- 不做节级/段级检索匹配（本项目已三次落空，见 AGENTS.md §7 第 10 条）。

---

## 8. 实施偏差与实测记录（2026-12-12 实施完成后追记）

设计 §4–§6 基本落地；以下是实施中改掉或细化的地方，均以代码与测试为准。

1. **错误作用域收窄。** 原设计把「步骤被内核拒」「编码不合法」都记作同一类错误，实现中标了 `scope`：
   `RULE_MISMATCH / IS_OUGHT_GAP / TERM_MISMATCH / HARD_CQ_OPEN` 是**证明层发现**（exit 0，照常出报告）；
   `UNKNOWN_RULE / META_RULE_IN_PROOF / TERM_STRUCTURE / ROLE_SORT / CONCLUSION_SORT` 等是**编码层错误**（exit 1）。
   规则名打错不是「论文的发现」，不能借「原则 3」放行——这一点由盲编实测暴露（只给协议的子代理在报错里分不清两者）。
2. **反驳的核验分三级。** 反驳自带论证按 `basis = rule / stated / null` 记依据：`rule` 是内核核过推理；
   `stated` 只核了「结论句出自论文」；`null` 是没有可核验的论证。报告据此把「被击败」分成**经核验**与
   **未经核验**两种；引擎的 `strong` 要求 `support == argued and verified is True and 未欠硬 CQ`。
   设计 §4.6 原来只说「asserted 的反驳是弱论证」，实测发现「有展开但只给结论句」是更常见的状态，必须单列，
   否则报告会把「内核已核验」写给并没有核过的东西。
3. **矩阵**：胜出者留空的格是**未评估**（`winner_missing`），不是「不满足」，也不计双重标准；
   双重标准只在胜出者 `meets is False` 时成立。
4. **候选—对手对应**只约束攻击作者结论（`target = T`）的对手；只攻击某条前提或步骤的对手没有给出替代答案，
   不必进候选矩阵。
5. **复合定理的排序**取各肢里最高的（N > V > E > F > D），由内核检查；这是为了让两位编码者对
   「实然 ∧ 应然」这类定理标得一致。设计原来没有规定。
6. **新增三条演绎规则** `dn`（双重否定消去）、`de_morgan_and`、`not_and_elim`：只给协议的子代理在实编中撞到
   「¬φ 且 ¬ψ ⊬ ¬(φ∧ψ)」，这类有效推理缺失会把论文的有效步骤误报成缺口。
   `immanent` 的 `own_commitment` 批判性问题升为 `hard`——它的形式与 `mt` 完全相同，不强制回答「条件句是否出自
   对手自己的承诺」，`immanent` 就只是改名后的 `mt`。
7. **反驳层可以记批判性问题**（`objections[].cq`），按与步骤相同的办法核验；`undercut` 的结论形式定为
   `~(D_i -> C_i)`，并加入类型—结论一致性检查。
8. **`source.type` 枚举化**（self / statute / judicial_interpretation / guiding_case / case / doctrine / empirical），
   `standing` 档只收前三种权威渊源。
9. **「托着结论的缺口」**（`top_gaps`）的定义扩展为：通向定理或定理任一合取肢的那一步所用的缺口。
   合取定理（「无论实然还是应然」）的每个合取肢各算一个顶。
10. **术语层与缺口的关系**：金标实测确认，`def_sub` 等值替代能把「定义 + 属性传递」从「未声明规则」变成
    零缺口步骤，缺口只留给真正的桥接。v0 的 2 条缺口在 v2 金标里先降为 1 条（G1 规则桥）；独立审计又发现
    论文只用「如果说」引入、从未断言的法益保护前件，记为前提型缺口 G2，最终为 2 条必要缺口（规则桥 + 前提缺口）。
11. **语料锚定**（设计只提「规则库是 Mathlib」）。实测补齐：`corpus_ground.py` 统计标记词在 299 篇中文语料里的
    命中与逐字例句，`gen_rule_doc.py` 生成 `references/rule-library.md`；按语料清洗标记词（零命中 10 → 0；
    「故」「构成」「推理」类假命中过半的词换掉）；frontmatter `source` 为 studio-draft/docx 的 7 篇本地稿件排除
    （自证）；标题含涉性主题关键词的论文只计数、不取例句；`《立法法》第103条`、`《刑法》第3条` 的出处用语料核对。
12. **呈现层**：新增 `audit_digest.py`（批量总览）与 `agreement.py`（一致性）。设计 §6.1 的一致性口径
    （原文跨度配对 + 结论级 κ）按原样实现，另加「原子经引文配对对齐后再比公式」。
13. **验收对照**：① 引擎测试 212 项全过（含伪造证明项拒绝、金标回归、审计记录结构、全部编码可评估）；
    ② 10 篇编码内核零错误、引文 304/304、状态 PROVED 4 / PROVED_WITH_GAPS 6、9 处必要缺口；
    ③ 稳定性：10 篇 × 4 种等价改写，状态零变化；④ 独立重编与一致性数字见
    `legal-formal/reports/编码一致性报告-v2.md`；⑤ 审稿版每个判断在技术版有对应的内核记录（报告逐条注明了依据）。
    其中 ②③ 由 `test_gold.py::TestAllEncodings` 与引擎的稳定性检查持续守住。
14. **独立审计落地（2026-12-12）**：设计 §6.2 只要求独立重编，未规定陈述审计的执行。实施中新增
    `legal-formal/audits/<citekey>.json`（未参与编码的评审者逐项判 `faithful` / `unfaithful` + 理由），
    `audit_digest.py` 与单篇报告显示覆盖/不忠实数，`tests/test_audits.py` 要求三篇金标必须有记录且 `ref`
    覆盖对应编码的全部可审项。首轮 11 项不忠实（蓝学友 P2/S1/C1；张峰铭 T-A1/S3/R1；马寅翔 T/P11/O1/C2）
    全部在编码层修正后由同一位评审者复审：蓝学友 22 项、张峰铭 24 项、马寅翔 31 项，均 0 项不忠实。
    复审同时纠正了两处此前的错误结论：张峰铭的 `OUGHT_IS_GAP` 是 A1 错记 F 制造的人工警告（A1 应为 V），
    马寅翔「两条击败经 rule 核验」中的 O1 是为过内核补出的 mp 形式，恢复为 undercut 后只剩利益盗窃说的
    O3 经规则核验。
