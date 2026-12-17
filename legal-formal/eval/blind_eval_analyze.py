#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""盲评结果汇总：按 design.json 的 A/B 映射还原 tool / baseline，统计各维均分与总体偏好。

只读 legal-formal/eval/blind-eval/{design,reviewer-1,reviewer-2}.json，
输出 legal-formal/eval/blind-eval/analysis.json 与 results.md。
"""
from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
BD = HERE / "blind-eval"
DIMS = [
    ("fact_citation", "事实/引文准确"),
    ("gap_specificity", "缺口具体性"),
    ("unsupported_claims", "无依据断言（分高=少）"),
    ("verifiability", "可复核性"),
    ("usefulness", "对法学研究者的有用性"),
    ("quotability", "是否可引用"),
]


def main() -> int:
    design = json.loads((BD / "design.json").read_text(encoding="utf-8"))
    reviewers = {}
    for r in ("reviewer-1", "reviewer-2"):
        reviewers[r] = json.loads((BD / f"{r}.json").read_text(encoding="utf-8"))

    rows = []
    for r, data in reviewers.items():
        for pi, meta in design["reviewers"][r].items():
            ck = meta["citekey"]
            mapping = meta["mapping"]  # {"A": "tool"|"baseline", ...}
            entry = data.get(pi)
            if not isinstance(entry, dict):
                continue
            for label, src in (("A", mapping["A"]), ("B", mapping["B"])):
                doc = entry.get(label, {})
                for key, _lab in DIMS:
                    cell = doc.get(key, {})
                    rows.append({"reviewer": r, "paper": pi, "citekey": ck, "source": src,
                                 "dim": key, "score": cell.get("score"), "reason": cell.get("reason", "")})
            pref = entry.get("overall_preference")
            pref_src = "tie" if pref == "tie" else mapping.get(pref)
            rows.append({"reviewer": r, "paper": pi, "citekey": ck, "source": "preference",
                         "dim": "overall_preference", "score": pref_src, "reason": entry.get("note", "")})

    def agg(paper_filter=None):
        out = {}
        for key, lab in DIMS:
            cell = {}
            for src in ("tool", "baseline"):
                vals = [x["score"] for x in rows
                        if x["dim"] == key and x["source"] == src and isinstance(x["score"], (int, float))
                        and (paper_filter is None or x["paper"] == paper_filter)]
                cell[src] = round(sum(vals) / len(vals), 2) if vals else None
                cell[src + "_n"] = len(vals)
            if cell["tool"] is not None and cell["baseline"] is not None:
                cell["delta_baseline_minus_tool"] = round(cell["baseline"] - cell["tool"], 2)
            out[key] = {"label": lab, **cell}
        prefs = [x["score"] for x in rows if x["dim"] == "overall_preference"
                 and (paper_filter is None or x["paper"] == paper_filter)]
        out["overall_preference"] = {"baseline": prefs.count("baseline"), "tool": prefs.count("tool"),
                                     "tie": prefs.count("tie"), "n": len(prefs)}
        return out

    analysis = {
        "note": "两位评审均为 LLM 评审子代理（法律背景提示），非人类专家；1–5 分，5 最好。unsupported_claims 分高表示无依据断言更少。",
        "overall": agg(),
        "per_paper": {p: agg(p) for p in ("paper-1", "paper-2", "paper-3")},
        "papers": design["papers"],
        "baseline_model": design["baseline_model"],
        "raw": rows,
    }
    (BD / "analysis.json").write_text(json.dumps(analysis, ensure_ascii=False, indent=2),
                                      encoding="utf-8", newline="\n")

    L = ["# 盲评结果（2 位 LLM 评审子代理；非人类专家）", "",
         f"裸模型评审：`{design['baseline_model']}`。映射见 `design.json`（种子 20261215，A/B 随机）。",
         "评分 1–5，5 最好；`unsupported_claims` 分越高表示无依据断言越少。", "",
         "## 全样本均分（3 篇 × 2 位评审）", "",
         "| 维度 | 工具审稿版 | 裸模型评审 | 差（裸模型−工具） |", "|---|---|---|---|"]
    for key, lab in DIMS:
        c = analysis["overall"][key]
        L.append(f"| {lab} | {c['tool']:.2f} | {c['baseline']:.2f} | {c['delta_baseline_minus_tool']:+.2f} |")
    op = analysis["overall"]["overall_preference"]
    L += ["", f"总体偏好（6 次判定）：裸模型评审 {op['baseline']}、工具审稿版 {op['tool']}、平手 {op['tie']}。", "",
          "## 逐篇均分", ""]
    for pi, pk in (("paper-1", "蓝学友"), ("paper-2", "彭文华"), ("paper-3", "胡雅岚")):
        pp = analysis["per_paper"][pi]
        op = pp["overall_preference"]
        L += [f"### {pk}", "", "| 维度 | 工具 | 裸模型 | 差 |", "|---|---|---|---|"]
        for key, lab in DIMS:
            c = pp[key]
            L.append(f"| {lab} | {c['tool']:.2f} | {c['baseline']:.2f} | {c['delta_baseline_minus_tool']:+.2f} |")
        L += ["", f"偏好：裸模型 {op['baseline']}、工具 {op['tool']}、平手 {op['tie']}。", ""]
    (BD / "results.md").write_text("\n".join(L), encoding="utf-8", newline="\n")
    print("\n".join(L))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
