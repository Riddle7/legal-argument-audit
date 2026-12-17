# legal-argument-audit

**Proof-carrying legal argument verification (`lfa/2`) — an LLM writes proof terms, a trusted kernel checks them.**

**法律论证的可核验形式化（`lfa/2`）：模型只写证明项，可信内核按规则库逐项核验。**

[中文](#中文) · [English](#english) · [实验报告](legal-formal/reports/模型对照与基线实验.md) · [协议](.agents/skills/legal-argument-audit/references/encoding-protocol.md) · [规则库](.agents/skills/legal-argument-audit/references/rule-library.md)

---

## 中文

### 这是什么

把一个法学论文的论证写成一份**证明项**（`theorem / atoms / premises / steps / gaps / rivals / objections`），然后由 `kernel.py` 按 `rules.json` 里的 58 条规则逐项做结构匹配：

- 论文**自述、援引、界定**的前提是什么；结论是否由它们推出；
- 论文**没有写出来**、但结论离不开的桥接（`gap`，对应 Lean 的 `sorry`）是什么，哪些是「托着结论的缺口」；
- 论文点名了哪些**对手**，回应是否经内核核验（`rule` 核过 / 只核了结论句 / 只有断言），哪些对手未被击败。

与 Lean 的分工相同：**写证明的人/模型可以犯错，内核不会放行错误的证明。** 但请特别注意边界：

> 内核核的是「证明项内部是否成立」；它**不**核「编码是否忠于原文」（由独立审计负责），更**不**裁判「前提是否真实、哪派理论对、结论在实体法上是否正确」。

### 状态与诚实声明（2026-12）

这是一个**研究原型**，不是成品审稿工具，也不是自动论文评分器。最近一轮模型对照实验发现（完整报告见 [`legal-formal/reports/模型对照与基线实验.md`](legal-formal/reports/模型对照与基线实验.md)）：

- 让两个便宜模型零样本、一次性盲编 3 篇论文（每篇一份新会话）：**6/6 都在编码层失败（exit 1，`INVALID`）**——不是引文抄错（引文命中 222/229 = **97.0%**），而是漏字段、枚举写错、规则名/节点类型写错等；因为编码无效，跨模型结论级 κ 在本轮**退化，不可解释**。
- 强模型裸评（kimi-k3.1-pro）vs 本工具审稿版的盲评（2 位 LLM 评审代理，非人类专家）：**裸评 6 : 0 全胜**；工具只在「事实/引文准确」一项接近（4.83 vs 5.00），在「缺口具体性」「对法学研究者的有用性」「是否可引用」上明显落后（2.00 vs 5.00 等）。
- 所以：**本工具不是「更强的审稿人」，也没有证据支持「模型无关」**。它的价值应定位在**可核验、可复现、可批量、带审计记录的论证检查基础设施**；本轮实验数据（盲编、裸评、盲评）全部保留在 `legal-formal/eval/`，包括失败结果。
- 还有一个结论来自实验本身：**编码忠实性不能由内核或模型自评代替**；没有独立审计的编码只能当假设。

### 目录结构

```
.
├─ legal-formal/                 # 可信内核、分析引擎、编码、审计、报告、评测数据
│  ├─ kernel.py logic.py         # 可信基：命题逻辑 + 内核（按 rules.json 核验）
│  ├─ rules.json                 # 58 条规则（演绎/涵摄/术语/解释方法/可废止图式/道义/元规则）
│  ├─ engine.py                  # 机器证明搜索、承重/必要缺口、反模型、论辩图、矩阵
│  ├─ audit_validate.py          # 编码层校验 + 引文逐字命中 + 文件级约定
│  ├─ audit_report.py            # 审稿版（给法学研究者）与技术版（给复核者）
│  ├─ agreement.py audit_digest.py negative_controls.py corpus_ground.py …
│  ├─ papers/                    # 20 份 lfa/2 参照编码（13 份有独立审计记录）
│  ├─ audits/                    # 独立审计记录（faithful / unfaithful / coverage_gap）
│  ├─ reports/                   # 审稿版报告、总览、一致性报告、负对照、模型对照实验…
│  ├─ eval/                      # 独立重编、模型盲编（glm/mimo）、强模型裸评、盲评实验数据
│  ├─ tests/                     # 273 项 unittest（内核 soundness/负对照/鲁棒性/协议…）
│  └─ legacy_v1/                 # v0 快照（只读）
├─ .agents/skills/legal-argument-audit/
│  ├─ SKILL.md                   # 使用协议（含蓝学友 worked example）
│  ├─ references/                # encoding-protocol.md、rule-library.md
│  └─ scripts/argument_audit.py  # CLI：校验 → 内核 → 引擎 → 报告
└─ docs/superpowers/             # 设计文档与实施计划（2026-12-12）
```

### 快速开始

依赖：**Python 3.10+，只用标准库**（不需要安装第三方包）。项目根目录执行：

```bash
export PYTHONDONTWRITEBYTECODE=1
python -B -X utf8 -m unittest discover -s legal-formal/tests
# → 273 tests OK（公开仓库不含受版权保护的论文全文时，1 项引文测试会自动 skip）
```

CLI（见 `.agents/skills/legal-argument-audit/SKILL.md` 与 `legal-formal/README.md`）：

```bash
# 单篇（citekey 或 JSON 路径）；示例：蓝学友金标编码
python -B -X utf8 .agents/skills/legal-argument-audit/scripts/argument_audit.py 蓝学友论法定犯的保护法益2024
# 全部 papers/
python -B -X utf8 .agents/skills/legal-argument-audit/scripts/argument_audit.py --batch
# 规则库一览
python -B -X utf8 .agents/skills/legal-argument-audit/scripts/argument_audit.py --library
# 只校验编码层 + 引文
python -B -X utf8 legal-formal/audit_validate.py 蓝学友论法定犯的保护法益2024
```

### 关于论文全文（重要）

**本仓库不包含 `Obsidian-Vault/03-Sources/*.fulltext.md` 论文全文**（受版权保护，不能随开源仓库分发）。影响：

- 编码 JSON 里的 `source_file` 指向 `Obsidian-Vault/03-Sources/<citekey>.fulltext.md`。没有全文时，`audit_validate.py` / `argument_audit.py` 会报「全文不存在」或引文无法核验（exit 2 / exit 1）。
- 如果你有合法访问权限，把对应 Markdown 全文放到仓库根目录 `Obsidian-Vault/03-Sources/<citekey>.fulltext.md` 即可全部恢复（引文逐字校验、报告生成、全部测试）。
- 公开仓库测试中，编码层检查始终运行；缺少全文时，引文命中类测试会自动 skip，`negative_controls.py` 的引文校验案例与真实低分面板用编码内引文合成的临时文本夹具验证引文命中逻辑（仅测试用，不代表真实语料）。
- JSON 编码/审计/报告中含有从原论文摘录的短引文，用于学术核验与研究；引文著作权属于原作者/原刊物，详见 [`DATA_NOTICE.md`](DATA_NOTICE.md)。
- 如果你要编码自己的论文：准备 `<你的论文>.fulltext.md`，把 `source_file` 指向它（相对路径或绝对路径），按 `.agents/skills/legal-argument-audit/references/encoding-protocol.md` 编码即可。

### 你可以拿它做什么

- **研究**：把「法律论证的可验证形式化」当研究对象——gold 编码语料、规则库、自动形式化 error taxonomy、内核反馈修复回路、论证结构测量；见 `legal-formal/eval/model-swap/` 与 `legal-formal/eval/blind-eval/` 的现有 pilot 与 `legal-formal/reports/模型对照与基线实验.md` 的后续建议。
- **批判阅读/自查**：对一篇论文（或自己的稿子）写出 `lfa/2` 编码，让内核告诉你：结论压在哪些前提上、哪些必要缺口托着结论、哪个对手的击败其实未经核验。
- **二次开发**：内核、规则库、编码格式、报告层、负对照基准都是纯标准库、可测试、可扩展；欢迎 issue / PR 贡献规则、编码、评测任务或使用反馈。

### 许可与引用

- 代码：MIT License（见 [`LICENSE`](LICENSE)）。
- 文档、编码/审计/实验数据：CC BY 4.0（第三人摘录引文权利仍归原作者/原刊物，见 [`DATA_NOTICE.md`](DATA_NOTICE.md)）。
- 引用：见 [`CITATION.cff`](CITATION.cff)（欢迎引用本仓库与实验报告）。

---

## English

**legal-argument-audit** is a research prototype for **proof-carrying legal argumentation** (schema `lfa/2`): an LLM (or a human) writes a *proof term* — `theorem / atoms / premises / steps / gaps / rivals / objections` — and a small trusted kernel checks it step by step against a 58-rule library (`rules.json`).

- It checks whether a paper's conclusion follows from **premises the paper itself states**, records bridges the paper never wrote as explicit `gaps` (Lean-style `sorry`), and marks whether rival theories are actually defeated via kernel-checked reasoning or only by assertion / conclusion-quote-only responses.
- **Boundary**: the kernel verifies the *internal* proof term. It does **not** verify that the encoding is faithful to the original text (independent audit does that), nor whether the premises are true, the legal doctrine is right, or the conclusion is substantively correct.

**Honest status (2026-12)**: this is not a finished review tool and not an automatic paper scorer. In the latest model-swap experiment, two small models' one-shot blind encodings failed at the encoding layer **6/6 (all `INVALID`)** despite 97.0% quote fidelity; conclusion-level agreement was therefore degenerate/uninterpretable. A blind evaluation by two LLM reviewer agents (not human experts) preferred a strong model's bare review over the tool's report **6/0** (the tool only matched on citation accuracy). The tool's defensible value is **mechanical verifiability, reproducibility, batchability and audit trails** — not "being a stronger reviewer". See [`legal-formal/reports/模型对照与基线实验.md`](legal-formal/reports/模型对照与基线实验.md) for all numbers, including negative results.

**Quick start**: Python 3.10+, standard library only.

```bash
export PYTHONDONTWRITEBYTECODE=1
python -B -X utf8 -m unittest discover -s legal-formal/tests   # 273 tests (1 skipped if fulltexts absent)
python -B -X utf8 .agents/skills/legal-argument-audit/scripts/argument_audit.py --library
```

**Full texts are not bundled** (`Obsidian-Vault/03-Sources/*.fulltext.md`, copyrighted journal articles). To verify quotes/reports locally, place your own lawful copies at `Obsidian-Vault/03-Sources/<citekey>.fulltext.md` — see Chinese section and [`DATA_NOTICE.md`](DATA_NOTICE.md).

**License**: code MIT; docs/annotations/experiment data CC BY 4.0 (third-party quotations remain with their original authors/publishers).

---

## Contributing / Roadmap

Issues and PRs are welcome, especially:
- additional audited `lfa/2` encodings (especially from other legal fields / jurisdictions);
- rules and counterexamples for `rules.json` (with tests);
- autoformalization tasks and repair-loop baselines built on the proof-term format and kernel feedback;
- corrections to the protocol / reports / honest negative results.

若你使用本仓库做研究，欢迎在 issue 里说明场景或提改进建议。当前路线图与失败实验后的机械检查清单见 `legal-formal/reports/模型对照与基线实验.md` §5–§6。
