#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 v0 编码（无 schema 字段的试点编码）迁移成 lfa/2。

v0 的一步 = from + 结论 + warrant_formula（把该步「前提→结论」抄成条件句）+ warrant_declared。
迁移把它翻译成证明项：
  - warrant_declared=true 且有 warrant_quote  → 一条 stated 前提（论文写出了这条一般规则）；
  - 否则                                        → 一个 gap（论文没有写出来）；
  - 再由 from（连同这条前提/缺口）与结论反推规则库里的规则名。
v0 的步骤靠「全前提集语义蕴涵」放宽了引用，常有 from 里缺中间结论的情况；这类步骤过不了内核时，
用机器证明重建步骤（steps_source = machine）。

原子排序、前提来源档都是启发式推断，所以迁移编码只能当回归夹具，不能当金标；
需要当金标的篇目必须按 references/encoding-protocol.md 重写。

用法：python legal-formal/migrate_v1.py [--src DIR] [--out DIR] [--dry-run]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import engine  # noqa: E402
import kernel  # noqa: E402
import logic  # noqa: E402

KIND_SORT = {"立场": "V", "定义": "D", "规范": "N", "事实": "F", "经验": "E", "学理": "V"}
RANK = kernel.SORT_RANK
PRIORITY = ["subs", "mp", "mt", "iff_mp", "iff_mt", "hs", "and_e", "ds", "or_e", "raa",
            "subs_chain", "subs_emp", "contrap"]


def _parse(s):
    try:
        return logic.parse(s) if isinstance(s, str) and s.strip() else None
    except Exception:
        return None


def infer_rule(rules, items, concl, sorts):
    """反推规则名：按优先级找第一条接受这些前提与结论、且角色排序合规的结构规则。"""
    for rid in PRIORITY:
        r = rules[rid]
        perm = kernel.match_step(r, items, concl)
        if perm is None:
            continue
        ok = True
        for k, idx in enumerate(perm):
            allow = r.get("role_sorts", {}).get(str(k))
            for i in (idx if isinstance(idx, list) else [idx]):
                if allow and sorts[i] not in allow:
                    ok = False
        if ok:
            return rid
    return None


def kernel_sort_of(e, atom_info):
    """裸原子或其否定取原子排序；道义式为 N；复合式为 None。"""
    if e is None:
        return None
    inner = e[1] if e[0] == "not" else e
    if inner[0] == "atom":
        return (atom_info.get(inner[1]) or {}).get("sort")
    return "N" if inner[0] in logic.DEONTIC else None


def migrate(old: dict, rules=None) -> dict:
    rules = rules or kernel.load_rules()
    prem = [p for p in old.get("premises", []) or [] if isinstance(p, dict)]
    steps = [s for s in old.get("steps", []) or [] if isinstance(s, dict)]
    concl = old.get("conclusion") or {}
    p_sort = {p["id"]: KIND_SORT.get(p.get("kind"), "V") for p in prem}
    p_form = {p["id"]: _parse(p.get("formula")) for p in prem}

    # 第一步：逐步确定 warrant 的去向（明述前提 / 缺口）与各步结论的排序
    next_p = 1 + max([int(p["id"][1:]) for p in prem if p["id"][1:].isdigit()] or [0])
    next_g, plan, new_prem, gaps, step_sort = 1, [], [], [], {}
    for s in steps:
        from_ids = [r for r in s.get("from", []) or [] if isinstance(r, str)]
        in_sorts = [p_sort.get(r, step_sort.get(r, "F")) for r in from_ids]
        wf = _parse(s.get("warrant_formula"))
        carrier = None
        if wf is not None and not any(p_form.get(r) == wf for r in from_ids):
            w = s.get("warrant") or "演绎"
            if w in ("文义", "体系", "目的", "判例"):
                ws = "N"
            elif w in ("学理", "类比"):
                ws = "V"
            else:
                ws = "N" if "N" in in_sorts else ("V" if "V" in in_sorts else "E")
            if s.get("warrant_declared") and (s.get("warrant_quote") or "").strip():
                pid = f"P{next_p}"
                next_p += 1
                new_prem.append({"id": pid, "formula": s["warrant_formula"], "sort": ws, "bin": "stated",
                                 "source": {"type": "self", "ref": ""}, "quote": s["warrant_quote"],
                                 "section": s.get("section", ""), "boundary": s.get("boundary", "mixed"),
                                 "boundary_reason": s.get("boundary_reason", "迁移编码：规则为论文明述"),
                                 "boundary_authority": s.get("boundary_authority", "学说")})
                carrier = pid
            else:
                gid = f"G{next_g}"
                next_g += 1
                gaps.append({"id": gid, "formula": s["warrant_formula"], "sort": ws, "kind": "rule",
                             "reason": "原文没有把这一步的推理规则写成一般性表述（迁移自 v0 的未声明规则）"})
                carrier = gid
        cf = _parse(s.get("conclusion"))
        c_sort = "N" if any(x in ("N", "V") for x in in_sorts) else "E"
        step_sort[s["id"]] = c_sort
        plan.append((s, from_ids, carrier))
    for p in new_prem:
        p_sort[p["id"]] = p["sort"]

    # 第二步：原子排序。裸原子前提的 kind 优先；其次是作为步骤结论被推出时的排序
    used_as_bare: dict[str, str] = {}
    for p in prem + new_prem:
        f = p_form.get(p["id"]) or _parse(p.get("formula"))
        if f is not None and f[0] == "atom":
            used_as_bare.setdefault(f[1], p_sort[p["id"]])
    atoms = []
    for a in old.get("atoms", []) or []:
        if not isinstance(a, dict) or not a.get("id"):
            continue
        aid = a["id"]
        s = used_as_bare.get(aid)
        if s is None:
            s = next((step_sort[st["id"]] for st in steps if st.get("conclusion") in (aid, f"~{aid}")), None)
        if s is None:
            s = "V" if aid[:1] in ("D", "C") else "F"
        atoms.append({"id": aid, "label": a.get("label", aid), "sort": s})
    atom_sort = {a["id"]: a["sort"] for a in atoms}

    # 第三步：落盘。裸原子前提（含否定形）的排序服从原子排序——v0 里同一原子在不同前提下 kind 不一致
    atom_info = {k: {"sort": v} for k, v in atom_sort.items()}
    out_prem = []
    for p in prem:
        q = dict(p)
        k = q.pop("kind", None)
        s = kernel_sort_of(p_form.get(p["id"]), atom_info) or KIND_SORT.get(k, "V")
        q["sort"] = s
        q["bin"] = "definitional" if s == "D" else "stated"
        q["source"] = {"type": "self", "ref": ""}
        q.setdefault("boundary", "mixed")
        out_prem.append(q)
    out_prem += new_prem
    form_of = {p["id"]: _parse(p.get("formula")) for p in out_prem}
    form_of.update({g["id"]: _parse(g.get("formula")) for g in gaps})
    concl_of = {s["id"]: _parse(s.get("conclusion")) for s in steps}

    out_steps = []
    for s, from_ids, carrier in plan:
        refs = ([] if carrier is None else [carrier]) + from_ids
        forms = [form_of.get(r) or concl_of.get(r) or ("atom", str(r)) for r in refs]
        rule = infer_rule(rules, list(zip(refs, forms)), concl_of.get(s["id"]),
                          [p_sort.get(r, step_sort.get(r, "F")) for r in refs])
        out_steps.append({"id": s["id"], "rule": rule or "mp", "from": refs, "conclusion": s["conclusion"],
                          "quote": s.get("quote", ""), "section": s.get("section", "")})

    thf = _parse(concl.get("formula"))
    th_sort = kernel_sort_of(thf, {k: {"sort": v} for k, v in atom_sort.items()}) or "N"

    rivals_in = ((old.get("debate") or {}).get("rivals")) or []
    objs_in = ((old.get("debate") or {}).get("objections")) or []
    rivals = [{"id": rv["id"], "label": rv.get("label", rv["id"]), "conclusion": rv.get("conclusion"),
               "premises": list(rv.get("premises", []) or []),
               "attacks": [{"target": "T", "type": "rebut"}], "steel_man": "", "quote": rv.get("quote", "")}
              for rv in rivals_in]
    objections = []
    for ob in objs_in:
        c = str(ob.get("conclusion", ""))
        target_d = c[2:-1] if c.startswith("~(") and c.endswith(")") else (c[1:] if c.startswith("~") else "")
        target = next((rv["id"] for rv in rivals_in if target_d in (rv.get("premises") or [])), None)
        if target is None:
            target = next((rv["id"] for rv in rivals_in if rv["id"][1:] == ob["id"][1:]), None)
        objections.append({"id": ob["id"], "label": ob.get("label", ""), "target": target,
                           "type": "undermine", "conclusion": ob.get("conclusion"),
                           "support": ob.get("support", "asserted"), "quote": ob.get("quote", "")})

    new = {"schema": "lfa/2", "citekey": old.get("citekey", ""), "title": old.get("title", ""),
           "source_file": old.get("source_file", ""),
           "theorem": {"formula": concl.get("formula", ""), "sort": th_sort,
                       "quote": concl.get("quote", ""), "section": concl.get("section", "")},
           "declared_stance": old.get("declared_stance", {}),
           "atoms": atoms, "premises": out_prem, "gaps": gaps, "steps": out_steps,
           "steps_source": "encoder",
           "rivals": rivals, "objections": objections,
           "criteria": old.get("criteria", []), "candidates": old.get("candidates", []),
           "selection": old.get("selection", {}),
           "not_encoded": old.get("not_encoded", []), "confidence": old.get("confidence", "low"),
           "notes": (old.get("notes", "") + "｜迁移编码：由 migrate_v1.py 自 v0 自动翻译，原子排序与规则名"
                     "为启发式推断，只作回归夹具；作金标须按协议重写。").strip("｜")}
    for c in new["candidates"]:
        if isinstance(c, dict) and "thesis_quote" in c and "thesis" not in c:
            c["thesis"] = c.pop("thesis_quote")
    return reconstruct(new, rules)


def reconstruct(new: dict, rules=None) -> dict:
    """v0 步骤过不了内核时，用机器证明重建步骤（机器证明同样要过内核）。"""
    rules = rules or kernel.load_rules()
    k = kernel.check(new, rules)
    if not any(e["scope"] == "proof" for e in k["errors"]) and k["status"] != "REJECTED":
        return new
    m = engine.machine_proof(new, rules)
    if not (m["proved"] and m["verified"]):
        return new
    renum = {s["id"]: f"S{i + 1}" for i, s in enumerate(m["steps"])}
    new["steps"] = [{"id": renum[s["id"]], "rule": s["rule"], "from": [renum.get(r, r) for r in s["from"]],
                     "conclusion": s["conclusion"], "quote": "", "section": "",
                     "note": "机器重建：v0 步骤的 from 缺中间结论，由机器证明补齐"}
                    for s in m["steps"]]
    new["steps_source"] = "machine"
    return new


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="v0 编码 → lfa/2")
    ap.add_argument("--src", default=str(HERE / "legacy_v1" / "papers"))
    ap.add_argument("--out", default=str(HERE / "papers"))
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    rules = kernel.load_rules()
    src, out = Path(a.src), Path(a.out)
    files = sorted(src.glob("*.json"))
    if not files:
        print(f"{src} 下没有 v0 编码")
        return 2
    for f in files:
        old = json.loads(f.read_text(encoding="utf-8"))
        if isinstance(old, dict) and old.get("schema") == "lfa/2":
            print(f"跳过（已是 lfa/2）：{f.name}")
            continue
        new = migrate(old, rules)
        k = kernel.check(new, rules)
        print(f"{f.stem[:28]:<30} 状态={k['status']:<18} 错误={len(k['errors']):<2} "
              f"缺口={len(k['closure']['gaps'])} 步骤={new['steps_source']:<8} "
              f"规则={[s['rule'] for s in new['steps']]}")
        for e in k["errors"]:
            print(f"    {e['code']}@{e['where']}: {e['msg'][:110]}")
        if not a.dry_run:
            ck = new["citekey"]
            if Path(ck).name != ck:
                print("  citekey 含路径分隔符，跳过落盘")
                continue
            (out / f"{ck}.json").write_text(json.dumps(new, ensure_ascii=False, indent=2) + "\n",
                                            encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
