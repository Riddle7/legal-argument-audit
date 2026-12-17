# minimax M3.1-flash 盲编提示词（用户手动在 minimax code 中运行）

目标：让 minimax code 用 **M3.1-flash** 对 3 篇论文各做一次独立盲编（lfa/2），
产物保存到 `legal-formal/eval/model-swap/minimax-m3.1-flash/<citekey>.json`。
本目录与另外两个模型（`glm-5.3-flash`、`mimo-v2.6-flash`）的盲编完全同协议、同禁令。

## 操作步骤

1. 在 minimax code 中打开/指向工作区 `<REPO_ROOT>`（若它使用别的根目录，把下面提示词里的
   `<REPO_ROOT>` 换成对应路径，并确保最终把文件放回
   `legal-formal/eval/model-swap/minimax-m3.1-flash/`）。
2. 确认模型为 **M3.1-flash**，然后对下面 3 段提示词**分别开新会话**（不要在同一会话里连着做三篇，
   避免跨篇污染）。
3. 每篇跑完后确认 JSON 已落盘；如果 minimax code 无法写该目录，把它的输出 JSON 手动保存为同名文件。
4. 跑完后告诉我（或自己跑）：`python -B -X utf8 legal-formal/audit_validate.py legal-formal/eval/model-swap/minimax-m3.1-flash/<citekey>.json`
   并把结果留档；`legal-formal/eval/model_swap_eval.py` 会自动把该模型纳入对照（若文件存在）。

---

## 提示词 1 / 3：蓝学友论法定犯的保护法益2024

```text
你是独立编码者。任务：按《论证编码协议（lfa/2）》对一篇中国刑法学论文做一次盲编，产出一份 lfa/2 JSON。

【严格盲编——只允许读取以下 3 个文件】
1. <REPO_ROOT>\.agents\skills\legal-argument-audit\references\encoding-protocol.md
2. <REPO_ROOT>\.agents\skills\legal-argument-audit\references\rule-library.md
3. <REPO_ROOT>\Obsidian-Vault\03-Sources\蓝学友论法定犯的保护法益2024.fulltext.md
禁止读取或搜索 legal-formal/ 目录下任何文件（papers/、eval/、audits/、reports/ 等），禁止读取
.agents/skills/legal-argument-audit/SKILL.md（含示例编码），禁止读取任何既有编码、审计或报告，也不要运行
legal-formal 下的校验/分析脚本。这是模型无关性实验的盲编，读既有结果会使本次编码作废。

【论文】citekey: 蓝学友论法定犯的保护法益2024
title: 论法定犯的保护法益
source_file 字段填写：Obsidian-Vault/03-Sources/蓝学友论法定犯的保护法益2024.fulltext.md

【编码要求】
- 按 encoding-protocol.md §1 的六步顺序：A 定理 → B 原子表（先冻结）→ C 公理 → D 证明 → E 对手 → F 自检。
- 只做一次独立编码；不要为了通过校验反复迭代修改。所有引文必须从全文逐字复制（去空白后为连续子串；
  原文标点原样保留，不改半角/全角，不拼接、不概括；避开页眉、页码、脚注编号；12–120 字符，定理引文取
  完整句并以句末标点收尾）。
- 规则名必须是 rule-library.md 中的规则 ID；不得自造规则。没有可编的对手就写 "rivals": []；
  not_encoded 与 confidence 必填。
- 输出的 JSON 顶层须有 schema:"lfa/2"、citekey、title、source_file、theorem、atoms、premises、gaps、
  steps、rivals、objections、not_encoded、confidence、notes（其余字段按协议）。

【落盘】
用 Write 工具把完整 JSON 写到：
<REPO_ROOT>\legal-formal\eval\model-swap\minimax-m3.1-flash\蓝学友论法定犯的保护法益2024.json
写完后只回复一行：DONE 蓝学友论法定犯的保护法益2024
```

---

## 提示词 2 / 3：彭文华《贪污贿赂案件解释（二）》…2026

```text
你是独立编码者。任务：按《论证编码协议（lfa/2）》对一篇中国刑法学论文做一次盲编，产出一份 lfa/2 JSON。

【严格盲编——只允许读取以下 3 个文件】
1. <REPO_ROOT>\.agents\skills\legal-argument-audit\references\encoding-protocol.md
2. <REPO_ROOT>\.agents\skills\legal-argument-audit\references\rule-library.md
3. <REPO_ROOT>\Obsidian-Vault\03-Sources\彭文华《贪污贿赂案件解释（二）》的意料之外与情理之中—以新司法解释第八条规定的参照标准为切入点2026.fulltext.md
禁止读取或搜索 legal-formal/ 目录下任何文件（papers/、eval/、audits/、reports/ 等），禁止读取
.agents/skills/legal-argument-audit/SKILL.md（含示例编码），禁止读取任何既有编码、审计或报告，也不要运行
legal-formal 下的校验/分析脚本。这是模型无关性实验的盲编，读既有结果会使本次编码作废。

【论文】citekey: 彭文华《贪污贿赂案件解释（二）》的意料之外与情理之中—以新司法解释第八条规定的参照标准为切入点2026
title: 《贪污贿赂案件解释（二）》的意料之外与情理之中—以新司法解释第八条规定的参照标准为切入点
source_file 字段填写：Obsidian-Vault/03-Sources/彭文华《贪污贿赂案件解释（二）》的意料之外与情理之中—以新司法解释第八条规定的参照标准为切入点2026.fulltext.md

【编码要求】
- 按 encoding-protocol.md §1 的六步顺序：A 定理 → B 原子表（先冻结）→ C 公理 → D 证明 → E 对手 → F 自检。
- 只做一次独立编码；不要为了通过校验反复迭代修改。所有引文必须从全文逐字复制（去空白后为连续子串；
  原文标点原样保留，不改半角/全角，不拼接、不概括；避开页眉、页码、脚注编号；12–120 字符，定理引文取
  完整句并以句末标点收尾）。
- 规则名必须是 rule-library.md 中的规则 ID；不得自造规则。没有可编的对手就写 "rivals": []；
  not_encoded 与 confidence 必填。
- 输出的 JSON 顶层须有 schema:"lfa/2"、citekey、title、source_file、theorem、atoms、premises、gaps、
  steps、rivals、objections、not_encoded、confidence、notes（其余字段按协议）。

【落盘】
用 Write 工具把完整 JSON 写到：
<REPO_ROOT>\legal-formal\eval\model-swap\minimax-m3.1-flash\彭文华《贪污贿赂案件解释（二）》的意料之外与情理之中—以新司法解释第八条规定的参照标准为切入点2026.json
写完后只回复一行：DONE 彭文华《贪污贿赂案件解释（二）》的意料之外与情理之中—以新司法解释第八条规定的参照标准为切入点2026
```

---

## 提示词 3 / 3：胡雅岚论数据犯罪的刑法分级规制2026

```text
你是独立编码者。任务：按《论证编码协议（lfa/2）》对一篇中国刑法学论文做一次盲编，产出一份 lfa/2 JSON。

【严格盲编——只允许读取以下 3 个文件】
1. <REPO_ROOT>\.agents\skills\legal-argument-audit\references\encoding-protocol.md
2. <REPO_ROOT>\.agents\skills\legal-argument-audit\references\rule-library.md
3. <REPO_ROOT>\Obsidian-Vault\03-Sources\胡雅岚论数据犯罪的刑法分级规制2026.fulltext.md
禁止读取或搜索 legal-formal/ 目录下任何文件（papers/、eval/、audits/、reports/ 等），禁止读取
.agents/skills/legal-argument-audit/SKILL.md（含示例编码），禁止读取任何既有编码、审计或报告，也不要运行
legal-formal 下的校验/分析脚本。这是模型无关性实验的盲编，读既有结果会使本次编码作废。

【论文】citekey: 胡雅岚论数据犯罪的刑法分级规制2026
title: 论数据犯罪的刑法分级规制
source_file 字段填写：Obsidian-Vault/03-Sources/胡雅岚论数据犯罪的刑法分级规制2026.fulltext.md

【编码要求】
- 按 encoding-protocol.md §1 的六步顺序：A 定理 → B 原子表（先冻结）→ C 公理 → D 证明 → E 对手 → F 自检。
- 只做一次独立编码；不要为了通过校验反复迭代修改。所有引文必须从全文逐字复制（去空白后为连续子串；
  原文标点原样保留，不改半角/全角，不拼接、不概括；避开页眉、页码、脚注编号；12–120 字符，定理引文取
  完整句并以句末标点收尾）。
- 规则名必须是 rule-library.md 中的规则 ID；不得自造规则。没有可编的对手就写 "rivals": []；
  not_encoded 与 confidence 必填。
- 输出的 JSON 顶层须有 schema:"lfa/2"、citekey、title、source_file、theorem、atoms、premises、gaps、
  steps、rivals、objections、not_encoded、confidence、notes（其余字段按协议）。

【落盘】
用 Write 工具把完整 JSON 写到：
<REPO_ROOT>\legal-formal\eval\model-swap\minimax-m3.1-flash\胡雅岚论数据犯罪的刑法分级规制2026.json
写完后只回复一行：DONE 胡雅岚论数据犯罪的刑法分级规制2026
```
