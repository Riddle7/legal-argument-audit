#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""logic.py 的回归：解析优先级、道义算子、结构匹配、实例化、语义工具。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import logic  # noqa: E402

P = logic.parse


class TestParse(unittest.TestCase):
    def test_precedence(self):
        self.assertEqual(P("A -> B -> C"), P("A -> (B -> C)"))
        self.assertEqual(P("A & B | C"), P("(A & B) | C"))
        self.assertEqual(P("~A & B"), P("(~A) & B"))
        self.assertEqual(P("A <-> B -> C"), P("A <-> (B -> C)"))
        self.assertEqual(P("A | B -> C"), P("(A | B) -> C"))

    def test_and_or_are_right_associative(self):
        self.assertEqual(P("A & B & C"), P("A & (B & C)"))
        self.assertEqual(P("A | B | C"), P("A | (B | C)"))
        self.assertEqual(P("(A & B) & C"), P("A & (B & C)"))
        self.assertEqual(P("(A | ~B) | C"), P("A | (~B | C)"))
        self.assertNotEqual(P("A & (B | C)"), P("(A & B) | C"))

    def test_canon_roundtrips(self):
        for s in ("(A1 & A2) -> A3", "~(A | ~B)", "A -> B -> C", "O(A & ~B) <-> P(C)"):
            self.assertEqual(P(s), P(logic.canon(P(s))), s)
        self.assertEqual(logic.canon(P("(A & B) & C")), logic.canon(P("A & (B & C)")))

    def test_deontic_operators(self):
        self.assertEqual(P("O(A) -> F(B)"), ("imp", ("O", ("atom", "A")), ("F", ("atom", "B"))))
        self.assertEqual(P("~P(A)"), ("not", ("P", ("atom", "A"))))
        self.assertEqual(P("O(A & B) -> O(A)"), ("imp", ("O", ("and", ("atom", "A"), ("atom", "B"))),
                                                 ("O", ("atom", "A"))))

    def test_deontic_operator_needs_parens(self):
        for bad in ("O", "F", "P", "O A", "P->A", "F(A)F(B)"):
            with self.assertRaises(ValueError):
                P(bad)

    def test_cjk_atom_allowed(self):
        self.assertEqual(P("秩序法益"), ("atom", "秩序法益"))
        self.assertEqual(P("T & E"), ("and", ("atom", "T"), ("atom", "E")))

    def test_greek_letters_are_metavariables(self):
        self.assertEqual(P("φ -> ψ"), ("imp", ("var", "φ"), ("var", "ψ")))

    def test_errors(self):
        for bad in ("", "(", "A ->", "& A", "A B", "(A))", "A ()"):
            with self.assertRaises(ValueError):
                P(bad)

    def test_whitespace_and_newlines(self):
        self.assertEqual(P(" (A1\n&\tA2) ->\n A3 "), P("(A1 & A2) -> A3"))


class TestAst(unittest.TestCase):
    def test_atoms(self):
        self.assertEqual(logic.formula_atoms(P("(A | ~B) -> O(C)")), {"A", "B", "C"})

    def test_vars(self):
        self.assertEqual(logic.pattern_vars(P("(φ & ψ) -> O(φ)")), {"φ", "ψ"})
        self.assertEqual(logic.pattern_vars(P("(A & B) -> C")), set())

    def test_conjuncts_disjuncts(self):
        self.assertEqual(logic.conjuncts(P("A & (B & C)")), [P("A"), P("B"), P("C")])
        self.assertEqual(logic.conjuncts(P("A")), [P("A")])
        self.assertEqual(logic.disjuncts(P("A | B | C")), [P("A"), P("B"), P("C")])

    def test_neg_and_strip(self):
        self.assertEqual(logic.strip_neg(P("~A")), P("A"))
        self.assertEqual(logic.strip_neg(P("A")), None)
        self.assertEqual(logic.neg(P("A")), P("~A"))

    def test_deontic_parts(self):
        self.assertEqual(logic.deontic_parts(P("O(A & B)")), ("O", P("A & B")))
        self.assertIsNone(logic.deontic_parts(P("~O(A)")))

    def test_substitute_atoms(self):
        self.assertEqual(logic.substitute_atoms(P("(A & B) -> O(C)"), {"A": "X", "B": "Y", "C": "Z"}),
                         P("(X & Y) -> O(Z)"))


class TestMatch(unittest.TestCase):
    def test_simple(self):
        self.assertEqual(logic.match(P("φ -> ψ"), P("A -> B")), {"φ": P("A"), "ψ": P("B")})

    def test_var_captures_compound(self):
        self.assertEqual(logic.match(P("φ"), P("(A & B) -> C")), {"φ": P("(A & B) -> C")})

    def test_repeated_var_must_bind_same(self):
        self.assertIsNone(logic.match(P("(φ & φ) -> ψ"), P("(A & B) -> C")))
        self.assertIsNotNone(logic.match(P("(φ & φ) -> ψ"), P("(A & A) -> C")))

    def test_deontic_pattern_does_not_match_bare(self):
        self.assertIsNone(logic.match(P("O(φ)"), P("A")))
        self.assertEqual(logic.match(P("O(φ)"), P("O(A & B)")), {"φ": P("A & B")})

    def test_shape_mismatch(self):
        self.assertIsNone(logic.match(P("φ -> ψ"), P("A & B")))
        self.assertIsNone(logic.match(P("~φ"), P("A")))

    def test_atom_in_pattern_is_literal(self):
        self.assertIsNone(logic.match(P("A -> φ"), P("B -> C")))
        self.assertEqual(logic.match(P("A -> φ"), P("A -> C")), {"φ": P("C")})

    def test_instantiate(self):
        env = logic.match(P("φ -> ψ"), P("(A & B) -> C"))
        self.assertEqual(logic.instantiate(P("ψ -> φ"), env), P("C -> (A & B)"))
        self.assertEqual(logic.instantiate(P("A -> B"), {}), P("A -> B"))


class TestSemantics(unittest.TestCase):
    def test_modus_ponens_entails(self):
        ok, cm = logic.entails([P("A -> B"), P("A")], P("B"))
        self.assertTrue(ok)
        self.assertIsNone(cm)

    def test_affirming_consequent_countermodel(self):
        ok, cm = logic.entails([P("A -> B"), P("B")], P("A"))
        self.assertFalse(ok)
        self.assertEqual(cm, {"A": False, "B": True})

    def test_equiv(self):
        self.assertTrue(logic.equiv(P("A -> B"), P("~B -> ~A")))
        self.assertFalse(logic.equiv(P("A -> B"), P("B -> A")))
        self.assertTrue(logic.equiv(P("O(A)"), P("O(A)")))

    def test_consistent(self):
        self.assertTrue(logic.consistent([P("A"), P("A -> B")]))
        self.assertFalse(logic.consistent([P("A"), P("~A")]))
        self.assertFalse(logic.consistent([P("A & ~A")]))

    def test_evaluate_deontic_as_opaque(self):
        self.assertTrue(logic.evaluate(P("O(A) & F(~A)"), {("O", P("A")): True, ("F", P("~A")): True}))


class TestRender(unittest.TestCase):
    def test_render_with_labels(self):
        lab = {"A1": "法益侵害", "A2": "规范违反", "A3": "可罚"}
        s = logic.render(P("(A1 & ~A2) -> O(A3)"), lab)
        self.assertEqual(s, "如果 法益侵害 且 不（规范违反），则 应当（可罚）")

    def test_render_falls_back_to_id(self):
        self.assertEqual(logic.render(P("A <-> B | C"), {}), "A 当且仅当 (B 或 C)")


if __name__ == "__main__":
    unittest.main(verbosity=2)
