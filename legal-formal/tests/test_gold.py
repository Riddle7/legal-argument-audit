#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""金标编码的回归：蓝学友篇按编码协议（lfa/2）人工编码，内核与引擎的结论必须稳定。

金标同时是 SKILL.md 的 worked example：改了规则库、内核或引擎之后这里变了，
就要先说明为什么变，再改断言。
"""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import audit_validate  # noqa: E402
import engine  # noqa: E402

LF = Path(__file__).resolve().parents[1]
GOLD = LF / "papers" / "蓝学友论法定犯的保护法益2024.json"


class TestGold(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not GOLD.exists():
            raise unittest.SkipTest("金标编码不在本机")
        cls.d = json.loads(GOLD.read_text(encoding="utf-8"))
        cls.r = engine.analyze(cls.d)
        cls.k = cls.r["kernel"]

    def test_gold_is_schema_v2(self):
        self.assertEqual(self.d["schema"], "lfa/2")
        self.assertEqual(self.d["citekey"], GOLD.stem)

    def test_kernel_accepts_without_errors(self):
        self.assertTrue(self.k["encoding_ok"], self.k["errors"])
        self.assertEqual([e["code"] for e in self.k["errors"]], [])
        # 两条有展开的反驳只给了结论句、没给 rule：内核如实警告「展开的论证未编码」
        self.assertEqual({w["code"] for w in self.k["warnings"]}, {"OBJ_CONCLUSION_ONLY"})

    def test_status_is_proved_with_gaps(self):
        self.assertEqual(self.k["status"], "PROVED_WITH_GAPS")
        self.assertEqual(self.r["status"], "PROVED_WITH_GAPS")
        self.assertFalse(self.r["disproved"])

    def test_term_layer_verifies_both_substitutions(self):
        """「定义 + 属性传递」两步经 def_sub 核验，不再是缺口（v0 编码把这两步记为未声明规则）。

        G2 是独立审计（2026-12-12）后新增的前提缺口：论文的「须同时满足两项条件」以「如果说发动刑罚的
        正当性基础是保护某种法益」为前件，而该前件从未被断言；原先把它换成 A1 是 EXCESS。
        """
        self.assertEqual([s["id"] for s in self.k["steps"] if s["rule"] == "def_sub"], ["S2", "S3"])
        self.assertEqual(self.k["closure"]["gaps"], ["G1", "G2"])

    def test_the_necessary_gaps_are_the_bridge_and_the_unstated_premise(self):
        """G1 是到「应当被界定为」的规则桥；G2 是论文只用「如果说」引入、从未断言的法益保护前件。"""
        self.assertEqual(self.r["necessary_gaps"], ["G1", "G2"])
        self.assertEqual(self.r["minimal_gap_sets"], [["G1", "G2"]])
        self.assertEqual(self.r["top_gaps"], ["G1"])      # 只有 G1 直接通向定理

    def test_load_bearing_normative_premises(self):
        # P1（须解释处罚正当性）仍是论文明述前提，但审计修订后不再是从 A2 到定理的必经环节；
        # P2（法益保护前件 -> 两项条件）是唯一承重的规范前提。
        self.assertEqual(self.r["load_bearing_normative"], ["P2"])

    def test_only_the_asserted_objection_fails_to_defeat_its_rival(self):
        deb = self.r["debate"]
        self.assertFalse(deb["author_accepted"])
        self.assertEqual(deb["unanswered_rivals"], [])
        self.assertEqual(deb["asserted_only_rivals"], ["R3"])
        self.assertEqual(deb["undefeated_rivals"], ["R3"])
        self.assertTrue(all(deb["strong"][x] for x in ("O1", "O2")))
        self.assertFalse(deb["strong"]["O3"])
        # 两个「被击败」只核了结论句出自论文，回应展开的论证没有编码
        self.assertEqual(deb["unverified_defeats"], ["R1", "R2"])
        self.assertEqual([o["basis"] for o in self.k["objections"]], ["stated", "stated", None])

    def test_stable_under_equivalent_rewrites(self):
        self.assertEqual(self.r["stability"]["failed"], [])

    def test_every_quote_hits_the_fulltext(self):
        if audit_validate.resolve_source(self.d["source_file"]) is None:
            self.skipTest("全文不在本机")
        v = audit_validate.validate(GOLD)
        self.assertEqual(v["exit"], 0, v["issues"])
        self.assertEqual(v["quotes"][0], v["quotes"][1])
        self.assertGreaterEqual(v["quotes"][1], 25)


def load_named(name):
    path = LF / "papers" / f"{name}.json"
    if not path.exists():
        return None
    d = json.loads(path.read_text(encoding="utf-8"))
    return d, engine.analyze(d)


class TestReviewedGold(unittest.TestCase):
    """另两篇经复核的金标：子代理独立编码、复核者修订。结论同样必须稳定。"""

    def test_zhang_the_two_limb_thesis_needs_both_top_bridges(self):
        got = load_named("张峰铭刑法是后置法吗2023")
        if got is None:
            self.skipTest("金标不在本机")
        d, r = got
        self.assertEqual(d["theorem"]["formula"], "A1 & A2")
        self.assertEqual(r["status"], "PROVED_WITH_GAPS")
        self.assertEqual(r["necessary_gaps"], ["G1", "G2"])
        self.assertEqual(r["top_gaps"], ["G1", "G2"])           # 两条路线各自的顶层桥接
        self.assertEqual(r["load_bearing_normative"], ["P1", "P2", "P3", "P4", "P5"])
        self.assertEqual(r["debate"]["unverified_defeats"], [])  # 对 D2、D4 的回应经 rule 核验
        warned = {w["code"] for w in r["kernel"]["warnings"]}
        # 独立审计（2026-12-12）：A1 的「实然」是解释性结论，原记 F 是排序错误，它制造的
        # OUGHT_IS_GAP 不是论文的发现；A1 改 V 后该警告应消失。
        self.assertNotIn("OUGHT_IS_GAP", warned)

    def test_ma_only_the_interest_theft_defeat_is_rule_verified(self):
        got = load_named("马寅翔使用性盗窃的可罚性之否定——兼论法益与构成要件解释的关系2015")
        if got is None:
            self.skipTest("金标不在本机")
        d, r = got
        self.assertEqual(r["status"], "PROVED")
        self.assertEqual(r["necessary_gaps"], [])
        # 独立审计（2026-12-12）：O1 原以 P11 + mp 冒充规则核验，实为为核验补出的形式；
        # 恢复为 undercut 后 R1 的击败只核了结论句。C2 拆分为利益盗窃说与价值取得论后，
        # 只有利益盗窃说（R2）的 O3 经 immanent 核验；R1、R3、R4、价值取得论（R5）均未经核验。
        self.assertEqual(r["debate"]["unverified_defeats"], ["R1", "R3", "R4", "R5"])
        self.assertEqual(r["debate"]["undefeated_rivals"], [])
        self.assertEqual(r["matrix"]["winner_unargued"], ["K3"])  # 作者方案在「与民法协调」一格只是引述


class TestAllEncodings(unittest.TestCase):
    def test_every_paper_encoding_is_evaluable(self):
        """papers/ 下的每一份编码都必须可评估：编码层零错误、引文全部命中。"""
        papers = sorted((LF / "papers").glob("*.json"))
        if not papers:
            self.skipTest("没有编码")
        for p in papers:
            with self.subTest(paper=p.stem):
                d = json.loads(p.read_text(encoding="utf-8"))
                v = audit_validate.validate(p)
                # 编码层本身必须永远干净；全文语料因版权不随公开仓库分发，
                # 缺少 <citekey>.fulltext.md 时跳过引文命中/退出码断言（见 public README）。
                self.assertEqual(v.get("errors", []), [],
                                 [e.get("msg") for e in v.get("errors", [])])
                if audit_validate.resolve_source(d.get("source_file", "")) is None:
                    continue
                self.assertEqual(v["exit"], 0, v["issues"] + [e["msg"] for e in v["errors"]])
                self.assertEqual(v["quotes"][0], v["quotes"][1], v.get("quote_misses"))
                self.assertGreater(v["quotes"][1], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
