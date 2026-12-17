#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""分析引擎 engine.py 的回归：机器证明必须过内核、必要缺口、承重前提、稳定性、论辩层。"""
import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import engine  # noqa: E402
import kernel  # noqa: E402
from test_kernel import base, category_doc, prem, term_base  # noqa: E402

PROVED = ("PROVED", "PROVED_WITH_GAPS", "DEFENSIBLE")


class TestMachineProof(unittest.TestCase):
    def test_machine_finds_missing_step(self):
        d = base()
        d["steps"] = []
        r = engine.analyze(d)
        self.assertEqual(r["status"], "UNPROVED")
        self.assertTrue(r["machine"]["proved"])
        self.assertTrue(r["machine"]["verified"])
        self.assertEqual(len(r["machine"]["steps"]), 1)
        self.assertEqual(r["machine"]["steps"][0]["rule"], "mp")

    def test_forged_machine_proof_is_rejected_by_kernel(self):
        d = base()
        d["steps"] = []
        steps = copy.deepcopy(engine.machine_proof(d)["steps"])
        steps[-1]["conclusion"] = "A1"
        self.assertFalse(engine.verify_machine(d, steps)["verified"])

    def test_machine_chain(self):
        d = base()
        d["atoms"] = [{"id": "A1", "label": "数额较大", "sort": "F"},
                      {"id": "A2", "label": "该当构成要件", "sort": "N"},
                      {"id": "A3", "label": "可罚", "sort": "N"}]
        d["premises"] = [prem("P1", "A1 -> A2", "N"), prem("P2", "A2 -> A3", "N", "standing", "formal", "《刑法》第264条", "statute"), prem("P3", "A1", "F")]
        d["steps"] = []
        m = engine.machine_proof(d)
        self.assertTrue(m["proved"])
        self.assertTrue(m["verified"])
        self.assertEqual(len(m["steps"]), 2)
        self.assertEqual({s["rule"] for s in m["steps"]}, {"mp"})

    def test_machine_uses_gaps_but_flags_them(self):
        d = base()
        d["premises"] = d["premises"][1:]
        d["gaps"] = [{"id": "G1", "formula": "A1 -> A3", "sort": "N", "kind": "rule", "reason": "原文未写"}]
        d["steps"] = []
        m = engine.machine_proof(d)
        self.assertTrue(m["proved"])
        self.assertEqual(m["gaps_used"], ["G1"])

    def test_machine_term_rules(self):
        d = term_base()
        d["steps"] = []
        m = engine.machine_proof(d)
        self.assertTrue(m["proved"], m)
        self.assertTrue(m["verified"])
        self.assertEqual({s["rule"] for s in m["steps"]}, {"trans_eq", "def_sub"})

    def test_machine_category_membership_rule(self):
        d = category_doc()
        d["steps"] = []
        m = engine.machine_proof(d)
        self.assertTrue(m["proved"], m)
        self.assertTrue(m["verified"])
        self.assertEqual({s["rule"] for s in m["steps"]}, {"category_membership"})

    def test_machine_does_not_use_conclusion_free_schemes(self):
        d = base()
        d["atoms"] = [{"id": "A1", "label": "规范目的", "sort": "V"},
                      {"id": "A2", "label": "关联命题", "sort": "V"},
                      {"id": "A3", "label": "应采某解释", "sort": "V"}]
        d["premises"] = [prem("P1", "A1", "V"), prem("P2", "A2", "V")]
        d["steps"] = []
        self.assertFalse(engine.machine_proof(d)["proved"])

    def test_disproved_when_negation_derivable(self):
        d = base()
        d["atoms"].append({"id": "A4", "label": "x", "sort": "F"})
        d["premises"].append(prem("P3", "A4 -> ~A3", "N"))
        d["premises"].append(prem("P4", "A4", "F"))
        r = engine.analyze(d)
        self.assertTrue(r["disproved"])
        self.assertEqual(r["status"], "PROVED")


class TestNecessaryGaps(unittest.TestCase):
    def with_gap(self):
        d = base()
        d["premises"] = d["premises"][1:]
        d["gaps"] = [{"id": "G1", "formula": "A1 -> A3", "sort": "N", "kind": "rule", "reason": "原文未写"}]
        d["steps"] = [{"id": "S1", "rule": "mp", "from": ["G1", "P2"], "conclusion": "A3", "quote": "q"}]
        return d

    def test_necessary_gap(self):
        r = engine.analyze(self.with_gap())
        self.assertEqual(r["status"], "PROVED_WITH_GAPS")
        self.assertEqual(r["necessary_gaps"], ["G1"])

    def test_redundant_gap_not_necessary(self):
        d = self.with_gap()
        d["atoms"].append({"id": "A4", "label": "数额较大", "sort": "F"})
        d["gaps"].append({"id": "G2", "formula": "(A1 & A4) -> A3", "sort": "N", "kind": "rule", "reason": "原文未写"})
        d["premises"].append(prem("P4", "A4", "F"))
        d["steps"].append({"id": "S2", "rule": "mp", "from": ["G2", "P2", "P4"], "conclusion": "A3", "quote": "q"})
        r = engine.analyze(d)
        self.assertEqual(r["necessary_gaps"], [])
        self.assertEqual(sorted(r["minimal_gap_sets"][0]), ["G1"])


class TestLoadBearing(unittest.TestCase):
    def test_both_premises_load_bearing(self):
        r = engine.analyze(base())
        self.assertTrue(all(a["load_bearing"] for a in r["axioms"]))

    def test_alternative_path_makes_premises_redundant(self):
        d = base()
        d["atoms"].append({"id": "A4", "label": "数额较大", "sort": "F"})
        d["premises"] += [prem("P3", "A4 -> A3", "N", "standing", "formal", "《刑法》第264条", "statute"), prem("P4", "A4", "F")]
        d["steps"].append({"id": "S2", "rule": "subs", "from": ["P3", "P4"], "conclusion": "A3", "quote": "q"})
        r = engine.analyze(d)
        self.assertTrue(all(not a["load_bearing"] for a in r["axioms"]))

    def test_axioms_list_bins_and_boundary(self):
        r = engine.analyze(base())
        self.assertEqual([a["bin"] for a in r["axioms"]], ["standing", "stated"])
        self.assertEqual(r["load_bearing_normative"], ["P1"])


class TestStability(unittest.TestCase):
    def test_status_invariant(self):
        d = base()
        d["premises"].append(prem("P3", "A1 -> A3", "N", "standing", "formal", "《刑法》第264条", "statute"))
        r = engine.analyze(d)
        self.assertEqual(r["status"], "PROVED")
        self.assertEqual(r["stability"]["failed"], [])
        self.assertGreaterEqual(r["stability"]["variants"], 4)

    def test_rename_keeps_kernel_report_equivalent(self):
        d = base()
        d["atoms"].append({"id": "A4", "label": "其他", "sort": "F"})
        k0 = kernel.check(d)
        names = []
        for v in engine.stability_variants(d):
            names.append(v["name"])
            self.assertEqual(kernel.check(v["doc"])["status"], k0["status"], v["name"])
        self.assertIn("atom-rename", names)
        self.assertIn("merge-duplicates", names)


class TestCounterModel(unittest.TestCase):
    def test_countermodel_when_not_entailed(self):
        d = base()
        d["premises"] = d["premises"][:1]
        d["steps"] = []
        r = engine.analyze(d)
        self.assertFalse(r["semantic"]["entailed"])
        self.assertIsNotNone(r["countermodel"])
        self.assertTrue(any("该当盗窃罪构成要件" in c and "假" in c for c in r["countermodel"]))

    def test_no_countermodel_when_entailed(self):
        d = base()
        d["steps"] = []
        r = engine.analyze(d)
        self.assertTrue(r["semantic"]["entailed"])
        self.assertIsNone(r["countermodel"])


def rival_doc(obj_support="argued", with_objection=True, verified=None):
    d = base()
    d["atoms"] += [{"id": "D1", "label": "价值可独立成为对象", "sort": "F"},
                   {"id": "C1", "label": "价值取得论", "sort": "N"},
                   {"id": "A9", "label": "可被单独占有", "sort": "F"}]
    d["premises"] += [prem("P3", "D1 -> A9", "F", boundary="formal"), prem("P4", "~A9", "F", boundary="formal")]
    d["rivals"] = [{"id": "R1", "label": "价值取得论", "conclusion": "C1", "premises": ["D1"],
                    "attacks": [{"target": "T", "type": "rebut"}], "steel_man": "s", "quote": "q"}]
    if with_objection:
        ob = {"id": "O1", "target": "R1", "type": "undermine", "conclusion": "~D1",
              "support": obj_support, "quote": "q"}
        if verified is not None:
            ob.update(premises=["P3", "P4"], rule="mt" if verified else "mp")
        d["objections"] = [ob]
    return d


class TestDebate(unittest.TestCase):
    def test_argued_objection_without_premises_is_weak(self):
        """标了「有展开」却什么都没给：报告说未经核验，引擎也不能把它当强论证。"""
        r = engine.analyze(rival_doc())
        deb = r["debate"]
        self.assertFalse(deb["author_accepted"])
        self.assertEqual(deb["undefeated_rivals"], ["R1"])
        self.assertEqual(deb["asserted_only_rivals"], ["R1"])

    def test_stated_conclusion_objection_reinstates_author(self):
        d = rival_doc()
        d["premises"].append(prem("P5", "~D1", "F", boundary="formal"))
        d["objections"][0].update(premises=["P5"])
        deb = engine.analyze(d)["debate"]
        self.assertTrue(deb["author_accepted"])
        self.assertEqual(deb["unanswered_rivals"], [])
        self.assertEqual(deb["unverified_defeats"], ["R1"])

    def test_asserted_objection_does_not_defeat_strong_rival(self):
        r = engine.analyze(rival_doc(obj_support="asserted"))
        deb = r["debate"]
        self.assertFalse(deb["author_accepted"])
        self.assertEqual(deb["undefeated_rivals"], ["R1"])
        self.assertEqual(deb["asserted_only_rivals"], ["R1"])

    def test_unanswered_rival(self):
        r = engine.analyze(rival_doc(with_objection=False))
        self.assertEqual(r["debate"]["unanswered_rivals"], ["R1"])
        self.assertFalse(r["debate"]["author_accepted"])

    def test_unverified_objection_counts_as_weak(self):
        r = engine.analyze(rival_doc(verified=False))
        self.assertEqual(r["debate"]["asserted_only_rivals"], ["R1"])
        self.assertFalse(r["debate"]["author_accepted"])

    def test_verified_objection_counts_as_strong(self):
        r = engine.analyze(rival_doc(verified=True))
        self.assertTrue(r["debate"]["author_accepted"])

    def test_no_rivals(self):
        r = engine.analyze(base())
        self.assertIsNone(r["debate"])

    def test_stated_only_objection_is_strong_but_flagged(self):
        """结论句出自论文、展开未编码的反驳：仍按有展开计，但这个「击败」要标成未经核验。"""
        d = rival_doc()
        d["premises"].append(prem("P5", "~D1", "F", boundary="formal"))
        d["objections"][0].update(premises=["P5"])
        r = engine.analyze(d)
        self.assertTrue(r["debate"]["author_accepted"])
        self.assertEqual(r["debate"]["unverified_defeats"], ["R1"])

    def test_rule_verified_objection_is_not_flagged_unverified(self):
        r = engine.analyze(rival_doc(verified=True))
        self.assertEqual(r["debate"]["unverified_defeats"], [])

    def test_objection_with_open_hard_cq_is_weak(self):
        d = rival_doc()
        d["premises"].append(prem("P6", "A9 | ~A9", "F", boundary="boundary"))
        d["objections"][0].update(rule="analogy", premises=["P3", "P6", "P4"],
                                  cq={"in_malam_partem": {"status": "open"}})
        r = engine.analyze(d)
        self.assertTrue(r["kernel"]["encoding_ok"], r["kernel"]["errors"])
        self.assertFalse(r["debate"]["author_accepted"])

    def test_top_gap_is_reported(self):
        """通向结论的那一步自己用了缺口：这比缺口藏在支线里严重，要单独报出来。"""
        d = base()
        d["premises"] = d["premises"][1:]
        d["gaps"] = [{"id": "G1", "formula": "A1 -> A3", "sort": "N", "kind": "rule", "reason": "原文未写"}]
        d["steps"] = [{"id": "S1", "rule": "mp", "from": ["G1", "P2"], "conclusion": "A3", "quote": "q"}]
        self.assertEqual(engine.analyze(d)["top_gaps"], ["G1"])


class TestMatrix(unittest.TestCase):
    def test_winner_blank_cell_is_missing_not_failing(self):
        """胜出者留空的格是「未评估」，不是「不满足」，更不能据此报双重标准。"""
        d = base()
        d["criteria"] = [{"id": "K1", "label": "K1", "quote": "q"}, {"id": "K2", "label": "K2", "quote": "q"}]
        d["candidates"] = [
            {"id": "C1", "label": "C1", "cells": {
                "K1": {"meets": False, "support": "argued", "quote": "x"},
                "K2": {"meets": False, "support": "argued", "quote": "x"}}},
            {"id": "C2", "label": "C2", "cells": {"K1": {"meets": True, "support": "argued", "quote": "y"}}}]
        d["selection"] = {"winner": "C2", "rule": "...", "declared": True}
        m = engine.check_matrix(d)
        self.assertEqual(m["winner_missing"], ["K2"])
        self.assertEqual(m["winner_fails"], [])
        self.assertEqual(m["double_standard"], [])

    def test_rival_attacking_a_premise_need_not_be_a_candidate(self):
        """只攻击某条前提的对手没有给出替代答案，不必出现在候选矩阵里。"""
        d = rival_doc()
        d["criteria"] = [{"id": "K1", "label": "K1", "quote": "q"}]
        d["candidates"] = [{"id": "C9", "label": "作者方案", "cells": {"K1": {"meets": True, "support": "argued"}}}]
        d["selection"] = {"winner": "C9", "rule": "r", "declared": True}
        d["rivals"][0]["attacks"] = [{"target": "P3", "type": "undermine"}]
        self.assertEqual(engine.analyze(d)["candidate_rival_mismatch"], [])
        d["rivals"][0]["attacks"] = [{"target": "T", "type": "rebut"}]
        self.assertEqual(engine.analyze(d)["candidate_rival_mismatch"], ["C1"])

    def test_flags_unargued_winner_and_missing_rule(self):
        d = base()
        d["criteria"] = [{"id": "K1", "label": "K1", "quote": "q"}, {"id": "K2", "label": "K2", "quote": "q"}]
        d["candidates"] = [
            {"id": "C1", "label": "C1", "cells": {
                "K1": {"meets": False, "support": "argued", "quote": "x"},
                "K2": {"meets": False, "support": "argued", "quote": "x"}}},
            {"id": "C2", "label": "C2", "cells": {
                "K1": {"meets": True, "support": "asserted", "reason": "a"},
                "K2": {"meets": True, "support": "asserted", "reason": "b"}}},
            {"id": "C3", "label": "C3", "cells": {
                "K1": {"meets": False, "support": "asserted", "quote": "x"},
                "K2": {"meets": False, "support": "asserted", "quote": "x"}}}]
        d["selection"] = {"winner": "C2", "rule": "...", "declared": False}
        m = engine.check_matrix(d)
        self.assertEqual(m["winner_unargued"], ["K1", "K2"])
        self.assertEqual(m["unsupported"], ["C3×K1", "C3×K2"])
        self.assertTrue(m["rule_missing"])
        self.assertFalse(m["underdetermined"])

    def test_flags_double_standard(self):
        d = base()
        d["criteria"] = [{"id": "K1", "label": "K1", "quote": "q"}]
        d["candidates"] = [
            {"id": "C1", "label": "C1", "cells": {"K1": {"meets": False, "support": "argued", "quote": "x"}}},
            {"id": "C2", "label": "C2", "cells": {"K1": {"meets": False, "support": "asserted", "quote": "x"}}}]
        d["selection"] = {"winner": "C2", "rule": "...", "declared": True}
        m = engine.check_matrix(d)
        self.assertEqual(m["winner_fails"], ["K1"])
        self.assertEqual(m["double_standard"], ["K1"])


class TestGrounded(unittest.TestCase):
    def test_reinstatement(self):
        g = engine.af_grounded(["T", "R", "O"], {("R", "T"), ("O", "R")})
        self.assertEqual(g, {"T", "O"})

    def test_mutual_attack_not_grounded(self):
        g = engine.af_grounded(["A", "B"], {("A", "B"), ("B", "A")})
        self.assertEqual(g, set())
        self.assertEqual(engine.af_cycles(["A", "B"], {("A", "B"), ("B", "A")}), ["A", "B"])

    def test_preferred(self):
        p = engine.af_preferred(["A", "B"], {("A", "B"), ("B", "A")})
        self.assertEqual(sorted(len(x) for x in p), [1, 1])


if __name__ == "__main__":
    unittest.main(verbosity=2)
