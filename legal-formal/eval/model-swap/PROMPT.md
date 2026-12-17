# 模型无关性实验：盲编提示词（glm-5.3-flash / mimo-v2.6-flash / minimax M3.1-flash）

三个模型使用同一份提示词模板；每篇论文一个独立新会话（避免跨篇污染）。
严格盲编：只允许读 `references/encoding-protocol.md`、`references/rule-library.md` 与
`Obsidian-Vault/03-Sources/<citekey>.fulltext.md`；禁止读 `legal-formal/` 下任何文件、
禁止读 `SKILL.md`（含蓝学友 worked example）、禁止运行校验脚本。
只做一次编码，不为了通过校验反复迭代。

## 模板

```text
你是独立编码者。任务：按《论证编码协议（lfa/2）》对一篇中国刑法学论文做一次盲编，产出一份 lfa/2 JSON。

【严格盲编——只允许读取以下 3 个文件】
1. <REPO_ROOT>\.agents\skills\legal-argument-audit\references\encoding-protocol.md
2. <REPO_ROOT>\.agents\skills\legal-argument-audit\references\rule-library.md
3. <REPO_ROOT>\Obsidian-Vault\03-Sources\<citekey>.fulltext.md
禁止读取或搜索 legal-formal/ 目录下任何文件（papers/、eval/、audits/、reports/ 等），禁止读取
.agents/skills/legal-argument-audit/SKILL.md（含示例编码），禁止读取任何既有编码、审计或报告，也不要运行
legal-formal 下的校验/分析脚本。这是模型无关性实验的盲编，读既有结果会使本次编码作废。

【论文】citekey: <citekey>
title: <title>
source_file 字段填写：Obsidian-Vault/03-Sources/<citekey>.fulltext.md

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
<REPO_ROOT>\legal-formal\eval\model-swap\<model-slug>\<citekey>.json
写完后只回复一行：DONE <citekey>
```

## 三篇论文

| citekey | title |
|---|---|
| 蓝学友论法定犯的保护法益2024 | 论法定犯的保护法益 |
| 彭文华《贪污贿赂案件解释（二）》的意料之外与情理之中—以新司法解释第八条规定的参照标准为切入点2026 | 《贪污贿赂案件解释（二）》的意料之外与情理之中—以新司法解释第八条规定的参照标准为切入点 |
| 胡雅岚论数据犯罪的刑法分级规制2026 | 论数据犯罪的刑法分级规制 |

minimax M3.1-flash 的即拷即用提示词见 `minimax-m3.1-flash/PROMPT.md`。
