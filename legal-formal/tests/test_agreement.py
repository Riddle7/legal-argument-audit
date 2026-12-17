#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""agreement.py 的回归：单元按原文跨度配对，原子经引文对齐后比公式，结论级判断是主指标。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import agreement  # noqa: E402

TEXT = ("甲说，使用性盗窃是暂时使用他人财物而不以所有意思取得。"
        "乙说，该当盗窃罪构成要件的行为可罚。"
        "丙说，使用性盗窃该当盗窃罪构成要件，这一点没有争议。"
        "丁说，所以使用性盗窃可罚。"
        "戊说，有学者主张价值取得论。"
        "己说，价值取得论无法说明财物返还。")


def prem(i, f, s, q, bin_="stated", boundary="mixed"):
    return {"id": i, "formula": f, "sort": s, "bin": bin_, "quote": q, "boundary": boundary,
            "source": {"type": "self", "ref": ""}}


def doc_a(src):
    return {
        "schema": "lfa/2", "citekey": "a", "title": "t", "source_file": src,
        "theorem": {"formula": "A3", "sort": "N", "quote": "丁说，所以使用性盗窃可罚。"},
        "declared_stance": {"label": "l", "quote": "丁说，所以使用性盗窃可罚。"},
        "atoms": [{"id": "A1", "label": "使用性盗窃该当盗窃罪构成要件", "sort": "F"},
                  {"id": "A3", "label": "使用性盗窃可罚", "sort": "N"},
                  {"id": "D1", "label": "价值可独立成为对象", "sort": "F"},
                  {"id": "C1", "label": "价值取得论", "sort": "N"}],
        "premises": [prem("P1", "A1 -> A3", "N", "乙说，该当盗窃罪构成要件的行为可罚。"),
                     prem("P2", "A1", "F", "丙说，使用性盗窃该当盗窃罪构成要件，这一点没有争议。"),
                     prem("P3", "~D1", "F", "己说，价值取得论无法说明财物返还。")],
        "gaps": [],
        "steps": [{"id": "S1", "rule": "mp", "from": ["P1", "P2"], "conclusion": "A3",
                   "quote": "丁说，所以使用性盗窃可罚。"}],
        "rivals": [{"id": "R1", "label": "价值取得论", "conclusion": "C1", "premises": ["D1"],
                    "attacks": [{"target": "T", "type": "rebut"}], "steel_man": "s",
                    "quote": "戊说，有学者主张价值取得论。"}],
        "objections": [{"id": "O1", "label": "无法说明返还", "target": "R1", "type": "undermine",
                        "conclusion": "~D1", "premises": ["P3"], "support": "argued",
                        "quote": "己说，价值取得论无法说明财物返还。"}],
        "criteria": [], "candidates": [], "selection": {},
        "not_encoded": ["无"], "confidence": "high", "notes": "",
    }


def doc_b(src):
    """与 A 同一篇论文的另一次编码：原子重新编号、前提换序、引文取同一句的不同切法。"""
    d = doc_a(src)
    d["citekey"] = "b"
    ren = {"A1": "A5", "A3": "A7", "D1": "D2", "C1": "C2"}
    for a in d["atoms"]:
        a["id"] = ren[a["id"]]
    d["theorem"]["formula"] = "A7"
    d["premises"] = [prem("P1", "A5", "F", "使用性盗窃该当盗窃罪构成要件"),
                     prem("P2", "A5 -> A7", "N", "乙说，该当盗窃罪构成要件的行为可罚。"),
                     prem("P3", "~D2", "F", "己说，价值取得论无法说明财物返还。")]
    d["steps"][0].update(**{"from": ["P2", "P1"], "conclusion": "A7"})
    d["rivals"][0].update(conclusion="C2", premises=["D2"])
    d["objections"][0]["conclusion"] = "~D2"
    return d


class TestSpanMatch(unittest.TestCase):
    def test_identical_and_disjoint(self):
        sa = {"P1": (0, 10), "P2": (20, 30), "P3": (50, 60)}
        sb = {"P1": (0, 10), "P2": (28, 38), "P9": (100, 110)}
        m = agreement.match_spans(sa, sb)
        self.assertEqual([(a, b) for a, b, _ in m], [("P1", "P1")])

    def test_containment_needs_a_minimum_length(self):
        self.assertEqual(agreement.match_spans({"P1": (0, 60)}, {"P1": (0, 8)}), [])       # 太短，不算同一处
        m = agreement.match_spans({"P1": (0, 60)}, {"P1": (0, 24)})
        self.assertEqual([(a, b) for a, b, _ in m], [("P1", "P1")])

    def test_greedy_takes_the_best_pair_first(self):
        sa = {"P1": (0, 10), "P2": (20, 30)}
        sb = {"X": (20, 30), "Y": (0, 6)}
        m = agreement.match_spans(sa, sb)
        self.assertEqual([(a, b) for a, b, _ in m], [("P2", "X"), ("P1", "Y")])


class TestCompare(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.tmp = tempfile.TemporaryDirectory()
        self.src = Path(self.tmp.name) / "全文.fulltext.md"
        self.src.write_text(TEXT, encoding="utf-8")
        self.a = doc_a(str(self.src))
        self.b = doc_b(str(self.src))

    def tearDown(self):
        self.tmp.cleanup()

    def test_units_match_across_renumbering_and_reordering(self):
        r = agreement.compare(self.a, self.b)
        self.assertEqual(r["units"]["premise"]["matched"], 3)
        self.assertEqual(r["units"]["premise"]["f1"], 1.0)
        self.assertEqual(r["units"]["step"]["matched"], 1)
        self.assertEqual(r["units"]["rival"]["matched"], 1)
        self.assertEqual(r["units"]["objection"]["matched"], 1)
        self.assertEqual(r["unmatched"], {"a": [], "b": []})

    def test_formulas_agree_after_atom_alignment(self):
        r = agreement.compare(self.a, self.b)
        self.assertEqual(r["attrs"]["premise_formula"], {"agree": 3, "comparable": 3})
        self.assertEqual(r["attrs"]["step_conclusion"], {"agree": 1, "comparable": 1})

    def test_polarity_mismatch_is_reported(self):
        self.b["premises"][0]["formula"] = "~A5"
        r = agreement.compare(self.a, self.b)
        self.assertEqual(r["attrs"]["premise_formula"], {"agree": 2, "comparable": 3})

    def test_rule_disagreement_is_reported(self):
        self.b["steps"][0]["rule"] = "subs"
        r = agreement.compare(self.a, self.b)
        self.assertEqual(r["attrs"]["step_rule"], {"agree": 0, "comparable": 1})

    def test_extra_premise_lowers_recall(self):
        self.b["atoms"].insert(0, {"id": "A9", "label": "使用性盗窃是暂时使用", "sort": "F"})
        self.b["premises"].append(prem("P4", "A9", "F", "甲说，使用性盗窃是暂时使用他人财物而不以所有意思取得。"))
        r = agreement.compare(self.a, self.b)
        self.assertEqual(r["units"]["premise"]["matched"], 3)
        self.assertEqual(r["units"]["premise"]["f1"], 0.857)
        self.assertEqual(len(r["unmatched"]["b"]), 1)

    def test_conclusion_level_agrees_for_equivalent_encodings(self):
        r = agreement.compare(self.a, self.b)
        self.assertTrue(r["conclusion"]["status"]["same"])
        self.assertTrue(r["conclusion"]["proved"]["same"])
        self.assertTrue(r["conclusion"]["undefeated_rivals"]["same"])
        self.assertTrue(r["conclusion"]["necessary_gaps"]["same"])
        self.assertTrue(r["conclusion_all_same"])

    def test_conclusion_level_detects_a_real_difference(self):
        self.b["objections"] = []            # 漏了反驳：对手变成「未回应」
        r = agreement.compare(self.a, self.b)
        self.assertFalse(r["conclusion"]["undefeated_rivals"]["same"])
        self.assertFalse(r["conclusion"]["author_accepted"]["same"])
        self.assertFalse(r["conclusion_all_same"])

    def test_gap_changes_status_and_necessary_gap_band(self):
        self.b["atoms"].insert(0, {"id": "A2", "label": "该当构成要件的行为可罚", "sort": "F"})
        self.b["premises"][1].update(formula="A5 -> A2", sort="F")
        self.b["gaps"] = [{"id": "G1", "formula": "A2 -> A7", "sort": "N", "kind": "rule", "reason": "r"}]
        self.b["steps"] = [
            {"id": "S1", "rule": "hs", "from": ["P2", "G1"], "conclusion": "A5 -> A7",
             "quote": "丁说，所以使用性盗窃可罚。"},
            {"id": "S2", "rule": "mp", "from": ["S1", "P1"], "conclusion": "A7",
             "quote": "丁说，所以使用性盗窃可罚。"}]
        r = agreement.compare(self.a, self.b)
        self.assertFalse(r["conclusion"]["status"]["same"])
        self.assertFalse(r["conclusion"]["necessary_gaps"]["same"])

    def test_invalid_encoding_is_flagged_not_hidden(self):
        self.b["steps"][0]["rule"] = "nope"
        r = agreement.compare(self.a, self.b)
        self.assertEqual(r["invalid"], ["b"])
        self.assertFalse(r["conclusion_all_same"])

    def test_criteria_match_by_head_term_before_colon(self):
        self.a["criteria"] = [{"id": "K1", "label": "说明力：能融贯解释我国实在法秩序的核心特征", "quote": "q"}]
        self.a["candidates"] = [{"id": "C1", "label": "甲说", "thesis": "t",
                                 "cells": {"K1": {"meets": True, "support": "argued", "quote": "q"}}}]
        self.b["criteria"] = [{"id": "K2", "label": "说明力: 能融贯解释实在法", "quote": "q"}]
        self.b["candidates"] = [{"id": "C2", "label": "甲说", "thesis": "t",
                                 "cells": {"K2": {"meets": False, "support": "argued", "quote": "q"}}}]
        r = agreement.compare(self.a, self.b)
        self.assertEqual(r["units"]["criterion"]["matched"], 1)
        self.assertEqual(r["attrs"]["matrix_meets"], {"agree": 0, "comparable": 1})


class TestKappa(unittest.TestCase):
    def test_perfect_and_chance(self):
        self.assertEqual(agreement.kappa([("x", "x")] * 5), (1.0, 5, 1.0))
        k, n, po = agreement.kappa([("x", "x"), ("x", "y"), ("y", "x"), ("y", "y")])
        self.assertEqual((n, po), (4, 0.5))
        self.assertAlmostEqual(k, 0.0)

    def test_constant_marginals(self):
        self.assertEqual(agreement.kappa([("x", "x"), ("x", "x")]), (1.0, 2, 1.0))
        self.assertEqual(agreement.kappa([("x", "y"), ("x", "y")]), (0.0, 2, 0.0))

    def test_empty(self):
        self.assertEqual(agreement.kappa([]), (None, 0, None))


class TestReport(unittest.TestCase):
    def test_report_names_numbers_and_disagreements(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "全文.fulltext.md"
            src.write_text(TEXT, encoding="utf-8")
            a, b = doc_a(str(src)), doc_b(str(src))
            b["objections"] = []
            res = agreement.compare_set({"甲篇": (a, b)})
            txt = agreement.report(res)
        self.assertIn("结论级", txt)
        self.assertIn("κ", txt)
        self.assertIn("甲篇", txt)
        self.assertIn("未被击败的对手", txt)
        self.assertEqual(res["overall"]["n"], 4)          # 四个结论级维度
        self.assertEqual(res["all_same"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
