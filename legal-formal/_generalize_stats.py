#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""泛化测试的编码统计：状态、引文、缺口、对手、警告、规则使用、协议摩擦记录是否齐备。

用法：
    python -B -X utf8 legal-formal/_generalize_stats.py [citekey …]
不给 citekey 时读取 legal-formal/reports/泛化测试/citekeys.txt（每行一个）。
输出：legal-formal/reports/泛化测试/编码统计.json + 终端表格。
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import audit_validate  # noqa: E402
import engine  # noqa: E402


def stats(ck: str) -> dict:
    p = HERE / "papers" / f"{ck}.json"
    v = audit_validate.validate(p)
    row = {"citekey": ck, "status": v.get("status"), "exit": v["exit"],
           "quotes": v.get("quotes"), "issues": v.get("issues", []),
           "encoding_errors": [e["code"] for e in v.get("errors", [])],
           "evaluable": v["exit"] == 0}
    if not row["evaluable"]:
        return row
    d = json.loads(p.read_text(encoding="utf-8"))
    r = engine.analyze(d)
    k = r["kernel"]
    row.update({
        "theorem": d["theorem"].get("formula"), "theorem_sort": d["theorem"].get("sort"),
        "premises": len(d.get("premises") or []), "gaps": len(d.get("gaps") or []),
        "gap_kinds": dict(Counter(g.get("kind") for g in d.get("gaps") or [])),
        "steps": len(d.get("steps") or []), "rivals": len(d.get("rivals") or []),
        "objections": len(d.get("objections") or []),
        "necessary_gaps": r["necessary_gaps"], "top_gaps": r["top_gaps"],
        "load_bearing_normative": len(r.get("load_bearing_normative") or []),
        "warnings": dict(Counter(w["code"] for w in k["warnings"])),
        "rule_use": dict(Counter(s.get("rule") for s in d.get("steps") or [])),
        "unverified_defeats": (r.get("debate") or {}).get("unverified_defeats", []),
        "undefeated_rivals": (r.get("debate") or {}).get("undefeated_rivals", []),
        "matrix_issues": engine.matrix_issue_count(r["matrix"]) if r.get("matrix") else 0,
        "stability_failed": r["stability"].get("failed") or [],
        "confidence": d.get("confidence"),
        "not_encoded": len(d.get("not_encoded") or []),
    })
    return row


def main(argv=None) -> int:
    args = list(argv if argv is not None else sys.argv[1:])
    if args:
        keys = args
    else:
        f = HERE / "reports" / "泛化测试" / "citekeys.txt"
        keys = [x.strip() for x in f.read_text(encoding="utf-8").splitlines() if x.strip()] if f.exists() else []
    if not keys:
        print("没有 citekey")
        return 2
    rows = [stats(ck) for ck in keys]
    out = HERE / "reports" / "泛化测试" / "编码统计.json"
    out.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    for r in rows:
        if not r["evaluable"]:
            print(f"{r['citekey'][:32]:<34} 不可评估 exit={r['exit']} {r['issues']}")
            continue
        print(f"{r['citekey'][:32]:<34} {r['status']:<18} 引文 {r['quotes'][0]}/{r['quotes'][1]} "
              f"缺口 {r['gaps']}（必要 {len(r['necessary_gaps'])}） 步骤 {r['steps']} "
              f"对手 {r['rivals']} 反驳 {r['objections']} 警告 {sum(r['warnings'].values())}")
    print(f"报告：{out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
