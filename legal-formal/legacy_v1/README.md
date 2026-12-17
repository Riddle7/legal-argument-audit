# legal-formal — 法学论文前提-推导检查（试点 v0）

一句话：**把论文自己的前提当公理，检查论文自己的推导。** 不做价值判断，不裁判哪一派理论对；只回答三个问题：

1. 论文声明的前提彼此能同时成立吗？
2. 每一步「因为 A 所以 B」，真的从这些前提推得出来吗？
3. 推不出来时，缺的是哪条假设？这条假设论文自己说过吗？

这是「内在批判」：标准由论文自己提供，所以批评者不能用「你凭什么用你的标准」挡回来。

## 用法

```bash
python legal-formal/checker.py legal-formal/papers/*.json --verify-quotes --mutate --out legal-formal/reports/试点报告.md
python legal-formal/tag_boundary.py   # 给前提/步骤补 formal|boundary|mixed
```

- `--verify-quotes`：每条引文必须能在 `source_file` 指向的全文里逐字命中（去空白后子串匹配），否则标「未命中」。
- `--mutate`：对每条前提做否定变异、对每条已声明规则做删除变异，看结论是否干净翻转；变异致前提集矛盾的单独计。
- `tag_boundary.py`：按 `kind` 默认 + 人工覆盖给前提打 boundary 三态；步骤继承其所用前提。

**法学审稿版**（给不写代码的法学研究者看）：

```bash
python legal-formal/plain_report.py
# 输出 reports/十篇-法学审稿版.md：一页纸 + 每篇「主张 / 论证链 / 对手与回应 / 承重前提 / 未写出的规则 / 总评」
```

它把编号、公式、求解器术语全部翻成法学语言；「对手被击败 / 未被击败」「承重前提」「没写出来的推理规则」都是这套翻译的固定词。
- `--out`：同时写 markdown 报告。
- 原子数上限 14（穷举 2^14 个赋值）。

测试：

```bash
cd legal-formal && python -B -X utf8 -m unittest test_checker -v
```

## 单篇 JSON schema

```json
{
  "citekey": "……",
  "title": "……",
  "source_file": "Obsidian-Vault/03-Sources/…….fulltext.md",
  "declared_stance": {"label": "结果无价值", "quote": "……", "section": "一、……"},
  "atoms": [{"id": "A1", "label": "法益侵害"}],
  "premises": [
    {"id": "P1", "formula": "A1", "quote": "……", "section": "……", "kind": "立场|定义|规范|事实|经验",
     "boundary": "formal|boundary|mixed",
     "boundary_reason": "为什么不能/能机器判",
     "boundary_authority": "该由谁定（立法者/法院/学说）"}
  ],
  "steps": [
    {"id": "S1", "from": ["P1"], "conclusion": "A2", "warrant": "演绎|体系|目的|文义|学理|判例|类比",
     "warrant_formula": "(A1 & A2) -> A3",
     "warrant_quote": "论文中表述该规则的原文；没有就留空",
     "warrant_declared": true,
     "camp": "该规则所属阵营；无则填「无」",
     "quote": "……", "section": "……"}
  ],
  "conclusion": {"formula": "A2", "quote": "……", "section": "……"},
  "criteria": [
    {"id": "K1", "label": "合格标准", "quote": "论文表述该标准的原文"}
  ],
  "candidates": [
    {"id": "C1", "label": "候选理论", "thesis_quote": "该候选的核心主张原文",
     "cells": {
       "K1": {"meets": false, "support": "argued|asserted", "quote": "原文", "reason": "短理由"}
     }}
  ],
  "selection": {"winner": "C2", "rule": "选择规则", "quote": "原文（没有就空）", "declared": false},
  "debate": {
    "author": {"id": "A", "label": "作者方案", "conclusion": "A9", "premises": [], "attacks": []},
    "rivals": [
      {"id": "R1", "label": "对手", "conclusion": "C1", "premises": ["D1"],
       "attacks": ["A"], "quote": "对手核心主张原文"}
    ],
    "objections": [
      {"id": "O1", "label": "反驳", "conclusion": "~D1", "premises": [],
       "attacks": [], "quote": "论文反驳该对手的原文"}
    ]
  },
  "confidence": "high|medium|low",
  "notes": "重建说明"
}
```

- `debate` 把对手变成 AF 论证节点：`R_i` 以 `D_i` 为前提支持 `C_i`，并攻击作者 `A`；
  `O_i` 否定 `D_i`（undercut），而不是硬碰 `C_i`。这样 AF 才能出现「作者被攻击、但攻击者被反驳击败」的 reinstatement。
- 只在论文确有候选比较时编码；没有对手的论文可以省略。

- `criteria` / `candidates` / `selection` 是论文「破」的那一半：候选 × 合格标准。
  `support` 为 `argued`（有专门段落论证）或 `asserted`（只有一句断言）。
  `selection.declared` 表示论文有没有把「为什么剩下的候选就是答案」写成规则。
  没有候选比较的论文可以省略这三层。

- 公式语法：`~` `&` `|` `->` `<->` 与括号；原子用 `A1` 这类 ID。
- `steps[].from` 可以写前提 ID（`P1`）、步 ID（`S1`）或公式（`A1 & A2`）。
- `warrant_formula` 是这一步实际使用的推理规则，必须写成通用蕴含式；`warrant_declared` 为 true 时该规则进入前提集。
  灰色地带：把结论换个说法写成的「规则句」不算声明——判据是它有没有提供独立于结论的理由。
- `boundary` 存储值 `formal / boundary / mixed`，报告显示为「**核验型 / 论证型 / 混合**」：
  核验型＝可机器核对；论证型＝须作者自己论证；混合＝一半可核一半要论证。
- 引文一律去换行后的连续片段，12–120 字，避开页眉、页码、脚注编号。

## 三个设计决定

1. **编码是一次重建，不是论文本身。** 报告只对「编码后的论证」负责；每篇都带 `confidence` 与 `notes`，编码可被读者推翻。这是本工具唯一诚实的姿态。
2. **只做命题逻辑。** 真实教义学论证需要谓词、量词、道义模态与可废止规则；v0 先把「前提-步-结论」的结构跑通，再升级逻辑层。
3. **修补是启发式。** 某步不成立时，工具只尝试「再加一个背景原子」这一种修补，不保证找到论文作者心里的那条前提；它给的是候选，不是判决。
4. **推理规则必须显式。** 命题逻辑不会自动把「A1 和 A2 推出 A3」认作有效；每一步的规则要单独写成公式，并标明论文是否说过。
   这是「隐含前提」检测的核心：论文声明的规则进前提集，没声明的规则就是断点。

## 论证图（AF）

每个 `step` 是一个论证节点；`A` 攻击 `B` 当 `A` 的结论与 `B` 的结论或任一前提不可同真（反驳/削弱）。
报告给出攻击边、接地扩展（必然接受）、偏好扩展（极大一致集）、攻击环，以及结论论证是否被接受。
修补搜索从「补一个原子」扩到「补两条原子」，对应 ARGIR 的溯因修补。

**注意**：AF 只在编码里有**对手论证**时才有内容。当前 10 篇试点只编码了作者的正面链，
所以攻击边全为 0；要让 AF 产出，需要把每个候选理论的论证（前提→主张）及其对作者前提的攻击也编码进来。
候选矩阵只是决策表，不是论证节点。

## 已知边界

- 原子选取本身带立场：把「法益侵害」和「规范违反」设成两个独立原子，就已经预设了它们可分。编码者必须把这种选择写进 `notes`。
- 论文的中心论证若不是演绎结构（概念辨析、比较法罗列），编码只能重建其最强版本，`confidence` 应标 low。
- 价值判断、定义之争不碰；工具只查「你的推导和你自己的承诺是否一致」。
