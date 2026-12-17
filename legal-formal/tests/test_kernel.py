#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""可信内核 kernel.py 的回归：合法证明被接受，伪造/不合规的证明项一律被拒。"""
import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import kernel  # noqa: E402


def prem(i, f, s, bin_="stated", boundary="mixed", ref="", typ="self"):
    return {"id": i, "formula": f, "sort": s, "bin": bin_, "source": {"type": typ, "ref": ref},
            "quote": "q", "boundary": boundary}


def base():
    return {
        "schema": "lfa/2", "citekey": "t", "title": "测试", "source_file": "x.md",
        "theorem": {"formula": "A3", "sort": "N", "quote": "q"},
        "declared_stance": {"label": "l", "quote": "q"},
        "atoms": [
            {"id": "A1", "label": "使用性盗窃该当盗窃罪构成要件", "sort": "F"},
            {"id": "A3", "label": "使用性盗窃可罚", "sort": "N"},
        ],
        "premises": [
            prem("P1", "A1 -> A3", "N", "standing", "formal", "《刑法》第264条", "statute"),
            prem("P2", "A1", "F"),
        ],
        "gaps": [],
        "steps": [{"id": "S1", "rule": "subs", "from": ["P1", "P2"], "conclusion": "A3", "quote": "q"}],
        "rivals": [], "objections": [], "criteria": [], "candidates": [],
        "selection": {},
        "not_encoded": ["无"], "confidence": "high", "notes": "",
    }


def codes(r):
    return [e["code"] for e in r["errors"]]


def wcodes(r):
    return [w["code"] for w in r["warnings"]]


class TestValidProof(unittest.TestCase):
    def test_valid_proof_is_proved(self):
        r = kernel.check(base())
        self.assertTrue(r["ok"], r["errors"])
        self.assertEqual(r["status"], "PROVED")
        self.assertEqual(r["closure"]["premises"], ["P1", "P2"])
        self.assertEqual(r["closure"]["steps"], ["S1"])
        self.assertEqual(r["steps"][0]["roles"], ["P1", "P2"])

    def test_mp_also_accepts_normative_major(self):
        d = base()
        d["steps"][0]["rule"] = "mp"
        self.assertEqual(kernel.check(d)["status"], "PROVED")

    def test_from_order_does_not_matter(self):
        d = base()
        d["steps"][0]["from"] = ["P2", "P1"]
        r = kernel.check(d)
        self.assertTrue(r["ok"], r["errors"])
        self.assertEqual(r["steps"][0]["roles"], ["P1", "P2"])

    def test_split_antecedent(self):
        d = base()
        d["atoms"].insert(1, {"id": "A2", "label": "数额较大", "sort": "F"})
        d["premises"][0]["formula"] = "(A1 & A2) -> A3"
        d["premises"].append(prem("P3", "A2", "F"))
        d["steps"][0].update(rule="mp", **{"from": ["P2", "P3", "P1"]})
        r = kernel.check(d)
        self.assertTrue(r["ok"], r["errors"])
        self.assertEqual(r["status"], "PROVED")
        self.assertEqual(r["steps"][0]["roles"], ["P1", "P2", "P3"])

    def test_or_addition_accepts_either_side(self):
        d = base()
        d["atoms"] += [{"id": "A4", "label": "侵占", "sort": "F"}]
        d["theorem"] = {"formula": "A4 | A3", "sort": "N", "quote": "q"}
        d["steps"] = [{"id": "S1", "rule": "subs", "from": ["P1", "P2"], "conclusion": "A3", "quote": "q"},
                      {"id": "S2", "rule": "or_i", "from": ["S1"], "conclusion": "A4 | A3", "quote": "q"}]
        self.assertEqual(kernel.check(d)["status"], "PROVED")


class TestForgedProofsRejected(unittest.TestCase):
    def test_compound_theorem_sort_is_the_highest_limb(self):
        """「实然 ∧ 应然」的定理排序取各肢里最高的，保证两位编码者标得一致。"""
        d = base()
        d["atoms"].append({"id": "A5", "label": "应然上不是后置法", "sort": "V"})
        d["theorem"]["formula"] = "A3 & A5"
        d["theorem"]["sort"] = "V"
        self.assertIn("SORT_MISMATCH", codes(kernel.check(d)))        # A3 是规范命题，最高肢不是 V
        d["theorem"]["sort"] = "N"
        self.assertNotIn("SORT_MISMATCH", codes(kernel.check(d)))

    def test_negation_equivalences(self):
        """双重否定、德摩根律、否定联言分解：有效推理，初版规则库漏了，论文里又常用。"""
        def doc(premises, rule, conclusion):
            d = base()
            d["atoms"] = [{"id": "A1", "label": "甲", "sort": "F"}, {"id": "A2", "label": "乙", "sort": "F"}]
            d["premises"] = premises
            d["theorem"].update(formula=conclusion, sort="F")
            d["steps"] = [{"id": "S1", "rule": rule, "from": [p["id"] for p in premises],
                           "conclusion": conclusion, "quote": "q"}]
            return d
        r = kernel.check(doc([prem("P1", "~~A1", "F")], "dn", "A1"))
        self.assertEqual(r["status"], "PROVED", r["errors"])
        r = kernel.check(doc([prem("P1", "~A1", "F"), prem("P2", "~A2", "F")], "de_morgan_and", "~(A1 & A2)"))
        self.assertEqual(r["status"], "PROVED", r["errors"])
        r = kernel.check(doc([prem("P1", "~(A1 & A2)", "F"), prem("P2", "A1", "F")], "not_and_elim", "~A2"))
        self.assertEqual(r["status"], "PROVED", r["errors"])
        r = kernel.check(doc([prem("P1", "~(A1 & A2)", "F"), prem("P2", "A1", "F")], "not_and_elim", "A2"))
        self.assertEqual(r["status"], "REJECTED")        # 换了结论就是伪造

    def test_unknown_rule_suggests_closest_name(self):
        d = base()
        d["steps"][0]["rule"] = "modusponens"
        r = kernel.check(d)
        self.assertIn("mp", r["errors"][0]["msg"])

    def test_unknown_rule(self):
        d = base()
        d["steps"][0]["rule"] = "modus_tollens"
        r = kernel.check(d)
        self.assertIn("UNKNOWN_RULE", codes(r))
        self.assertEqual([e["scope"] for e in r["errors"]], ["encoding"])
        self.assertEqual(r["status"], "INVALID")
        self.assertFalse(r["encoding_ok"])
        self.assertIn("mt", r["errors"][0]["msg"])

    def test_wrong_rule_lists_applicable_rules(self):
        d = base()
        d["steps"][0]["rule"] = "mt"
        r = kernel.check(d)
        self.assertIn("RULE_MISMATCH", codes(r))
        self.assertEqual(r["status"], "REJECTED")
        e = r["errors"][0]
        self.assertIn("subs", e["msg"] + e.get("hint", ""))

    def test_swapped_conclusion(self):
        d = base()
        d["atoms"].append({"id": "A4", "label": "使用性盗窃不可罚", "sort": "N"})
        d["steps"][0]["conclusion"] = "A4"
        self.assertIn("RULE_MISMATCH", codes(kernel.check(d)))

    def test_affirming_consequent(self):
        d = base()
        d["steps"].append({"id": "S2", "rule": "mp", "from": ["P1", "S1"], "conclusion": "A1", "quote": "q"})
        r = kernel.check(d)
        self.assertIn("RULE_MISMATCH", codes(r))
        self.assertIn("affirming_consequent", r["errors"][0].get("hint", ""))

    def test_denying_antecedent(self):
        d = base()
        d["premises"][1]["formula"] = "~A1"
        d["steps"][0].update(rule="mp", conclusion="~A3")
        r = kernel.check(d)
        self.assertIn("RULE_MISMATCH", codes(r))
        self.assertIn("denying_antecedent", r["errors"][0].get("hint", ""))

    def test_a_contrario_needs_biconditional(self):
        d = base()
        d["premises"][1]["formula"] = "~A1"
        d["steps"][0].update(rule="a_contrario", conclusion="~A3")
        r = kernel.check(d)
        self.assertIn("RULE_MISMATCH", codes(r))
        self.assertIn("denying_antecedent", r["errors"][0].get("hint", ""))

    def test_a_contrario_accepted_with_closure_premise(self):
        d = base()
        d["premises"][0]["formula"] = "A1 <-> A3"
        d["premises"][1]["formula"] = "~A1"
        d["steps"][0].update(rule="a_contrario", conclusion="~A3")
        r = kernel.check(d)
        self.assertTrue(r["ok"], r["errors"])
        self.assertEqual(r["steps"][0]["defeasible"], False)

    def test_forward_reference(self):
        d = base()
        d["steps"].append({"id": "S2", "rule": "subs", "from": ["P1", "S3"], "conclusion": "A3", "quote": "q"})
        self.assertIn("BAD_REF", codes(kernel.check(d)))

    def test_meta_rule_cannot_prove(self):
        d = base()
        d["steps"][0]["rule"] = "lex_specialis"
        self.assertIn("META_RULE_IN_PROOF", codes(kernel.check(d)))

    def test_def_sub_rejects_negated_conclusion(self):
        """定义置换只能推出肯定式述谓：~A3 不能由「甲=乙」+「甲有属性p」证出。"""
        d = base()
        d["atoms"] = [
            {"id": "A1", "label": "甲=乙", "sort": "D", "identity": ["甲", "乙"]},
            {"id": "A2", "label": "甲有属性p", "sort": "E",
             "predication": {"subject": "甲", "predicate": "有属性p"}},
            {"id": "A3", "label": "乙有属性p", "sort": "E",
             "predication": {"subject": "乙", "predicate": "有属性p"}},
        ]
        d["theorem"] = {"formula": "~A3", "sort": "E", "quote": "q"}
        d["premises"] = [prem("P1", "A1", "D", "definitional", "boundary"),
                         prem("P2", "A2", "E")]
        d["steps"] = [{"id": "S1", "rule": "def_sub", "from": ["P1", "P2"],
                       "conclusion": "~A3", "quote": "q"}]
        r = kernel.check(d)
        self.assertIn("TERM_MISMATCH", codes(r))
        self.assertEqual(r["status"], "REJECTED")
        self.assertTrue(r["encoding_ok"])

    def test_composite_premise_sort_is_the_highest_limb(self):
        """顶层合取前提的排序取各肢最高：复合式不能靠「own=None」跳过排序检查，否则是—应当可被绕过。"""
        d = base()
        d["atoms"] = [
            {"id": "A1", "label": "甲事实", "sort": "F"},
            {"id": "A2", "label": "乙规范", "sort": "N"},
            {"id": "A3", "label": "丙事实", "sort": "F"},
        ]
        d["premises"] = [prem("P1", "A1", "F"),
                         prem("P2", "A2 & A3", "F")]       # 含规范肢却标 F
        d["theorem"] = {"formula": "A1 & (A2 & A3)", "sort": "N", "quote": "q"}
        d["steps"] = [{"id": "S1", "rule": "and_i", "from": ["P1", "P2"],
                       "conclusion": "A1 & (A2 & A3)", "quote": "q"}]
        r = kernel.check(d)
        self.assertIn("SORT_MISMATCH", codes(r))
        self.assertEqual(r["status"], "INVALID")

    def test_hard_cq_open_does_not_cascade_to_bad_ref(self):
        """证明层发现（硬 CQ 未回应）让步骤不可用，但下游引用它是证明层发现，不是编码层 BAD_REF。"""
        d = analogy()
        d["atoms"].append({"id": "A5", "label": "本案应否定处罚", "sort": "N"})
        d["theorem"] = {"formula": "A5", "sort": "N", "quote": "q"}
        d["premises"].append(prem("P4", "A4 -> A5", "N"))
        d["steps"].append({"id": "S2", "rule": "mp", "from": ["P4", "S1"],
                           "conclusion": "A5", "quote": "q"})
        r = kernel.check(d)
        self.assertIn("HARD_CQ_OPEN", codes(r))
        self.assertIn("BLOCKED_UPSTREAM", codes(r))
        self.assertNotIn("BAD_REF", codes(r))
        self.assertTrue(r["encoding_ok"])
        self.assertEqual(r["status"], "REJECTED")

    def test_gap_used_only_in_an_objection_is_not_unused(self):
        d = base()
        d["atoms"].append({"id": "A4", "label": "辅助事实", "sort": "F"})
        d["atoms"] += [{"id": "D1", "label": "对手前提", "sort": "F"},
                       {"id": "C1", "label": "对手主张", "sort": "N"}]
        d["gaps"] = [{"id": "G1", "formula": "A4", "sort": "F", "kind": "premise",
                      "reason": "原文未写"}]
        d["rivals"] = [{"id": "R1", "label": "对手", "conclusion": "C1", "premises": ["D1"],
                        "attacks": [{"target": "T", "type": "rebut"}],
                        "steel_man": "强版本", "quote": "q"}]
        d["objections"] = [{"id": "O1", "target": "R1", "type": "undermine",
                            "conclusion": "~D1", "premises": ["G1"],
                            "support": "asserted", "quote": "q"}]
        r = kernel.check(d)
        self.assertTrue(r["ok"], r["errors"])
        self.assertNotIn("GAP_UNUSED", wcodes(r))


class TestPremiseBins(unittest.TestCase):
    def test_missing_bin(self):
        d = base()
        del d["premises"][1]["bin"]
        self.assertIn("BIN_MISSING", codes(kernel.check(d)))

    def test_excess_bin(self):
        d = base()
        d["premises"][1]["bin"] = "assumed"
        self.assertIn("BIN_ILLEGAL", codes(kernel.check(d)))

    def test_stated_needs_quote(self):
        d = base()
        d["premises"][1]["quote"] = ""
        self.assertIn("QUOTE_MISSING", codes(kernel.check(d)))

    def test_standing_needs_ref(self):
        d = base()
        d["premises"][0]["source"] = {"type": "statute", "ref": ""}
        self.assertIn("SOURCE_REF_MISSING", codes(kernel.check(d)))

    def test_definitional_needs_sort_d(self):
        d = base()
        d["premises"][1]["bin"] = "definitional"
        self.assertIn("BIN_SORT_MISMATCH", codes(kernel.check(d)))

    def test_gap_must_not_carry_quote(self):
        d = base()
        d["premises"][0]["bin"] = "gap"
        self.assertIn("GAP_HAS_QUOTE", codes(kernel.check(d)))

    def test_gap_object_must_not_carry_quote(self):
        d = base()
        d["premises"] = d["premises"][1:]
        d["gaps"] = [{"id": "G1", "formula": "A1 -> A3", "sort": "N", "kind": "rule",
                      "reason": "原文未写", "quote": "q"}]
        d["steps"][0].update(rule="mp", **{"from": ["G1", "P2"]})
        r = kernel.check(d)
        self.assertIn("GAP_HAS_QUOTE", codes(r))
        self.assertEqual(r["status"], "INVALID")

    def test_gap_must_have_reason(self):
        d = base()
        d["premises"][0].update(bin="gap", quote="")
        d["premises"][0].pop("source", None)
        self.assertIn("GAP_REASON_MISSING", codes(kernel.check(d)))

    def test_gap_premise_is_a_sorry(self):
        d = base()
        d["premises"][0].update(bin="gap", quote="", reason="原文未写出这条规范")
        d["premises"][0].pop("source", None)
        r = kernel.check(d)
        self.assertTrue(r["ok"], r["errors"])
        self.assertEqual(r["status"], "PROVED_WITH_GAPS")
        self.assertEqual(r["closure"]["gaps"], ["P1"])

    def test_gap_object_is_a_sorry(self):
        d = base()
        d["premises"] = d["premises"][1:]
        d["gaps"] = [{"id": "G1", "formula": "A1 -> A3", "sort": "N", "kind": "rule", "reason": "原文未写"}]
        d["steps"][0]["from"] = ["G1", "P2"]
        r = kernel.check(d)
        self.assertTrue(r["ok"], r["errors"])
        self.assertEqual(r["status"], "PROVED_WITH_GAPS")
        self.assertEqual(r["closure"]["gaps"], ["G1"])

    def test_boundary_missing(self):
        d = base()
        del d["premises"][1]["boundary"]
        self.assertIn("BOUNDARY_MISSING", codes(kernel.check(d)))


class TestSorts(unittest.TestCase):
    def test_premise_sort_must_match_atom_sort(self):
        d = base()
        d["premises"][1]["sort"] = "N"
        self.assertIn("SORT_MISMATCH", codes(kernel.check(d)))

    def test_theorem_sort_must_match_atom(self):
        d = base()
        d["theorem"]["sort"] = "F"
        self.assertIn("SORT_MISMATCH", codes(kernel.check(d)))

    def test_is_ought_gap(self):
        d = base()
        d["premises"][0].update(sort="E", bin="stated", source={"type": "self", "ref": ""})
        d["steps"][0]["rule"] = "mp"
        self.assertIn("IS_OUGHT_GAP", codes(kernel.check(d)))

    def test_ought_is_gap_is_warning(self):
        d = base()
        d["atoms"][1]["sort"] = "F"
        d["theorem"]["sort"] = "F"
        d["atoms"][0]["sort"] = "V"
        d["premises"][1]["sort"] = "V"
        r = kernel.check(d)
        self.assertIn("OUGHT_IS_GAP", wcodes(r))

    def test_subs_requires_normative_major(self):
        d = base()
        d["premises"][0].update(sort="E", bin="stated", source={"type": "self", "ref": ""})
        self.assertIn("ROLE_SORT", codes(kernel.check(d)))

    def test_unknown_sort(self):
        d = base()
        d["premises"][1]["sort"] = "X"
        self.assertIn("SORT_ILLEGAL", codes(kernel.check(d)))

    def test_sort_missing(self):
        d = base()
        del d["premises"][1]["sort"]
        self.assertIn("SORT_MISSING", codes(kernel.check(d)))


def empirical(conclusion_sort="E"):
    """经验概括用到个案上：大前提排序 E。结论是经验命题时合法；是规范命题时触于是—应当检查。"""
    d = base()
    d["atoms"] = [{"id": "A1", "label": "使用他人财物", "sort": "F"},
                  {"id": "A3", "label": "通常造成财产损失", "sort": conclusion_sort}]
    d["theorem"] = {"formula": "A3", "sort": conclusion_sort, "quote": "q"}
    d["premises"][0].update(sort="E", bin="stated", source={"type": "self", "ref": ""})
    d["steps"][0]["rule"] = "subs_emp"
    return d


def analogy(cq=None, relevance_sort="V"):
    d = base()
    d["atoms"] = [
        {"id": "A1", "label": "两案在关键事实上相同", "sort": "F"},
        {"id": "A2", "label": "基础案适用规则R", "sort": "N"},
        {"id": "A3", "label": "相同点与规则R相关", "sort": relevance_sort},
        {"id": "A4", "label": "本案适用规则R", "sort": "N"}]
    d["theorem"] = {"formula": "A4", "sort": "N", "quote": "q"}
    d["premises"] = [prem("P1", "A1", "F"), prem("P2", "A2", "N"), prem("P3", "A3", relevance_sort)]
    d["steps"] = [{"id": "S1", "rule": "analogy", "from": ["P1", "P2", "P3"], "conclusion": "A4", "quote": "q"}]
    if cq:
        d["steps"][0]["cq"] = cq
    return d


class TestDefeasible(unittest.TestCase):
    def test_empirical_major_cannot_yield_normative_conclusion(self):
        self.assertIn("IS_OUGHT_GAP", codes(kernel.check(empirical(conclusion_sort="N"))))

    def test_unanswered_cq_is_open_goal_and_defensible(self):
        r = kernel.check(empirical())
        self.assertTrue(r["ok"], r["errors"])
        self.assertEqual(r["status"], "DEFENSIBLE")
        self.assertEqual({c["cq"] for c in r["open_cqs"]}, {"in_scope", "strength"})
        self.assertTrue(r["steps"][0]["defeasible"])

    def test_answered_cq_clears_warning(self):
        d = empirical()
        d["steps"][0]["cq"] = {"in_scope": {"status": "answered", "ref": "P2"},
                               "strength": {"status": "na", "note": "非量化概括"}}
        r = kernel.check(d)
        self.assertEqual(r["open_cqs"], [])
        self.assertEqual(r["status"], "DEFENSIBLE")

    def test_hard_cq_open_is_error_and_answer_clears_it(self):
        r = kernel.check(analogy())
        self.assertIn("HARD_CQ_OPEN", codes(r))
        d = analogy(cq={"in_malam_partem": {"status": "answered", "ref": "P2", "note": "有利类推"}})
        r = kernel.check(d)
        self.assertNotIn("HARD_CQ_OPEN", codes(r))
        self.assertTrue(r["ok"], r["errors"])
        self.assertEqual(r["status"], "DEFENSIBLE")

    def test_role_sorts_on_defeasible_scheme(self):
        self.assertIn("ROLE_SORT", codes(kernel.check(analogy(relevance_sort="F"))))

    def test_consequence_accepts_value_typed_consequence_premise(self):
        """后果命题可以是 V（预测性教义判断）——不要逼编码者为过内核把 V 错标成 F。"""
        d = base()
        d["atoms"] = [
            {"id": "A1", "label": "采销项税标准将致体系结构性失衡", "sort": "V"},
            {"id": "A2", "label": "体系结构性失衡不可欲", "sort": "V"},
            {"id": "A3", "label": "不应采销项税标准", "sort": "N"},
        ]
        d["theorem"] = {"formula": "A3", "sort": "N", "quote": "q"}
        d["premises"] = [prem("P1", "A1", "V"), prem("P2", "A2", "V")]
        d["steps"] = [{"id": "S1", "rule": "consequence", "from": ["P1", "P2"],
                       "conclusion": "A3", "quote": "q"}]
        r = kernel.check(d)
        self.assertTrue(r["ok"], r["errors"])
        self.assertNotIn("ROLE_SORT", codes(r))
        self.assertEqual(r["status"], "DEFENSIBLE")


def standard_application_doc(cq=None):
    d = base()
    d["atoms"] = [
        {"id": "A1", "label": "启动利益输送进程即受贿着手", "sort": "V"},
        {"id": "A2", "label": "本案仅达成创造可能性的合意", "sort": "F"},
        {"id": "A3", "label": "本案不成立受贿罪着手", "sort": "V"},
    ]
    d["theorem"] = {"formula": "A3", "sort": "V", "quote": "q"}
    d["premises"] = [prem("P1", "A1", "V", boundary="boundary"),
                     prem("P2", "A2", "F", boundary="formal")]
    d["steps"] = [{"id": "S1", "rule": "standard_application", "from": ["P1", "P2"],
                   "conclusion": "A3", "quote": "q",
                   "cq": cq if cq is not None else {
                       "applicability": {"status": "answered", "ref": "P2"},
                       "standard_validity": {"status": "answered", "ref": "P1"}}}]
    return d


def systematic_consistency_doc(cq=None):
    d = base()
    d["atoms"] = [
        {"id": "A1", "label": "两高案例以抵扣是否有进项税基础判定骗税", "sort": "F"},
        {"id": "A2", "label": "刑事立法以真实前端税款基础区分逃税与骗税", "sort": "V"},
        {"id": "A3", "label": "虚开罪定性须与骗取出口退税罪标准一致", "sort": "N"},
        {"id": "A4", "label": "进项税标准更能保持体系一致性", "sort": "V"},
    ]
    d["theorem"] = {"formula": "A4", "sort": "V", "quote": "q"}
    d["premises"] = [prem("P1", "A1", "F", boundary="formal"),
                     prem("P2", "A2", "V", boundary="boundary"),
                     prem("P3", "A3", "N", boundary="boundary")]
    d["steps"] = [{"id": "S1", "rule": "systematic_consistency", "from": ["P1", "P2", "P3"],
                   "conclusion": "A4", "quote": "q",
                   "cq": cq if cq is not None else {
                       "same_standard": {"status": "answered", "ref": "P2"},
                       "system_scope": {"status": "answered", "ref": "P3"},
                       "real_conflict": {"status": "answered", "ref": "P3"}}}]
    return d


def mechanism_fit_doc(cq=None):
    d = base()
    d["atoms"] = [
        {"id": "A1", "label": "符合增值税运行机理是评价标准优劣的准则", "sort": "V"},
        {"id": "A2", "label": "进项税标准按真实前端税款基础判断抵扣", "sort": "F"},
        {"id": "A3", "label": "进项税标准符合增值税运行机理", "sort": "V"},
    ]
    d["theorem"] = {"formula": "A3", "sort": "V", "quote": "q"}
    d["premises"] = [prem("P1", "A1", "V", boundary="boundary"),
                     prem("P2", "A2", "F", boundary="formal")]
    d["steps"] = [{"id": "S1", "rule": "mechanism_fit", "from": ["P1", "P2"],
                   "conclusion": "A3", "quote": "q",
                   "cq": cq if cq is not None else {
                       "mechanism_accurate": {"status": "answered", "ref": "P1"},
                       "standard_fits": {"status": "answered", "ref": "P2"}}}]
    return d


class TestP1RuleInbox(unittest.TestCase):
    """泛化测试 P1 小批入库的四条规则的回归：合法用法接受、伪造用法拒绝。"""

    def test_standard_application_accepts_doctrinal_standard_and_case(self):
        r = kernel.check(standard_application_doc())
        self.assertTrue(r["ok"], r["errors"])
        self.assertEqual(r["status"], "DEFENSIBLE")
        self.assertEqual(r["steps"][0]["role_map"], ["P1", "P2"])
        self.assertTrue(r["steps"][0]["defeasible"])

    def test_standard_application_enforces_role_and_conclusion_sorts(self):
        d = standard_application_doc()
        d["atoms"][1]["sort"] = "E"
        d["premises"][1]["sort"] = "E"
        self.assertIn("ROLE_SORT", codes(kernel.check(d)))
        d = standard_application_doc()
        d["atoms"][2]["sort"] = "F"
        d["theorem"]["sort"] = "F"
        self.assertIn("CONCLUSION_SORT", codes(kernel.check(d)))
        d = standard_application_doc(cq={})
        r = kernel.check(d)
        self.assertTrue(r["ok"], r["errors"])
        self.assertIn("OPEN_CQ", wcodes(r))

    def test_systematic_consistency_accepts_three_premises(self):
        r = kernel.check(systematic_consistency_doc())
        self.assertTrue(r["ok"], r["errors"])
        self.assertEqual(r["status"], "DEFENSIBLE")
        self.assertEqual(r["steps"][0]["role_map"], ["P1", "P2", "P3"])

    def test_systematic_consistency_hard_cq_and_three_premise_shape(self):
        r = kernel.check(systematic_consistency_doc(cq={}))
        self.assertIn("HARD_CQ_OPEN", codes(r))
        self.assertTrue(r["encoding_ok"])
        self.assertEqual(r["status"], "REJECTED")
        d = systematic_consistency_doc()
        d["steps"][0]["from"] = ["P1", "P2"]
        self.assertIn("RULE_MISMATCH", codes(kernel.check(d)))
        d = systematic_consistency_doc()
        d["atoms"][2]["sort"] = "F"
        d["premises"][2]["sort"] = "F"
        self.assertIn("ROLE_SORT", codes(kernel.check(d)))

    def test_mechanism_fit_accepts_criterion_and_fit(self):
        r = kernel.check(mechanism_fit_doc())
        self.assertTrue(r["ok"], r["errors"])
        self.assertEqual(r["status"], "DEFENSIBLE")
        self.assertEqual(r["steps"][0]["role_map"], ["P1", "P2"])

    def test_mechanism_fit_rejects_descriptive_role0_and_factual_conclusion(self):
        d = mechanism_fit_doc()
        d["atoms"][0]["sort"] = "F"
        d["premises"][0]["sort"] = "F"
        self.assertIn("ROLE_SORT", codes(kernel.check(d)))
        d = mechanism_fit_doc()
        d["atoms"][2]["sort"] = "F"
        d["theorem"]["sort"] = "F"
        self.assertIn("CONCLUSION_SORT", codes(kernel.check(d)))


def category_doc():
    d = base()
    d["atoms"] = [
        {"id": "A1", "label": "财产性利益属于物权范畴", "sort": "V",
         "category": {"member": "财产性利益", "category": "物"}},
        {"id": "A2", "label": "物可以被盗窃", "sort": "N",
         "predication": {"subject": "物", "predicate": "可以被盗窃"}},
        {"id": "A3", "label": "财产性利益可以被盗窃", "sort": "V",
         "predication": {"subject": "财产性利益", "predicate": "可以被盗窃"}},
    ]
    d["theorem"] = {"formula": "A3", "sort": "V", "quote": "q"}
    d["premises"] = [prem("P1", "A1", "V", boundary="boundary"),
                     prem("P2", "A2", "N", boundary="boundary")]
    d["steps"] = [{"id": "S1", "rule": "category_membership", "from": ["P1", "P2"],
                   "conclusion": "A3", "quote": "q"}]
    return d


def term_base():
    d = base()
    d["atoms"] = [
        {"id": "A1", "label": "法定犯法益=秩序法益", "sort": "D", "identity": ["法定犯法益", "秩序法益"]},
        {"id": "A2", "label": "秩序法益=可持续展开的主体间互动", "sort": "D",
         "identity": ["秩序法益", "可持续展开的主体间互动"]},
        {"id": "A3", "label": "互动兼具地方性与普世性", "sort": "E",
         "predication": {"subject": "可持续展开的主体间互动", "predicate": "兼具地方性与普世性"}},
        {"id": "A4", "label": "法定犯法益=可持续展开的主体间互动", "sort": "D",
         "identity": ["法定犯法益", "可持续展开的主体间互动"]},
        {"id": "A5", "label": "法定犯法益兼具地方性与普世性", "sort": "E",
         "predication": {"subject": "法定犯法益", "predicate": "兼具地方性与普世性"}}]
    d["theorem"] = {"formula": "A5", "sort": "E", "quote": "q"}
    d["premises"] = [prem("P1", "A1", "D", "definitional", "boundary"),
                     prem("P2", "A2", "D", "definitional", "boundary"),
                     prem("P3", "A3", "E")]
    d["steps"] = [
        {"id": "S1", "rule": "trans_eq", "from": ["P1", "P2"], "conclusion": "A4", "quote": "q"},
        {"id": "S2", "rule": "def_sub", "from": ["S1", "P3"], "conclusion": "A5", "quote": "q"}]
    return d


class TestTermLayer(unittest.TestCase):
    def test_identity_chain_and_substitution(self):
        r = kernel.check(term_base())
        self.assertTrue(r["ok"], r["errors"])
        self.assertEqual(r["status"], "PROVED")
        self.assertEqual(r["closure"]["premises"], ["P1", "P2", "P3"])

    def test_subject_mismatch_rejected(self):
        d = term_base()
        d["atoms"][2]["predication"]["subject"] = "社会秩序"
        r = kernel.check(d)
        self.assertIn("TERM_MISMATCH", codes(r))
        self.assertIn("社会秩序", r["errors"][0]["msg"])

    def test_predicate_mismatch_rejected(self):
        d = term_base()
        d["atoms"][4]["predication"]["predicate"] = "兼具先在性与后设性"
        self.assertIn("TERM_MISMATCH", codes(kernel.check(d)))

    def test_sym_eq(self):
        d = term_base()
        d["atoms"].append({"id": "A6", "label": "秩序法益=法定犯法益", "sort": "D",
                           "identity": ["秩序法益", "法定犯法益"]})
        d["theorem"] = {"formula": "A6", "sort": "D", "quote": "q"}
        d["steps"] = [{"id": "S1", "rule": "sym_eq", "from": ["P1"], "conclusion": "A6", "quote": "q"}]
        self.assertEqual(kernel.check(d)["status"], "PROVED")

    def test_identity_requires_sort_d(self):
        d = term_base()
        d["atoms"][0]["sort"] = "F"
        d["premises"][0].update(sort="F", bin="stated")
        self.assertIn("TERM_STRUCTURE", codes(kernel.check(d)))

    def test_non_identity_atom_cannot_feed_trans_eq(self):
        d = term_base()
        d["atoms"][0].pop("identity")
        self.assertIn("TERM_STRUCTURE", codes(kernel.check(d)))

    def test_category_membership_accepts_membership_and_upper_property(self):
        r = kernel.check(category_doc())
        self.assertTrue(r["ok"], r["errors"])
        self.assertEqual(r["status"], "PROVED")
        self.assertEqual(r["steps"][0]["role_map"], ["P1", "P2"])

    def test_category_membership_rejects_category_mismatch(self):
        d = category_doc()
        d["atoms"][1]["predication"]["subject"] = "债权"
        r = kernel.check(d)
        self.assertIn("TERM_MISMATCH", codes(r))
        self.assertEqual(r["status"], "REJECTED")
        self.assertTrue(r["encoding_ok"])

    def test_category_membership_rejects_subject_and_predicate_mismatch(self):
        d = category_doc()
        d["atoms"][2]["predication"]["subject"] = "债权"
        self.assertIn("TERM_MISMATCH", codes(kernel.check(d)))
        d = category_doc()
        d["atoms"][2]["predication"]["predicate"] = "可以被骗取"
        self.assertIn("TERM_MISMATCH", codes(kernel.check(d)))

    def test_category_membership_rejects_negated_conclusion_and_missing_fields(self):
        d = category_doc()
        d["theorem"] = {"formula": "~A3", "sort": "V", "quote": "q"}
        d["steps"][0]["conclusion"] = "~A3"
        self.assertIn("TERM_MISMATCH", codes(kernel.check(d)))
        d = category_doc()
        d["atoms"][0].pop("category")
        self.assertIn("TERM_STRUCTURE", codes(kernel.check(d)))
        d = category_doc()
        d["atoms"][0]["category"] = {"member": "", "category": "物"}
        self.assertIn("TERM_STRUCTURE", codes(kernel.check(d)))


class TestDeontic(unittest.TestCase):
    def test_dmp(self):
        d = base()
        d["atoms"] = [{"id": "A1", "label": "缴纳罚款", "sort": "F"},
                      {"id": "A2", "label": "申报", "sort": "F"}]
        d["theorem"] = {"formula": "O(A2)", "sort": "N", "quote": "q"}
        d["premises"] = [prem("P1", "O(A1 -> A2)", "N"), prem("P2", "O(A1)", "N")]
        d["steps"] = [{"id": "S1", "rule": "dmp", "from": ["P1", "P2"], "conclusion": "O(A2)", "quote": "q"}]
        r = kernel.check(d)
        self.assertTrue(r["ok"], r["errors"])
        self.assertEqual(r["status"], "PROVED")

    def test_plain_mp_cannot_enter_deontic_scope(self):
        d = base()
        d["atoms"] = [{"id": "A1", "label": "缴纳罚款", "sort": "F"},
                      {"id": "A2", "label": "被记录", "sort": "F"}]
        d["theorem"] = {"formula": "O(A2)", "sort": "N", "quote": "q"}
        d["premises"] = [prem("P1", "A1 -> A2", "F"), prem("P2", "O(A1)", "N")]
        d["steps"] = [{"id": "S1", "rule": "mp", "from": ["P1", "P2"], "conclusion": "O(A2)", "quote": "q"}]
        self.assertIn("RULE_MISMATCH", codes(kernel.check(d)))

    def test_deontic_conflict_flagged(self):
        d = base()
        d["atoms"].append({"id": "A5", "label": "公开其个人信息", "sort": "N"})
        d["premises"] += [prem("P3", "O(A5)", "N"), prem("P4", "F(A5)", "N")]
        self.assertIn("DEONTIC_CONFLICT", wcodes(kernel.check(d)))


class TestStatusAndGoals(unittest.TestCase):
    def test_unproved(self):
        d = base()
        d["steps"] = []
        r = kernel.check(d)
        self.assertEqual(r["status"], "UNPROVED")
        self.assertTrue(r["goals"])

    def test_missing_minor_is_reported_as_goal(self):
        d = base()
        d["premises"] = d["premises"][:1]
        d["steps"] = []
        r = kernel.check(d)
        self.assertEqual(r["status"], "UNPROVED")
        self.assertTrue(any("该当盗窃罪构成要件" in g for g in r["goals"]))

    def test_petitio(self):
        d = base()
        d["premises"].append(prem("P3", "A3", "N", boundary="boundary"))
        self.assertIn("PETITIO", wcodes(kernel.check(d)))

    def test_non_load_bearing_step_ignored(self):
        d = base()
        d["atoms"].append({"id": "A9", "label": "其他结论", "sort": "F"})
        d["premises"].append(prem("P3", "A1 -> A9", "F", boundary="formal"))
        d["steps"].append({"id": "S2", "rule": "mp", "from": ["P3", "P2"], "conclusion": "A9", "quote": "q"})
        r = kernel.check(d)
        self.assertEqual(r["status"], "PROVED")
        self.assertEqual(r["closure"]["steps"], ["S1"])


class TestStructure(unittest.TestCase):
    def test_schema_required(self):
        d = base()
        del d["schema"]
        self.assertIn("SCHEMA", codes(kernel.check(d)))

    def test_atom_namespace(self):
        d = base()
        d["atoms"][0]["id"] = "P1"
        self.assertIn("ATOM_ID", codes(kernel.check(d)))

    def test_step_namespace(self):
        d = base()
        d["steps"][0]["id"] = "P1"
        self.assertIn("ID_NAMESPACE", codes(kernel.check(d)))

    def test_undeclared_atom(self):
        d = base()
        d["premises"][1]["formula"] = "A9"
        self.assertIn("ATOM_UNDECLARED", codes(kernel.check(d)))

    def test_atom_limit(self):
        d = base()
        for i in range(4, 30):
            d["atoms"].append({"id": f"A{i}", "label": f"x{i}", "sort": "F"})
        self.assertIn("ATOM_LIMIT", codes(kernel.check(d)))

    def test_bad_formula(self):
        d = base()
        d["premises"][1]["formula"] = "A1 ->"
        self.assertIn("FORMULA", codes(kernel.check(d)))

    def test_duplicate_premise_id(self):
        d = base()
        d["premises"][1]["id"] = "P1"
        self.assertIn("DUP_ID", codes(kernel.check(d)))

    def rival_base(self):
        d = base()
        d["atoms"] += [{"id": "D1", "label": "价值可独立成为对象", "sort": "F"},
                       {"id": "C1", "label": "价值取得论", "sort": "N"},
                       {"id": "A9", "label": "可被单独占有", "sort": "F"}]
        d["premises"] += [prem("P3", "D1 -> A9", "F", boundary="formal"),
                          prem("P4", "~A9", "F", boundary="formal")]
        d["rivals"] = [{"id": "R1", "label": "价值取得论", "conclusion": "C1", "premises": ["D1"],
                        "attacks": [{"target": "T", "type": "rebut"}], "steel_man": "s", "quote": "q"}]
        d["objections"] = [{"id": "O1", "target": "R1", "type": "undermine", "conclusion": "~D1",
                            "premises": ["P3", "P4"], "rule": "mt", "support": "argued", "quote": "q"}]
        return d

    def test_objection_mini_proof_accepted(self):
        r = kernel.check(self.rival_base())
        self.assertTrue(r["ok"], r["errors"])
        self.assertTrue(r["objections"][0]["verified"])

    def test_objection_mini_proof_forged(self):
        d = self.rival_base()
        d["objections"][0]["rule"] = "mp"
        self.assertIn("OBJECTION_INVALID", codes(kernel.check(d)))

    def test_objection_resting_on_a_stated_premise_is_verified(self):
        """作者用整节论证后直接断言「~D1」：这条明述前提本身就是反驳，无需 rule 也应核验为强论证。"""
        d = self.rival_base()
        d["premises"].append(prem("P5", "~D1", "F", boundary="formal"))
        d["objections"][0].update(premises=["P5"])
        d["objections"][0].pop("rule")
        r = kernel.check(d)
        self.assertTrue(r["ok"], r["errors"])
        self.assertTrue(r["objections"][0]["verified"])

    def test_objection_resting_on_an_unrelated_premise_is_unverified_not_illegal(self):
        """协议 §10：没给 rule 的反驳只能核结论句；展开的论证无法核验是证明层警告，不是编码错误。"""
        d = self.rival_base()
        d["objections"][0].update(premises=["P3"])
        d["objections"][0].pop("rule")
        r = kernel.check(d)
        self.assertIn("OBJ_UNVERIFIED", wcodes(r))
        self.assertNotIn("OBJECTION_INVALID", codes(r))
        self.assertTrue(r["ok"], r["errors"])
        self.assertTrue(r["encoding_ok"])
        self.assertIsNone(r["objections"][0]["verified"])

    def test_objection_type_mismatch_warns(self):
        """标成 undermine（攻击前提）却给出 ~对手主张的结论：结构合法，但类型与结论对不上。"""
        d = self.rival_base()
        d["premises"].append(prem("P5", "~C1", "N", boundary="boundary"))
        d["objections"][0].update(premises=["P5"], conclusion="~C1")
        d["objections"][0].pop("rule")
        r = kernel.check(d)
        self.assertTrue(r["ok"], r["errors"])
        self.assertIn("OBJECTION_TYPE_MISMATCH", wcodes(r))

    def test_objection_type_consistent_is_silent(self):
        self.assertNotIn("OBJECTION_TYPE_MISMATCH", wcodes(kernel.check(self.rival_base())))

    def test_rival_structural_checks(self):
        d = base()
        d["rivals"] = [{"id": "R1", "label": "x", "conclusion": "C7", "premises": ["D9"],
                        "attacks": [{"target": "T", "type": "destroys"}], "steel_man": "s", "quote": "q"}]
        c = codes(kernel.check(d))
        self.assertIn("ATOM_UNDECLARED", c)
        self.assertIn("ATTACK_TYPE", c)

    def test_rival_kind_and_source_enums(self):
        d = self.rival_base()
        d["rivals"][0].update(kind="judicial_path", source="paper_description")
        r = kernel.check(d)
        self.assertTrue(r["ok"], r["errors"])
        self.assertEqual(r["rivals"][0]["kind"], "judicial_path")
        self.assertNotIn("RIVAL_KIND", codes(r))
        self.assertNotIn("RIVAL_SOURCE_WEAK", wcodes(r))

        d = self.rival_base()
        d["rivals"][0]["kind"] = "school"
        self.assertIn("RIVAL_KIND", codes(kernel.check(d)))

        d = self.rival_base()
        d["rivals"][0]["source"] = "author_concession"
        r = kernel.check(d)
        self.assertTrue(r["ok"], r["errors"])
        self.assertIn("RIVAL_SOURCE_WEAK", wcodes(r))

        d = self.rival_base()
        d["rivals"][0].pop("quote")
        self.assertIn("RIVAL_QUOTE_MISSING", wcodes(kernel.check(d)))

    def test_secondary_claims_are_validated(self):
        d = base()
        d["secondary_claims"] = [{"label": "第二项主张", "quote": "q", "section": "结论"}]
        r = kernel.check(d)
        self.assertTrue(r["ok"], r["errors"])
        self.assertEqual(len(r["secondary_claims"]), 1)

        d = base()
        d["secondary_claims"] = [{"label": "缺引文"}]
        self.assertIn("SECONDARY_CLAIMS", codes(kernel.check(d)))

    def test_theorem_and_atom_compound_warnings(self):
        d = base()
        d["atoms"][1]["label"] = "使用性盗窃可罚并且应受刑罚"
        self.assertIn("THEOREM_ATOM_COMPOUND", wcodes(kernel.check(d)))
        d = base()
        d["atoms"].append({"id": "A4", "label": "应当保护法益和要求限制刑罚", "sort": "V"})
        self.assertIn("ATOM_COMPOUND", wcodes(kernel.check(d)))

    def test_debate_layer_error_clears_ok(self):
        """论辩层的结构错误也必须让 ok 变 False——回归：ok 曾在论辩层检查之前就被算定。"""
        d = self.rival_base()
        d["objections"][0]["type"] = "destroys"
        r = kernel.check(d)
        self.assertIn("ATTACK_TYPE", codes(r))
        self.assertFalse(r["ok"])

    def test_objection_basis_rule_vs_stated(self):
        """反驳自带论证的核验分两级：rule（内核核过推理）/ stated（只核了结论句出自论文）。"""
        r = kernel.check(self.rival_base())
        self.assertEqual(r["objections"][0]["basis"], "rule")
        self.assertNotIn("OBJ_CONCLUSION_ONLY", wcodes(r))
        d = self.rival_base()
        d["premises"].append(prem("P5", "~D1", "F", boundary="formal"))
        d["objections"][0].update(premises=["P5"])
        d["objections"][0].pop("rule")
        r = kernel.check(d)
        self.assertEqual(r["objections"][0]["basis"], "stated")
        self.assertIn("OBJ_CONCLUSION_ONLY", wcodes(r))

    def test_objection_resting_on_a_verified_step_inherits_rule_basis(self):
        """反驳引用的是内核已核验的步骤：它的依据就是那条步骤的 rule，不算「只核了结论句」。"""
        d = self.rival_base()
        d["steps"].append({"id": "S2", "rule": "mt", "from": ["P3", "P4"], "conclusion": "~D1", "quote": "q"})
        d["objections"][0].update(premises=["S2"])
        d["objections"][0].pop("rule")
        r = kernel.check(d)
        self.assertEqual(r["objections"][0]["basis"], "rule")
        self.assertNotIn("OBJ_CONCLUSION_ONLY", wcodes(r))

    def test_undercut_conclusion_form(self):
        """undercut 攻击推论链：结论应是否定「对手由其前提推出主张」，写成 ~D 就对不上。"""
        d = self.rival_base()
        d["objections"][0].update(type="undercut", conclusion="~(D1 -> C1)", support="asserted")
        d["objections"][0].pop("rule")
        d["objections"][0].pop("premises")
        self.assertNotIn("OBJECTION_TYPE_MISMATCH", wcodes(kernel.check(d)))
        d["objections"][0]["conclusion"] = "~D1"
        self.assertIn("OBJECTION_TYPE_MISMATCH", wcodes(kernel.check(d)))

    def test_objection_cq_is_checked_like_a_step(self):
        d = self.rival_base()
        d["premises"].append(prem("P6", "A9 | ~A9", "F", boundary="boundary"))
        d["objections"][0].update(rule="analogy", premises=["P3", "P6", "P4"], cq={"in_malam_partem": {"status": "open"}})
        r = kernel.check(d)
        self.assertIn("HARD_CQ_OPEN", codes(r))
        self.assertIn("HARD_CQ_OPEN@O1", [f"{e['code']}@{e['where']}" for e in r["errors"]])
        self.assertTrue(r["objections"][0]["cqs_open_hard"])
        d["objections"][0]["cq"] = {"in_malam_partem": {"status": "answered", "ref": "P3"}}
        r = kernel.check(d)
        self.assertNotIn("HARD_CQ_OPEN", codes(r))
        self.assertFalse(r["objections"][0]["cqs_open_hard"])

    def test_source_type_enum(self):
        d = base()
        self.assertNotIn("SOURCE_TYPE", codes(kernel.check(d)))
        d["premises"][1]["source"]["type"] = "vibes"
        self.assertIn("SOURCE_TYPE", codes(kernel.check(d)))
        d["premises"][0]["source"]["type"] = "doctrine"      # standing 档只收法条/司法解释/指导案例
        self.assertIn("SOURCE_TYPE", codes(kernel.check(d)))

    def test_proof_and_encoding_scopes(self):
        """被拒步骤是审计发现（proof），规则名打错是编码错误（encoding）。"""
        d = base()
        d["premises"][1]["formula"] = "~A1"
        d["steps"][0].update(rule="mp", conclusion="~A3")       # 否定前件
        r = kernel.check(d)
        self.assertEqual([e["scope"] for e in r["errors"]], ["proof"])
        self.assertTrue(r["encoding_ok"])
        self.assertFalse(r["ok"])
        self.assertEqual(r["status"], "REJECTED")
        d["steps"][0]["rule"] = "modus_ponens"
        r = kernel.check(d)
        self.assertEqual([e["scope"] for e in r["errors"]], ["encoding"])
        self.assertFalse(r["encoding_ok"])

    def test_input_not_mutated(self):
        d = base()
        snap = copy.deepcopy(d)
        kernel.check(d)
        self.assertEqual(d, snap)


class TestStatementDuplication(unittest.TestCase):
    """陈述重复普查：同一命题不能以两个编号出现（只查字面重复）。"""

    def test_same_statement_under_two_premise_ids_warns(self):
        d = base()
        d["premises"].append(prem("P3", "A1", "F"))       # 与 P2 同式
        r = kernel.check(d)
        self.assertTrue(r["ok"], r["errors"])
        self.assertEqual(r["status"], "PROVED")
        self.assertIn("DUP_STATEMENT", wcodes(r))
        c = r["statement_census"]
        self.assertEqual((c["statements"], c["distinct"]), (3, 2))
        self.assertEqual(len(c["duplicate_groups"]), 1)
        self.assertEqual(c["duplicate_groups"][0]["severity"], "warning")

    def test_premise_and_gap_same_statement_is_encoding_error(self):
        d = base()
        d["gaps"] = [{"id": "G1", "formula": "A1", "sort": "F", "kind": "premise", "reason": "原文未写"}]
        r = kernel.check(d)
        self.assertIn("DUP_STATEMENT", codes(r))
        self.assertEqual(r["status"], "INVALID")
        self.assertEqual(r["statement_census"]["duplicate_groups"][0]["severity"], "error")

    def test_gap_and_gap_same_statement_warns(self):
        d = base()
        d["premises"] = d["premises"][1:]          # 去掉 P1，避免与缺口形成跨档重复
        d["gaps"] = [
            {"id": "G1", "formula": "A1 -> A3", "sort": "N", "kind": "rule", "reason": "原文未写"},
            {"id": "G2", "formula": "A1 -> A3", "sort": "N", "kind": "rule", "reason": "同上"},
        ]
        d["steps"] = [{"id": "S1", "rule": "mp", "from": ["G1", "P2"], "conclusion": "A3", "quote": "q"}]
        r = kernel.check(d)
        self.assertEqual(r["status"], "PROVED_WITH_GAPS")
        self.assertIn("DUP_STATEMENT", wcodes(r))
        self.assertEqual(r["statement_census"]["duplicate_groups"][0]["severity"], "warning")

    def test_atom_label_duplicate_warns(self):
        d = base()
        d["atoms"].append({"id": "A4", "label": "使用性盗窃可罚", "sort": "N"})
        r = kernel.check(d)
        self.assertIn("DUP_ATOM", wcodes(r))
        self.assertEqual(r["statement_census"]["atom_duplicates"][0]["ids"], ["A3", "A4"])

    def test_atom_identity_duplicate_warns_and_reversed_pair_counts(self):
        d = base()
        d["atoms"] += [
            {"id": "A4", "label": "甲", "sort": "D", "identity": ["X", "Y"]},
            {"id": "A5", "label": "乙", "sort": "D", "identity": ["Y", "X"]},
        ]
        r = kernel.check(d)
        self.assertIn("DUP_ATOM", wcodes(r))
        self.assertEqual(r["statement_census"]["atom_duplicates"][0]["kind"], "identity")

    def test_atom_category_duplicate_warns(self):
        d = base()
        d["atoms"] += [
            {"id": "A4", "label": "甲", "sort": "V",
             "category": {"member": "X", "category": "Y"}},
            {"id": "A5", "label": "乙", "sort": "V",
             "category": {"member": "X", "category": "Y"}},
        ]
        r = kernel.check(d)
        self.assertIn("DUP_ATOM", wcodes(r))
        self.assertIn("category", {x["kind"] for x in r["statement_census"]["atom_duplicates"]})

    def test_distinct_conjunctions_are_not_duplicates(self):
        d = base()
        d["atoms"].append({"id": "A4", "label": "情节严重", "sort": "F"})
        d["premises"] = [prem("P1", "(A1 & A4) -> A3", "N"),
                         prem("P2", "A1", "F"), prem("P3", "A4", "F")]
        d["steps"] = [{"id": "S1", "rule": "mp", "from": ["P1", "P2", "P3"],
                       "conclusion": "A3", "quote": "q"}]
        r = kernel.check(d)
        self.assertTrue(r["ok"], r["errors"])
        self.assertNotIn("DUP_STATEMENT", wcodes(r))


if __name__ == "__main__":
    unittest.main(verbosity=2)
