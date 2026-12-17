#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""法学论文「前提-推导」检查器（试点 v0）。

做三件事：
  1. 一致性：论文自己声明的前提集能否同时成立。
  2. 可导性：每一步推导、以及最终结论，是否真从前提推出；不可导时给反模型。
  3. 修补定位：某步不成立时，找「再加一条什么假设就成立」，并标出该假设不在原文。

输入是 papers/<citekey>.json（schema 见 legal-formal/README.md）。
纯 stdlib，命题逻辑，原子数 <= 14 时穷举。
"""
from __future__ import annotations

import copy
import itertools
import json
import re
import sys
from collections import Counter
from pathlib import Path

TOKEN = re.compile(r"\s*(<->|->|~|&|\||\(|\)|[A-Za-z_][A-Za-z0-9_]*|[\u4e00-\u9fff]+)")

PREMISE_LABEL = {"formal": "核验型", "boundary": "论证型", "mixed": "混合"}
KIND_LABEL = {"premise": "前提", "rule": "规则"}


def plabel(x: str) -> str:
    return PREMISE_LABEL.get(x, x)


# ---------- 解析 ----------
def tokenize(s: str) -> list[str]:
    pos, out = 0, []
    while pos < len(s):
        m = TOKEN.match(s, pos)
        if not m or m.end() == pos:
            raise ValueError(f"无法解析: {s[pos:pos + 20]!r}")
        out.append(m.group(1))
        pos = m.end()
    return out


class Parser:
    def __init__(self, toks: list[str]):
        self.t, self.i = toks, 0

    def peek(self):
        return self.t[self.i] if self.i < len(self.t) else None

    def eat(self, want=None):
        tok = self.peek()
        if want is not None and tok != want:
            raise ValueError(f"期望 {want!r}，得到 {tok!r}")
        self.i += 1
        return tok

    def parse(self):
        e = self.iff()
        if self.peek() is not None:
            raise ValueError(f"多余 token: {self.peek()!r}")
        return e

    def iff(self):
        left = self.imp()
        while self.peek() == "<->":
            self.eat()
            left = ("iff", left, self.imp())
        return left

    def imp(self):
        left = self.or_()
        if self.peek() == "->":
            self.eat()
            return ("imp", left, self.imp())
        return left

    def or_(self):
        left = self.and_()
        while self.peek() == "|":
            self.eat()
            left = ("or", left, self.and_())
        return left

    def and_(self):
        left = self.not_()
        while self.peek() == "&":
            self.eat()
            left = ("and", left, self.not_())
        return left

    def not_(self):
        if self.peek() == "~":
            self.eat()
            return ("not", self.not_())
        return self.atom()

    def atom(self):
        tok = self.eat()
        if tok == "(":
            e = self.iff()
            self.eat(")")
            return e
        if tok in ("&", "|", "->", "<->", "~", ")"):
            raise ValueError(f"意外的 {tok!r}")
        return ("atom", tok)


def parse_formula(s: str):
    return Parser(tokenize(s)).parse()


def formula_atoms(e) -> set[str]:
    k = e[0]
    if k == "atom":
        return {e[1]}
    if k == "not":
        return formula_atoms(e[1])
    return formula_atoms(e[1]) | formula_atoms(e[2])


def evaluate(e, a: dict[str, bool]) -> bool:
    k = e[0]
    if k == "atom":
        return a[e[1]]
    if k == "not":
        return not evaluate(e[1], a)
    if k == "and":
        return evaluate(e[1], a) and evaluate(e[2], a)
    if k == "or":
        return evaluate(e[1], a) or evaluate(e[2], a)
    if k == "imp":
        return (not evaluate(e[1], a)) or evaluate(e[2], a)
    if k == "iff":
        return evaluate(e[1], a) == evaluate(e[2], a)
    raise ValueError(k)


# ---------- 检查 ----------
def models_of(premises: list, atoms: list[str]) -> list[dict[str, bool]]:
    out = []
    for bits in itertools.product([False, True], repeat=len(atoms)):
        a = dict(zip(atoms, bits))
        if all(evaluate(p, a) for p in premises):
            out.append(a)
    return out


def entails(assumptions: list, concl, mods: list[dict[str, bool]]) -> tuple[bool, dict | None]:
    """mods 中满足全部 assumptions 的模型，是否都满足 concl。"""
    for a in mods:
        if not all(evaluate(p, a) for p in assumptions):
            continue
        if not evaluate(concl, a):
            return False, a
    return True, None


def fmt_model(a: dict[str, bool], labels: dict[str, str], only: set[str] | None = None) -> str:
    items = sorted(a.items())
    if only:
        items = [(k, v) for k, v in items if k in only]
    return " · ".join(f"{labels.get(k, k)}={'T' if v else 'F'}" for k, v in items)


def load_bearing_steps(steps: list, concl) -> set[str]:
    """从结论反向追踪：哪些步真正位于通往结论的路径上。"""
    smap = {s["id"]: s for s in steps}
    by_atom: dict[str, set[str]] = {}
    for s in steps:
        for a in formula_atoms(s["concl"]):
            by_atom.setdefault(a, set()).add(s["id"])
    keep: set[str] = set()
    queue = []
    for a in formula_atoms(concl):
        for sid in by_atom.get(a, ()):
            if sid not in keep:
                keep.add(sid)
                queue.append(sid)
    while queue:
        sid = queue.pop()
        for ref in smap[sid]["raw"].get("from", []):
            if ref in smap and ref not in keep:
                keep.add(ref)
                queue.append(ref)
    return keep


def check_matrix(d: dict) -> dict | None:
    """检查「候选 × 合格标准」的排除/胜出结构。

    只看结构，不判候选本身对不对：
      - 排除是否有原文支持；
      - 胜出者是否满足全部标准，且满足是「论证过」还是「只断言」；
      - 选择规则是否声明；
      - 是否双重标准（用某标准淘汰对手，却不用同一标准要求胜出者）；
      - 是否多个候选同时满足全部标准。
    """
    crit = d.get("criteria", [])
    cands = d.get("candidates", [])
    if not crit or not cands:
        return None
    kids = [k["id"] for k in crit]
    sel = d.get("selection", {})
    winner = sel.get("winner")

    unsupported = []
    missing = []
    for c in cands:
        for kid in kids:
            cell = c.get("cells", {}).get(kid)
            if cell is None:
                missing.append(f"{c['id']}×{kid}")
                continue
            if cell.get("meets") is False and cell.get("support") != "argued":
                unsupported.append(f"{c['id']}×{kid}")

    w = next((c for c in cands if c["id"] == winner), None)
    winner_unknown = bool(winner) and w is None
    winner_fails, winner_unargued = [], []
    if w:
        for kid in kids:
            cell = w.get("cells", {}).get(kid, {})
            if cell.get("meets") is not True:
                winner_fails.append(f"{kid}")
            elif cell.get("support") != "argued":
                winner_unargued.append(f"{kid}")

    full = [c["id"] for c in cands
            if all(c.get("cells", {}).get(kid, {}).get("meets") is True for kid in kids)]
    underdetermined = len(full) > 1

    rule_missing = not sel.get("declared") or not (sel.get("rule") or "").strip()

    double = []
    if w:
        for kid in kids:
            eliminated_on = [c["id"] for c in cands
                             if c["id"] != winner
                             and c.get("cells", {}).get(kid, {}).get("meets") is False]
            if eliminated_on and w.get("cells", {}).get(kid, {}).get("meets") is not True:
                double.append(kid)

    return {
        "criteria": crit,
        "candidates": cands,
        "winner": winner,
        "winner_unknown": winner_unknown,
        "unsupported": unsupported,
        "missing": missing,
        "winner_fails": winner_fails,
        "winner_unargued": winner_unargued,
        "underdetermined": underdetermined,
        "full": full,
        "rule_missing": rule_missing,
        "selection": sel,
        "double_standard": double,
    }


def _ref_formula(d: dict, ref: str, prem_by_id: dict, step_concl: dict):
    if ref in prem_by_id:
        return parse_formula(prem_by_id[ref]["formula"])
    if ref in step_concl:
        return step_concl[ref]
    return parse_formula(ref)


def af_attacks(args: list[dict]) -> set[tuple[str, str]]:
    """A 攻击 B：A 的结论与 B 的结论/任一前提不可同真；弱论证不能攻击强论证。"""
    strength = {a["id"]: a.get("strength", "strong") for a in args}
    out = set()
    for a in args:
        for b in args:
            if a["id"] == b["id"]:
                continue
            if strength.get(a["id"]) == "weak" and strength.get(b["id"]) == "strong":
                continue
            atoms = sorted(formula_atoms(a["conclusion"]) | formula_atoms(b["conclusion"]))
            if not models_of([a["conclusion"], b["conclusion"]], atoms):
                out.add((a["id"], b["id"]))
                continue
            for p in b["premises"]:
                atoms = sorted(formula_atoms(a["conclusion"]) | formula_atoms(p))
                if not models_of([a["conclusion"], p], atoms):
                    out.add((a["id"], b["id"]))
                    break
    return out


def af_grounded(ids: list[str], attacks: set[tuple[str, str]]) -> set[str]:
    """Dung 接地扩展：最小不动点 F(S) = {a | a 的所有攻击者都被 S 攻击}。"""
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


def af_preferred(ids: list[str], attacks: set[tuple[str, str]]) -> list[set[str]]:
    """偏好扩展：极大的一致可接受集（≤12 个论证时穷举，否则跳过）。"""
    A = list(ids)
    if len(A) > 12:
        return []

    def conflict_free(S):
        return not any((a, b) in attacks for a in S for b in S)

    def admissible(S):
        if not conflict_free(S):
            return False
        for a in S:
            for b in A:
                if (b, a) in attacks and not any((c, b) in attacks for c in S):
                    return False
        return True

    sets = []
    for r in range(len(A) + 1):
        for comb in itertools.combinations(A, r):
            S = set(comb)
            if admissible(S):
                sets.append(S)
    maximal = [S for S in sets if not any(S < T for T in sets)]
    return maximal


def af_cycles(ids: list[str], attacks: set[tuple[str, str]]) -> list[str]:
    """返回位于攻击环上的论证（含自攻击）。"""
    out = []
    for a in ids:
        stack = [b for (x, b) in attacks if x == a]
        seen = set()
        while stack:
            b = stack.pop()
            if b == a:
                out.append(a)
                break
            if b in seen:
                continue
            seen.add(b)
            stack += [c for (x, c) in attacks if x == b]
    return sorted(set(out))


def _debate_args(d: dict) -> list[dict]:
    deb = d.get("debate") or {}
    out = []
    a = deb.get("author")
    if a:
        out.append({"id": a["id"], "premises": [parse_formula(x) for x in a.get("premises", [])],
                    "conclusion": parse_formula(a["conclusion"]),
                    "strength": a.get("strength", "strong"), "raw": a})
    for x in deb.get("rivals", []):
        out.append({"id": x["id"], "premises": [parse_formula(y) for y in x.get("premises", [])],
                    "conclusion": parse_formula(x["conclusion"]),
                    "strength": x.get("strength", "strong"), "raw": x})
    for x in deb.get("objections", []):
        strength = x.get("strength") or ("weak" if x.get("support") == "asserted" else "strong")
        out.append({"id": x["id"], "premises": [parse_formula(y) for y in x.get("premises", [])],
                    "conclusion": parse_formula(x["conclusion"]),
                    "strength": strength, "raw": x})
    return out


def analyze_af(d: dict) -> dict | None:
    steps = d.get("steps", [])
    if not steps and not d.get("debate"):
        return None
    prem_by_id = {p["id"]: p for p in d.get("premises", [])}
    step_concl = {s["id"]: parse_formula(s["conclusion"]) for s in steps}
    args = []
    for s in steps:
        args.append({
            "id": s["id"],
            "premises": [_ref_formula(d, x, prem_by_id, step_concl) for x in s.get("from", [])],
            "conclusion": step_concl[s["id"]],
            "raw": s,
        })
    args += _debate_args(d)
    ids = [a["id"] for a in args]
    strength = {a["id"]: a.get("strength", "strong") for a in args}
    attacks = af_attacks(args)
    for x in args:
        for t in x["raw"].get("attacks", []):
            if strength.get(x["id"]) == "weak" and strength.get(t) == "strong":
                continue
            attacks.add((x["id"], t))
    g = af_grounded(ids, attacks)
    pref = af_preferred(ids, attacks)
    cyc = af_cycles(ids, attacks)
    concl_formula = d.get("conclusion", {}).get("formula", "")
    author = (d.get("debate") or {}).get("author")
    if author:
        concl_arg = author["id"]
    else:
        concl_arg = next((a["id"] for a in args if a["raw"].get("conclusion") == concl_formula), None)
        if concl_arg is None and args:
            concl_arg = args[-1]["id"]
    return {
        "arguments": [{"id": a["id"], "conclusion": a["raw"].get("conclusion", "")} for a in args],
        "attacks": sorted(attacks),
        "grounded": sorted(g),
        "preferred": [sorted(x) for x in pref],
        "cycles": cyc,
        "conclusion_arg": concl_arg,
        "attackers": sorted({a for (a, b) in attacks if b == concl_arg}) if concl_arg else [],
        "accepted_grounded": concl_arg in g if concl_arg else None,
        "accepted_preferred": any(concl_arg in x for x in pref) if concl_arg else None,
    }


def check_paper(d: dict, verify_source: bool = False) -> dict:
    labels = {x["id"]: x.get("label", x["id"]) for x in d.get("atoms", [])}
    prem_by_id = {p["id"]: p for p in d.get("premises", [])}

    step_concl = {s["id"]: parse_formula(s["conclusion"]) for s in d.get("steps", [])}

    def resolve(ref: str):
        if ref in prem_by_id:
            return parse_formula(prem_by_id[ref]["formula"])
        if ref in step_concl:
            return step_concl[ref]
        return parse_formula(ref)

    base_premises = [parse_formula(p["formula"]) for p in d.get("premises", [])]
    concl = parse_formula(d["conclusion"]["formula"])
    steps = []
    for s in d.get("steps", []):
        steps.append({
            "id": s["id"],
            "from": [resolve(x) for x in s.get("from", [])],
            "concl": step_concl[s["id"]],
            "rule": parse_formula(s["warrant_formula"]) if s.get("warrant_formula") else None,
            "declared": bool(s.get("warrant_declared")),
            "camp": s.get("camp", "无"),
            "raw": s,
        })

    declared_rules = [s["rule"] for s in steps if s["declared"] and s["rule"]]
    unstated_rules = [s["rule"] for s in steps if not s["declared"] and s["rule"]]
    premises = base_premises + declared_rules
    bearing = load_bearing_steps(steps, concl)

    atom_set = set()
    for p in premises:
        atom_set |= formula_atoms(p)
    atom_set |= formula_atoms(concl)
    for s in steps:
        for f in s["from"]:
            atom_set |= formula_atoms(f)
        atom_set |= formula_atoms(s["concl"])
        if s["rule"]:
            atom_set |= formula_atoms(s["rule"])
    atoms = sorted(atom_set)
    if len(atoms) > 14:
        raise ValueError(f"{d.get('citekey')}: 原子 {len(atoms)} 个，超过穷举上限 14")

    mods = models_of(premises, atoms)
    consistent = bool(mods)

    step_results = []
    if consistent:
        for s in steps:
            ok, cm = entails(premises + s["from"], s["concl"], mods)
            missing = None
            if not ok and not s["declared"] and s["rule"] is not None:
                m2 = models_of(premises + [s["rule"]], atoms)
                ok2, _ = entails(premises + [s["rule"]] + s["from"], s["concl"], m2)
                missing = {"rule": s["raw"].get("warrant_formula"), "sufficient": ok2}
            fixes = [] if ok else find_fixes(premises, s, atoms, mods, labels)
            step_results.append({"id": s["id"], "valid": ok, "countermodel": cm,
                                 "fixes": fixes, "missing_rule": missing,
                                 "rule_declared": s["declared"], "camp": s["camp"],
                                 "load_bearing": s["id"] in bearing,
                                 "raw": s["raw"]})
        final_ok, final_cm = entails(premises, concl, mods)
        neg_ok, _ = entails(premises, ("not", concl), mods)
        allp = premises + unstated_rules
        am = models_of(allp, atoms)
        admitted_ok = bool(am) and all(evaluate(concl, a) for a in am)
        necessary = []
        for i, s in enumerate(steps):
            if s["declared"] or not s["rule"]:
                continue
            others = [x["rule"] for j, x in enumerate(steps)
                      if j != i and not x["declared"] and x["rule"]]
            am2 = models_of(premises + others, atoms)
            ok2 = bool(am2) and all(evaluate(concl, a) for a in am2)
            if not ok2:
                necessary.append(s["id"])
    else:
        step_results = [{"id": s["id"], "valid": None, "countermodel": None,
                         "fixes": [], "missing_rule": None,
                         "rule_declared": s["declared"], "camp": s["camp"],
                         "load_bearing": s["id"] in bearing,
                         "raw": s["raw"]} for s in steps]
        final_ok, final_cm, neg_ok, admitted_ok = None, None, None, None
        necessary = []

    quotes = []
    if verify_source:
        src = Path(d.get("source_file", ""))
        if src.exists():
            text = re.sub(r"\s+", "", src.read_text(encoding="utf-8", errors="replace"))
            items = [("stance", d.get("declared_stance", {}).get("quote", ""))]
            items += [(p["id"], p.get("quote", "")) for p in d.get("premises", [])]
            for s in d.get("steps", []):
                items.append((s["id"], s.get("quote", "")))
                if s.get("warrant_quote"):
                    items.append((s["id"] + ".rule", s["warrant_quote"]))
            for k in d.get("criteria", []):
                items.append(("K:" + k["id"], k.get("quote", "")))
            for c in d.get("candidates", []):
                for kid, cell in c.get("cells", {}).items():
                    items.append((f"{c['id']}×{kid}", cell.get("quote", "")))
            deb = d.get("debate") or {}
            if deb.get("author", {}).get("quote"):
                items.append(("A", deb["author"]["quote"]))
            for key in ("rivals", "objections"):
                for x in deb.get(key, []):
                    items.append((x["id"], x.get("quote", "")))
            items += [("conclusion", d.get("conclusion", {}).get("quote", ""))]
            for tag, q in items:
                if not q:
                    continue
                quotes.append({"tag": tag, "ok": re.sub(r"\s+", "", q) in text})
        else:
            quotes.append({"tag": "source", "ok": False, "note": "源文件不存在"})

    return {
        "citekey": d.get("citekey", "?"),
        "title": d.get("title", ""),
        "stance": d.get("declared_stance", {}),
        "atoms": atoms,
        "labels": labels,
        "premises": d.get("premises", []),
        "steps": step_results,
        "conclusion": d.get("conclusion", {}),
        "confidence": d.get("confidence", "?"),
        "notes": d.get("notes", ""),
        "consistent": consistent,
        "models": len(mods),
        "final_valid": final_ok,
        "final_countermodel": final_cm,
        "negation_valid": neg_ok,
        "admitted_valid": admitted_ok,
        "unstated_rules": len(unstated_rules),
        "unstated_load": sum(1 for s in steps if s["id"] in bearing and not s["declared"] and s["rule"]),
        "necessary_unstated": len(necessary),
        "necessary_ids": necessary,
        "matrix": check_matrix(d),
        "af": analyze_af(d),
        "debate": d.get("debate"),
        "quotes": quotes,
    }


def find_fixes(premises, step, atoms, mods, labels, limit=3, max_size=2):
    """找非平凡假设（单条或两条），使该步成立且前提集仍一致。"""
    involved = set()
    for f in step["from"]:
        involved |= formula_atoms(f)
    involved |= formula_atoms(step["concl"])
    cand = []
    for atom in atoms:
        if atom in involved:
            continue
        for sign in (True, False):
            if sign and all(a[atom] for a in mods):
                continue
            if not sign and all(not a[atom] for a in mods):
                continue
            cand.append((atom, sign))
    out = []
    for size in range(1, max_size + 1):
        for combo in itertools.combinations(cand, size):
            lits = [("atom", atom) if sign else ("not", ("atom", atom)) for atom, sign in combo]
            new_mods = [a for a in mods if all(a[atom] == sign for atom, sign in combo)]
            if not new_mods:
                continue
            ok, _ = entails(premises + lits + step["from"], step["concl"], new_mods)
            if ok:
                label = " & ".join(("" if sign else "¬") + labels.get(atom, atom) for atom, sign in combo)
                if label not in out:
                    out.append(label)
                if len(out) >= limit:
                    return out
    return out


# ---------- 报告 ----------
def matrix_issue_count(r: dict) -> int:
    m = r.get("matrix")
    if not m:
        return 0
    return (len(m["unsupported"]) + len(m["winner_fails"]) + len(m["winner_unargued"])
            + len(m["double_standard"]) + (1 if m["underdetermined"] else 0)
            + (1 if m["rule_missing"] else 0) + (1 if m.get("winner_unknown") else 0))


def render(results: list[dict]) -> str:
    L = ["# 法学论文前提-推导检查（试点）", ""]
    ok_steps = bad_steps = 0
    for r in results:
        ok_steps += sum(1 for s in r["steps"] if s["valid"])
        bad_steps += sum(1 for s in r["steps"] if s["valid"] is False)
    L += [
        f"- 论文 {len(results)} 篇；前提自洽 {sum(1 for r in results if r['consistent'])} 篇；"
        f"结论可导 {sum(1 for r in results if r['final_valid'])} 篇",
        f"- 推导步 {ok_steps + bad_steps} 个：成立 {ok_steps}，不成立 {bad_steps}",
        "",
        "> 这是方法试点：每篇的编码都是对论文论证的一次重建，重建本身可被质疑；"
        "报告只对「编码后的论证」负责，不对论文下判决。",
        "",
        "## 怎么读",
        "",
        "- **声明规则可导**：只承认论文原文中显式表述的推理规则时，结论能否推出。",
        "- **未声明规则**：编码者判断论文没有把该步的推理规则写成一般性表述。"
        "灰色地带是把结论换个说法写成的「规则句」——按本报告口径不算声明，因为它没有提供独立于结论的理由。",
        "- **承重**：该步是否位于通往结论的路径上；非承重步不成立不影响结论。",
        "- **必要未声明**：逐条移除某条未声明规则后，结论不再可导，才算「必要」。"
        "分母是未声明规则总数；「声明规则可导 ✓」时，必要数必为 0。",
        "- **承认后可导**：把未声明规则也当前提接受后，结论能否推出。"
        "若为 ✓，说明断点是「默会规则」而非「事实缺口」。",
        "- 置信度 low 的篇目只能当假设看；每条引文都已逐字回源，但引文存在不等于编码忠实。",
        "- **前提性质**：核验型（可机器核对）/ 论证型（须作者自己论证）/ 混合。"
        "**承重未辩护**：否定后结论干净翻转的论证型/混合前提数；「未辩护」指工具未检出可核辩护，"
        "不等于作者一定没论证，需回原文核对。",
        "- **变异翻转/总**：否定前提或删除规则后，结论干净翻转的变异数 / 变异总数；"
        "变异导致前提集矛盾的另行计入「矛盾」，不算翻转——矛盾说明该前提与其他前提绑定，不能据此说它不承重。",
        "- **论证矩阵**：候选 × 合格标准。✓ 论证过 / △ 仅断言 / ✗ 淘汰 / ? 未评估。"
        "矩阵只查结构（排除有无论证、胜出者是否满足标准、是否双重标准、选择规则是否声明），不判候选本身对不对。",
        "- **论证图（AF）**：每个推导步是一个论证；结论互斥或前提被否定 = 攻击。"
        "接地扩展是必然接受的论证集；偏好扩展是极大一致集；攻击环提示循环或相互支撑。",
        "",
        "## 总览",
        "",
        "| 论文 | 置信 | 自洽 | 声明可导 | 必要未声明(条/总) | 前提性质(核/论/混) | 承重未辩护 | 变异翻转/总 | 矛盾 | 矩阵问题 | 断点 |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in results:
        bad = [s["id"] for s in r["steps"] if s["valid"] is False and s.get("load_bearing")]
        dead = [s["id"] for s in r["steps"] if s["valid"] is False and not s.get("load_bearing")]
        brk = ", ".join(bad) or "—"
        if dead:
            brk += f"（非承重：{','.join(dead)}）"
        bc = Counter(p.get("boundary", "未标") for p in r["premises"])
        muts = r.get("mutations", [])
        flips = [m for m in muts if m["flip"]]
        contra = [m for m in muts if m["contradiction"]]
        bflips = [m for m in flips
                  if m["kind"] == "premise" and m["boundary"] in ("boundary", "mixed")]
        L.append(f"| {r['citekey'][:28]} | {r['confidence']} | "
                 f"{'✓' if r['consistent'] else '✗'} | "
                 f"{'✓' if r['final_valid'] else '✗'} | "
                 f"{r.get('necessary_unstated', 0)}/{r.get('unstated_rules', 0)} | "
                 f"{bc.get('formal', 0)}/{bc.get('boundary', 0)}/{bc.get('mixed', 0)} | "
                 f"{len(bflips) if muts else '—'} | "
                 f"{f'{len(flips)}/{len(muts)}' if muts else '—'} | "
                 f"{len(contra) if muts else '—'} | "
                 f"{matrix_issue_count(r) if r.get('matrix') else '—'} | {brk} |")
    L.append("")

    bad_steps_all = [(r, s) for r in results for s in r["steps"] if s["valid"] is False]
    with_fix = [x for x in bad_steps_all if x[1]["fixes"]]
    L += ["## 失败模式", "",
          f"- 不成立步 {len(bad_steps_all)} 个：其中 {len(with_fix)} 个可由「补一个背景原子」修补，"
          f"{len(bad_steps_all) - len(with_fix)} 个需要桥接规则或补编码中间步。", ""]
    if bad_steps_all:
        L += ["| 论文 | 步 | 承重 | 修补候选 | 类型 |", "|---|---|---|---|---|"]
        for r, s in bad_steps_all:
            if s.get("missing_rule"):
                typ = "未声明规则"
                cand = f"`{s['missing_rule']['rule']}`"
            elif s["fixes"]:
                typ = "缺背景假设"
                cand = " 或 ".join(s["fixes"])
            else:
                typ = "缺桥接规则/编码不全"
                cand = "—"
            L.append(f"| {r['citekey'][:20]} | {s['id']} | "
                     f"{'是' if s.get('load_bearing') else '否'} | {cand} | {typ} |")
        L.append("")

    mats = [r["matrix"] for r in results if r.get("matrix")]
    if mats:
        L += ["## 矩阵问题", "",
              f"- 有矩阵 {len(mats)} 篇；排除仅断言 {sum(len(m['unsupported']) for m in mats)} 处；"
              f"胜出者合规仅断言 {sum(len(m['winner_unargued']) for m in mats)} 处；"
              f"选择规则未声明 {sum(1 for m in mats if m['rule_missing'])} 篇；"
              f"双重标准 {sum(len(m['double_standard']) for m in mats)} 处；"
              f"多重胜出 {sum(1 for m in mats if m['underdetermined'])} 篇；"
              f"未评估格 {sum(len(m.get('missing', [])) for m in mats)} 处。", ""]

    afs = [r["af"] for r in results if r.get("af")]
    if afs:
        L += ["## 论证图问题", "",
              f"- 有 AF {len(afs)} 篇；结论不在接地扩展 "
              f"{sum(1 for a in afs if not a['accepted_grounded'])} 篇；"
              f"有攻击环 {sum(1 for a in afs if a['cycles'])} 篇；"
              f"只在偏好扩展中 "
              f"{sum(1 for a in afs if a['accepted_preferred'] and not a['accepted_grounded'])} 篇。", ""]

    stances = Counter(r["stance"].get("label", "未标") for r in results if r.get("stance"))
    if stances:
        L += ["## 立场分布", "", "| 声明立场 | 篇数 | 结论可导 |", "|---|---|---|"]
        for label, n in stances.most_common():
            ok = sum(1 for r in results
                     if r.get("stance", {}).get("label") == label and r["final_valid"])
            L.append(f"| {label} | {n} | {ok} |")
        L.append("")

    for r in results:
        L += [f"## {r['citekey']}", "", f"*{r['title']}*", ""]
        st = r["stance"]
        if st:
            L += [f"**声明立场**：{st.get('label', '')}　「{st.get('quote', '')}」", ""]
        L += ["**前提**：", ""]
        for p in r["premises"]:
            L.append(f"- `{p['id']}` {p['formula']}　[{plabel(p.get('boundary', ''))}]　—　「{p.get('quote', '')}」")
        L += ["", "**推导**：", "", "| 步 | 从 | 到 | 规则 | 承重 | 结果 | 反模型 / 修补 |",
              "|---|---|---|---|---|---|---|"]
        for s in r["steps"]:
            frm = ", ".join(s["raw"].get("from", []))
            concl = s["raw"].get("conclusion", "")
            if s["raw"].get("warrant_formula"):
                rule = "已声明" if s.get("rule_declared") else "**未声明**"
            else:
                rule = "—"
            bear = "是" if s.get("load_bearing") else "否"
            if s["valid"] is None:
                res, note = "前提冲突", ""
            elif s["valid"]:
                res, note = "成立", ("规则已入前提" if s.get("rule_declared") else "")
            else:
                res = "**不成立**"
                if s.get("missing_rule"):
                    note = (f"需未声明规则 `{s['missing_rule']['rule']}`"
                            + ("（补入即成立）" if s["missing_rule"]["sufficient"] else "（补入仍不成立）"))
                elif s["countermodel"]:
                    note = "反模型：" + fmt_model(s["countermodel"], r["labels"])
                else:
                    note = ""
                if s["fixes"]:
                    note += "　修补：" + " 或 ".join(s["fixes"])
            L.append(f"| {s['id']} | {frm} | {concl} | {rule} | {bear} | {res} | {note} |")

        L += ["", "**推理规则**：", ""]
        for s in r["steps"]:
            wf = s["raw"].get("warrant_formula")
            wq = s["raw"].get("warrant_quote", "")
            camp = s.get("camp", "无")
            tail = f"　阵营：{camp}" if camp and camp != "无" else ""
            if not wf:
                L.append(f"- {s['id']}：未编码规则{tail}")
            elif s.get("rule_declared"):
                L.append(f"- {s['id']}：`{wf}`　已声明「{wq}」{tail}")
            else:
                L.append(f"- {s['id']}：`{wf}`　**未声明**（无原文规则句）{tail}")

        if r.get("mutations"):
            muts = r["mutations"]
            bc = Counter(p.get("boundary", "未标") for p in r["premises"])
            flips = [m for m in muts if m["flip"]]
            bflips = [m for m in flips
                      if m["kind"] == "premise" and m["boundary"] in ("boundary", "mixed")]
            dead = [m for m in muts if not m["flip"] and not m["contradiction"]]
            contra = [m for m in muts if m["contradiction"]]
            L += ["", f"**前提性质**：核验型 {bc.get('formal', 0)} / 论证型 {bc.get('boundary', 0)} / "
                      f"混合 {bc.get('mixed', 0)}；", ""]
            if bflips:
                L.append("承重但未辩护的论证型前提：" + "、".join(
                    f"{m['id']}（{plabel(m['boundary'])}，{m.get('authority') or '—'}）" for m in bflips))
            else:
                bcontra = [m for m in muts if m["contradiction"] and m["kind"] == "premise"
                           and m["boundary"] in ("boundary", "mixed")]
                if bcontra:
                    L.append("承重但未辩护的论证型前提：无干净翻转；但 " + "、".join(
                        f"{m['id']}（{plabel(m['boundary'])}）" for m in bcontra)
                        + " 否定后前提集矛盾——它们与其他前提绑定，不能据此说结论不依赖它们。")
                else:
                    L.append("承重但未辩护的论证型前提：无——结论不依赖任何论证型/混合前提。")
            L += ["", f"**变异测试**：{len(muts)} 个变异：翻转 {len(flips)}，"
                      f"无影响 {len(dead)}，矛盾 {len(contra)}。"]
            if flips:
                L.append("- 翻转：" + "、".join(
                    f"{m['id']}（{KIND_LABEL.get(m['kind'], m['kind'])}，{plabel(m['boundary'])}）"
                    for m in flips))
            if dead:
                L.append("- 无影响（冗余或非承重）：" + "、".join(m["id"] for m in dead))
            if contra:
                L.append("- 变异致前提矛盾：" + "、".join(m["id"] for m in contra))

        if r.get("matrix"):
            mx = r["matrix"]
            kids = [k["id"] for k in mx["criteria"]]
            L += ["", "**论证矩阵**（候选 × 合格标准）：", ""]
            L.append("| 候选 | " + " | ".join(f"{k['id']} {k['label']}" for k in mx["criteria"]) + " |")
            L.append("|---|" + "---|" * len(kids))
            for c in mx["candidates"]:
                cells = []
                for k in kids:
                    cell = c.get("cells", {}).get(k)
                    if not cell:
                        cells.append("—")
                        continue
                    if cell.get("meets") is True:
                        mark = "✓" if cell.get("support") == "argued" else "△"
                    elif cell.get("meets") is False:
                        mark = "✗" if cell.get("support") == "argued" else "✗?"
                    else:
                        mark = "?"
                    cells.append(f"{mark} {cell.get('reason', '')}")
                L.append(f"| {c['label']} | " + " | ".join(cells) + " |")
            L += ["", "**矩阵检查**："]
            if mx.get("missing"):
                L.append(f"- 未评估格（只淘汰不逐格审）：{len(mx['missing'])} 处")
            if mx.get("winner_unknown"):
                L.append(f"- **胜出者不在候选列表中**：{mx['winner']}")
            if mx["unsupported"]:
                L.append("- 排除仅有断言、无论证：" + "、".join(mx["unsupported"]))
            if mx["winner_fails"]:
                L.append("- **胜出者未满足标准**：" + "、".join(mx["winner_fails"]))
            if mx["winner_unargued"]:
                L.append("- 胜出者合规仅有断言（△）：" + "、".join(mx["winner_unargued"]))
            if mx["double_standard"]:
                L.append("- **双重标准**：" + "、".join(mx["double_standard"]))
            if mx["underdetermined"]:
                L.append("- 多个候选同时满足全部标准：" + "、".join(mx["full"]))
            if mx["rule_missing"]:
                rule = mx["selection"].get("rule") or "未给出"
                L.append(f"- **选择规则未声明**：{rule}")
            if not any([mx.get("winner_unknown"), mx["unsupported"], mx["winner_fails"],
                        mx["winner_unargued"], mx["double_standard"],
                        mx["underdetermined"], mx["rule_missing"]]):
                L.append("- 无结构问题。")

        if r.get("af"):
            af = r["af"]
            L += ["", f"**论证图（AF）**：{len(af['arguments'])} 个论证，"
                      f"{len(af['attacks'])} 条攻击；接地扩展：" +
                      ("、".join(af["grounded"]) or "空") + "。"]
            if af["cycles"]:
                L.append("- 攻击环：" + "、".join(af["cycles"]))
            if af["attacks"]:
                L.append("- 攻击边：" + "、".join(f"{a}→{b}" for a, b in af["attacks"]))
            if af["preferred"]:
                L.append("- 偏好扩展：" + "；".join("{" + ",".join(x) + "}" for x in af["preferred"]))
            ca = af["conclusion_arg"]
            if ca:
                if af["accepted_grounded"]:
                    extra = ""
                    if af.get("attackers"):
                        extra = (f"；被 {'、'.join(af['attackers'])} 攻击，但攻击者均已被击败"
                                 f"（reinstatement）")
                    L.append(f"- 结论论证 {ca}：在接地扩展中（必然接受）{extra}。")
                elif af["accepted_preferred"]:
                    L.append(f"- 结论论证 {ca}：不在接地扩展，但在偏好扩展中（有条件接受）。")
                else:
                    L.append(f"- 结论论证 {ca}：**不在任何扩展中**（被击败）。")

        if r.get("debate"):
            deb = r["debate"]
            L += ["", "**论辩图**："]
            if deb.get("author"):
                L.append(f"- 作者 {deb['author'].get('id', 'A')}：{deb['author'].get('label', '')}")
            for x in deb.get("rivals", []):
                L.append(f"- 对手 {x['id']}：{x.get('label', '')}"
                         f"（前提 {'、'.join(x.get('premises', [])) or '—'} → {x.get('conclusion', '')}；"
                         f"攻击 {'、'.join(x.get('attacks', [])) or '—'}）")
            for x in deb.get("objections", []):
                L.append(f"- 反驳 {x['id']}：{x.get('label', '')}（{x.get('conclusion', '')}）")
        L += ["", f"**结论**：`{r['conclusion'].get('formula', '')}`　—　"
                  f"「{r['conclusion'].get('quote', '')}」", ""]
        if not r["consistent"]:
            L.append("**诊断**：前提集自相矛盾，系统无模型——先查前提，不必看推导。")
        elif r["final_valid"] and r["negation_valid"]:
            L.append("**诊断**：前提同时推出结论与否证——前提集把话说死了（或编码过强）。")
        elif r["final_valid"]:
            dead = [s["id"] for s in r["steps"] if s["valid"] is False and not s.get("load_bearing")]
            extra = f"另有 {len(dead)} 个非承重步不成立（{', '.join(dead)}），不影响结论。" if dead else ""
            L.append("**诊断**：结论在论文自己声明的规则下可导。" + extra)
        elif r.get("admitted_valid"):
            nec = r.get("necessary_unstated", 0)
            total = r.get("unstated_rules", 0)
            extra = f"（共 {total} 条未声明，其余 {total - nec} 条非必要）" if total > nec else ""
            ids = f"：{', '.join(r.get('necessary_ids', []))}" if r.get("necessary_ids") else ""
            L.append(f"**诊断**：结论依赖 {nec} 条必要的未声明规则{ids}{extra}；"
                     f"承认这些规则后结论可导，争点转移到规则本身。")
        elif r["negation_valid"]:
            L.append("**诊断**：前提反而推出结论的否定——这是最强的矛盾形态。")
        else:
            bad = [s for s in r["steps"] if s["valid"] is False]
            if bad:
                L.append(f"**诊断**：结论不可导，断在 {', '.join(s['id'] for s in bad)}。")
            else:
                L.append("**诊断**：结论不可导，且断点不在已编码的步上——需要补编码中间步。")
        if r["notes"]:
            L += ["", f"*编码说明*：{r['notes']}"]
        if r["quotes"]:
            n_ok = sum(1 for q in r["quotes"] if q["ok"])
            L += ["", f"*引文核验*：{n_ok}/{len(r['quotes'])} 条在全文逐字命中"
                      + ("" if n_ok == len(r["quotes"]) else "　**有未命中项**")]
            for q in r["quotes"]:
                if not q["ok"]:
                    L.append(f"  - `{q['tag']}` 未命中")
        L.append("")
    return "\n".join(L)


def run_mutations(d: dict, base: dict | None = None) -> tuple[dict, list[dict]]:
    """对每条前提做否定、对每条已声明规则做删除，看结论是否翻转。

    flip = 基线「承认未声明规则后」可导，而变异后不可导 → 该前提/规则是承重的。
    contradiction = 变异后前提集无模型 → 该前提与其他前提冗余冲突。
    """
    if base is None:
        base = check_paper(d, verify_source=False)
    base_ok = bool(base.get("admitted_valid"))
    out = []
    for i, p in enumerate(d.get("premises", [])):
        m = copy.deepcopy(d)
        m["premises"][i]["formula"] = f"~({p['formula']})"
        r = check_paper(m, verify_source=False)
        contradiction = not r["consistent"]
        out.append({
            "kind": "premise", "id": p["id"],
            "boundary": p.get("boundary", "boundary"),
            "authority": p.get("boundary_authority", ""),
            "formula": p["formula"], "mutant": m["premises"][i]["formula"],
            "consistent": r["consistent"], "admitted_valid": r["admitted_valid"],
            "final_valid": r["final_valid"],
            "flip": base_ok and not contradiction and not bool(r["admitted_valid"]),
            "contradiction": contradiction,
        })
    for i, s in enumerate(d.get("steps", [])):
        if s.get("warrant_declared") and s.get("warrant_formula"):
            m = copy.deepcopy(d)
            m["steps"][i]["warrant_declared"] = False
            m["steps"][i]["warrant_formula"] = None
            r = check_paper(m, verify_source=False)
            contradiction = not r["consistent"]
            out.append({
                "kind": "rule", "id": s["id"],
                "boundary": s.get("boundary", "boundary"),
                "authority": s.get("boundary_authority", ""),
                "formula": s["warrant_formula"], "mutant": "(删除规则)",
                "consistent": r["consistent"], "admitted_valid": r["admitted_valid"],
                "final_valid": r["final_valid"],
                "flip": base_ok and not contradiction and not bool(r["admitted_valid"]),
                "contradiction": contradiction,
            })
    return base, out


def main(argv):
    argv = list(argv[1:])
    out_path = None
    if "--out" in argv:
        i = argv.index("--out")
        out_path = argv[i + 1]
        del argv[i:i + 2]
    flags = {a for a in argv if a.startswith("--")}
    args = [a for a in argv if not a.startswith("--")]
    if not args:
        print("用法: python checker.py papers/*.json [--verify-quotes] [--out 报告.md]")
        return 2
    results = []
    for p in args:
        d = json.loads(Path(p).read_text(encoding="utf-8"))
        r = check_paper(d, verify_source="--verify-quotes" in flags)
        if "--mutate" in flags:
            _, muts = run_mutations(d, base=r)
            r["mutations"] = muts
        results.append(r)
    out = render(results)
    if out_path:
        Path(out_path).write_text(out, encoding="utf-8", newline="\n")
        print(f"已写 {out_path}")
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
