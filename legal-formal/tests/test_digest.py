#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""audit_digest.py 的回归：批量体检的汇总数字必须与逐篇结果一致。"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_digest  # noqa: E402
from test_engine import rival_doc  # noqa: E402
from test_kernel import base  # noqa: E402


def write_papers(tmp):
    papers = Path(tmp) / "papers"
    papers.mkdir()
    src = Path(tmp) / "src.md"
    src.write_text("q 论文全文 q q", encoding="utf-8")
    docs = {}
    d1 = base()
    d1.update(citekey="甲篇", source_file=str(src))
    docs["甲篇"] = d1
    d2 = rival_doc()
    d2.update(citekey="乙篇", source_file=str(src))
    d2["premises"].append({"id": "P5", "formula": "~D1", "sort": "F", "bin": "stated",
                           "source": {"type": "self", "ref": ""}, "quote": "q", "boundary": "formal"})
    d2["objections"][0].update(premises=["P5"])
    docs["乙篇"] = d2
    d3 = base()
    d3.update(citekey="丙篇", source_file=str(src))
    d3["steps"][0]["rule"] = "nope"          # 编码层错误
    docs["丙篇"] = d3
    for ck, doc in docs.items():
        (papers / f"{ck}.json").write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    audits = Path(tmp) / "audits"
    audits.mkdir()
    (audits / "甲篇.json").write_text(json.dumps({
        "reviewer": "审计员", "date": "2026-12-12", "total": 3,
        "items": [{"ref": "T", "verdict": "faithful", "note": "一致"},
                  {"ref": "P1", "verdict": "unfaithful", "note": "公式多出成分"}]},
        ensure_ascii=False), encoding="utf-8")
    (audits / "丙篇.json").write_text("{broken", encoding="utf-8")
    return papers, audits


class TestDigest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.papers, self.audits = write_papers(self.tmp.name)
        self.res = audit_digest.digest(sorted(self.papers.glob("*.json")), self.audits)

    def test_counts(self):
        s = self.res["summary"]
        self.assertEqual(s["n"], 3)
        self.assertEqual(s["status"]["PROVED"], 2)
        self.assertEqual(s["status"]["INVALID"], 1)
        self.assertEqual(s["encoding_error_papers"], 1)
        self.assertEqual(s["disproved"], 0)
        self.assertEqual(s["rivals"], 1)
        self.assertEqual(s["undefeated_rivals"], 0)     # P5 与结论同公式：stated 依据，强论证
        self.assertEqual(s["unverified_defeats"], 1)
        self.assertEqual(s["gaps"], 0)
        self.assertEqual(s["proof_steps"], 2)          # 甲篇与乙篇各 1 步；丙篇编码层错误不计
        self.assertEqual(s["gap_free_steps"], 2)
        self.assertEqual(s["gap_dependent_steps"], 0)
        self.assertEqual(s["gap_dependency_rate"], 0.0)
        self.assertEqual(s["max_gap_free_chain"], 1)
        self.assertEqual(s["rules_used_distinct"], 1)  # 两篇都是 subs
        self.assertEqual(s["rule_usage"].get("subs"), 2)

    def test_audit_counts(self):
        s = self.res["summary"]
        self.assertEqual(s["audit_done"], 1)
        self.assertEqual(s["audit_none"], 1)
        self.assertEqual(s["audit_broken"], 1)
        self.assertEqual(s["audit_items"], 2)
        self.assertEqual(s["audit_unfaithful"], 1)
        self.assertEqual(s["audit_coverage_gaps"], 0)
        self.assertEqual(sorted(s["unaudited_papers"]), ["丙篇", "乙篇"])

    def test_quote_totals(self):
        self.assertEqual(self.res["summary"]["quotes"], (sum(r["quotes"][1] for r in self.res["papers"]),
                                                         sum(r["quotes"][1] for r in self.res["papers"])))

    def test_report_has_table_and_summary(self):
        txt = audit_digest.report(self.res)
        self.assertIn("论证体检总览", txt)
        self.assertIn("rules.json", txt)
        for ck in ("甲篇", "乙篇", "丙篇"):
            self.assertIn(ck, txt)
        self.assertIn("未经核验的击败", txt)
        self.assertIn("独立审计", txt)
        self.assertIn("证明质量", txt)
        self.assertIn("已审 2/3（1 不忠实）", txt)
        self.assertIn("未审计", txt)
        self.assertIn("无法读取", txt)

    def test_cli_writes_outputs(self):
        import contextlib
        import io
        out = Path(self.tmp.name) / "out"
        with contextlib.redirect_stdout(io.StringIO()):
            rc = audit_digest.main(["--papers", str(self.papers), "--audits", str(self.audits),
                                    "--out-dir", str(out)])
        self.assertEqual(rc, 0)
        self.assertTrue((out / "论证体检总览.md").exists())
        data = json.loads((out / "audit-digest.json").read_text(encoding="utf-8"))
        self.assertEqual(data["summary"]["n"], 3)
        self.assertEqual(data["summary"]["audit_done"], 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
