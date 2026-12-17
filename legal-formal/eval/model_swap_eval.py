#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""模型无关性实验的采集脚本：原样校验每个模型的盲编，并用 agreement.compare_set 做一致性对照。

不修改任何规则、内核或既有编码；只读 `legal-formal/eval/model-swap/<model>/<citekey>.json`
与 `legal-formal/papers/` 下的参照编码。输出：
  - legal-formal/eval/model-swap/validation.json   每份编码的 exit / 引文 / 状态 / 缺口 / 对手 / 警告
  - legal-formal/eval/model-swap/agreement/*.json|md  各对照的一致性结果
  - legal-formal/eval/model-swap/experiment-results.json  汇总

CLI 的「原样跑」记录见 `validation-cli.log`（由 Bash 直接调用 audit_validate.py / argument_audit.py 生成）；
本脚本只用同源函数复算结构化字段。

用法：
    PYTHONDONTWRITEBYTECODE=1 python -B -X utf8 legal-formal/eval/model_swap_eval.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
LF = HERE.parent
ROOT = LF.parent
sys.path.insert(0, str(LF))

import agreement  # noqa: E402
import audit_validate  # noqa: E402
import engine  # noqa: E402

PAPERS = [
    "蓝学友论法定犯的保护法益2024",
    "彭文华《贪污贿赂案件解释（二）》的意料之外与情理之中—以新司法解释第八条规定的参照标准为切入点2026",
    "胡雅岚论数据犯罪的刑法分级规制2026",
]
SWAP = HERE / "model-swap"
REF_DIR = LF / "papers"


def model_dirs() -> list[Path]:
    """model-swap 下含至少一份编码 json 的模型目录（按名排序）。"""
    out = []
    for d in sorted(SWAP.iterdir()):
        if not d.is_dir():
            continue
        if any(f.suffix == ".json" for f in d.iterdir() if f.is_file()):
            out.append(d)
    return out


def _brief(x) -> dict:
    if not isinstance(x, dict):
        return {"raw": str(x)}
    return {k: x[k] for k in ("code", "where", "msg", "hint") if k in x}


def summarize_one(path: Path, model: str) -> dict:
    ck = path.stem
    row = {"model": model, "citekey": ck, "path": str(path.relative_to(ROOT)).replace("\\", "/")}
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:
        row.update({"json_parse_error": str(e), "validate_exit": 2})
        return row
    if not isinstance(d, dict):
        row.update({"json_parse_error": "顶层不是 JSON 对象", "validate_exit": 2})
        return row

    v = audit_validate.validate(path)
    ok, total = v.get("quotes", (0, 0))
    th = d.get("theorem") if isinstance(d.get("theorem"), dict) else {}
    row.update({
        "validate_exit": v.get("exit"),
        "status": v.get("status"),
        "quotes_ok": ok,
        "quotes_total": total,
        "quote_misses": v.get("quote_misses", []),
        "encoding_errors": [_brief(x) for x in v.get("errors", [])],
        "proof_findings": [_brief(x) for x in v.get("findings", [])],
        "warnings": [_brief(x) for x in v.get("warnings", [])],
        "issues": v.get("issues", []),
        "quote_warnings": v.get("quote_warnings", []),
        "confidence": d.get("confidence"),
        "theorem": {"formula": th.get("formula"), "quote": th.get("quote"), "section": th.get("section")},
        "counts": {
            k: len(d.get(k) or []) if isinstance(d.get(k), list) else 0
            for k in ("atoms", "premises", "gaps", "steps", "rivals", "objections",
                      "criteria", "candidates", "secondary_claims")
        },
    })

    try:
        r = engine.analyze(d)
        deb = r.get("debate") or {}
        mat = r.get("matrix") or {}
        row["engine"] = {
            "status": r.get("status"),
            "disproved": bool(r.get("disproved")),
            "load_bearing_normative": len(r.get("load_bearing_normative") or []),
            "necessary_gaps": len(r.get("necessary_gaps") or []),
            "gaps_total": len(d.get("gaps") or []),
            "undefeated_rivals": list(deb.get("undefeated_rivals") or []),
            "unanswered_rivals": list(deb.get("unanswered_rivals") or []),
            "asserted_only_rivals": list(deb.get("asserted_only_rivals") or []),
            "unverified_defeats": list(deb.get("unverified_defeats") or []),
            "author_accepted": bool(deb.get("author_accepted")),
            "matrix_problem": bool(
                mat.get("underdetermined") or mat.get("rule_missing") or mat.get("unsupported")
                or mat.get("winner_unknown") or mat.get("double_standard")
            ),
        }
    except Exception as e:  # 编码层错误可能让引擎抛异常：作为结果记录
        row["engine_error"] = f"{type(e).__name__}: {e}"
    return row


def collect_validation() -> dict:
    models = model_dirs()
    rows = []
    for md in models:
        for ck in PAPERS:
            p = md / f"{ck}.json"
            if p.exists():
                rows.append(summarize_one(p, md.name))
    out = {"models": [m.name for m in models], "rows": rows}
    (SWAP / "validation.json").write_text(json.dumps(out, ensure_ascii=False, indent=2),
                                          encoding="utf-8", newline="\n")
    return out


def _load_dir(d: Path) -> dict:
    docs = {}
    for ck in PAPERS:
        p = d / f"{ck}.json"
        if not p.exists():
            continue
        try:
            docs[ck] = json.loads(p.read_text(encoding="utf-8"))
        except Exception as e:
            docs[ck] = {"_load_error": str(e)}
    return docs


def run_agreement() -> list[dict]:
    models = [m.name for m in model_dirs()]
    out_dir = SWAP / "agreement"
    out_dir.mkdir(exist_ok=True)
    ref = _load_dir(REF_DIR)
    model_docs = {m: _load_dir(SWAP / m) for m in models}
    comparisons: list[tuple[str, dict, dict]] = []
    for m in models:
        comparisons.append((f"papers_vs_{m}", ref, model_docs[m]))
    for i in range(len(models)):
        for j in range(i + 1, len(models)):
            comparisons.append((f"{models[i]}_vs_{models[j]}", model_docs[models[i]], model_docs[models[j]]))

    results = []
    for label, da, db in comparisons:
        docs = {}
        for ck in PAPERS:
            if ck in da and ck in db and "_load_error" not in da[ck] and "_load_error" not in db[ck]:
                title = (da[ck].get("title") or ck) if isinstance(da[ck], dict) else ck
                docs[ck] = (da[ck], db[ck])
        if not docs:
            results.append({"label": label, "error": "没有可比较的配对"})
            continue
        try:
            res = agreement.compare_set(docs)
            txt = agreement.report(res)
            (out_dir / f"{label}.json").write_text(json.dumps(res, ensure_ascii=False, indent=1),
                                                   encoding="utf-8", newline="\n")
            (out_dir / f"{label}.md").write_text(txt, encoding="utf-8", newline="\n")
            o = res["overall"]
            print(f"[agreement] {label}: 四维全一致 {res['all_same']}/{res['n_papers']}；"
                  f"总体 κ {o.get('kappa')}（{o.get('agree')}/{o.get('n')}）")
            results.append({"label": label, "n_papers": res["n_papers"], "all_same": res["all_same"],
                            "overall": o, "pooled": res["pooled"],
                            "papers": [{"title": p["title"], "conclusion_all_same": p["conclusion_all_same"],
                                        "invalid": p["invalid"], "units": p["units"],
                                        "attrs": p["attrs"], "conclusion": p["conclusion"],
                                        "unmatched_count": {k: len(v) for k, v in p["unmatched"].items()}}
                                       for p in res["papers"]]})
        except Exception as e:
            print(f"[agreement] {label}: 失败 {type(e).__name__}: {e}")
            results.append({"label": label, "error": f"{type(e).__name__}: {e}"})
    (SWAP / "agreement-results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2),
                                                 encoding="utf-8", newline="\n")
    return results


def main() -> int:
    val = collect_validation()
    print(f"校验 {len(val['rows'])} 份编码；模型目录：{', '.join(val['models']) or '（无）'}")
    for r in val["rows"]:
        q = f"{r.get('quotes_ok', 0)}/{r.get('quotes_total', 0)}"
        print(f"  {r['model']:<22} {r['citekey'][:22]:<24} exit={r.get('validate_exit')} "
              f"引文={q} 状态={r.get('status')} 错误={len(r.get('encoding_errors', []))} "
              f"警告={len(r.get('warnings', []))}")
    ag = run_agreement()
    out = {"validation": val, "agreement": ag}
    (SWAP / "experiment-results.json").write_text(json.dumps(out, ensure_ascii=False, indent=2),
                                                  encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
