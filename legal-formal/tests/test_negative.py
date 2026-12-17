#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""负对照基准的回归：所有负例必须被检出，所有正对照必须零误报。"""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
import negative_controls as nc  # noqa: E402


class TestNegativeControls(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.res = nc.run()
        cls.rows = {r["id"]: r for r in cls.res["rows"]}

    def test_all_cases_match_expected(self):
        failures = [(r["id"], r["mismatches"]) for r in self.res["rows"] if not r["ok"]]
        self.assertEqual(failures, [], f"未通过用例：{failures}")

    def test_metrics(self):
        s = self.res["summary"]
        self.assertGreaterEqual(s["negative_total"], 20)
        self.assertEqual(s["negative_detected"], s["negative_total"])
        self.assertEqual(s["detection_rate"], 1.0)
        self.assertGreaterEqual(s["positive_total"], 6)
        self.assertEqual(s["positive_passed"], s["positive_total"])
        self.assertEqual(s["false_positive_rate"], 0.0)

    def test_covers_required_categories(self):
        cats = {r["category"] for r in self.res["rows"]}
        for required in ("形式谬误", "是—应当", "术语层", "可废止图式", "编码层",
                         "未证", "否证", "原子合并", "稻草人对手", "反驳未核验",
                         "真实编码变异", "引文校验", "正对照"):
            self.assertIn(required, cats)
        # 合成负例（非真实编码变异/引文校验）至少 15 个
        synthetic = [r for r in self.res["rows"]
                     if r["kind"] == "negative" and r["stage"] == "kernel"
                     and r["category"] != "真实编码变异"]
        self.assertGreaterEqual(len(synthetic), 15)

    def test_key_detections(self):
        r = self.rows["synthetic_affirming_consequent"]
        self.assertEqual(r["actual"]["status"], "REJECTED")
        self.assertIn("RULE_MISMATCH", r["actual"]["errors"])
        r = self.rows["validate_forged_stated_quote"]
        self.assertEqual(r["actual"]["exit"], 1)
        self.assertIn("P8", r["actual"]["quote_misses"])
        r = self.rows["synthetic_gap_object_has_quote"]
        self.assertEqual(r["actual"]["status"], "INVALID")
        self.assertIn("GAP_HAS_QUOTE", r["actual"]["errors"])

    def test_real_weak_panel(self):
        weak = self.res["real_weak"]
        self.assertEqual(len(weak), 3)
        for w in weak:
            self.assertTrue(w["ok"], f"{w['citekey']}：{w['mismatches']}")
            self.assertLess(w["s4"], 6.0)
            self.assertEqual(w["status"], "PROVED_WITH_GAPS")
            self.assertGreaterEqual(w["gaps"], 1)
            self.assertIsNotNone(w["audit"], "真实低分论文须有独立审计记录")
            self.assertEqual(w["audit"]["unfaithful"], 0)
            self.assertEqual(w["audit"]["covered"], w["audit"]["total"])

    def test_cli_writes_outputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            with contextlib.redirect_stdout(io.StringIO()):
                rc = nc.main(["--out-dir", tmp])
            self.assertEqual(rc, 0)
            self.assertTrue((Path(tmp) / nc.REPORT_NAME).exists())
            self.assertTrue((Path(tmp) / nc.JSON_NAME).exists())
            data = json.loads((Path(tmp) / nc.JSON_NAME).read_text(encoding="utf-8"))
            self.assertEqual(data["summary"]["real_weak_total"], 3)


if __name__ == "__main__":
    unittest.main(verbosity=2)
