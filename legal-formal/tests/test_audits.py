#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""独立审计记录的回归：记录必须可读、覆盖全部可审项，且金标三篇必须有记录。

内核核「证明项对不对」，独立审计核「证明项忠不忠于原文」。没有记录就是没有审计——
报告会标「未经独立审计」，本测试把「金标必须有记录」钉成门控，而不是写在文档里的建议。
"""
import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_report  # noqa: E402

AUDIT_DIR = HERE / "audits"
PAPERS = HERE / "papers"
GOLD = [
    "蓝学友论法定犯的保护法益2024",
    "张峰铭刑法是后置法吗2023",
    "马寅翔使用性盗窃的可罚性之否定——兼论法益与构成要件解释的关系2015",
]


def audit_refs(doc: dict) -> list[str]:
    """一份编码的全部可审项：定理 + 前提 + 缺口 + 步骤 + 对手 + 反驳。"""
    refs = ["T"]
    for key in ("premises", "gaps", "steps", "rivals", "objections"):
        refs += [x["id"] for x in (doc.get(key) or [])]
    return refs


class TestAudits(unittest.TestCase):
    def test_audit_dir_exists(self):
        self.assertTrue(AUDIT_DIR.is_dir(), "独立审计目录 legal-formal/audits 缺失")

    def test_records_wellformed_and_cover_items(self):
        records = sorted(AUDIT_DIR.glob("*.json"))
        self.assertTrue(records, "没有任何独立审计记录")
        for p in records:
            with self.subTest(audit=p.name):
                a = json.loads(p.read_text(encoding="utf-8"))
                self.assertIsInstance(a, dict)
                self.assertTrue(a.get("reviewer"), "缺 reviewer")
                self.assertTrue(a.get("date"), "缺 date")
                self.assertIn("total", a)
                items = [x for x in a.get("items") or [] if isinstance(x, dict)]
                self.assertTrue(items, "审计没有逐项判定")
                self.assertEqual(a["total"], len(items), "total 与 items 数不一致")
                refs = [x.get("ref") for x in items]
                self.assertEqual(len(refs), len(set(refs)), "同一 ref 被判了两次")
                for it in items:
                    self.assertIn(it.get("verdict"), {"faithful", "unfaithful", "coverage_gap"},
                                  f"{it.get('ref')} 的 verdict 非法")
                    self.assertTrue((it.get("note") or "").strip(), f"{it.get('ref')} 缺理由")
                paper = PAPERS / p.name
                self.assertTrue(paper.exists(), "审计记录没有对应的编码")
                doc = json.loads(paper.read_text(encoding="utf-8"))
                expected = set(audit_refs(doc))
                missing = expected - set(refs)
                self.assertFalse(missing, f"审计未覆盖：{'、'.join(sorted(missing))}")

    def test_gold_papers_are_audited(self):
        for ck in GOLD:
            with self.subTest(citekey=ck):
                audit = audit_report.load_audit(ck, AUDIT_DIR)
                self.assertIsNotNone(audit, "金标没有独立审计记录")
                self.assertFalse(audit.get("broken"), "审计记录无法读取")
                self.assertGreater(audit["covered"], 0, "审计记录为空")


if __name__ == "__main__":
    unittest.main(verbosity=2)
