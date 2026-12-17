#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""批量论证体检的总览：把 papers/（或指定目录）下每份编码的判定汇总成一页。

逐篇报告回答「这篇论文的结论是否由它自己的前提推出」；本脚本回答「这一批编码整体上是什么样」：
证明状态分布、编码层错误、引文命中、缺口（含托着结论的缺口）、承重规范/价值前提、未回应/未被击败/
击败未经核验的对手、矩阵问题、警告分布。数字全部来自 kernel / engine，不新增判断。

用法：
    python -B -X utf8 legal-formal/audit_digest.py [--papers DIR] [--out-dir DIR]
输出：reports/论证体检总览.md、reports/audit-digest.json
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import audit_report  # noqa: E402
import audit_validate  # noqa: E402
import engine  # noqa: E402

REPORT_NAME = "论证体检总览.md"
JSON_NAME = "audit-digest.json"


def proof_quality(k: dict) -> dict:
    """证明质量画像：只在证明闭包内计，避免把未承重步骤算进去。

    - gap_dependent_steps：传递依赖里含缺口（缺口对象或 bin=gap 前提）的步骤；
    - gap_free_steps：不依赖任何缺口的步骤；
    - max_gap_free_chain：只用非缺口前提/步骤的最长推导链深度；
    - rule_diversity / rules_used：闭包步骤用到的规则种类。
    """
    recs = {x["id"]: x for x in (k.get("steps") or []) if isinstance(x, dict) and "id" in x}
    closure = k.get("closure") or {}
    steps = [sid for sid in (closure.get("steps") or []) if sid in recs]
    gaps = set(closure.get("gaps") or [])
    dep: set[str] = set()
    changed = True
    while changed:
        changed = False
        for sid in steps:
            if sid in dep:
                continue
            if any(r in gaps or r in dep for r in (recs[sid].get("roles") or [])):
                dep.add(sid)
                changed = True
    depth: dict[str, int] = {}
    for sid in steps:                       # closure.steps 按原节点序，是拓扑序
        if sid in dep:
            continue
        d = 1
        for r in recs[sid].get("roles") or []:
            if r in depth:
                d = max(d, depth[r] + 1)
        depth[sid] = d
    rules = sorted({recs[sid].get("rule") for sid in steps if recs[sid].get("rule")})
    return {"steps_total": len(steps),
            "gap_free_steps": len(steps) - len(dep),
            "gap_dependent_steps": len(dep),
            "gap_dependency_ratio": (len(dep) / len(steps)) if steps else 0.0,
            "max_gap_free_chain": max(depth.values()) if depth else 0,
            "rule_diversity": len(rules), "rules_used": rules}


def paper_row(path: Path, audit_dir=None) -> dict:
    """一篇的判定。一切字段都来自 validate / analyze；审计状态来自 audits/。"""
    v = audit_validate.validate(path)
    audit = audit_report.load_audit(path.stem, audit_dir) if audit_dir is not None else None
    row = {"citekey": path.stem, "status": v.get("status"), "quotes": v.get("quotes", (0, 0)),
           "encoding_errors": len(v.get("errors", [])), "findings": len(v.get("findings", [])),
           "quote_warnings": Counter(w["code"] for w in v.get("quote_warnings", [])),
           "warnings": Counter(), "gaps": 0, "necessary_gaps": 0, "top_gaps": [],
           "load_bearing_normative": 0, "disproved": False, "matrix_issues": 0,
           "rivals": 0, "undefeated_rivals": 0, "unanswered_rivals": 0,
           "asserted_only_rivals": 0, "unverified_defeats": 0, "stability_failed": [],
           "confidence": None, "evaluable": v["exit"] == 0, "audit": audit,
           "steps_total": 0, "gap_free_steps": 0, "gap_dependent_steps": 0,
           "gap_dependency_ratio": 0.0, "max_gap_free_chain": 0,
           "rule_diversity": 0, "rules_used": []}
    if not row["evaluable"]:
        row["why"] = "；".join(v.get("issues", []))[:120]
        return row
    d = json.loads(path.read_text(encoding="utf-8"))
    r = engine.analyze(d)
    k = r["kernel"]
    row["confidence"] = d.get("confidence")
    row["warnings"] = Counter(w["code"] for w in k["warnings"])
    row["gaps"] = len(k["closure"]["gaps"])
    row["necessary_gaps"] = len(r["necessary_gaps"])
    row["top_gaps"] = r.get("top_gaps", [])
    row["load_bearing_normative"] = len(r.get("load_bearing_normative") or [])
    row["disproved"] = bool(r["disproved"])
    row["matrix_issues"] = engine.matrix_issue_count(r["matrix"]) if r.get("matrix") else 0
    row.update(proof_quality(k))
    deb = r.get("debate")
    if deb:
        row["rivals"] = len(k["rivals"])
        row["undefeated_rivals"] = len(deb["undefeated_rivals"])
        row["unanswered_rivals"] = len(deb["unanswered_rivals"])
        row["asserted_only_rivals"] = len(deb["asserted_only_rivals"])
        row["unverified_defeats"] = len(deb.get("unverified_defeats", []))
    row["stability_failed"] = r["stability"].get("failed") or []
    return row


def digest(paths, audit_dir=None) -> dict:
    rows = [paper_row(Path(p), audit_dir) for p in paths]
    ok = [r for r in rows if r["evaluable"]]
    warnings = Counter()
    for r in ok:
        warnings.update(r["warnings"])
    quote_warnings = Counter()
    for r in rows:
        quote_warnings.update(r["quote_warnings"])
    done = [r for r in rows if _audit_state(r) == "done"]
    rule_usage = Counter()
    for r in ok:
        rule_usage.update(r.get("rules_used") or [])
    total_steps = sum(r.get("steps_total", 0) for r in ok)
    dep_steps = sum(r.get("gap_dependent_steps", 0) for r in ok)
    summary = {
        "n": len(rows),
        "n_evaluable": len(ok),
        "status": dict(Counter(r["status"] for r in rows)),
        "encoding_error_papers": sum(1 for r in rows if r["encoding_errors"]),
        "findings": sum(r["findings"] for r in rows),
        "quotes": (sum(r["quotes"][0] for r in rows), sum(r["quotes"][1] for r in rows)),
        "gaps": sum(r["gaps"] for r in ok),
        "necessary_gaps": sum(r["necessary_gaps"] for r in ok),
        "top_gap_papers": sum(1 for r in ok if r["top_gaps"]),
        "proof_steps": total_steps,
        "gap_free_steps": sum(r.get("gap_free_steps", 0) for r in ok),
        "gap_dependent_steps": dep_steps,
        "gap_dependency_rate": (dep_steps / total_steps) if total_steps else 0.0,
        "max_gap_free_chain": max((r.get("max_gap_free_chain", 0) for r in ok), default=0),
        "rules_used_distinct": len(rule_usage),
        "rule_usage": dict(rule_usage.most_common()),
        "load_bearing_normative": sum(r["load_bearing_normative"] for r in ok),
        "disproved": sum(1 for r in ok if r["disproved"]),
        "rivals": sum(r["rivals"] for r in ok),
        "undefeated_rivals": sum(r["undefeated_rivals"] for r in ok),
        "unanswered_rivals": sum(r["unanswered_rivals"] for r in ok),
        "asserted_only_rivals": sum(r["asserted_only_rivals"] for r in ok),
        "unverified_defeats": sum(r["unverified_defeats"] for r in ok),
        "matrix_issues": sum(r["matrix_issues"] for r in ok),
        "warnings": dict(warnings),
        "quote_warnings": dict(quote_warnings),
        "quote_warning_papers": sum(1 for r in rows if r["quote_warnings"]),
        "stability_failed_papers": sum(1 for r in ok if r["stability_failed"]),
        "audit_done": len(done),
        "audit_none": sum(1 for r in rows if _audit_state(r) == "none"),
        "audit_empty": sum(1 for r in rows if _audit_state(r) == "empty"),
        "audit_broken": sum(1 for r in rows if _audit_state(r) == "broken"),
        "audit_items": sum(r["audit"]["covered"] for r in done),
        "audit_unfaithful": sum(r["audit"]["unfaithful"] for r in done),
        "audit_coverage_gaps": sum(r["audit"].get("coverage_gaps", 0) for r in done),
        "unaudited_papers": [r["citekey"] for r in rows if _audit_state(r) != "done"],
    }
    return {"papers": rows, "summary": summary}


def _audit_state(row: dict) -> str:
    """none / broken / empty / done。没有记录就是没有审计，不得渲染成通过。"""
    a = row.get("audit")
    if a is None:
        return "none"
    if a.get("broken"):
        return "broken"
    return "done" if a.get("covered") else "empty"


def _audit_cell(row: dict) -> str:
    state = _audit_state(row)
    if state == "none":
        return "未审计"
    if state == "broken":
        return "无法读取"
    if state == "empty":
        return "无可审项"
    a = row["audit"]
    s = f"已审 {a['covered']}/{a.get('total', a['covered'])}"
    flags = []
    if a["unfaithful"]:
        flags.append(f"{a['unfaithful']} 不忠实")
    if a.get("coverage_gaps"):
        flags.append(f"{a['coverage_gaps']} 覆盖不足")
    return s + (f"（{'；'.join(flags)}）" if flags else "")


def _cell(x) -> str:
    return str(x).replace("|", "｜")


def report(res: dict) -> str:
    s = res["summary"]
    st = s["status"]
    L = ["# 论证体检总览", "",
         f"- {audit_report.provenance_line()}",
         f"- 编码 {s['n']} 份，可评估 {s['n_evaluable']} 份；编码层有错 {s['encoding_error_papers']} 份；"
         f"引文命中 {s['quotes'][0]}/{s['quotes'][1]}",
         f"- 独立审计（陈述忠实性）：已审 {s['audit_done']} 篇（覆盖 {s['audit_items']} 项，"
         f"{s['audit_unfaithful']} 项判为不忠实"
         + (f"，{s['audit_coverage_gaps']} 项覆盖不足" if s.get('audit_coverage_gaps') else "")
         + f"）；**未审计 {s['audit_none'] + s['audit_empty']} 篇**；"
         f"记录无法读取 {s['audit_broken']} 篇",]
    if s["quote_warnings"]:
        L.append(f"- 引文格式提示 {sum(s['quote_warnings'].values())} 处（"
                 + "、".join(f"{k} {v}" for k, v in sorted(s["quote_warnings"].items())) + "）")
    L += [f"- 证明状态：" + "、".join(f"{k} {v}" for k, v in sorted(st.items())),
         f"- 证明层发现 {s['findings']} 处；缺口 {s['gaps']}（必要 {s['necessary_gaps']}）；"
         f"托着结论的缺口在 {s['top_gap_papers']} 篇里出现",
         f"- 证明质量（证明闭包内）：步 {s.get('proof_steps', 0)}，其中依赖缺口 {s.get('gap_dependent_steps', 0)}"
         f"（{s.get('gap_dependency_rate', 0.0) * 100:.1f}%），无缺口步 {s.get('gap_free_steps', 0)}；"
         f"最长无缺口链 {s.get('max_gap_free_chain', 0)} 步；用到 {s.get('rules_used_distinct', 0)} 种规则"
         + ("（" + "、".join(f"{k} {v}" for k, v in s.get("rule_usage", {}).items()) + "）" if s.get("rule_usage") else ""),
         f"- 承重规范/价值前提共 {s['load_bearing_normative']} 条；结论被论文自述前提否证 {s['disproved']} 篇；"
         f"稳定性失败 {s['stability_failed_papers']} 篇",
         f"- 对手 {s['rivals']} 个：未被击败 {s['undefeated_rivals']}、未回应 {s['unanswered_rivals']}、"
         f"仅断言或未核验 {s['asserted_only_rivals']}；**未经核验的击败 {s['unverified_defeats']}**",
         f"- 候选矩阵问题共 {s['matrix_issues']} 处", ""]
    if s["warnings"]:
        L += ["警告分布：" + "、".join(f"{k} {v}" for k, v in sorted(s["warnings"].items(), key=lambda x: -x[1])), ""]
    L += ["| 编码 | 状态 | 独立审计 | 引文 | 编码层错误 | 证明层发现 | 缺口/必要 | 托着结论 | 证明质量(无缺口步/步·链深·规则) | 承重规范 | 对手(未被击败/未核验击败) | 矩阵问题 |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in res["papers"]:
        audit_cell = _audit_cell(r)
        if not r["evaluable"]:
            L.append(f"| {_cell(r['citekey'])} | {_cell(r['status'])} | {audit_cell} | — | {r['encoding_errors']} | — | — | — | — | — | — | — |")
            continue
        top = "、".join(r["top_gaps"]) or "—"
        quality = (f"{r.get('gap_free_steps', 0)}/{r.get('steps_total', 0)}"
                   f"·{r.get('max_gap_free_chain', 0)}·{r.get('rule_diversity', 0)}")
        L.append(f"| {_cell(r['citekey'])} | {_cell(r['status'])} | {audit_cell} | {r['quotes'][0]}/{r['quotes'][1]} | "
                 f"{r['encoding_errors']} | {r['findings']} | {r['gaps']}/{r['necessary_gaps']} | {top} | "
                 f"{quality} | "
                 f"{r['load_bearing_normative']} | {r['rivals']}（{r['undefeated_rivals']}/{r['unverified_defeats']}） | "
                 f"{r['matrix_issues']} |")
    L += ["", "> 数字全部来自 kernel / engine（逐篇报告见 `reports/论证体检/`）。",
          "> 缺口数随编码粒度变化，不是论文质量的分数；「证明质量」列的「无缺口步/步」= 证明闭包内传递前提"
          "不含缺口的步骤数，「链深」= 只用非缺口前提与步骤的最长推导链，「规则」= 闭包内用到的规则种数；"
          "它是编码与语料画像，不是论文质量分。",
          "> 独立审计核的是「公式是否忠于原文」，与内核的「证明项是否合法」是两道不同的检查；"
          "未审计篇目的陈述忠实性未经核验，不得说成已核。"]
    if s.get("unaudited_papers"):
        L.append("> 未审计/无记录篇目（引用批量数字时须注明含未审计编码）："
                 + "、".join(s["unaudited_papers"]) + "。")
    L.append("")
    return "\n".join(L)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="批量论证体检总览")
    ap.add_argument("--papers", default=str(HERE / "papers"), help="编码目录（默认 legal-formal/papers）")
    ap.add_argument("--audits", default=str(HERE / "audits"), help="独立审计目录（默认 legal-formal/audits）")
    ap.add_argument("--out-dir", default=str(HERE / "reports"), help="输出目录")
    a = ap.parse_args(argv)
    papers = sorted(Path(a.papers).glob("*.json"))
    if not papers:
        print("没有编码")
        return 2
    with contextlib.redirect_stdout(io.StringIO()):
        res = digest(papers, Path(a.audits))
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / REPORT_NAME).write_text(report(res), encoding="utf-8", newline="\n")
    (out / JSON_NAME).write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    s = res["summary"]
    print(f"{s['n']} 份：可评估 {s['n_evaluable']}；状态 " + "、".join(f"{k} {v}" for k, v in sorted(s["status"].items())))
    print(f"引文 {s['quotes'][0]}/{s['quotes'][1]}；缺口 {s['gaps']}（必要 {s['necessary_gaps']}）；"
          f"击败未经核验 {s['unverified_defeats']}")
    print(f"独立审计：已审 {s['audit_done']} 篇（{s['audit_unfaithful']} 项不忠实）；"
          f"未审计 {s['audit_none'] + s['audit_empty']} 篇；记录无法读取 {s['audit_broken']} 篇")
    print(f"报告：{out / REPORT_NAME}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
