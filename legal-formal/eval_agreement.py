#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""比较两份独立编码（gold vs pred），算 P/R/F1 与 Cohen's κ。

用法：
    python legal-formal/eval_agreement.py <citekey> [...]
    python legal-formal/eval_agreement.py --all
"""
import json
import re
import sys
from difflib import SequenceMatcher
from pathlib import Path

THRESH = {"premise": 0.70, "step": 0.55, "rival": 0.55, "objection": 0.55}


def norm(s):
    return re.sub(r"\s+", "", s or "")


def sim(a, b):
    na, nb = norm(a), norm(b)
    if not na or not nb:
        return 0.0
    if na in nb or nb in na:
        return min(len(na), len(nb)) / max(len(na), len(nb))
    return SequenceMatcher(None, na, nb).ratio()


def labels(d):
    return {a["id"]: a.get("label", "") for a in d.get("atoms", [])}


def concl_text(d, s):
    lab = labels(d)
    f = s.get("conclusion", "")
    if f in lab:
        return lab[f]
    if f.startswith("~") and f[1:] in lab:
        return "不" + lab[f[1:]]
    return f


def match_items(ref, pred, key_ref, key_pred, threshold):
    used = set()
    pairs = []
    for a in ref:
        best, best_sim = -1, 0.0
        for j, b in enumerate(pred):
            if j in used:
                continue
            s = sim(key_ref(a), key_pred(b))
            if s > best_sim:
                best_sim, best = s, j
        if best >= 0 and best_sim >= threshold:
            used.add(best)
            pairs.append((a, pred[best]))
    return pairs


def prf(m, n_ref, n_pred):
    p = m / n_pred if n_pred else 0.0
    r = m / n_ref if n_ref else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return p, r, f


def kappa(pairs):
    vals = [(a, b) for a, b in pairs if a and b]
    n = len(vals)
    if n == 0:
        return None, 0
    cats = sorted({a for a, _ in vals} | {b for _, b in vals})
    po = sum(1 for a, b in vals if a == b) / n
    pe = sum((sum(1 for a, _ in vals if a == c) / n) *
             (sum(1 for _, b in vals if b == c) / n) for c in cats)
    return (1.0 if pe == 1 else (po - pe) / (1 - pe)), n


def compare(ck):
    gold = json.loads(Path(f"legal-formal/papers/{ck}.json").read_text(encoding="utf-8"))
    pred = json.loads(Path(f"legal-formal/eval/{ck}.json").read_text(encoding="utf-8"))

    gp = match_items(gold.get("premises", []), pred.get("premises", []),
                     lambda x: x.get("quote", ""), lambda x: x.get("quote", ""),
                     THRESH["premise"])
    gs = match_items(gold.get("steps", []), pred.get("steps", []),
                     lambda x: concl_text(gold, x), lambda x: concl_text(pred, x),
                     THRESH["step"])
    gr = match_items((gold.get("debate") or {}).get("rivals", []),
                     (pred.get("debate") or {}).get("rivals", []),
                     lambda x: x.get("label", ""), lambda x: x.get("label", ""),
                     THRESH["rival"])
    go = match_items((gold.get("debate") or {}).get("objections", []),
                     (pred.get("debate") or {}).get("objections", []),
                     lambda x: x.get("label", ""), lambda x: x.get("label", ""),
                     THRESH["objection"])

    def row(name, pairs, n_ref, n_pred):
        p, r, f = prf(len(pairs), n_ref, n_pred)
        return f"| {name} | {n_ref} | {n_pred} | {len(pairs)} | {p:.2f} | {r:.2f} | {f:.2f} |"

    lines = [f"### {ck}", "",
             "| 项目 | gold | pred | 匹配 | P | R | F1 |", "|---|---|---|---|---|---|---|",
             row("前提", gp, len(gold.get("premises", [])), len(pred.get("premises", []))),
             row("步骤", gs, len(gold.get("steps", [])), len(pred.get("steps", []))),
             row("对手", gr, len((gold.get("debate") or {}).get("rivals", [])),
                 len((pred.get("debate") or {}).get("rivals", []))),
             row("反驳", go, len((gold.get("debate") or {}).get("objections", [])),
                 len((pred.get("debate") or {}).get("objections", [])))]
    bk, bn = kappa([(a.get("boundary"), b.get("boundary")) for a, b in gp])
    sk, sn = kappa([(a.get("support"), b.get("support")) for a, b in go])
    lines += ["", f"- boundary κ：{'—' if bk is None else f'{bk:.2f}'}（n={bn}）",
              f"- support κ：{'—' if sk is None else f'{sk:.2f}'}（n={sn}）", ""]
    return lines


def main(argv):
    args = argv[1:]
    if not args or args[0] == "--all":
        cks = [p.stem for p in sorted(Path("legal-formal/eval").glob("*.json"))]
    else:
        cks = args
    if not cks:
        print("legal-formal/eval/ 下没有可比较的编码")
        return 1
    out = ["# 金标一致性报告（gold vs pred）", "",
           "> gold = 已复核的 `legal-formal/papers/*.json`；pred = 独立代理按 skill 协议重编。",
           "> 匹配阈值：前提 0.70（引文/包含）、步骤 0.55（结论标签）、对手/反驳 0.55（理论名）。", ""]
    for ck in cks:
        out += compare(ck)
    Path("legal-formal/reports/金标一致性报告.md").write_text(
        "\n".join(out), encoding="utf-8", newline="\n")
    print("已写 legal-formal/reports/金标一致性报告.md")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
