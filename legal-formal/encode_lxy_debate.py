#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""给蓝学友篇补「对手论证」：三个对手 + 三条反驳 + 作者论证，接进 AF。"""
import json
import re
from pathlib import Path

CK = "蓝学友论法定犯的保护法益2024"
P = Path(f"legal-formal/papers/{CK}.json")

R1_THESIS = "复杂客体观虽然发现了法定犯保护“秩序法益+个人法益”的复数客体结构"
R1_PREMISE = "表面上看，将“后设且地方化的秩序法益”与“先在且普世的个人法益”并列作为法定犯的保护客体，似乎既能化解法定犯地方性与刑罚普世性之间的矛盾，又能兼顾法定犯后设性与刑罚谦抑性。"
O1 = "此举只是把矛盾转化成了秩序法益与个人法益的关系问题，而复杂客体观本身又无法澄清这两种法益之间的关系"
R2_THESIS = "强调秩序法益应当被进一步还原为或关联到个人法益"
R2_PREMISE = "就“秩序法益‘应当’被还原为或关联到个人法益上”这一价值论断而言，既有研究已经作了相当充分的论证"
O2 = "还原论者始终没有提供具体的还原标准，没有澄清秩序法益究竟是“如何”被还原为个人法益的。"
R3_THESIS = "有论者干脆放弃寻找法定犯的保护法益，转而主张法定犯没有保护法益（即法益阙如说）"
R3_PREMISE = "法定犯就是旨在惩处那些不服从国家行政管理的行为"
O3 = "法益阙如说只不过是以一种更加激进的方式重新表述法定犯的处罚正当性问题罢了。"

d = json.loads(P.read_text(encoding="utf-8"))
src = re.sub(r"\s+", "", Path(d["source_file"]).read_text(encoding="utf-8", errors="replace"))
quotes = {"R1t": R1_THESIS, "R1p": R1_PREMISE, "O1": O1,
          "R2t": R2_THESIS, "R2p": R2_PREMISE, "O2": O2,
          "R3t": R3_THESIS, "R3p": R3_PREMISE, "O3": O3}
bad = [k for k, q in quotes.items() if re.sub(r"\s+", "", q) not in src]
if bad:
    raise SystemExit(f"引文未命中：{bad}")

existing = {a["id"] for a in d["atoms"]}
for aid, label in [
    ("D1", "复杂客体观前提：秩序法益与个人法益可并列且足以指导解释/批判"),
    ("D2", "还原论前提：已经有可操作的还原标准"),
    ("D3", "法益阙如说前提：放弃法益概念即可消解正当性问题"),
    ("C1", "复杂客体观：法定犯保护秩序法益+个人法益"),
    ("C2", "个人法益还原论：秩序法益应还原为个人法益"),
    ("C3", "法益阙如说：法定犯没有保护法益"),
]:
    if aid not in existing:
        d["atoms"].append({"id": aid, "label": label})

d["debate"] = {
    "author": {"id": "A", "label": "主体间互动说（作者）", "conclusion": "A9",
               "premises": [], "attacks": []},
    "rivals": [
        {"id": "R1", "label": "复杂客体观", "conclusion": "C1", "premises": ["D1"],
         "attacks": ["A"], "quote": R1_THESIS},
        {"id": "R2", "label": "个人法益还原论", "conclusion": "C2", "premises": ["D2"],
         "attacks": ["A"], "quote": R2_THESIS},
        {"id": "R3", "label": "法益阙如说", "conclusion": "C3", "premises": ["D3"],
         "attacks": ["A"], "quote": R3_THESIS},
    ],
    "objections": [
        {"id": "O1", "label": "复杂客体观无法澄清两种法益关系", "conclusion": "~D1",
         "premises": [], "attacks": [], "support": "argued", "quote": O1},
        {"id": "O2", "label": "还原论没有还原标准", "conclusion": "~D2",
         "premises": [], "attacks": [], "support": "argued", "quote": O2},
        {"id": "O3", "label": "法益阙如说只是重述问题", "conclusion": "~D3",
         "premises": [], "attacks": [], "support": "asserted", "quote": O3},
    ],
}
if "论辩图已编码" not in d.get("notes", ""):
    d["notes"] = (d.get("notes", "") +
                  " 论辩图已编码：R1/R2/R3 各以 D1/D2/D3 为前提支持 C1/C2/C3，并攻击作者 A；"
                  "O1/O2/O3 分别以 ~D1/~D2/~D3 削弱三个对手的前提（undercut），不硬碰其结论。")
P.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
print("论辩图已写入；9 条引文全部逐字命中")
