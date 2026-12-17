#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""对 papers/*.json 做落盘前体检：schema、公式可解析、引文逐字命中、编码规模。"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import checker  # noqa: E402

REQUIRED = ("citekey", "title", "source_file", "declared_stance", "atoms",
            "premises", "steps", "conclusion", "confidence", "notes")


def check_file(path: Path):
    issues = []
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:
        return {"path": path.name, "ok": False, "issues": [f"JSON 解析失败: {e}"]}
    for k in REQUIRED:
        if k not in d:
            issues.append(f"缺字段 {k}")
    if issues:
        return {"path": path.name, "ok": False, "issues": issues}

    ids = [a.get("id") for a in d["atoms"]]
    if len(ids) != len(set(ids)):
        issues.append("原子 ID 重复")
    pids = [p.get("id") for p in d["premises"]]
    if len(pids) != len(set(pids)):
        issues.append("前提 ID 重复")
    if not (3 <= len(d["premises"]) <= 8):
        issues.append(f"前提 {len(d['premises'])} 条（建议 3-6）")
    if not (1 <= len(d["steps"]) <= 6):
        issues.append(f"推导 {len(d['steps'])} 步（建议 2-5）")
    if not (3 <= len(ids) <= 14) and not (d.get("debate") or d.get("candidates")):
        issues.append(f"原子 {len(ids)} 个（建议 5-10）")
    elif len(ids) > 24:
        issues.append(f"原子 {len(ids)} 个（上限 24）")

    try:
        r = checker.check_paper(d, verify_source=True)
    except Exception as e:
        return {"path": path.name, "ok": False, "issues": issues + [f"检查失败: {e}"]}

    q_ok = sum(1 for q in r["quotes"] if q["ok"])
    q_all = len(r["quotes"])
    if q_all and q_ok < q_all:
        miss = [q["tag"] for q in r["quotes"] if not q["ok"]]
        issues.append(f"引文未命中 {q_all - q_ok}/{q_all}: {','.join(miss)}")
    if any(not (p.get("quote") or "").strip() for p in d["premises"]):
        issues.append("有前提缺引文")
    if any(not (s.get("quote") or "").strip() for s in d["steps"]):
        issues.append("有推导步缺引文")
    for s in d["steps"]:
        if s.get("warrant_declared") and not s.get("warrant_formula"):
            issues.append(f"{s['id']} 标为已声明但缺 warrant_formula")
        if not s.get("warrant_formula"):
            issues.append(f"{s['id']} 缺 warrant_formula")

    if d.get("criteria") or d.get("candidates"):
        kids = [k.get("id") for k in d.get("criteria", [])]
        cids = [c.get("id") for c in d.get("candidates", [])]
        if not kids:
            issues.append("有 candidates 但缺 criteria")
        if len(cids) != len(set(cids)):
            issues.append("候选 ID 重复")
        for c in d.get("candidates", []):
            for k in kids:
                cell = c.get("cells", {}).get(k)
                if not cell:
                    continue  # 稀疏矩阵：未评估格由 checker 报告
                if not isinstance(cell.get("meets"), bool):
                    issues.append(f"{c['id']}×{k} meets 非布尔")
                if cell.get("support") not in ("argued", "asserted"):
                    issues.append(f"{c['id']}×{k} support 非法")
                if not (cell.get("quote") or "").strip():
                    issues.append(f"{c['id']}×{k} 缺引文")
        sel = d.get("selection") or {}
        if sel.get("winner") and sel["winner"] not in cids:
            issues.append("winner 不在候选列表")
        if "declared" not in sel:
            issues.append("selection 缺 declared")

    deb = d.get("debate")
    if deb:
        author = deb.get("author") or {}
        if not author.get("id") or not author.get("conclusion"):
            issues.append("debate.author 缺 id/conclusion")
        dids = [author.get("id")] if author else []
        for key in ("rivals", "objections"):
            for x in deb.get(key, []):
                if not x.get("id") or not x.get("conclusion"):
                    issues.append(f"debate.{key} 缺 id/conclusion")
                dids.append(x.get("id"))
                if not (x.get("quote") or "").strip():
                    issues.append(f"{x.get('id')} 缺引文")
        if len(dids) != len(set(dids)):
            issues.append("debate ID 重复")

    if not d.get("not_encoded"):
        issues.append("缺 not_encoded（未编码模块未声明）")

    return {
        "path": path.name, "ok": not issues, "issues": issues,
        "citekey": d["citekey"], "confidence": d["confidence"],
        "atoms": len(ids), "premises": len(d["premises"]), "steps": len(d["steps"]),
        "quotes": f"{q_ok}/{q_all}",
        "consistent": r["consistent"], "final_valid": r["final_valid"],
    }


def main(argv):
    paths = [Path(p) for p in argv[1:]] or sorted(Path("legal-formal/papers").glob("*.json"))
    if not paths:
        print("没有找到 papers/*.json")
        return 1
    rows = [check_file(p) for p in paths]
    print(f"{'文件':44s}{'置信':>6s}{'原子':>5s}{'前提':>5s}{'步':>4s}{'引文':>8s}  状态")
    for r in rows:
        if "issues" not in r:
            continue
        status = "OK" if r["ok"] else "；".join(r["issues"])
        print(f"{r['path'][:42]:44s}{r.get('confidence',''):>6s}{r.get('atoms',''):>5}"
              f"{r.get('premises',''):>5}{r.get('steps',''):>4}{r.get('quotes',''):>8}  {status}")
    bad = [r for r in rows if not r["ok"]]
    print(f"\n{len(rows)} 篇：合格 {len(rows) - len(bad)}，有问题 {len(bad)}")
    return 0 if not bad else 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
