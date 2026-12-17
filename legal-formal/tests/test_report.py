#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""argument_audit CLI 的回归：端到端跑一份编码，核对退出码与报告形态。"""
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
LF = HERE.parent
sys.path.insert(0, str(LF))
sys.path.insert(0, str(HERE))
import audit_report  # noqa: E402
import engine  # noqa: E402
import kernel  # noqa: E402
from test_kernel import base, prem  # noqa: E402


class TestReport(unittest.TestCase):
    def run_doc(self, d, audit=None):
        r = engine.analyze(d)
        meta = {"quotes": (2, 2), "misses": [], "audit": audit}
        return audit_report.plain(d, r, meta), audit_report.tech(d, r, meta), r

    def test_audit_banner_shows_coverage_and_flags_unfaithful(self):
        audit = {"reviewer": "r", "date": "2026-12-12", "covered": 19, "total": 19,
                 "unfaithful": 1, "source": "x.json"}
        plain, _, _ = self.run_doc(base(), audit)
        self.assertIn("已独立审计 19/19 项", plain)
        self.assertIn("1 项判为不忠实", plain)
        self.assertIn("不得引用为已核", plain)

    def test_quote_warnings_and_secondary_claims_are_shown(self):
        d = base()
        d["secondary_claims"] = [{"label": "第二项主张", "quote": "q", "section": "结论"}]
        r = engine.analyze(d)
        meta = {"quotes": (2, 2), "misses": [], "audit": None,
                "quote_warnings": [{"code": "QUOTE_TRUNCATED", "where": "theorem", "msg": "截断"}]}
        plain = audit_report.plain(d, r, meta)
        tech = audit_report.tech(d, r, meta)
        self.assertIn("引文格式提示", plain)
        self.assertIn("次要主张", plain)
        self.assertIn("次要主张（未纳入证明）", tech)
        self.assertIn("QUOTE_TRUNCATED", tech)

    def test_plain_report_reads_without_ids_or_formulas(self):
        plain, tech, r = self.run_doc(base())
        self.assertIn("证明状态", plain)
        self.assertIn("涵摄", plain)
        self.assertIn("未经独立审计", plain)
        self.assertNotRegex(plain, r"\b[APS]\d+\b")      # 审稿版不出现编号
        self.assertNotIn("->", plain)                     # 审稿版不出现公式
        self.assertIn("`A3`", tech)                      # 技术版保留公式与 ID
        self.assertIn("P1", tech)

    def test_gap_wording(self):
        d = base()
        d["premises"] = d["premises"][1:]
        d["gaps"] = [{"id": "G1", "formula": "A1 -> A3", "sort": "N", "kind": "rule", "reason": "原文未写"}]
        d["steps"] = [{"id": "S1", "rule": "mp", "from": ["G1", "P2"], "conclusion": "A3", "quote": "q"}]
        plain, tech, r = self.run_doc(d)
        self.assertIn("补齐缺口后结论闭合", plain)
        self.assertIn("〔缺口〕", plain)
        self.assertIn("1 处必要", plain)

    def test_rejected_step_is_explained_in_plain_language(self):
        d = base()
        d["premises"][1]["formula"] = "~A1"
        d["steps"][0].update(rule="mp", conclusion="~A3")
        plain, tech, r = self.run_doc(d)
        self.assertEqual(r["status"], "REJECTED")
        self.assertIn("被内核拒绝的推理步骤", plain)
        self.assertIn("否定前件", plain)

    def test_unproved_goals_in_plain(self):
        d = base()
        d["premises"] = d["premises"][:1]
        d["steps"] = []
        plain, tech, r = self.run_doc(d)
        self.assertEqual(r["status"], "UNPROVED")
        self.assertIn("还缺什么", plain)
        self.assertIn("该当盗窃罪构成要件", plain)

    def test_provenance_line_shows_rules_sha_and_date(self):
        plain, tech, _ = self.run_doc(base())
        self.assertIn("rules.json", plain)
        self.assertIn("sha256", plain)
        self.assertIn("rules.json", tech)

    def test_audit_absent_and_present(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(audit_report.load_audit("x", tmp))
            (Path(tmp) / "x.json").write_text(json.dumps({
                "reviewer": "r", "date": "2026-12-12",
                "items": [{"ref": "P1", "verdict": "faithful"}, {"ref": "P2", "verdict": "unfaithful"},
                          {"ref": "T", "verdict": "coverage_gap"}]},
                ensure_ascii=False), encoding="utf-8")
            a = audit_report.load_audit("x", tmp)
            self.assertEqual((a["covered"], a["unfaithful"], a["coverage_gaps"]), (3, 1, 1))
            self.assertEqual(audit_report.load_audit("../evil", tmp), audit_report.load_audit("evil", tmp))
            # coverage_gap 在报告里与 unfaithful 分开显示，不被说成不忠实
            plain, _, _ = self.run_doc(base(), a)
            self.assertIn("1 项判为不忠实", plain)
            self.assertIn("1 项记为覆盖不足", plain)

    def test_low_confidence_banner(self):
        d = base()
        d["confidence"] = "low"
        plain, _, _ = self.run_doc(d)
        self.assertIn("只能当假设", plain)

    def test_claim_shows_quote_without_final_period(self):
        """定理引文不以句号收尾也要显示原句；以逗号收尾的残片才退回公式。"""
        d = base()
        d["theorem"]["quote"] = "使用性盗窃不应作为盗窃罪来处理"
        self.assertEqual(audit_report.claim(d), "使用性盗窃不应作为盗窃罪来处理")
        d["theorem"]["quote"] = "使用性盗窃不应作为盗窃罪来处理，"
        self.assertIn("可罚", audit_report.claim(d))

    def test_stated_only_objection_wording(self):
        from test_engine import rival_doc
        d = rival_doc()
        d["premises"].append(prem("P5", "~D1", "F", boundary="formal"))
        d["objections"][0].update(premises=["P5"])
        plain, tech, r = self.run_doc(d)
        row = [ln for ln in plain.splitlines() if ln.startswith("| 价值取得论")][0]
        self.assertIn("展开的论证未编码", row)
        self.assertNotIn("内核已核验", row)
        self.assertIn("未经核验", row)

    def test_rule_verified_objection_wording(self):
        from test_engine import rival_doc
        plain, _, _ = self.run_doc(rival_doc(verified=True))
        row = [ln for ln in plain.splitlines() if ln.startswith("| 价值取得论")][0]
        self.assertIn("内核已核验", row)
        self.assertNotIn("未编码", row)
        self.assertEqual(row.rstrip().endswith("被击败 |"), True)

    def test_attack_on_premise_names_the_premise(self):
        from test_engine import rival_doc
        d = rival_doc()
        d["rivals"][0]["attacks"] = [{"target": "P3", "type": "undermine"}]
        plain, _, _ = self.run_doc(d)
        row = [ln for ln in plain.splitlines() if ln.startswith("| 价值取得论")][0]
        self.assertIn("攻击作者的前提", row)
        self.assertNotIn("反驳其结论", row)


class TestCli(unittest.TestCase):
    def test_cli_writes_both_reports_and_exits_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc = base()
            doc["citekey"] = "cli测试"
            src = Path(tmp) / "src.md"
            src.write_text("q 论文全文 q q", encoding="utf-8")
            doc["source_file"] = str(src)
            p = Path(tmp) / "cli测试.json"
            p.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
            out = Path(tmp) / "out"
            cp = subprocess.run([sys.executable, "-B", "-X", "utf8",
                                 str(LF.parent / ".agents" / "skills" / "legal-argument-audit" / "scripts" / "argument_audit.py"),
                                 str(p), "--out-dir", str(out)],
                                capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
            self.assertTrue((out / "cli测试.md").exists())
            self.assertTrue((out / "cli测试.tech.md").exists())
            self.assertIn("前提与规则闭合", (out / "cli测试.md").read_text(encoding="utf-8"))

    def test_cli_exit_two_when_source_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc = base()
            doc["citekey"] = "缺全文"
            doc["source_file"] = "nope/absent.md"
            p = Path(tmp) / "缺全文.json"
            p.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
            out = Path(tmp) / "out"
            cp = subprocess.run([sys.executable, "-B", "-X", "utf8",
                                 str(LF.parent / ".agents" / "skills" / "legal-argument-audit" / "scripts" / "argument_audit.py"),
                                 str(p), "--out-dir", str(out)],
                                capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(cp.returncode, 2, cp.stdout + cp.stderr)
            self.assertFalse((out / "缺全文.md").exists())

    def test_cli_exit_one_on_bad_quote(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc = base()
            doc["citekey"] = "坏引文"
            src = Path(tmp) / "src.md"
            src.write_text("q 论文全文 q q", encoding="utf-8")
            doc["source_file"] = str(src)
            doc["premises"][1]["quote"] = "这句话全文里没有"
            p = Path(tmp) / "坏引文.json"
            p.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
            out = Path(tmp) / "out"
            cp = subprocess.run([sys.executable, "-B", "-X", "utf8",
                                 str(LF.parent / ".agents" / "skills" / "legal-argument-audit" / "scripts" / "argument_audit.py"),
                                 str(p), "--out-dir", str(out)],
                                capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(cp.returncode, 1, cp.stdout + cp.stderr)
            self.assertFalse((out / "坏引文.md").exists())

    def _run(self, tmp, name, doc):
        src = Path(tmp) / "src.md"
        src.write_text("q 论文全文 q q", encoding="utf-8")
        doc["citekey"] = name
        doc["source_file"] = str(src)
        p = Path(tmp) / f"{name}.json"
        p.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        out = Path(tmp) / "out"
        cp = subprocess.run([sys.executable, "-B", "-X", "utf8",
                             str(LF.parent / ".agents" / "skills" / "legal-argument-audit" / "scripts" / "argument_audit.py"),
                             str(p), "--out-dir", str(out)],
                            capture_output=True, text=True, encoding="utf-8")
        return cp, out

    def test_cli_reports_rejected_step_with_exit_zero(self):
        """被内核拒绝的推理步骤是审计发现，不是编码错误：退出码 0，报告列出被拒步骤。"""
        with tempfile.TemporaryDirectory() as tmp:
            doc = base()
            doc["premises"][1]["formula"] = "~A1"
            doc["steps"][0].update(rule="mp", conclusion="~A3")      # 否定前件
            cp, out = self._run(tmp, "否定前件", doc)
            self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
            plain = (out / "否定前件.md").read_text(encoding="utf-8")
            self.assertIn("被内核拒绝的推理步骤", plain)
            self.assertIn("否定前件", plain)
            self.assertIn("被拒", cp.stdout)

    def test_cli_exit_one_on_encoding_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc = base()
            doc["steps"][0]["rule"] = "nope"
            cp, out = self._run(tmp, "规则名打错", doc)
            self.assertEqual(cp.returncode, 1, cp.stdout + cp.stderr)
            self.assertFalse((out / "规则名打错.md").exists())


class TestClaims(unittest.TestCase):
    """报告级允许/禁止声称：每条都由机器状态生成，限定语是声称的一部分。"""

    def meta(self, audit=None, quotes=(2, 2)):
        return {"quotes": quotes, "misses": [], "audit": audit}

    def claims_of(self, d, audit=None, quotes=(2, 2)):
        return audit_report.claims(d, engine.analyze(d), self.meta(audit, quotes))

    @staticmethod
    def texts(c):
        return ([x["claim"] for x in c["allowed"]],
                [x["claim"] for x in c["forbidden"]])

    def test_proved_claims_are_qualified(self):
        allowed, forbidden = self.texts(self.claims_of(base()))
        self.assertTrue(any("按本编码" in x and "无缺口" in x for x in allowed))
        # 无审计时不得称已核；不得把「按编码推出」说成「结论正确」
        self.assertIn("该论文的结论已被证明为正确。", forbidden)
        self.assertIn("本论证已通过独立审计。", forbidden)
        self.assertIn("内核确认了编码对原文的忠实性。", forbidden)
        self.assertIn("本报告覆盖论文的全部论证。", forbidden)

    def test_gap_claims_forbid_complete_chain(self):
        d = base()
        d["premises"] = d["premises"][1:]
        d["gaps"] = [{"id": "G1", "formula": "A1 -> A3", "sort": "N", "kind": "rule", "reason": "原文未写"}]
        d["steps"] = [{"id": "S1", "rule": "mp", "from": ["G1", "P2"], "conclusion": "A3", "quote": "q"}]
        allowed, forbidden = self.texts(self.claims_of(d))
        self.assertTrue(any("1 处论文未写出的桥接" in x for x in allowed))
        self.assertIn("论文写出了从前提到结论的全部推理。", forbidden)
        self.assertIn("论文的论证链没有跳跃。", forbidden)

    def test_unverified_defeat_forbidden(self):
        from test_engine import rival_doc
        d = rival_doc()
        d["premises"].append(prem("P5", "~D1", "F", boundary="formal"))
        d["objections"][0].update(premises=["P5"])
        allowed, forbidden = self.texts(self.claims_of(d))
        self.assertIn("所有被击败的对手都经过了内核核验。", forbidden)
        self.assertTrue(any("未经核验" in x for x in allowed))

    def test_unfaithful_audit_forbids_clean_audit_claim(self):
        audit = {"reviewer": "r", "date": "2026-12-12", "covered": 19, "total": 19,
                 "unfaithful": 1, "source": "x.json"}
        allowed, forbidden = self.texts(self.claims_of(base(), audit))
        self.assertIn("独立审计未发现问题。", forbidden)
        self.assertIn("本报告的编码已可引用为已核。", forbidden)
        self.assertTrue(any("1 项判为不忠实" in x for x in allowed))

    def test_empty_audit_record_is_not_a_pass(self):
        audit = {"reviewer": "r", "date": "2026-12-12", "covered": 0, "total": 0,
                 "unfaithful": 0, "source": "x.json"}
        allowed, forbidden = self.texts(self.claims_of(base(), audit))
        self.assertIn("本论证已通过独立审计。", forbidden)
        self.assertFalse(any("独立审计覆盖" in x for x in allowed))

    def test_invalid_doc_only_code_claim(self):
        d = base()
        d["schema"] = "lfa/1"
        allowed, forbidden = self.texts(self.claims_of(d, quotes=(0, 0)))
        self.assertEqual(allowed, ["编码有误，本报告不能评估该论证。"])
        self.assertIn("该论文的论证成立或不成立。", forbidden)

    def test_claims_rendered_in_plain_without_ids(self):
        d = base()
        r = engine.analyze(d)
        meta = self.meta()
        plain = audit_report.plain(d, r, meta)
        tech = audit_report.tech(d, r, meta)
        self.assertIn("本报告允许的声称", plain)
        self.assertIn("本报告禁止的声称", plain)
        self.assertNotRegex(plain, r"\b[APS]\d+\b")
        self.assertIn("允许的声称（限定语是声称的一部分）", tech)
        self.assertIn("禁止的声称", tech)

    def test_claims_are_json_serializable(self):
        json.dumps(self.claims_of(base()), ensure_ascii=False)

    def test_duplicate_statement_visible_in_reports(self):
        d = base()
        d["premises"].append(prem("P3", "A1", "F"))
        r = engine.analyze(d)
        meta = self.meta()
        plain = audit_report.plain(d, r, meta)
        tech = audit_report.tech(d, r, meta)
        self.assertIn("编码重复陈述", plain)
        self.assertIn("陈述重复普查", tech)
        allowed, forbidden = self.texts(audit_report.claims(d, r, meta))
        self.assertTrue(any("按去重后的命题计" in x for x in allowed))
        self.assertIn("承重前提的条数没有重复计数。", forbidden)


if __name__ == "__main__":
    unittest.main(verbosity=2)
