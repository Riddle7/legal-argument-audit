# legal-formal — 法学论证的证明承载核验（v2）

一句话：**LLM 只写证明项，可信内核做判定。** 把一篇论文的论证写成 `theorem / premises / steps / gaps`，
由 `kernel.py` 按规则库逐项核验「结论是否由论文自己陈述的前提推出」。

这是「内在批判」：标准由论文自己提供，所以批评者不能用「你凭什么用你的标准」挡回来。
本工具不裁判前提真不真、哪一派理论对，只核三件事：这一步推理规则库认不认；结论压在哪些前提上；
哪些桥接是论文没有写出来的（`sorry`）。

与 Lean 的对应：`theorem` 定理、`premises` 公理、`steps` 证明、`gaps` `sorry`、`rules.json` Mathlib、
`kernel.py` 内核、承重前提/必要缺口 `#print axioms`、反模型 反例、独立审计 陈述审计。
使用它的技能在 `.agents/skills/legal-argument-audit/`（`SKILL.md` + `references/encoding-protocol.md`）。

## 目录

| 文件 | 作用 | 可信基 |
|---|---|---|
| `logic.py` | 命题逻辑与道义算子的 AST、解析、规范化、结构匹配、穷举赋值 | 是 |
| `kernel.py` | 可信内核：按规则库核验证明项与论辩层，输出状态、闭包、报错、警告 | 是 |
| `rules.json` | 规则库（单一事实源，58 条：演绎 / 涵摄 / 术语 / 解释方法 / 可废止图式 / 道义 / 元规则） | 是 |
| `engine.py` | 分析引擎（不在可信基内）：机器证明搜索、承重与必要缺口、反模型、稳定性、论辩图、矩阵 | 否 |
| `audit_validate.py` | 落盘前体检：内核核验 + 引文逐字命中 + 文件级约定；给出退出码 | — |
| `audit_report.py` | 报告层：审稿版（无编号无公式）与技术版 | — |
| `agreement.py` | 两份独立编码的一致性：原文跨度配对 + 结论级 κ |
| `audit_digest.py` | 批量总览：状态分布、缺口、承重前提、证明质量画像、对手（未被击败 / 未经核验的击败）、警告分布、独立审计覆盖 | — |
| `negative_controls.py` | 负对照基准：合成负例 + 真实编码变异 + 引文校验 + 真实低分论文面板，报告检出率与误报率 | — |
| `corpus_ground.py` | 规则库的语料锚定：标记词在 03-Sources 全文里的命中与例句 | — |
| `gen_rule_doc.py` | 由 `rules.json` + 语料锚点生成 `references/rule-library.md` | — |
| `migrate_v1.py` | 把 v0 编码迁移到 lfa/2（排序与规则名为启发式，只作回归夹具） | — |
| `papers/` | 编码（`<citekey>.json`，schema `lfa/2`） | — |
| `audits/` | 独立审计记录（`<citekey>.json`，由未参与编码的评审者写） | — |
| `reports/` | 体检报告、语料锚定报告、一致性报告。根目录下的《十篇-法学审稿版.md》《试点10篇.md》《金标一致性报告.md》《十篇速览.txt》《引文与编码体检.txt》是 v0 产物（快照另存于 `legacy_v1/reports/`），不代表现状 | — |
| `eval/` | 独立重编（`v2/` A 侧、`v2b/` B 侧、`v2-baseline/` 只给协议的基线）与 v0 的 `eval/*.json` | — |
| `tests/` | 单元测试（unittest） | — |
| `legacy_v1/` | v0 快照（编码、评估、报告、v0 的 SKILL.md），只读 | — |

v0 的引擎脚本（`checker.py`、`validate.py`、`plain_report.py`、`eval_agreement.py`、`tag_boundary.py` 等）
原地保留，只服务 `test_checker.py` 的 16 项 legacy 测试；新工作一律走 v2。

## 用法

```bash
cd /path/to/legal-argument-audit   # 仓库根目录
export PYTHONDONTWRITEBYTECODE=1
# 单篇（citekey 或 JSON 路径）
python -B -X utf8 .agents/skills/legal-argument-audit/scripts/argument_audit.py <citekey>
# 全部
python -B -X utf8 .agents/skills/legal-argument-audit/scripts/argument_audit.py --batch
# 只校验、不出报告
python -B -X utf8 legal-formal/audit_validate.py [<citekey> …]
# 规则库一览
python -B -X utf8 .agents/skills/legal-argument-audit/scripts/argument_audit.py --library
# 批量总览（报告 → reports/论证体检总览.md）
python -B -X utf8 legal-formal/audit_digest.py
# 负对照基准（报告 → reports/负对照基准.md；全部符合预期时退出码 0，否则 1）
python -B -X utf8 legal-formal/negative_controls.py
```

**不要用 `python -I`**（会切断用户 site-packages，见项目 AGENTS.md）。

| 退出码 | 含义 |
|---|---|
| 0 | 可评估，报告已生成（可以带审计发现） |
| 1 | 编码层有错误，或引文未命中；不出报告 |
| 2 | 无法评估（编码或全文缺失） |

报告落在 `reports/论证体检/<citekey>.md`（审稿版）与 `<citekey>.tech.md`（技术版）。

## 证明状态

`PROVED` / `DEFENSIBLE`（无缺口但用了可废止图式）/ `PROVED_WITH_GAPS` / `UNPROVED` / `REJECTED`（有步骤被内核拒绝）/
`INVALID`（编码层有错误）。叠加判断：结论被否证、对手未被击败、击败未经核验、矩阵问题。

审稿版不写「已证明」这类容易被读成「论文结论已被证明为正确」的措辞：`PROVED` 写作「前提与规则闭合」，
`PROVED_WITH_GAPS` 写作「补齐缺口后结论闭合」，限定语始终跟结论一起出现。

## 负对照基准（P0）

已有真实论文编码状态都是 `PROVED` / `PROVED_WITH_GAPS`，证明层发现为 0——编码自洽，但不能单独证明
内核有判别力。`negative_controls.py` 用 28 个负例（形式谬误、是—应当、术语错配、硬 CQ 未回应、编码层错误、
未证/否证、循环论证、原子合并、稻草人对手、未核验反驳、真实编码变异、引文校验）与 8 个正对照，
要求负例全部检出（状态/错误码/警告/退出码）、正对照零错误零警告。报告：
`reports/负对照基准.md`、`reports/negative-controls.json`；单测 `test_negative.py`。

**真实低分论文面板**（2026-12-15）：从 `paper-eval` S4 深度精评最低分中选 3 篇有可编码论证中心的中文论文——
白洁《环境监管渎职犯罪相关问题探讨》（5.20）、徐忠麟《我国离子型稀土开发中环境问题的法律思考》（5.30）、
胡雅岚《论数据犯罪的刑法分级规制》（5.40）——按协议编码进 `papers/`，由未参与编码的独立评审子代理审计进
`audits/`。面板验证的是低分论文在该工具下的**结构画像**：编码可评估（exit 0）、结论依赖论文未写出的缺口，
并呈现对应的弱论证特征（白洁、徐忠麟无具名对手；胡雅岚的对手来自作者重构、反驳只核结论句、矩阵缺选择规则）。
它不是论文质量分。

## 内核核验什么

证明项里没有的东西就是不存在。内核逐项做结构匹配，不接受模型的自我声明：

1. **结构与命名**：schema、ID 命名空间（A/D/C/P/G/S/R/O/K）、原子声明与上限（24）、公式可解析。
2. **排序**：裸原子前提的排序等于原子排序；顶层合取/析取（前提、步骤结论与定理）的排序取各肢最高；
   结论为规范/价值的一步，输入里至少有一条规范/价值前提（`IS_OUGHT_GAP`）；反之只给警告（`OUGHT_IS_GAP`）。
3. **来源档**：`stated` / `standing` / `definitional` / `gap`，四档之外即错；`source.type` 只认枚举值。
4. **推理**：每一步按所引规则做模式匹配（含术语层四条规则、可废止图式的批判性问题）；
   肯定后件、否定前件、选言未穷尽一律探测并提示。
5. **论辩层**：对手有最强版本、前提（D）与主张（C）；反驳的类型与结论对得上；反驳自身的论证按
   `rule`（核过推理）/ `stated`（只核了结论句出自论文）/ 无 三级记依据。

**错误分两个作用域**：编码层（encoding）是证明项不合法，必须修；证明层（proof：`RULE_MISMATCH`、
`IS_OUGHT_GAP`、`TERM_MISMATCH`、`HARD_CQ_OPEN`、`BLOCKED_UPSTREAM`）是审计发现，照常出报告。
证明层未接受的步骤仍登记公式供下游引用；下游引用它是 `BLOCKED_UPSTREAM`（证明层），不再级联成
编码层 `BAD_REF`。警告不挡报告，但逐条要么消掉、要么在 `notes` 里写明为什么保留。

## 规则库怎么长

规则库里没有的推理方式，编码时只能写成 `gap` 并建议入库；入库由人确认（与 `paper-eval/moves-vocab.md`
同一纪律：词表外不得自造）。入库步骤：

1. 改 `rules.json`：`id / name / aka / family / kind / premises / conclusion / roles / role_sorts? /
   conclusion_sorts? / cqs / hints / source / moves / markers`。前提与结论用元变量 φ ψ χ ξ ρ 写模式；
   道义算子 `O(φ)` `F(φ)` `P(φ)`。术语层规则额外写 `term_rule`，原子按 `identity` / `category` /
   `predication` 字符串结构核验（格式见协议 §7）。
2. 加单测：合法用法被接受，换了前提或结论的伪造用法被拒（`tests/test_kernel.py`）。
3. 标记词先在语料里探针，再填。改完重算：

   ```bash
   python -B -X utf8 legal-formal/corpus_ground.py     # → reports/corpus-anchors.json、规则库语料锚定报告.md
   python -B -X utf8 legal-formal/gen_rule_doc.py       # → references/rule-library.md（勿手改）
   ```

4. 全量测试，并确认 `tests/test_gold.py` 的金标结论不变；变了要先说明为什么。

`corpus_ground.py` 的口径：只统计中文篇；排除 frontmatter `source` 为 `studio-draft` 或 `docx*` 的本地稿件
（本工具自己产线的东西进语料等于自证）；标题含涉性主题关键词的论文只计数、不取例句。
**标记词频不是推理类型的识别结果**：某篇出现「因此」不说明作者在这里做了一次假言推理。

## 一致性度量

```bash
python -B -X utf8 legal-formal/agreement.py                                   # papers/ 对 eval/v2/
python -B -X utf8 legal-formal/agreement.py --gold DIR_A --other DIR_B --out-dir DIR  # 任意两份编码目录
```

- 单元层：前提/步骤/反驳按**原文跨度**配对（引文定位到去空白全文，IoU ≥ 0.5 或包含且短引文 ≥ 12 字）；
  对手按理论名；公式不比字符串——原子先经配对的前提与定理对齐，再比规范形。
- 结论层（主指标）：结论证出没有 / 未被击败的对手 / 承重规范/价值前提数 / 必要缺口数，跨篇汇总 Cohen's κ；
  同时报告原始一致计数与一致率的 Wilson 95% 区间（样本量小时比 κ 更有信息量）。
- 数字由脚本产出，未达标如实写进报告，不调阈值。样本量小时 κ 只作描述。
- `eval/v2/` 当前有 5 篇独立重编：张峰铭、马寅翔（初版），蓝学友、陈璇、彭文华（2026-12-15 由未参与编码、
  未看既有编码的子代理独立重编）；其中彭文华（司法解释评注）仍有结论级分歧，详见
  `reports/编码一致性报告-v2.md` 的逐篇「未能配对的单元」与结论级逐维表。
- **模型无关性与裸评基线实验（2026-12-16）**：见 [`reports/模型对照与基线实验.md`](reports/模型对照与基线实验.md)。
  数据在 `eval/model-swap/`（glm-5.3-flash / mimo-v2.6-flash 盲编、`minimax-m3.1-flash/PROMPT.md`）、
  `eval/baseline/kimi-k3.1-pro/`（强模型裸评）与 `eval/blind-eval/`（2 位 LLM 评审子代理盲评）。
  结果：零样本单次盲编 6/6 编码层 INVALID（引文 222/229 = 97.0% 命中），结论级 κ 在本次数据上退化；
  工具审稿版在盲评 6 次判定中 0 次胜过裸评，价值应定位为可核验/可复现/可批量。

## 独立审计

`audits/<citekey>.json` 由**未参与编码的评审者**写，逐项判定「公式是否忠于原文」（协议 §15）：
`{"reviewer", "date", "total", "items": [{"ref", "verdict", "note"}]}`，`ref` 覆盖 T、P、G、S、R、O。
`verdict` 三种：`faithful` / `unfaithful`（公式把原文写错、写强或写弱）/ `coverage_gap`（公式本身没错，
但该项对应的原文论证没有被编码覆盖——**覆盖不足，不是不忠实**，报告与总览单列）。
单篇报告与批量总览都显示「已审 覆盖/总数、不忠实数、覆盖不足数」；没有记录的篇目标「未经独立审计」，
审出 `unfaithful` 的篇目在被修正并重审前不得说成已核。`tests/test_audits.py` 要求三篇金标必须有记录，
且每条记录的 `ref` 覆盖对应编码的全部可审项。**审计后发现编码失真时，先修编码、再由同一位评审者复审并更新
记录**；不要为了保住「已审计」标记而把不忠实项删掉。
单篇报告与总览头部写明 `rules.json` 的 sha256（前 16 位）与报告生成日期，便于核对该报告依据的规则库版本。

当前记录：三篇金标（22/24/31 项）、7 篇泛化样本（陈璇 18、彭文华 22、刘荣 18、卢勤忠 20、雷磊 24、
汉斯·泰勒 16、王乐 25）与 3 篇真实低分论文（白洁 6、徐忠麟 6、胡雅岚 10 项）均有记录，**0 项不忠实**
（泛化样本复审见 2026-12-15 记录；低分样本由 3 位未参与编码的独立评审子代理审计，均 0 项不忠实、0 项覆盖不足）。
其余 7 份试点/回归夹具编码尚无审计记录（批量总览单列篇名并
注明「引用批量数字时须注明含未审计编码」；它们不参与任何「已独立审计」的结论）。
泛化测试报告：`reports/协议泛化测试-7篇.md`；低分样本画像：`reports/负对照基准.md` §真实低分论文。

## 定理选择与对手类型（P0，2026-12-12）

- **多主张论文**：主定理 + `secondary_claims`（每条带逐字引文；报告在技术版列出、不纳入证明）。定理取结论节
  对标题的回答；摘要比结论强时，摘要句放 `declared_stance`。`QUOTE_TRUNCATED` / `THEOREM_FROM_ABSTRACT`
  由 `audit_validate.py` 提示（不改变退出码，单篇报告与总览显示）。
- **对手类型**：`kind: theory | judicial_path | practice`（默认 theory）；`source: paper_description |
  author_reconstruction | author_concession`（默认 paper_description）。后两者触发 `RIVAL_SOURCE_WEAK`；
  缺引文触发 `RIVAL_QUOTE_MISSING`。没有可编的对手就空着 `rivals: []`，不要拿作者自己的让步充数。
- **原子合并**：`ATOM_COMPOUND` 扩展了「和/与/并」的启发式（两侧都有谓语才提示）；定理原子另有
  `THEOREM_ATOM_COMPOUND`。都是警告，但报告与 `notes` 要逐条处理。

## 测试

```bash
PYTHONDONTWRITEBYTECODE=1 python -B -X utf8 -m unittest discover -s legal-formal/tests
```

以现场运行为准（含 `test_logic / test_kernel / test_engine / test_report / test_agreement / test_gold /
test_audits / test_digest / test_negative / test_rule_soundness / test_robustness / test_corpus_ground /
test_checker`）。`test_gold.py` 钉住三篇金标的结论；`TestAllEncodings` 要求 `papers/`
下每份编码都可评估且引文全中；`test_rule_soundness.py` 用真值表/有界 Kripke 模型检验全部严格规则；
`test_robustness.py` 要求错误输入不崩溃、退出码语义稳定。

## 已知边界

- **内核不核「忠不忠于原文」。** 引文逐字命中只证明这句话在全文里；引文是否支持公式、对手是否写成最强版本、
  有没有把几个主张合成一个原子，只能靠独立审计。
- **反驳只核到结论句时，「被击败」是未经核验的。** 报告逐条标明；想让它算数，就把回应写成带规则的步骤。
- **缺口数随编码粒度变化，不是论文质量的分数。** 两次独立编码的分歧由 `agreement.py` 度量。
- 不做量词、谓词逻辑与模态；术语层只服务 `def_sub / trans_eq / sym_eq / category_membership`；可废止图式
  核的是形式与批判性问题，不是图式的实质适用性。
- 迁移自 v0 的编码（`steps_source: "machine"`）只作回归夹具，不作金标。
