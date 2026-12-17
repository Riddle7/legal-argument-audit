#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""给蓝学友篇补「候选 × 合格标准」矩阵（破的那一半），并逐条核验引文。"""
import json
import re
from pathlib import Path

CK = "蓝学友论法定犯的保护法益2024"
P = Path(f"legal-formal/papers/{CK}.json")

K1 = "其一，就个罪解释而言，法定犯的保护法益要有助于化解法定犯地方性与刑罚普世性之间的矛盾。在该法益指导下，司法者既要能够解释特定行为在此时此地当罚，又要能够解释同一行为在彼时彼地不当罚，同时还要确保当罚与不当罚的区分标准具有统一性。"
K2 = "其二，就立法批判而言，法定犯的保护法益应当兼顾法定犯后设性与刑罚谦抑性，既要为法定犯立法预留必要的后设空间，同时还要能够限制法定犯立法，避免处罚范围不当扩张。"

C1K1 = "复杂客体观虽然发现了法定犯保护“秩序法益+个人法益”的复数客体结构，但是没能澄清这两种法益之间的内在关联，以致于无法有效指导法定犯个罪解释和立法批判"
C1K2 = "此举只是把矛盾转化成了秩序法益与个人法益的关系问题，而复杂客体观本身又无法澄清这两种法益之间的关系，以致于既无法指导法定犯个罪解释，也无力限制法定犯的处罚范围。"
C2K1 = "个人法益还原论虽然在价值论层面澄清了秩序法益与个人法益之间的关联，但始终无法将这种价值关联实证化，以致于只能作出偏颇的个罪解释和立法批判"
C2K2 = "在还原标准阙如的个人法益还原论指导下，无论是对法定犯个罪的解释还是对法定犯立法的批判，都呈现出“价值立场宣誓有余而逻辑论证不足”的偏颇状态。"
C3 = "法益阙如说只不过是以一种更加激进的方式重新表述法定犯的处罚正当性问题罢了。"
C4K1 = "由于主体间互动兼具地方性与普世性，所以仅凭“主体间性秩序法益”这一项就可以同时解释法定犯地方性与刑罚普世性"
C4K2 = "将法定犯所保护的秩序法益具体化为社会诸领域可持续展开的主体间互动，不仅符合社会秩序现实，而且能够化解前述两对矛盾以及源于这两对矛盾的一系列司法和立法难题。"

d = json.loads(P.read_text(encoding="utf-8"))
src = re.sub(r"\s+", "", Path(d["source_file"]).read_text(encoding="utf-8", errors="replace"))

quotes = {"K1": K1, "K2": K2, "C1K1": C1K1, "C1K2": C1K2, "C2K1": C2K1,
          "C2K2": C2K2, "C3": C3, "C4K1": C4K1, "C4K2": C4K2}
bad = [k for k, q in quotes.items() if re.sub(r"\s+", "", q) not in src]
if bad:
    raise SystemExit(f"引文未命中：{bad}")

d["criteria"] = [
    {"id": "K1", "label": "解释地方性/普世性，且区分标准统一", "quote": K1},
    {"id": "K2", "label": "兼顾后设性/谦抑性，既留空间又限扩张", "quote": K2},
]
d["candidates"] = [
    {"id": "C1", "label": "复杂客体观", "thesis_quote": "法定犯同时保护秩序法益和个人法益",
     "cells": {
         "K1": {"meets": False, "support": "argued", "quote": C1K1, "reason": "无法澄清秩序/个人法益关系"},
         "K2": {"meets": False, "support": "argued", "quote": C1K2, "reason": "无力限制处罚范围"}}},
    {"id": "C2", "label": "个人法益还原论", "thesis_quote": "秩序法益应被还原为或关联到个人法益",
     "cells": {
         "K1": {"meets": False, "support": "argued", "quote": C2K1, "reason": "价值关联无法实证化"},
         "K2": {"meets": False, "support": "argued", "quote": C2K2, "reason": "立法批判偏颇"}}},
    {"id": "C3", "label": "法益阙如说", "thesis_quote": "法定犯没有保护法益",
     "cells": {
         "K1": {"meets": False, "support": "asserted", "quote": C3, "reason": "只是重述问题"},
         "K2": {"meets": False, "support": "asserted", "quote": C3, "reason": "未提供立法边界"}}},
    {"id": "C4", "label": "主体间互动说（作者）", "thesis_quote": "秩序法益=可持续展开的主体间互动",
     "cells": {
         "K1": {"meets": True, "support": "asserted", "quote": C4K1, "reason": "互动兼具地方性/普世性"},
         "K2": {"meets": True, "support": "asserted", "quote": C4K2, "reason": "互动兼具先在性/后设性"}}},
]
d["selection"] = {
    "winner": "C4",
    "rule": "能同时满足 K1 与 K2 的候选即为法定犯的适格法益",
    "quote": "",
    "declared": False,
}

P.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
print("矩阵已写入；9 条引文全部逐字命中")
for c in d["candidates"]:
    print(c["id"], c["label"], {k: (v["meets"], v["support"]) for k, v in c["cells"].items()})
