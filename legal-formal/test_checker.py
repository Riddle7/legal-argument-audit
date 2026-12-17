#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""checker.py 的最小回归：有效/无效推理、前提冲突、修补定位。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import checker  # noqa: E402


def mk(**kw):
    d = {
        "citekey": "test",
        "title": "test",
        "atoms": [{"id": "A", "label": "A"}, {"id": "B", "label": "B"}, {"id": "C", "label": "C"}],
        "premises": [],
        "steps": [],
        "conclusion": {"formula": "A"},
    }
    d.update(kw)
    return d


class TestChecker(unittest.TestCase):
    def test_modus_ponens_valid(self):
        r = checker.check_paper(mk(
            premises=[{"id": "P1", "formula": "A->B"}, {"id": "P2", "formula": "A"}],
            steps=[{"id": "S1", "from": ["P1", "P2"], "conclusion": "B"}],
            conclusion={"formula": "B"},
        ))
        self.assertTrue(r["consistent"])
        self.assertTrue(r["steps"][0]["valid"])
        self.assertTrue(r["final_valid"])

    def test_affirming_consequent_invalid(self):
        r = checker.check_paper(mk(
            premises=[{"id": "P1", "formula": "A->B"}, {"id": "P2", "formula": "B"}],
            steps=[{"id": "S1", "from": ["P2"], "conclusion": "A"}],
            conclusion={"formula": "A"},
        ))
        self.assertFalse(r["steps"][0]["valid"])
        self.assertFalse(r["final_valid"])
        self.assertFalse(r["negation_valid"])
        self.assertIsNotNone(r["final_countermodel"])

    def test_inconsistent_premises(self):
        r = checker.check_paper(mk(
            premises=[{"id": "P1", "formula": "A"}, {"id": "P2", "formula": "~A"}],
            steps=[{"id": "S1", "from": ["P1"], "conclusion": "B"}],
            conclusion={"formula": "B"},
        ))
        self.assertFalse(r["consistent"])
        self.assertIsNone(r["final_valid"])

    def test_repair_finds_background_assumption(self):
        r = checker.check_paper(mk(
            premises=[{"id": "P1", "formula": "A->C"}],
            steps=[{"id": "S1", "from": ["B"], "conclusion": "C"}],
            conclusion={"formula": "C"},
        ))
        self.assertFalse(r["steps"][0]["valid"])
        self.assertIn("A", r["steps"][0]["fixes"])

    def test_conclusion_and_negation_both_entailed(self):
        r = checker.check_paper(mk(
            premises=[{"id": "P1", "formula": "A"}, {"id": "P2", "formula": "~A"}],
            conclusion={"formula": "A"},
        ))
        self.assertFalse(r["consistent"])

    def test_step_assumptions_are_used(self):
        """步骤的 from 必须作为假设代入；即使该前提不是全局前提。"""
        r = checker.check_paper(mk(
            premises=[{"id": "P1", "formula": "A"}],
            steps=[
                {"id": "S1", "from": ["P1"], "conclusion": "B",
                 "warrant_formula": "A -> B", "warrant_declared": False},
                {"id": "S2", "from": ["S1"], "conclusion": "C",
                 "warrant_formula": "B -> C", "warrant_declared": True},
            ],
            conclusion={"formula": "C"},
        ))
        self.assertTrue(r["steps"][1]["valid"])

    def test_necessary_unstated_rules(self):
        r = checker.check_paper(mk(
            premises=[{"id": "P1", "formula": "A"}],
            steps=[
                {"id": "S1", "from": ["P1"], "conclusion": "B",
                 "warrant_formula": "A -> B", "warrant_declared": False},
                {"id": "S2", "from": ["S1"], "conclusion": "C",
                 "warrant_formula": "B -> C", "warrant_declared": False},
            ],
            conclusion={"formula": "C"},
        ))
        self.assertEqual(r["necessary_unstated"], 2)

    def test_redundant_unstated_rule_not_necessary(self):
        r = checker.check_paper(mk(
            premises=[{"id": "P1", "formula": "A"}],
            steps=[
                {"id": "S1", "from": ["P1"], "conclusion": "B",
                 "warrant_formula": "A -> B", "warrant_declared": False},
                {"id": "S2", "from": ["P1"], "conclusion": "B",
                 "warrant_formula": "A -> B", "warrant_declared": False},
            ],
            conclusion={"formula": "B"},
        ))
        self.assertEqual(r["necessary_unstated"], 0)

    def test_mutation_detects_load_bearing_premise(self):
        d = mk(
            premises=[{"id": "P1", "formula": "A"}, {"id": "P2", "formula": "B"}],
            steps=[{"id": "S1", "from": ["P1", "P2"], "conclusion": "C",
                    "warrant_formula": "(A & B) -> C", "warrant_declared": True}],
            conclusion={"formula": "C"},
        )
        base, muts = checker.run_mutations(d)
        self.assertTrue(base["admitted_valid"])
        self.assertEqual(len(muts), 3)
        self.assertTrue(all(m["flip"] for m in muts))

    def test_mutation_flags_contradiction(self):
        d = mk(
            premises=[{"id": "P1", "formula": "A"},
                      {"id": "P2", "formula": "A -> B"},
                      {"id": "P3", "formula": "B"}],
            steps=[],
            conclusion={"formula": "B"},
        )
        _, muts = checker.run_mutations(d)
        m3 = [m for m in muts if m["id"] == "P3"][0]
        self.assertTrue(m3["contradiction"])

    def test_matrix_flags_unargued_winner_and_missing_rule(self):
        d = mk()
        d["criteria"] = [{"id": "K1", "label": "K1"}, {"id": "K2", "label": "K2"}]
        d["candidates"] = [
            {"id": "C1", "label": "C1", "cells": {
                "K1": {"meets": False, "support": "argued", "quote": "x"},
                "K2": {"meets": False, "support": "argued", "quote": "x"}}},
            {"id": "C2", "label": "C2", "cells": {
                "K1": {"meets": True, "support": "asserted", "reason": "a"},
                "K2": {"meets": True, "support": "asserted", "reason": "b"}}},
            {"id": "C3", "label": "C3", "cells": {
                "K1": {"meets": False, "support": "asserted", "quote": "x"},
                "K2": {"meets": False, "support": "asserted", "quote": "x"}}},
        ]
        d["selection"] = {"winner": "C2", "rule": "...", "declared": False}
        m = checker.check_matrix(d)
        self.assertEqual(m["winner_unargued"], ["K1", "K2"])
        self.assertEqual(m["unsupported"], ["C3×K1", "C3×K2"])
        self.assertTrue(m["rule_missing"])
        self.assertFalse(m["underdetermined"])

    def test_matrix_flags_double_standard(self):
        d = mk()
        d["criteria"] = [{"id": "K1", "label": "K1"}]
        d["candidates"] = [
            {"id": "C1", "label": "C1",
             "cells": {"K1": {"meets": False, "support": "argued", "quote": "x"}}},
            {"id": "C2", "label": "C2",
             "cells": {"K1": {"meets": False, "support": "asserted", "quote": "x"}}},
        ]
        d["selection"] = {"winner": "C2", "rule": "...", "declared": True}
        m = checker.check_matrix(d)
        self.assertEqual(m["winner_fails"], ["K1"])
        self.assertEqual(m["double_standard"], ["K1"])

    def test_af_reinstatement(self):
        d = mk(
            premises=[{"id": "P1", "formula": "A"},
                      {"id": "P2", "formula": "C"},
                      {"id": "P3", "formula": "D"}],
            steps=[
                {"id": "S1", "from": ["P1"], "conclusion": "B",
                 "warrant_formula": "A -> B", "warrant_declared": True},
                {"id": "S2", "from": ["P2"], "conclusion": "~B",
                 "warrant_formula": "C -> ~B", "warrant_declared": True},
                {"id": "S3", "from": ["P3"], "conclusion": "~C",
                 "warrant_formula": "D -> ~C", "warrant_declared": True},
            ],
            conclusion={"formula": "B"},
        )
        af = checker.check_paper(d)["af"]
        self.assertIn("S1", af["grounded"])
        self.assertIn("S3", af["grounded"])
        self.assertTrue(af["accepted_grounded"])

    def test_af_mutual_rebuttal_cycle(self):
        d = mk(
            premises=[{"id": "P1", "formula": "A"}, {"id": "P2", "formula": "C"}],
            steps=[
                {"id": "S1", "from": ["P1"], "conclusion": "B",
                 "warrant_formula": "A -> B", "warrant_declared": True},
                {"id": "S2", "from": ["P2"], "conclusion": "~B",
                 "warrant_formula": "C -> ~B", "warrant_declared": True},
            ],
            conclusion={"formula": "B"},
        )
        af = checker.check_paper(d)["af"]
        self.assertEqual(af["cycles"], ["S1", "S2"])
        self.assertFalse(af["accepted_grounded"])

    def test_declared_rule_makes_step_valid(self):
        r = checker.check_paper(mk(
            premises=[{"id": "P1", "formula": "A"}, {"id": "P2", "formula": "B"}],
            steps=[{"id": "S1", "from": ["P1", "P2"], "conclusion": "C",
                    "warrant_formula": "(A & B) -> C", "warrant_declared": True}],
            conclusion={"formula": "C"},
        ))
        self.assertTrue(r["steps"][0]["valid"])
        self.assertTrue(r["final_valid"])
        self.assertEqual(r["unstated_rules"], 0)

    def test_unstated_rule_is_flagged_and_admission_restores_validity(self):
        r = checker.check_paper(mk(
            premises=[{"id": "P1", "formula": "A"}, {"id": "P2", "formula": "B"}],
            steps=[{"id": "S1", "from": ["P1", "P2"], "conclusion": "C",
                    "warrant_formula": "(A & B) -> C", "warrant_declared": False}],
            conclusion={"formula": "C"},
        ))
        self.assertFalse(r["steps"][0]["valid"])
        self.assertIsNotNone(r["steps"][0]["missing_rule"])
        self.assertTrue(r["steps"][0]["missing_rule"]["sufficient"])
        self.assertFalse(r["final_valid"])
        self.assertTrue(r["admitted_valid"])
        self.assertEqual(r["unstated_rules"], 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
