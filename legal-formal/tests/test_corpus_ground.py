#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""corpus_ground.py / gen_rule_doc.py 的回归：用 tempfile 造迷你语料，不读也不写真实语料。

    PYTHONDONTWRITEBYTECODE=1 python -B -X utf8 -m unittest discover -s legal-formal/tests -p "test_corpus_ground.py"
"""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import corpus_ground as cg  # noqa: E402
import gen_rule_doc as gd  # noqa: E402

DIMS = ("problem_awareness", "doctrinal_depth", "innovation",
        "opponent_handling", "structure_rhythm", "language_norm")

MINI_RULES = {
    "_meta": {"version": "test", "sorts": {"N": "规范", "F": "事实"}},
    "rules": [
        {"id": "mp", "name": "假言推理", "aka": ["肯定前件"], "family": "deductive", "kind": "strict",
         "premises": ["φ -> ψ", "φ"], "conclusion": "ψ", "split_antecedent": 1,
         "roles": ["大前提", "小前提"], "summary": "已知若φ则ψ且φ，得ψ。", "source": "命题逻辑",
         "moves": ["规范解释"], "markers": ["因此", "既然"], "cqs": []},
        {"id": "cd", "name": "二难推理", "aka": [], "family": "deductive", "kind": "strict",
         "premises": ["φ -> ψ", "χ -> ξ", "φ | χ"], "conclusion": "ψ | ξ",
         "roles": ["前提一", "前提二", "前提三"], "role_sorts": {"0": ["N"]}, "conclusion_sorts": ["N"],
         "summary": "两条路各有后果。", "source": "命题逻辑", "moves": ["反例回应", "学理评述"],
         "markers": ["要么…要么", "位阶"],
         "cqs": [{"id": "exhaustive", "text": "是否穷尽？", "hard": True},
                 {"id": "other", "text": "另一问？", "hard": False}]},
        {"id": "lex", "name": "测试元规则", "aka": [], "family": "meta", "kind": "meta",
         "premises": [], "conclusion": "", "roles": [], "summary": "只在论辩层用。", "source": "测试",
         "moves": [], "markers": ["位阶", "举重以明轻"], "cqs": []},
    ],
}

# PaperA：六维 8.5 → 高分。因此×3（摘要 1、正文 2），既然×1，要么…要么×1，位阶×1
PAPER_A = """---
citekey: "PaperA"
title: "自动驾驶中的刑事责任研究"
authors: "甲"
year: 2026
journal: "法学研究"
source: "pdfminer-laparams"
---

# 自动驾驶中的刑事责任研究

自动驾驶引发事故，因此需要讨论刑事责任。

关键词：自动驾驶；刑事责任

一、问题的提出

自动驾驶汽车发生了交通事故。因此，有必要讨论生产者的刑事责任。
既然技术尚不成熟，就应当审慎立法。因此，立法应当留有余地。

（一）具体展开

责任要么由生产者承担，要么由使用者承担。位阶不同，规范效力也不同。
"""

# PaperB：六维 6.0 → 低分。因此×2（摘要 1、正文 1），既然×2，要么…要么×1（另一处间隔 36 字，超限不计），位阶×0
PAPER_B = """---
citekey: "PaperB"
title: "过失犯归责"
authors: "乙"
year: 2025
journal: "中外法学"
source: "pdf-flow"
---

# 过失犯归责

过失犯的归责因此存在争议。

关键词：过失犯

一、问题的提出

甲因此构成了过失致人死亡罪。既然无法避免，既然无法预见，就难以归责。
要么刑法过度介入，要么刑法无所作为。
要么一方主张严格的责任规则并且要求行为人对所有可以避免的结果都承担刑事责任，要么另一方反对。
"""

# PaperC：英文，六维 6.0。含「因此」×5，但非中文篇不计入任何组。
PAPER_C = """---
citekey: "PaperC"
title: "Criminal Liability of Autonomous Vehicles"
authors: "C. Doe"
year: 2024
journal: "Law and Technology"
source: "pdfminer-laparams"
---

# Criminal Liability of Autonomous Vehicles

## Abstract

Autonomous vehicles raise difficult questions of criminal liability. This paper argues that
the existing doctrines of negligence and of objective imputation are sufficient to deal with
them. Therefore, no new legislation is needed, and courts should apply the established tests.
因此因此因此因此因此
"""

A_SECTIONS = [("一、问题的提出", "问题引入", ["规范解释", "反例回应"]),
              ("二、归责框架", "教义论证", ["规范解释"])]      # 「二、归责框架」在全文里不存在
B_SECTIONS = [("一、问题的提出", "问题引入", ["规范解释", "学理评述"])]


def make_deep(citekey, score, sections=()):
    return {
        "citekey": citekey,
        "qualitative_scores": {k: {"score": score, "evidence": ["证据"], "comment": ""} for k in DIMS},
        "structure": {"sections": [
            {"heading": h, "function": f, "moves": [{"move": m, "evidence": "证据"} for m in moves]}
            for h, f, moves in sections]},
        "borrowable_points": [],
        "verdict": "",
    }


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def build_root(root, papers, rules=MINI_RULES):
    """按仓库布局铺迷你语料：<root>/legal-formal/rules.json、paper-eval/papers、Obsidian-Vault/03-Sources。"""
    rules_path = root / "legal-formal" / "rules.json"
    write(rules_path, json.dumps(rules, ensure_ascii=False, indent=1))
    for citekey, deep, text in papers:
        write(root / "paper-eval" / "papers" / f"{citekey}.deep.json", json.dumps(deep, ensure_ascii=False))
        write(root / "Obsidian-Vault" / "03-Sources" / f"{citekey}.fulltext.md", text)
    return rules_path


def three_papers():
    return [
        ("PaperA", make_deep("PaperA", 8.5, A_SECTIONS), PAPER_A),
        ("PaperB", make_deep("PaperB", 6.0, B_SECTIONS), PAPER_B),
        ("PaperC", make_deep("PaperC", 6.0), PAPER_C),
    ]


def marker_of(result, rule_id, marker):
    rule = next(r for r in result["rules"] if r["id"] == rule_id)
    return next(m for m in rule["markers"] if m["marker"] == marker)


class TestMiniCorpus(unittest.TestCase):
    """3 篇迷你语料：1 高分、2 低分，其中 1 篇英文应被排除。"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.rules_path = build_root(self.root, three_papers())
        self.result = cg.build_anchors(self.root, self.rules_path)

    def test_groups(self):
        c = self.result["corpus"]
        self.assertEqual((c["n_deep"], c["n_with_fulltext"]), (3, 3))
        self.assertEqual((c["n_zh"], c["n_high"], c["n_low"], c["n_mid"], c["n_nonzh"]), (2, 1, 1, 0, 1))
        self.assertEqual(c["n_noscore"], 0)
        self.assertEqual([p["citekey"] for p in c["papers"] if p["band"] == "high"], ["PaperA"])
        self.assertEqual([p["citekey"] for p in c["papers"] if p["band"] == "low"], ["PaperB"])
        self.assertEqual(c["excluded_self_drafts"], [])
        self.assertEqual(c["sensitive_topic_like"], [])

    def test_marker_counts(self):
        got = {m: (marker_of(self.result, "mp", m)["all"]["count"],
                   marker_of(self.result, "mp", m)["high"]["count"],
                   marker_of(self.result, "mp", m)["low"]["count"],
                   marker_of(self.result, "mp", m)["all"]["df"],
                   marker_of(self.result, "mp", m)["high"]["df"],
                   marker_of(self.result, "mp", m)["low"]["df"])
               for m in ("因此", "既然")}
        self.assertEqual(got["因此"], (5, 3, 2, 2, 1, 1))      # 英文篇里的「因此」没有计入
        self.assertEqual(got["既然"], (3, 1, 2, 2, 1, 1))
        gap = marker_of(self.result, "cd", "要么…要么")
        self.assertEqual(gap["mode"], "gap")
        self.assertEqual((gap["all"]["count"], gap["high"]["count"], gap["low"]["count"]), (2, 1, 1))
        rank = marker_of(self.result, "lex", "位阶")
        self.assertEqual((rank["all"]["count"], rank["high"]["count"], rank["low"]["count"], rank["low"]["df"]),
                         (1, 1, 0, 0))
        self.assertEqual(rank["direction"], "高>低")
        zero = marker_of(self.result, "lex", "举重以明轻")
        self.assertEqual((zero["all"]["count"], zero["direction"], zero["examples"]), (0, "持平", []))
        self.assertEqual(self.result["zero_hit_markers"], ["举重以明轻"])

    def test_rule_level_and_rates(self):
        mp = next(r for r in self.result["rules"] if r["id"] == "mp")
        self.assertEqual((mp["marker_any"]["all"]["count"], mp["marker_any"]["all"]["df"]), (8, 2))  # 因此5+既然3
        chars = self.result["corpus"]["chars"]
        for group in cg.GROUPS:
            st = marker_of(self.result, "mp", "因此")[group]
            self.assertEqual(st["per_10k"], round(st["count"] / chars[group] * 10000, 4))
        self.assertEqual(marker_of(self.result, "lex", "位阶")["shared_with"], ["cd"])
        self.assertEqual(self.result["shared_markers"], {"位阶": ["cd", "lex"]})

    def test_moves(self):
        mv = next(r for r in self.result["rules"] if r["id"] == "mp")["moves"]
        self.assertEqual((mv["all"]["count"], mv["all"]["df"], mv["high"]["count"], mv["low"]["count"]), (3, 2, 2, 1))
        cd = next(r for r in self.result["rules"] if r["id"] == "cd")["moves"]
        self.assertEqual((cd["all"]["count"], cd["high"]["count"], cd["low"]["count"]), (2, 1, 1))
        self.assertEqual(cd["by_move"]["学理评述"]["low"]["count"], 1)
        self.assertEqual(cd["by_move"]["反例回应"]["low"]["count"], 0)
        self.assertEqual(next(r for r in self.result["rules"] if r["id"] == "lex")["moves"], {})

    def test_examples_are_verbatim(self):
        for rule in self.result["rules"]:
            for entry in rule["markers"]:
                for ex in entry["examples"]:
                    raw = (self.root / "Obsidian-Vault" / "03-Sources" / f"{ex['citekey']}.fulltext.md").read_text(
                        encoding="utf-8")
                    core = cg.strip_ws(ex["text"])
                    self.assertIn(core, cg.strip_ws(raw))                  # 全文去空白后逐字命中
                    self.assertGreaterEqual(len(core), cg.EXAMPLE_MIN_LEN)
                    self.assertLessEqual(len(core), cg.EXAMPLE_MAX_LEN)
        texts = [(ex["citekey"], cg.strip_ws(ex["text"]), ex["function"])
                 for ex in marker_of(self.result, "mp", "因此")["examples"]]
        self.assertEqual(texts, [("PaperA", "因此，有必要讨论生产者的刑事责任。", "问题引入"),
                                 ("PaperB", "甲因此构成了过失致人死亡罪。", "问题引入")])
        # 优先高分篇；摘要里的句子不作例句；间隔超限的那句虽含标记词也不必入选
        self.assertEqual(len(marker_of(self.result, "mp", "既然")["examples"]), 2)
        self.assertTrue(all("摘要" not in ex["text"] for r in self.result["rules"] for m in r["markers"]
                            for ex in m["examples"]))
        self.assertEqual(self.result["_meta"]["n_examples_verified"], 7)   # 因此/既然/要么…要么 各 2，位阶 1

    def test_cli_writes_both_outputs(self):
        out = self.root / "legal-formal" / "reports"
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cg.main(["--root", str(self.root), "--out-dir", str(out)]), 0)
        data = json.loads((out / cg.ANCHORS_NAME).read_text(encoding="utf-8"))
        self.assertEqual(data["corpus"]["n_high"], 1)
        report = (out / cg.REPORT_NAME).read_text(encoding="utf-8")
        self.assertIn("deep 3 篇 / 中文 2 篇 / 高分 1 / 低分 1", report)
        self.assertIn(cg.DISCLAIMER, report)
        self.assertIn("## 二、规则×指标总表", report)
        self.assertNotIn("\r\n", report)


class TestBands(unittest.TestCase):
    def test_weighted_total_and_bars(self):
        self.assertEqual(cg.weighted_total(make_deep("x", 8.0)), 8.0)
        self.assertEqual(cg.band_of(cg.weighted_total(make_deep("x", 8.0))), "high")    # 8.0 不被浮点算到线下
        self.assertEqual(cg.band_of(cg.weighted_total(make_deep("x", 7.0))), "mid")
        self.assertEqual(cg.band_of(cg.weighted_total(make_deep("x", 6.99))), "low")
        broken = make_deep("x", 9.0)
        del broken["qualitative_scores"]["innovation"]
        self.assertIsNone(cg.weighted_total(broken))
        self.assertEqual(cg.band_of(None), "noscore")

    def test_chinese_detection(self):
        self.assertGreaterEqual(cg.cjk_ratio_head(PAPER_A), cg.CJK_MIN_RATIO)
        self.assertLess(cg.cjk_ratio_head(PAPER_C), cg.CJK_MIN_RATIO)
        self.assertEqual(cg.classify_paper(make_deep("x", 9.0), PAPER_C)["band"], "nonzh")

    def test_mid_band_stays_out_of_contrast_and_self_drafts_are_excluded(self):
        """本地稿件（产线稿、自稿）是本工具自己的产物，进语料等于自证，一律排除。"""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        papers = three_papers() + [
            ("PaperM", make_deep("PaperM", 7.5), PAPER_B.replace("PaperB", "PaperM")),
            ("PaperS", make_deep("PaperS", 9.0), PAPER_A.replace("PaperA", "PaperS").replace(
                'source: "pdfminer-laparams"', 'source: "studio-draft"')),
        ]
        result = cg.build_anchors(root, build_root(root, papers))
        c = result["corpus"]
        self.assertEqual((c["n_deep"], c["n_with_fulltext"], c["n_zh"], c["n_high"], c["n_mid"], c["n_low"]),
                         (5, 5, 3, 1, 1, 1))
        self.assertEqual((marker_of(result, "mp", "既然")["all"]["count"],
                          marker_of(result, "mp", "既然")["low"]["count"]), (5, 2))
        self.assertEqual(c["excluded_self_drafts"], ["PaperS"])
        for rule in result["rules"]:
            for m in rule["markers"]:
                for ex in m["examples"]:
                    self.assertNotEqual(ex["citekey"], "PaperS")


class TestHelpers(unittest.TestCase):
    SECTIONS = [{"heading": "引言", "function": "问题引入", "moves": []},
                {"heading": "一、正文", "function": "教义论证", "moves": []}]

    def raw_with(self, body, title="测试"):
        return ('---\ncitekey: "X"\ntitle: "%s"\nsource: "pdf-flow"\n---\n\n# 测试\n\n'
                "摘要：这里有一句摘要，因此不算正文。\n\n关键词：测试\n\n%s" % (title, body))

    def one(self, body, sections=None):
        found = cg.example_sentences(self.raw_with(body), sections or self.SECTIONS, {"因此": None})
        return found.get("因此")

    def test_count_hits_literal_and_gap(self):
        self.assertEqual(cg.count_hits("甲因此乙因此", "因此"), 2)
        self.assertEqual(cg.count_hits("要么甲，要么乙。", "要么…要么"), 1)
        self.assertEqual(cg.count_hits("要么" + "长" * 31 + "，要么", "要么…要么"), 0)     # 间隔超限
        self.assertEqual(cg.count_hits("要么甲。要么乙。", "要么…要么"), 0)                # 间隔不能跨句读
        self.assertEqual(cg.count_hits("要么" + "长" * cg.GAP_MAX + "要么", "要么…要么"), 1)
        self.assertEqual(cg.count_hits("AB", "a", cg.marker_regex("a")), 0)                 # 字面匹配区分大小写

    def test_split_segments(self):
        stripped = cg.strip_ws("甲。乙. 丙;丁3.5 戊")
        self.assertEqual([stripped[s:e] for s, e in cg.split_segments(stripped, [])],
                         ["甲。", "乙.", "丙;", "丁3.5戊"])                            # 小数点不算句读
        cuts = cg.paragraph_cuts("甲乙\n\n丙\n\n\n丁\n")
        self.assertEqual(cuts, [2, 3, 4])

    def test_front_block_and_fragment_are_skipped(self):
        ex = self.one("一、正文\n\n上一句话很长，有逗号，有停顿，但是没有句号，因为跨页的时候被页眉块打断了，"
                      "所以它不是标题样的段\n\n因此这一句是残片，不能用。")
        self.assertIsNone(ex)            # 上一段不以句读收尾：其后是残片，不是句首

    def test_intro_is_inferred_when_heading_absent(self):
        # 正文里没有「引言」这个字面标题：题头区块之后、首个编号标题之前的文字推定为首节
        ex = self.one("这是开篇的句子，因此属于首节。\n\n一、正文\n\n正文里的句子因此可以定位。")
        self.assertEqual(cg.strip_ws(ex["text"]), "这是开篇的句子，因此属于首节。")
        self.assertEqual((ex["function"], ex["section_inferred"]), ("问题引入", True))

    def test_footnote_mark_is_trimmed_but_counts_are_not(self):
        ex = self.one("一、正文\n\n〔7〕因此这一句的脚注号要先剥掉才可以。")
        self.assertEqual(cg.strip_ws(ex["text"]), "因此这一句的脚注号要先剥掉才可以。")
        self.assertEqual(ex["function"], "教义论证")
        ex = self.one("一、正文\n\n3因此，数字脚注号也要剥掉才可以。")
        self.assertEqual(cg.strip_ws(ex["text"]), "因此，数字脚注号也要剥掉才可以。")
        body = "一、正文\n\n3名被告人因此被定罪，这里的数字是数量词。"
        self.assertEqual(cg.strip_ws(self.one(body)["text"]), cg.strip_ws(body.split("\n\n")[-1]))
        self.assertEqual(cg.count_hits(cg.strip_ws(self.raw_with(body)), "因此"), 2)      # 摘要 1 + 正文 1，计数不受剥前缀影响

    def test_glued_heading_is_trimmed(self):
        ex = self.one("一、正文\n\n1.小标题\n因此这一句前面粘着标题行。")
        self.assertEqual(cg.strip_ws(ex["text"]), "因此这一句前面粘着标题行。")

    def test_dirty_or_short_sentences_are_rejected(self):
        self.assertIsNone(self.one("一、正文\n\n因此不能用。"))                              # 短于下限
        self.assertIsNone(self.one("一、正文\n\n因此这一句有标点碎屑，，不能用，也不应该用。"))       # 标点碎屑
        self.assertIsNone(self.one("一、正文\n\n”因此这一句以闭引号开头，属于残片，不能用。"))       # 闭引号起头
        self.assertIsNone(self.one("一、正文\n\n参见某人：《某书》，载《某刊》2020年第1期，因此这是引注。"))  # 引注

    def test_half_width_terminator(self):
        ex = self.one("一、正文\n\nThis ends with a period. 因此这是下一句，长度足够用来做例句。")
        self.assertEqual(cg.strip_ws(ex["text"]), "因此这是下一句，长度足够用来做例句。")

    def test_direction(self):
        self.assertEqual(cg.direction({"per_10k": 0.0}, {"per_10k": 0.0}), ("持平", None))
        self.assertEqual(cg.direction({"per_10k": 2.0}, {"per_10k": 0.0}), ("高>低", None))
        self.assertEqual(cg.direction({"per_10k": 1.0}, {"per_10k": 3.0})[0], "低>高")
        self.assertEqual(cg.direction({"per_10k": 1.0}, {"per_10k": 1.05}), ("持平", 0.952))

    def test_verify_examples_raises_on_miss(self):
        good = {"citekey": "X", "text": "甲因此乙，这一句长度足够用来做校验。"}
        self.assertTrue(cg.check_example(good, cg.strip_ws("……" + good["text"] + "……")))
        self.assertFalse(cg.check_example({"citekey": "X", "text": "甲因此乙，这一句长度足够用来做校验"},
                                          cg.strip_ws("别的全文")))
        self.assertFalse(cg.check_example({"citekey": "X", "text": "太短"}, "太短"))
        with self.assertRaises(AssertionError):
            cg.verify_examples({"因此": [{"citekey": "X", "text": "全文里没有这一句，长度足够用来做校验。"}]},
                               lambda ck: "别的全文")
        self.assertEqual(cg.verify_examples({"因此": [good]}, lambda ck: good["text"]), 1)


class TestGenRuleDoc(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.rules_path = build_root(self.root, three_papers())
        self.anchors = cg.build_anchors(self.root, self.rules_path)

    def test_render_with_anchors(self):
        doc = gd.render(MINI_RULES, self.anchors)
        self.assertEqual(doc.splitlines()[0], "> " + gd.HEADER_NOTE)
        for needle in ("假言推理", "二难推理", "测试元规则", "## 一、演绎（deductive）", "## 二、元规则（meta）",
                       "## 三、批判性问题总表", "## 四、hard 批判性问题清单", "【hard】是否穷尽？",
                       "标记词 df 高 1 / 低 1（全库 2；共 8 次）",       # 规则级 = 因此 5 + 既然 3
                       "例句：「因此，有必要讨论生产者的刑事责任。」",
                       "排序须为：规范", "结论排序：规范", "φ → ψ", "无形式模式"):
            self.assertIn(needle, doc)
        self.assertNotIn(gd.UNANCHORED, doc)
        self.assertIn("  1. 【hard】是否穷尽？", doc)              # hard 标在批判性问题上
        self.assertNotIn("  2. 【hard】", doc)
        self.assertIn("| cd 二难推理 | exhaustive | 是否穷尽？ |", doc)

    def test_render_without_anchors(self):
        doc = gd.render(MINI_RULES, None)
        self.assertIn(gd.UNANCHORED, doc)
        self.assertNotIn("df 高", doc)
        partial = {"rules": [{"id": "mp", "markers": [], "marker_any": None, "moves": {}}]}
        doc = gd.render(MINI_RULES, partial)
        self.assertEqual(doc.count(gd.UNANCHORED), 2)         # 锚定数据里只有 mp；cd、lex 写「未锚定」
        self.assertIn("- 语料锚点：无标记词。", doc)

    def test_cli(self):
        out = self.root / "skill" / "references" / "rule-library.md"
        anchors_path = self.root / "anchors.json"
        write(anchors_path, json.dumps(self.anchors, ensure_ascii=False))
        missing = self.root / "no-such-anchors.json"
        with contextlib.redirect_stdout(io.StringIO()) as captured:
            self.assertEqual(gd.main(["--rules", str(self.rules_path), "--anchors", str(anchors_path),
                                      "--out", str(out)]), 0)
            self.assertNotIn(gd.UNANCHORED, captured.getvalue())
            text = out.read_text(encoding="utf-8")
            self.assertEqual(text.splitlines()[0], "> " + gd.HEADER_NOTE)
            self.assertIn("假言推理", text)
            self.assertIn("df 高 1 / 低 1", text)
            self.assertNotIn("\r\n", text)
            self.assertEqual(gd.main(["--rules", str(self.rules_path), "--anchors", str(missing),
                                      "--out", str(out)]), 0)              # 锚定文件不存在：照常生成，写「未锚定」
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(gd.main(["--rules", str(self.root / "no-such-rules.json"), "--out", str(out)]), 2)
        self.assertIn(gd.UNANCHORED, out.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
