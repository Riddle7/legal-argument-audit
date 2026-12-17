#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""规则库的语义健全性回归。

严格规则必须在命题/道义语义下是有效的：
- 非道义严格规则：对替换后的具体公式做真值表 entailment（结构模式不靠个例）；
- 结论自由规则（and_e / or_i）：对内核匹配器做正反例探测；
- 道义严格规则：用有界 Kripke 模型（serial frames）穷举检验；
- 术语层规则：由 test_kernel 的结构测试覆盖，这里只保证它们被正确归类。

新增严格规则如果落在这四类之外，本测试会报出来——避免一条不可靠的严格规则静默入库。
"""
import itertools
import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import kernel  # noqa: E402
import logic  # noqa: E402

RULES = kernel.load_rules()
CONCRETE = {"φ": "X1", "ψ": "X2", "χ": "X3", "ξ": "X4", "ρ": "X5"}
DEONTIC = ("O", "F", "P")


def instantiate(text):
    for var, atom in CONCRETE.items():
        text = text.replace(var, atom)
    return text


def has_deontic(e):
    if e[0] in DEONTIC:
        return True
    if e[0] in ("atom", "var"):
        return False
    if e[0] == "not":
        return has_deontic(e[1])
    return has_deontic(e[1]) or has_deontic(e[2])


def atoms_of(e, out=None):
    out = set() if out is None else out
    if e[0] == "atom":
        out.add(e[1])
    elif e[0] in ("not",) + DEONTIC:
        atoms_of(e[1], out)
    elif e[0] not in ("var",):
        atoms_of(e[1], out)
        atoms_of(e[2], out)
    return out


def kripke_eval(e, world, rel, val):
    k = e[0]
    if k == "atom":
        return val[(world, e[1])]
    if k == "not":
        return not kripke_eval(e[1], world, rel, val)
    if k == "and":
        return kripke_eval(e[1], world, rel, val) and kripke_eval(e[2], world, rel, val)
    if k == "or":
        return kripke_eval(e[1], world, rel, val) or kripke_eval(e[2], world, rel, val)
    if k == "imp":
        return (not kripke_eval(e[1], world, rel, val)) or kripke_eval(e[2], world, rel, val)
    if k == "iff":
        return kripke_eval(e[1], world, rel, val) == kripke_eval(e[2], world, rel, val)
    if k == "O":
        return all(kripke_eval(e[1], v, rel, val) for v in rel[world])
    if k == "P":
        return any(kripke_eval(e[1], v, rel, val) for v in rel[world])
    if k == "F":
        return all(not kripke_eval(e[1], v, rel, val) for v in rel[world])
    raise AssertionError(f"未知节点 {e!r}")


def kripke_entails(premises, conclusion, worlds=2, serial=True):
    """有界穷举：worlds 个世界、所有关系（可要求 serial）与所有赋值。"""
    atoms = sorted(set().union(*(atoms_of(p) for p in premises), atoms_of(conclusion)))
    row_options = []
    for mask in range(1 << worlds):
        row = tuple(w for w in range(worlds) if mask >> w & 1)
        if serial and not row:
            continue
        row_options.append(row)
    for rows in itertools.product(row_options, repeat=worlds):
        rel = {w: rows[w] for w in range(worlds)}
        bits_len = worlds * len(atoms)
        for bits in itertools.product([False, True], repeat=bits_len):
            val = {(w, a): bits[w * len(atoms) + i]
                   for w in range(worlds) for i, a in enumerate(atoms)}
            for w in range(worlds):
                if all(kripke_eval(p, w, rel, val) for p in premises) \
                        and not kripke_eval(conclusion, w, rel, val):
                    return False, (rows, bits, w)
    return True, None


class TestRuleClassification(unittest.TestCase):
    def test_strict_rules_are_covered(self):
        term, free, deontic, prop = set(), set(), set(), set()
        for rid, r in RULES.items():
            if r.get("kind") != "strict":
                continue
            if r.get("term_rule"):
                term.add(rid)
            elif r.get("free_conclusion"):
                free.add(rid)
            elif any(has_deontic(p) for p in r["_pats"]) or has_deontic(r["_concl"]):
                deontic.add(rid)
            else:
                prop.add(rid)
        self.assertEqual(term, {"def_sub", "trans_eq", "sym_eq", "category_membership"})
        self.assertLessEqual(free, {"and_e", "or_i"})
        self.assertGreaterEqual(len(prop), 15)
        self.assertGreaterEqual(len(deontic), 6)
        self.assertEqual(len(term) + len(free) + len(deontic) + len(prop),
                         sum(1 for r in RULES.values() if r.get("kind") == "strict"))


class TestStrictPropositionalRules(unittest.TestCase):
    def test_every_strict_propositional_rule_entails(self):
        checked = []
        for rid, r in RULES.items():
            if r.get("kind") != "strict" or r.get("term_rule") or r.get("free_conclusion"):
                continue
            pre = [logic.parse(instantiate(p)) for p in r["premises"]]
            con = logic.parse(instantiate(r["conclusion"]))
            if any(has_deontic(p) for p in pre + [con]):
                continue
            ok, model = logic.entails(pre, con, limit_units=30)
            self.assertTrue(ok, f"{rid} 不是语义有效的严格规则；反模型 {model}")
            checked.append(rid)
        self.assertGreaterEqual(len(checked), 15, checked)


class TestFreeConclusionRules(unittest.TestCase):
    def accepted(self, rid, froms, conclusion):
        items = [(f"N{i}", logic.parse(f)) for i, f in enumerate(froms)]
        return kernel.match_step(RULES[rid], items, logic.parse(conclusion)) is not None

    def test_and_e(self):
        self.assertTrue(self.accepted("and_e", ["A1 & A2"], "A1"))
        self.assertTrue(self.accepted("and_e", ["A1 & A2"], "A2"))
        self.assertFalse(self.accepted("and_e", ["A1 & A2"], "A3"))

    def test_or_i(self):
        self.assertTrue(self.accepted("or_i", ["A1"], "A1 | A2"))
        self.assertFalse(self.accepted("or_i", ["A1"], "A2 | A3"))


class TestDeonticStrictRules(unittest.TestCase):
    def test_every_deontic_strict_rule_is_valid_in_serial_frames(self):
        checked = []
        for rid, r in RULES.items():
            if r.get("kind") != "strict" or r.get("term_rule") or r.get("free_conclusion"):
                continue
            pre = [logic.parse(instantiate(p)) for p in r["premises"]]
            con = logic.parse(instantiate(r["conclusion"]))
            if not (any(has_deontic(p) for p in pre + [con])):
                continue
            ok, cm = kripke_entails(pre, con, worlds=2, serial=True)
            self.assertTrue(ok, f"{rid} 在 serial 道义模型下不是有效规则；反模型 {cm}")
            checked.append(rid)
        self.assertGreaterEqual(len(checked), 6, checked)

    def test_ought_implies_permitted_needs_seriality(self):
        """O(φ) ⇒ P(φ) 依赖 serial frames（SDL 的 D 公理）；非 serial 框架下有效反例。"""
        pre = [logic.parse("O(X1)")]
        con = logic.parse("P(X1)")
        ok_serial, _ = kripke_entails(pre, con, worlds=2, serial=True)
        ok_plain, cm = kripke_entails(pre, con, worlds=2, serial=False)
        self.assertTrue(ok_serial)
        self.assertFalse(ok_plain)
        self.assertIsNotNone(cm)


if __name__ == "__main__":
    unittest.main(verbosity=2)
