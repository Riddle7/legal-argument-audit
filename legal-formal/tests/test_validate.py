#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""audit_validate 的引文格式提示：完整句、摘要取源、次要主张引文。"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_validate  # noqa: E402
from test_kernel import base  # noqa: E402


class TestQuoteWarnings(unittest.TestCase):
    def test_quote_truncated(self):
        d = {"theorem": {"quote": "这句话没有句号", "section": "四、结论"},
             "declared_stance": {"quote": "这是一句完整的话。", "section": "四、结论"}}
        ws = audit_validate.quote_warnings(d)
        self.assertEqual([w["code"] for w in ws], ["QUOTE_TRUNCATED"])
        self.assertEqual(ws[0]["where"], "theorem")

    def test_theorem_from_abstract(self):
        d = {"theorem": {"quote": "完整句。", "section": "内容提要"},
             "declared_stance": {"quote": "完整句。", "section": "六、结语"}}
        ws = audit_validate.quote_warnings(d)
        self.assertIn("THEOREM_FROM_ABSTRACT", [w["code"] for w in ws])

    def test_short_quote_warning(self):
        """过短引文易歧义命中（如「法益」）：只提示、不改变退出码。"""
        d = base()
        d["premises"][0]["quote"] = "法益"
        d["theorem"]["quote"] = "这是一句足够长的完整定理引文。"
        ws = audit_validate.quote_warnings(d)
        self.assertIn("QUOTE_SHORT", [w["code"] for w in ws])
        self.assertIn("P1", [w["where"] for w in ws if w["code"] == "QUOTE_SHORT"])

    def test_secondary_claims_quotes_collected(self):
        d = base()
        d["secondary_claims"] = [{"label": "第二项", "quote": "q", "section": "结论"}]
        tags = [t for t, _ in audit_validate.collect_quotes(d)]
        self.assertIn("secondary:0", tags)

    def test_validate_attaches_warnings(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "src.md"
            src.write_text("q q q", encoding="utf-8")
            d = base()
            d["source_file"] = str(src)
            d["theorem"]["section"] = "内容提要"
            d["declared_stance"]["section"] = "六、结语"
            d["secondary_claims"] = [{"label": "第二项", "quote": "q", "section": "结语"}]
            p = Path(tmp) / "t.json"
            p.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
            res = audit_validate.validate(p)
            codes = [w["code"] for w in res["quote_warnings"]]
            self.assertIn("QUOTE_TRUNCATED", codes)
            self.assertIn("THEOREM_FROM_ABSTRACT", codes)
            self.assertEqual(res["quotes"][0], res["quotes"][1])


if __name__ == "__main__":
    unittest.main(verbosity=2)
