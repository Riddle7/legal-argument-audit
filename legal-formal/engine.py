#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""分析引擎（不在可信基内）。

机器证明搜索、必要缺口、承重前提、反模型、稳定性、论辩层、候选矩阵。
引擎的每个「证出来了」都要把证明项回送 kernel 复核才算数；它自己说了不算。
"""
from __future__ import annotations

import copy
import itertools

import kernel
import logic

PROVED_STATUSES = ("PROVED", "PROVED_WITH_GAPS", "DEFENSIBLE")
MAX_DERIVED = 400
MAX_ROUNDS = 25
MACHINE_BASE = 1000


def _try_parse(s):
    try:
        return logic.parse(s) if isinstance(s, str) and s.strip() else None
    except Exception:
        return None


def _neg(f):
    return f[1] if f[0] == "not" else ("not", f)


# ---------- 机器证明搜索 ----------
def machine_proof(d: dict, rules=None) -> dict:
    """只用有结构模式的严格规则做饱和。缺口也参与，但沿用下去的结论都带缺口标记。

    结论自由的图式（目的论证、类比等）机器不替作者选用——那需要作者自己交代批判性问题。
    返回 proved / disproved（且是否只靠明述前提）/ steps（只保留通向目标的那部分）/ verified。
    """
    rules = rules or kernel.load_rules()
    atoms = {a["id"]: a for a in (d.get("atoms") or []) if isinstance(a, dict) and isinstance(a.get("id"), str)}
    thf = _try_parse((d.get("theorem") or {}).get("formula"))
    if thf is None:
        return {"proved": False, "disproved": False, "disproved_stated": False, "steps": [],
                "verified": None, "gaps_used": []}
    known: dict[str, dict] = {}
    order: list[str] = []

    def add(f, ref=None, rule=None, parents=(), gap=False):
        k = logic.canon(f)
        if k in known or len(known) >= MAX_DERIVED:
            return False
        known[k] = {"f": f, "ref": ref, "rule": rule, "parents": list(parents),
                    "gap": gap or any(known[p]["gap"] for p in parents)}
        order.append(k)
        return True

    for p in d.get("premises", []) or []:
        f = _try_parse(p.get("formula")) if isinstance(p, dict) else None
        if f is not None:
            add(f, ref=p.get("id"), gap=p.get("bin") == "gap")
    for g in d.get("gaps", []) or []:
        f = _try_parse(g.get("formula")) if isinstance(g, dict) else None
        if f is not None:
            add(f, ref=g.get("id"), gap=True)
    term_rules = [r for r in rules.values() if r.get("term_rule")]

    for _ in range(MAX_ROUNDS):
        grew = False
        ns = [(k, known[k]) for k in order]
        imps = [(k, n) for k, n in ns if n["f"][0] == "imp"]
        iffs = [(k, n) for k, n in ns if n["f"][0] == "iff"]
        by_con: dict[str, list] = {}
        by_ant: dict[str, list] = {}
        for k, n in imps:
            by_con.setdefault(logic.canon(n["f"][2]), []).append((k, n))
            by_ant.setdefault(logic.canon(n["f"][1]), []).append((k, n))
        # 假言推理（合取前件拆开供给）
        for k, n in imps:
            keys = [logic.canon(c) for c in logic.conjuncts(n["f"][1])]
            if all(x in known for x in keys):
                grew |= add(n["f"][2], rule="mp", parents=[k] + keys)
        # 否定后件、逆否、归谬
        for k, n in imps:
            nk = logic.canon(logic.neg(n["f"][2]))
            if nk in known:
                grew |= add(logic.neg(n["f"][1]), rule="mt", parents=[k, nk])
            grew |= add(("imp", logic.neg(n["f"][2]), logic.neg(n["f"][1])), rule="contrap", parents=[k])
            for k2, n2 in by_con.get(nk, []):
                if n2["f"][1] == n["f"][1]:
                    grew |= add(logic.neg(n["f"][1]), rule="raa", parents=[k, k2])
        # 假言连锁、充要条件证明
        for k, n in imps:
            for k2, n2 in by_con.get(logic.canon(n["f"][2]), []):
                grew |= add(("imp", n["f"][1], n2["f"][2]), rule="hs", parents=[k, k2])
            back = logic.canon(("imp", n["f"][2], n["f"][1]))
            if back in known:
                grew |= add(("iff", n["f"][1], n["f"][2]), rule="iff_intro", parents=[k, back])
        # 充要条件推理、等值传递
        for k, n in iffs:
            a, b = n["f"][1], n["f"][2]
            for side, other in ((a, b), (b, a)):
                sk, nk = logic.canon(side), logic.canon(logic.neg(side))
                if sk in known:
                    grew |= add(other, rule="iff_mp", parents=[k, sk])
                if nk in known:
                    grew |= add(logic.neg(other), rule="iff_mt", parents=[k, nk])
            for k2, n2 in iffs:
                if k2 != k and n["f"][2] == n2["f"][1]:
                    grew |= add(("iff", n["f"][1], n2["f"][2]), rule="iff_trans", parents=[k, k2])
                if k2 != k and n["f"][1] == n2["f"][2]:
                    grew |= add(("iff", n["f"][2], n2["f"][1]), rule="iff_trans", parents=[k, k2])
        # 选言分解、选言穷尽；联言分解
        for k, n in ns:
            f = n["f"]
            if f[0] == "or":
                a, b = f[1], f[2]
                for one, other in ((a, b), (b, a)):
                    if logic.canon(logic.neg(one)) in known:
                        grew |= add(other, rule="ds", parents=[k, logic.canon(logic.neg(one))])
                for ka, na in by_ant.get(logic.canon(a), []):
                    for kb, nb in by_ant.get(logic.canon(b), []):
                        if na["f"][2] == nb["f"][2]:
                            grew |= add(na["f"][2], rule="or_e", parents=[k, ka, kb])
            if f[0] == "and":
                grew |= add(f[1], rule="and_e", parents=[k])
                grew |= add(f[2], rule="and_e", parents=[k])
        # 道义
        for k, n in ns:
            f = n["f"]
            if f[0] == "O" and f[1][0] == "imp":
                phi, psi = f[1][1], f[1][2]
                ko, kf = logic.canon(("O", phi)), logic.canon(("F", psi))
                if ko in known:
                    grew |= add(("O", psi), rule="dmp", parents=[k, ko])
                if kf in known:
                    grew |= add(("F", phi), rule="dmt", parents=[k, kf])
            if f[0] == "O":
                grew |= add(("P", f[1]), rule="perm_intro", parents=[k])
                grew |= add(("F", logic.neg(f[1])), rule="obl_forb", parents=[k])
            if f[0] == "F":
                grew |= add(("not", ("P", f[1])), rule="forb_elim", parents=[k])
                grew |= add(("O", logic.neg(f[1])), rule="forb_obl", parents=[k])
            if f[0] == "P":
                grew |= add(("not", ("F", f[1])), rule="perm_elim", parents=[k])
        # 术语层：结论只能是已声明且带术语结构的原子，一律交给 kernel.match_term 判定
        bare = [(k, n["f"]) for k, n in ns if n["f"][0] == "atom"]
        for r in term_rules:
            width = 1 if r["term_rule"] == "sym_eq" else 2
            for aid, a in atoms.items():
                if not (a.get("identity") or a.get("predication") or a.get("category")):
                    continue
                out = ("atom", aid)
                if logic.canon(out) in known:
                    continue
                for combo in itertools.permutations(bare, width):
                    perm, _msg = kernel.match_term(r, [(f"x{i}", f) for i, (_, f) in enumerate(combo)],
                                                   out, atoms)
                    if perm is not None:
                        grew |= add(out, rule=r["id"], parents=[combo[i][0] for i in perm])
                        break
        if not grew:
            break

    tk, nk = logic.canon(thf), logic.canon(_neg(thf))

    def slice_of(target):
        if target not in known:
            return None
        need, stack = set(), [target]
        while stack:
            k = stack.pop()
            if k in need:
                continue
            need.add(k)
            stack += known[k]["parents"]
        return need

    pos, neg = slice_of(tk), slice_of(nk)
    out = {"proved": pos is not None, "disproved": neg is not None,
           "disproved_stated": neg is not None and not any(known[k]["gap"] for k in neg),
           "steps": [], "verified": None, "gaps_used": []}
    if pos is None:
        return out
    ref_of, derived = {}, 0
    for k in order:
        if k not in pos:
            continue
        n = known[k]
        if n["ref"] is None:
            n = dict(n, ref=f"S{MACHINE_BASE + derived}")
            known[k] = n
            derived += 1
        ref_of[k] = n["ref"]
        if n["rule"] is None and n["gap"]:
            out["gaps_used"].append(n["ref"])
    out["steps"] = [{"id": known[k]["ref"], "rule": known[k]["rule"],
                     "from": [ref_of[p] for p in known[k]["parents"]],
                     "conclusion": logic.canon(known[k]["f"])}
                    for k in order if k in pos and known[k]["rule"] is not None]
    out["verified"] = verify_machine(d, out["steps"])["verified"]
    return out


def verify_machine(d: dict, steps: list) -> dict:
    """把机器证明项装进一份临时编码，交给内核复核。内核不接受就不算证出来。"""
    doc = copy.deepcopy(d)
    doc["steps"] = [{"id": s["id"], "rule": s["rule"], "from": list(s["from"]),
                     "conclusion": s["conclusion"], "quote": "machine"} for s in steps]
    k = kernel.check(doc)
    mine = [e for e in k["errors"] if e["where"][1:].isdigit() and int(e["where"][1:]) >= MACHINE_BASE]
    return {"verified": k["status"] in PROVED_STATUSES and not mine,
            "status": k["status"], "errors": mine[-5:]}


def _prune(d: dict, removed: set) -> dict:
    """删掉若干前提/缺口，以及依赖它们的步骤（传递）。"""
    doc = copy.deepcopy(d)
    gone = set(removed)
    doc["premises"] = [p for p in doc.get("premises", []) or [] if p.get("id") not in gone]
    doc["gaps"] = [g for g in doc.get("gaps", []) or [] if g.get("id") not in gone]
    while True:
        dead = {s["id"] for s in doc.get("steps", []) or [] if any(r in gone for r in s.get("from", []) or [])}
        if not dead:
            break
        gone |= dead
        doc["steps"] = [s for s in doc.get("steps", []) if s["id"] not in dead]
    for ob in doc.get("objections", []) or []:
        if any(r in gone for r in ob.get("premises", []) or []):
            ob.pop("premises", None)
            ob.pop("rule", None)
    return doc


def provable_without(d: dict, removed: set, rules=None) -> bool:
    """去掉这些节点后，结论还能不能证出来（靠剩余的编码证明，或机器证明）。"""
    rules = rules or kernel.load_rules()
    doc = _prune(d, removed)
    if kernel.check(doc, rules)["status"] in PROVED_STATUSES:
        return True
    m = machine_proof(doc, rules)
    return bool(m["proved"] and m["verified"])


# ---------- 语义视角（分析工具，不在可信基内） ----------
def semantic_view(d: dict, labels: dict | None = None) -> dict:
    """真值表视角：前提是否语义蕴涵结论、是否蕴涵否定、是否一致，以及一个反模型。"""
    thf = _try_parse((d.get("theorem") or {}).get("formula"))
    stated, allp = [], []
    for p in d.get("premises", []) or []:
        f = _try_parse(p.get("formula")) if isinstance(p, dict) else None
        if f is not None:
            allp.append(f)
            if p.get("bin") != "gap":
                stated.append(f)
    for g in d.get("gaps", []) or []:
        f = _try_parse(g.get("formula")) if isinstance(g, dict) else None
        if f is not None:
            allp.append(f)
    if thf is None:
        return {"evaluated": False}
    ent, cm = logic.entails(allp, thf)
    ent_stated, _ = logic.entails(stated, thf)
    neg_ent, _ = logic.entails(stated, _neg(thf))
    out = {"evaluated": ent is not None, "entailed": ent, "entailed_stated": ent_stated,
           "negation_entailed_stated": neg_ent, "consistent": logic.consistent(allp),
           "countermodel": None}
    if ent is False and cm is not None:
        labels = labels or {}
        show = set(logic.leaves(thf))
        for f in stated:
            show |= set(logic.leaves(f))
        parts = []
        for leaf in sorted(cm, key=str):
            if leaf in show:
                name = leaf if isinstance(leaf, str) else logic.render(leaf, labels)
                parts.append(f"{labels.get(name, name)}={'真' if cm[leaf] else '假'}")
        out["countermodel"] = parts
    return out


# ---------- 稳定性（蜕变测试） ----------
def _map_doc_formulas(doc: dict, fn) -> dict:
    def mf(s):
        f = _try_parse(s)
        return logic.canon(fn(f)) if f is not None else s

    for p in doc.get("premises", []) or []:
        if isinstance(p, dict):
            p["formula"] = mf(p.get("formula"))
    for g in doc.get("gaps", []) or []:
        if isinstance(g, dict):
            g["formula"] = mf(g.get("formula"))
    for s in doc.get("steps", []) or []:
        if isinstance(s, dict):
            s["conclusion"] = mf(s.get("conclusion"))
    if isinstance(doc.get("theorem"), dict):
        doc["theorem"]["formula"] = mf(doc["theorem"].get("formula"))
    return doc


def stability_variants(d: dict, seed: int = 7) -> list[dict]:
    """与证明状态无关的改写：原子改名、前提换序、合并等值前提、公式规范化。状态必须不变。

    置换是确定性的轮转（由 seed 决定转动几位），不用随机源：蜕变测试要的是可复现。
    """
    out = []
    ids = sorted((a["id"] for a in d.get("atoms", []) or [] if isinstance(a, dict)
                  and isinstance(a.get("id"), str) and re_is_author_atom(a["id"])),
                 key=lambda x: int(x[1:]))
    if ids:
        cut = seed % len(ids)
        perm = ids[cut:] + ids[:cut]
        if perm == ids:
            perm = ids[::-1]
        mapping = dict(zip(ids, perm))
        doc = copy.deepcopy(d)
        _map_doc_formulas(doc, lambda f: logic.substitute_atoms(f, mapping))
        for a in doc.get("atoms", []) or []:
            if isinstance(a, dict) and a.get("id") in mapping:
                a["id"] = mapping[a["id"]]
        out.append({"name": "atom-rename", "doc": doc})

    def rotate(items):
        n = len(items)
        if n < 2:
            return items
        cut = (seed + 1) % n
        return items[cut:] + items[:cut] if cut else items[::-1]

    doc = copy.deepcopy(d)
    doc["premises"] = rotate(doc.get("premises", []) or [])
    doc["gaps"] = rotate(doc.get("gaps", []) or [])
    out.append({"name": "premise-shuffle", "doc": doc})
    doc = copy.deepcopy(d)
    first: dict[str, str] = {}
    alias: dict[str, str] = {}
    keep = []
    for p in doc.get("premises", []) or []:
        f = _try_parse(p.get("formula")) if isinstance(p, dict) else None
        k = logic.canon(f) if f is not None else None
        if k is None:
            keep.append(p)
            continue
        if k in first:
            alias[p["id"]] = first[k]
        else:
            first[k] = p["id"]
            keep.append(p)
    if alias:
        doc["premises"] = keep
        for s in doc.get("steps", []) or []:
            s["from"] = [alias.get(r, r) for r in s.get("from", []) or []]
        for ob in doc.get("objections", []) or []:
            if ob.get("premises"):
                ob["premises"] = [alias.get(r, r) for r in ob["premises"]]
    out.append({"name": "merge-duplicates", "doc": doc})
    out.append({"name": "normal-form", "doc": _map_doc_formulas(copy.deepcopy(d), lambda f: f)})
    return out


def re_is_author_atom(x: str) -> bool:
    return len(x) > 1 and x[0] == "A" and x[1:].isdigit()


def stability(d: dict, rules=None) -> dict:
    rules = rules or kernel.load_rules()
    base_status = kernel.check(d, rules)["status"]
    failed = []
    variants = stability_variants(d)
    for v in variants:
        try:
            if kernel.check(v["doc"], rules)["status"] != base_status:
                failed.append(v["name"])
        except Exception:  # 改写本身出错也算不稳定
            failed.append(v["name"])
    return {"variants": len(variants), "failed": failed, "base_status": base_status, "skipped": False}


# ---------- 论辩层（Dung AF） ----------
def af_grounded(ids, attacks) -> set:
    """接地扩展：最小不动点 F(S) = {a | a 的所有攻击者都被 S 攻击}。"""
    A = set(ids)

    def F(S):
        out = set()
        for a in A:
            attackers = {b for (b, x) in attacks if x == a}
            if all(any((c, b) in attacks for c in S) for b in attackers):
                out.add(a)
        return out

    S = set()
    while True:
        S2 = F(S)
        if S2 == S:
            return S
        S = S2


def af_preferred(ids, attacks) -> list[set]:
    """偏好扩展：极大一致可接受集（≤12 个论证时穷举，否则跳过）。"""
    A = list(ids)
    if len(A) > 12:
        return []

    def admissible(S):
        if any((a, b) in attacks for a in S for b in S):
            return False
        return all(any((c, b) in attacks for c in S)
                   for a in S for b in A if (b, a) in attacks)

    sets = [set(c) for r in range(len(A) + 1) for c in itertools.combinations(A, r) if admissible(set(c))]
    return [S for S in sets if not any(S < T for T in sets)]


def af_cycles(ids, attacks) -> list:
    out = set()
    for a in ids:
        stack = [b for (x, b) in attacks if x == a]
        seen = set()
        while stack:
            b = stack.pop()
            if b == a:
                out.add(a)
                break
            if b in seen:
                continue
            seen.add(b)
            stack += [c for (x, c) in attacks if x == b]
    return sorted(out)


def debate(d: dict, k: dict) -> dict | None:
    """对手与反驳进 Dung AF。对手按最强版本处理（强论证）；只有断言或内核核不过的反驳是弱论证。"""
    rivals = k.get("rivals") or []
    if not rivals:
        return None
    objs = k.get("objections") or []
    rival_ids = [r["id"] for r in rivals]
    ids = ["T"] + rival_ids + [o["id"] for o in objs]
    strong = {"T": True, **{r: True for r in rival_ids}}
    author_side = {"T"} | {s["id"] for s in d.get("steps", []) or []} | {
        p["id"] for p in d.get("premises", []) or [] if isinstance(p, dict) and p.get("bin") != "gap"}
    attacks = set()
    for rv in d.get("rivals", []) or []:
        if not isinstance(rv, dict):
            continue
        for at in rv.get("attacks", []) or []:
            if isinstance(at, dict) and at.get("target") in author_side:
                attacks.add((rv["id"], "T"))
    for o in objs:
        # 强论证 = 有展开 + 内核核过（带 rule 核推理，或至少核了结论句出自论文）+ 强制批判性问题已回应
        strong[o["id"]] = (o["support"] == "argued" and o["verified"] is True
                           and not o.get("cqs_open_hard"))
        if o["target"] in rival_ids:
            attacks.add((o["id"], o["target"]))
    attacks = {(a, b) for a, b in attacks if not (strong.get(a) is False and strong.get(b, True))}
    g = af_grounded(ids, attacks)
    targeting: dict[str, list] = {}
    for o in objs:
        targeting.setdefault(o["target"], []).append(o)
    rule_strong = {o["id"] for o in objs if strong[o["id"]] and o.get("basis") == "rule"}
    return {"grounded": sorted(g), "preferred": [sorted(x) for x in af_preferred(ids, attacks)],
            "cycles": af_cycles(ids, attacks), "attacks": sorted(attacks),
            "author_accepted": "T" in g,
            "undefeated_rivals": [r for r in rival_ids if r in g],
            "unanswered_rivals": [r for r in rival_ids if not targeting.get(r)],
            "asserted_only_rivals": [r for r in rival_ids if targeting.get(r)
                                     and all(not strong[o["id"]] for o in targeting[r])],
            # 被击败，但击败它的反驳没有一条经 rule 核过推理（只核了结论句出自论文）
            "unverified_defeats": [r for r in rival_ids if r not in g
                                   and not any(o["target"] == r and o["id"] in rule_strong for o in objs)],
            "strong": {i: strong.get(i, True) for i in ids}}


# ---------- 候选矩阵 ----------
def check_matrix(d: dict) -> dict | None:
    """候选 × 合格标准的结构检查：只查结构，不判候选本身对不对。"""
    crit = [c for c in d.get("criteria", []) or [] if isinstance(c, dict)]
    cands = [c for c in d.get("candidates", []) or [] if isinstance(c, dict)]
    if not crit or not cands:
        return None
    kids = [k["id"] for k in crit]
    sel = d.get("selection") or {}
    winner = sel.get("winner")
    unsupported, missing = [], []
    for c in cands:
        for kid in kids:
            cell = c.get("cells", {}).get(kid)
            if cell is None:
                missing.append(f"{c['id']}×{kid}")
            elif cell.get("meets") is False and cell.get("support") != "argued":
                unsupported.append(f"{c['id']}×{kid}")
    w = next((c for c in cands if c["id"] == winner), None)
    winner_fails, winner_unargued, winner_missing = [], [], []
    if w:
        for kid in kids:
            cell = w.get("cells", {}).get(kid)
            if cell is None:
                winner_missing.append(kid)          # 留空 = 未评估，不是不满足
            elif cell.get("meets") is not True:
                winner_fails.append(kid)
            elif cell.get("support") != "argued":
                winner_unargued.append(kid)
    full = [c["id"] for c in cands
            if all(c.get("cells", {}).get(kid, {}).get("meets") is True for kid in kids)]
    double = []
    if w:
        for kid in kids:
            eliminated_on = [c["id"] for c in cands if c["id"] != winner
                             and c.get("cells", {}).get(kid, {}).get("meets") is False]
            if eliminated_on and w.get("cells", {}).get(kid, {}).get("meets") is False:
                double.append(kid)
    return {"criteria": crit, "candidates": cands, "winner": winner,
            "winner_unknown": bool(winner) and w is None, "unsupported": unsupported, "missing": missing,
            "winner_fails": winner_fails, "winner_unargued": winner_unargued, "winner_missing": winner_missing,
            "underdetermined": len(full) > 1, "full": full,
            "rule_missing": not sel.get("declared") or not (sel.get("rule") or "").strip(),
            "selection": sel, "double_standard": double}


def matrix_issue_count(m: dict) -> int:
    return (len(m["unsupported"]) + len(m["winner_fails"]) + len(m["winner_unargued"])
            + len(m["double_standard"]) + (1 if m["underdetermined"] else 0)
            + (1 if m["rule_missing"] else 0) + (1 if m.get("winner_unknown") else 0))


# ---------- 汇总 ----------
def analyze(d: dict, rules=None) -> dict:
    """一份编码的完整分析：先过内核，再做机器证明、承重、稳定性、论辩、矩阵。"""
    rules = rules or kernel.load_rules()
    k = kernel.check(d, rules)
    r: dict = {"kernel": k, "status": k["status"], "ok": k["ok"]}
    enc_ok = not any(e["scope"] == "encoding" for e in k["errors"])
    r["machine"] = machine_proof(d, rules)
    sem = semantic_view(d, k.get("labels"))
    r["semantic"] = sem
    r["countermodel"] = sem.get("countermodel")
    # 结论被论文自述前提否证：机器从明述前提推出否定，或语义上蕴涵否定
    r["disproved"] = bool(r["machine"]["disproved_stated"] or sem.get("negation_entailed_stated"))
    r["axioms"] = [dict(b, load_bearing=False) for b in k["bins"]]
    r["necessary_gaps"], r["minimal_gap_sets"] = [], []
    r["stability"] = {"variants": 0, "failed": [], "skipped": True}
    if enc_ok and k["status"] in PROVED_STATUSES:
        gap_ids = set(k["closure"]["gaps"])
        for a in r["axioms"]:
            if a["id"] in k["closure"]["premises"] and a["id"] not in gap_ids:
                a["load_bearing"] = not provable_without(d, {a["id"]}, rules)
        for gid in sorted(gap_ids):
            if not provable_without(d, {gid}, rules):
                r["necessary_gaps"].append(gid)
        if 0 < len(gap_ids) <= 8:
            for size in range(1, len(gap_ids) + 1):
                for combo in itertools.combinations(sorted(gap_ids), size):
                    if provable_without(d, gap_ids - set(combo), rules):
                        r["minimal_gap_sets"].append(list(combo))
                if r["minimal_gap_sets"]:
                    break
    if enc_ok:
        r["stability"] = stability(d, rules)
    # 同一命题的多个编号只计一条（DUP_STATEMENT 已如实报警告；计数不能跟着重复）
    seen_norm: dict[str, str] = {}
    for a in r["axioms"]:
        if a["load_bearing"] and a.get("sort") in ("N", "V"):
            f = k["known"].get(a["id"], {}).get("f")
            seen_norm.setdefault(logic.canon(f) if f is not None else a["id"], a["id"])
    r["load_bearing_normative"] = list(seen_norm.values())
    r["debate"] = debate(d, k)
    r["matrix"] = check_matrix(d)
    if r["matrix"]:
        # 作者自己的方案是候选但不是对手；只要求「攻击作者结论的非胜出候选」与对手一一对应。
        # 只攻击某条前提或步骤的对手没有给出替代答案，不必进候选矩阵。
        winner = (r["matrix"].get("selection") or {}).get("winner")
        cand_ids = {c["id"] for c in d.get("candidates", []) or [] if isinstance(c, dict)} - {winner}
        rival_c = {rv.get("conclusion") for rv in d.get("rivals", []) or [] if isinstance(rv, dict)
                   and any(isinstance(at, dict) and at.get("target") == "T" for at in rv.get("attacks") or [])}
        r["candidate_rival_mismatch"] = sorted(cand_ids ^ rival_c)
    # 直接托着结论的缺口：通向定理的那一步自己就用了缺口，或定理本身被写成缺口。
    # 合取定理（「实然 ∧ 应然」）的每个合取肢各算一个顶——每条路线的顶层桥接都要报出来。
    top = set()
    thf = k["theorem"]["f"] if k.get("theorem") else None
    if thf is not None:
        tops = {logic.canon(thf)} | {logic.canon(c) for c in logic.conjuncts(thf)}
        for rec in k["steps"]:
            if rec["ok"] and logic.canon(k["known"][rec["id"]]["f"]) in tops:
                top |= {ref for ref in rec["roles"] if k["known"][ref]["kind"] == "gap"}
        top |= {gid for gid in k["closure"]["gaps"] if logic.canon(k["known"][gid]["f"]) in tops}
    r["top_gaps"] = sorted(top)
    return r
