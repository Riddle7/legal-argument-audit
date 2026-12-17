#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""鲁棒性回归：错误输入不崩溃、结果确定、编码层/证明层退出码语义稳定。"""
import contextlib
import copy
import io
import json
import random
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
import audit_validate  # noqa: E402
import kernel  # noqa: E402
import negative_controls as nc  # noqa: E402

STATUSES = {"INVALID", "PROVED", "PROVED_WITH_GAPS", "UNPROVED", "DEFENSIBLE", "REJECTED"}
VALUES = [None, True, 123, "字符串", [], {}, [1, 2], {"x": 1}]


def _paths(obj, prefix=()):
    out = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            out.append(prefix + (k,))
            out.extend(_paths(v, prefix + (k,)))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            if i < 3:
                out.append(prefix + (i,))
                out.extend(_paths(v, prefix + (i,)))
    return out


def _setpath(doc, path, val=None, delete=False):
    cur = doc
    for p in path[:-1]:
        try:
            cur = cur[p]
        except Exception:
            return
    last = path[-1]
    try:
        if delete:
            if isinstance(cur, dict):
                cur.pop(last, None)
            elif isinstance(last, int) and last < len(cur):
                cur.pop(last)
        else:
            cur[last] = val
    except Exception:
        pass


def mutate(doc, rng, rounds=None):
    d = copy.deepcopy(doc)
    ps = _paths(d)
    for _ in range(rounds if rounds is not None else rng.randint(1, 3)):
        if not ps:
            break
        path = rng.choice(ps)
        if rng.choice(["del", "set"]) == "del":
            _setpath(d, path, delete=True)
        else:
            _setpath(d, path, rng.choice(VALUES))
        ps = _paths(d)
    return d


class TestKernelRobustness(unittest.TestCase):
    def test_malformed_docs_never_crash_and_are_deterministic(self):
        rng = random.Random(20261215)
        base = nc.base()
        for i in range(200):
            d = base if i == 0 else mutate(base, rng)
            try:
                r1 = kernel.check(d)
                r2 = kernel.check(copy.deepcopy(d))
            except Exception as e:                       # pragma: no cover
                self.fail(f"第 {i} 个变异输入抛异常：{type(e).__name__}: {e}")
            self.assertIsInstance(r1, dict)
            self.assertIn(r1.get("status"), STATUSES)
            self.assertEqual(json.dumps(r1, ensure_ascii=False, sort_keys=True),
                             json.dumps(r2, ensure_ascii=False, sort_keys=True))

    def test_kernel_does_not_mutate_input(self):
        d = nc.base()
        before = json.dumps(d, ensure_ascii=False, sort_keys=True)
        kernel.check(d)
        self.assertEqual(before, json.dumps(d, ensure_ascii=False, sort_keys=True))

    def test_top_level_non_dict(self):
        for bad in (None, [], "x", 1, True):
            r = kernel.check(bad)
            self.assertEqual(r["status"], "INVALID")
            self.assertIn("STRUCT", [e["code"] for e in r["errors"]])


class TestValidateRobustness(unittest.TestCase):
    def _run(self, tmp, name, doc_or_text):
        p = Path(tmp) / name
        if isinstance(doc_or_text, str):
            p.write_text(doc_or_text, encoding="utf-8")
        else:
            p.write_text(json.dumps(doc_or_text, ensure_ascii=False), encoding="utf-8")
        r1 = audit_validate.validate(p)
        r2 = audit_validate.validate(p)
        s1 = json.dumps({"exit": r1["exit"], "status": r1.get("status"),
                         "issues": r1["issues"]}, ensure_ascii=False, sort_keys=True)
        s2 = json.dumps({"exit": r2["exit"], "status": r2.get("status"),
                         "issues": r2["issues"]}, ensure_ascii=False, sort_keys=True)
        self.assertEqual(s1, s2)
        self.assertIn(r1["exit"], (0, 1, 2))
        return r1

    def test_malformed_json_and_weird_types_never_crash(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(self._run(tmp, "bad.json", "{broken")["exit"], 2)
            self.assertEqual(self._run(tmp, "arr.json", "[]")["exit"], 2)
            self.assertEqual(self._run(tmp, "num.json", "123")["exit"], 2)
            d = nc.base()
            d.update(citekey=123, title=True, source_file=456, theorem=[], declared_stance="x")
            self._run(tmp, "weird.json", d)
            # 随机变异 100 次，validate 与 quote_warnings 都不得崩溃
            rng = random.Random(7)
            for i in range(100):
                d = mutate(nc.base(), rng)
                p = Path(tmp) / f"m{i}.json"
                p.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
                try:
                    audit_validate.validate(p)
                except Exception as e:                   # pragma: no cover
                    self.fail(f"validate 第 {i} 个变异输入抛异常：{type(e).__name__}: {e}")

    def test_exit_code_semantics(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "src.md"
            src.write_text("q 论文全文", encoding="utf-8")
            d = nc.base()
            d["source_file"] = str(src)
            r = self._run(tmp, "t.json", d)
            self.assertEqual(r["exit"], 0)
            self.assertEqual(r["status"], "PROVED")
            # 编码层错误 -> exit 1
            d2 = copy.deepcopy(d)
            d2["steps"][0]["rule"] = "nope"
            r = self._run(tmp, "t.json", d2)
            self.assertEqual(r["exit"], 1)
            self.assertEqual(r["status"], "INVALID")
            # 证明层发现（否定前件）-> 常出报告，exit 0
            d3 = copy.deepcopy(d)
            d3["atoms"][0]["sort"] = "F"
            d3["atoms"][1]["sort"] = "F"
            d3["theorem"]["sort"] = "F"
            d3["premises"][0].update(formula="A1 -> A3", sort="F")
            d3["premises"] = [d3["premises"][0],
                              {**d3["premises"][1], "formula": "A3", "sort": "F"}]
            d3["steps"][0].update(rule="mp", **{"from": ["P1", "P2"]}, conclusion="A1")
            d3["theorem"]["formula"] = "A1"
            r = self._run(tmp, "t.json", d3)
            self.assertEqual(r["exit"], 0)
            self.assertEqual(r["status"], "REJECTED")

    def test_cli_exit_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "bad.json"
            p.write_text("{broken", encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()):
                rc = audit_validate.main([str(p)])
            self.assertEqual(rc, 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
