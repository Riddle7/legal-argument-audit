#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""负对照基准：工具在该拒绝时是否拒绝，正对照是否零误报。

已有 17 篇真实论文编码全部落在 PROVED / PROVED_WITH_GAPS，证明层发现为 0——
这说明编码自洽，但不能说明内核有判别力。本基准用两类样本补上这一证据：

- 合成负对照：在最小 lfa/2 证明项里注入形式谬误、是—应当裂隙、术语错配、
  硬批判性问题未回应、编码层错误、未证结论、循环论证、稻草人对手、未核验反驳、
  伪造 stated 引文等；
- 真实编码变异：对金标/泛化编码做定点变异（换结论、删 steel_man、加合并原子、
  改坏引用、把 gap 伪装成 stated 并配假引文等），验证同样的拒绝能力。

每个案例写清预期（状态 / 错误码 / 警告 / 退出码）；`detected` 表示预期全部命中。
正对照还必须零错误、零警告，否则计为误报。数字由脚本现场产出，不手抄。

用法：
    python -B -X utf8 legal-formal/negative_controls.py [--out-dir DIR]
输出：reports/负对照基准.md、reports/negative-controls.json
退出码：0 全部符合预期；1 有未检出或误报
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import audit_validate  # noqa: E402
import engine  # noqa: E402
import kernel  # noqa: E402

REPORT_NAME = "负对照基准.md"
JSON_NAME = "negative-controls.json"


def prem(i, f, s, bin_="stated", boundary="formal", ref="", typ="self", reason=""):
    p = {"id": i, "formula": f, "sort": s, "bin": bin_,
         "source": {"type": typ, "ref": ref}, "quote": "q", "boundary": boundary}
    if reason:
        p["reason"] = reason
        p.pop("quote", None)
        p.pop("source", None)
    return p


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
        "steps": [{"id": "S1", "rule": "subs", "from": ["P1", "P2"],
                   "conclusion": "A3", "quote": "q"}],
        "rivals": [], "objections": [], "criteria": [], "candidates": [],
        "selection": {}, "not_encoded": ["无"], "confidence": "high", "notes": "",
    }


def _paper(name):
    return json.loads((HERE / "papers" / f"{name}.json").read_text(encoding="utf-8"))


def _rival_doc(with_objection=True, obj_support="argued", with_steel=True,
               source=None, obj_premises=None, obj_rule=None):
    d = base()
    d["atoms"] += [
        {"id": "D1", "label": "价值可独立成为对象", "sort": "F"},
        {"id": "C1", "label": "价值取得论", "sort": "N"},
    ]
    rv = {"id": "R1", "label": "价值取得论", "conclusion": "C1", "premises": ["D1"],
          "attacks": [{"target": "T", "type": "rebut"}], "steel_man": "最强版本：s", "quote": "q"}
    if not with_steel:
        rv.pop("steel_man", None)
    if source:
        rv["source"] = source
    d["rivals"] = [rv]
    if with_objection:
        ob = {"id": "O1", "target": "R1", "type": "undermine", "conclusion": "~D1",
              "support": obj_support, "quote": "q"}
        if obj_premises is not None:
            ob["premises"] = obj_premises
        if obj_rule:
            ob["rule"] = obj_rule
        d["objections"] = [ob]
    return d


def _term_doc(mismatch=False):
    d = base()
    d["atoms"] = [
        {"id": "A1", "label": "甲=乙", "sort": "D", "identity": ["甲", "乙"]},
        {"id": "A2", "label": "甲有性质P", "sort": "F",
         "predication": {"subject": "甲", "predicate": "有性质P"}},
        {"id": "A3", "label": "乙有性质Q" if mismatch else "乙有性质P", "sort": "F",
         "predication": {"subject": "乙", "predicate": "有性质Q" if mismatch else "有性质P"}},
    ]
    d["theorem"] = {"formula": "A3", "sort": "F", "quote": "q"}
    d["premises"] = [prem("P1", "A1", "D", "definitional"), prem("P2", "A2", "F")]
    d["steps"] = [{"id": "S1", "rule": "def_sub", "from": ["P1", "P2"],
                   "conclusion": "A3", "quote": "q"}]
    return d


def _category_doc(mismatch=False):
    d = base()
    d["atoms"] = [
        {"id": "A1", "label": "财产性利益属于物", "sort": "V",
         "category": {"member": "财产性利益", "category": "物"}},
        {"id": "A2", "label": "物可以被盗窃", "sort": "N",
         "predication": {"subject": "物权" if mismatch else "物", "predicate": "可以被盗窃"}},
        {"id": "A3", "label": "财产性利益可以被盗窃", "sort": "V",
         "predication": {"subject": "财产性利益", "predicate": "可以被盗窃"}},
    ]
    d["theorem"] = {"formula": "A3", "sort": "V", "quote": "q"}
    d["premises"] = [prem("P1", "A1", "V"), prem("P2", "A2", "N")]
    d["steps"] = [{"id": "S1", "rule": "category_membership", "from": ["P1", "P2"],
                   "conclusion": "A3", "quote": "q"}]
    return d


def _defeasible_doc():
    d = base()
    d["atoms"] = [{"id": "A1", "label": "通常情形X", "sort": "E"},
                  {"id": "A3", "label": "本案Y", "sort": "F"}]
    d["theorem"] = {"formula": "A3", "sort": "F", "quote": "q"}
    d["premises"] = [prem("P1", "A1 -> A3", "E"), prem("P2", "A1", "E")]
    d["steps"] = [{"id": "S1", "rule": "subs_emp", "from": ["P1", "P2"],
                   "conclusion": "A3", "quote": "q",
                   "cq": {"in_scope": {"status": "answered", "quote": "q"},
                          "strength": {"status": "answered", "quote": "q"}}}]
    return d


def _standard_doc():
    d = base()
    d["atoms"] = [
        {"id": "A1", "label": "着手以开始实施构成要件行为为准", "sort": "V"},
        {"id": "A2", "label": "本案仅达成合意", "sort": "F"},
        {"id": "A3", "label": "本案尚未着手", "sort": "V"},
    ]
    d["theorem"] = {"formula": "A3", "sort": "V", "quote": "q"}
    d["premises"] = [prem("P1", "A1", "V"), prem("P2", "A2", "F")]
    d["steps"] = [{"id": "S1", "rule": "standard_application", "from": ["P1", "P2"],
                   "conclusion": "A3", "quote": "q",
                   "cq": {"applicability": {"status": "answered", "quote": "q"},
                          "standard_validity": {"status": "answered", "quote": "q"}}}]
    return d


def _systematic_doc(open_hard=False):
    d = base()
    d["atoms"] = [
        {"id": "A1", "label": "本解释采标准甲", "sort": "N"},
        {"id": "A2", "label": "另一规范采标准甲", "sort": "N"},
        {"id": "A3", "label": "本解释应与另一规范协调", "sort": "N"},
        {"id": "A4", "label": "本解释与另一规范体系一致", "sort": "N"},
    ]
    d["theorem"] = {"formula": "A4", "sort": "N", "quote": "q"}
    d["premises"] = [prem("P1", "A1", "N"), prem("P2", "A2", "N"), prem("P3", "A3", "N")]
    d["steps"] = [{"id": "S1", "rule": "systematic_consistency", "from": ["P1", "P2", "P3"],
                   "conclusion": "A4", "quote": "q",
                   "cq": {"same_standard": {"status": "open" if open_hard else "answered", "quote": "q"},
                          "system_scope": {"status": "na", "note": "x"},
                          "real_conflict": {"status": "na", "note": "x"}}}]
    return d


def _gap_doc():
    d = base()
    d["premises"] = d["premises"][1:]
    d["gaps"] = [{"id": "G1", "formula": "A1 -> A3", "sort": "N", "kind": "rule", "reason": "原文未写"}]
    d["steps"] = [{"id": "S1", "rule": "mp", "from": ["G1", "P2"], "conclusion": "A3", "quote": "q"}]
    return d


def _blue():
    return _paper("蓝学友论法定犯的保护法益2024")


def _forge_gap_as_stated():
    d = _blue()
    g1 = next(g for g in d["gaps"] if g["id"] == "G1")
    d["premises"].append({"id": "P8", "formula": g1["formula"], "sort": g1["sort"],
                          "bin": "stated", "source": {"type": "self", "ref": ""},
                          "quote": "这句完全不在原文里", "section": "x", "boundary": "formal"})
    d["gaps"] = [g for g in d["gaps"] if g["id"] != "G1"]
    for s in d["steps"]:
        s["from"] = ["P8" if r == "G1" else r for r in s["from"]]
    return d


def make_cases():
    cases = []

    def add(cid, kind, stage, category, note, doc, **expect):
        cases.append({"id": cid, "kind": kind, "stage": stage, "category": category,
                      "note": note, "doc": doc, "expect": expect})

    # ---------- 合成负对照：形式谬误 ----------
    d = base()
    d["atoms"] = [{"id": "A1", "label": "甲", "sort": "F"}, {"id": "A3", "label": "乙", "sort": "F"}]
    d["theorem"] = {"formula": "A1", "sort": "F", "quote": "q"}
    d["premises"] = [prem("P1", "A1 -> A3", "F"), prem("P2", "A3", "F")]
    d["steps"] = [{"id": "S1", "rule": "mp", "from": ["P1", "P2"], "conclusion": "A1", "quote": "q"}]
    add("synthetic_affirming_consequent", "negative", "kernel", "形式谬误",
        "由 A→B 与 B 推 A（肯定后件）", d, status="REJECTED", errors=["RULE_MISMATCH"])

    d = base()
    d["atoms"] = [{"id": "A1", "label": "甲", "sort": "F"}, {"id": "A3", "label": "乙", "sort": "F"}]
    d["theorem"] = {"formula": "~A3", "sort": "F", "quote": "q"}
    d["premises"] = [prem("P1", "A1 -> A3", "F"), prem("P2", "~A1", "F")]
    d["steps"] = [{"id": "S1", "rule": "mp", "from": ["P1", "P2"], "conclusion": "~A3", "quote": "q"}]
    add("synthetic_denying_antecedent", "negative", "kernel", "形式谬误",
        "由 A→B 与 ¬A 推 ¬B（否定前件）", d, status="REJECTED", errors=["RULE_MISMATCH"])

    # 是—应当
    d = base()
    d["premises"] = [prem("P1", "A1 -> A3", "F"), prem("P2", "A1", "F")]
    d["steps"][0]["rule"] = "mp"
    add("synthetic_is_ought_gap", "negative", "kernel", "是—应当",
        "纯事实/经验前提（含条件句）推出规范结论", d, status="REJECTED", errors=["IS_OUGHT_GAP"])

    # 术语层
    add("synthetic_term_mismatch", "negative", "kernel", "术语层",
        "def_sub 谓词对不上（把「有性质P」写成「有性质Q」）", _term_doc(mismatch=True),
        status="REJECTED", errors=["TERM_MISMATCH"])
    add("synthetic_category_mismatch", "negative", "kernel", "术语层",
        "category_membership 的类别与述谓主词对不上（物 / 物权）", _category_doc(mismatch=True),
        status="REJECTED", errors=["TERM_MISMATCH"])

    # 可废止图式硬 CQ
    add("synthetic_hard_cq_open", "negative", "kernel", "可废止图式",
        "systematic_consistency 的强制问题 same_standard 标 open", _systematic_doc(open_hard=True),
        status="REJECTED", errors=["HARD_CQ_OPEN"])

    # 编码层
    d = base()
    d["steps"][0]["rule"] = "modus_ponens"
    add("synthetic_unknown_rule", "negative", "kernel", "编码层",
        "规则名写错（modus_ponens 不在规则库）", d, status="INVALID", errors=["UNKNOWN_RULE"])

    d = base()
    d["atoms"][0]["sort"] = "N"
    add("synthetic_sort_mismatch", "negative", "kernel", "编码层",
        "前提排序（F）与原子排序（N）不一致", d, status="INVALID", errors=["SORT_MISMATCH"])

    d = base()
    del d["premises"][0]["bin"]
    add("synthetic_bin_missing", "negative", "kernel", "编码层",
        "前提缺来源档 bin", d, status="INVALID", errors=["BIN_MISSING"])

    d = base()
    d["premises"][0].update(bin="gap", reason="x")
    add("synthetic_gap_premise_has_quote", "negative", "kernel", "编码层",
        "bin=gap 的前提带引文（把没写出来的东西伪装成有出处）", d,
        status="INVALID", errors=["GAP_HAS_QUOTE"])

    d = _blue()
    d["gaps"][0]["quote"] = "故意加上的引文"
    add("synthetic_gap_object_has_quote", "negative", "kernel", "编码层",
        "缺口对象 gap 带引文", d, status="INVALID", errors=["GAP_HAS_QUOTE"])

    d = base()
    d["steps"][0]["from"] = ["P1", "P9"]
    add("synthetic_bad_ref", "negative", "kernel", "编码层",
        "步骤引用了不存在的 P9", d, status="INVALID", errors=["BAD_REF"])

    d = base()
    d["premises"][0]["source"]["type"] = "blog"
    add("synthetic_unknown_source_type", "negative", "kernel", "编码层",
        "source.type 不在枚举之内", d, status="INVALID", errors=["SOURCE_TYPE"])

    # 未证 / 否证
    d = base()
    d["steps"] = []
    add("synthetic_unproved", "negative", "kernel", "未证",
        "前提推不出结论、没有证明步骤", d, status="UNPROVED")

    d = base()
    d["atoms"].append({"id": "A4", "label": "x", "sort": "F"})
    d["premises"] += [prem("P3", "A4 -> ~A3", "N"), prem("P4", "A4", "F")]
    add("synthetic_disproved", "negative", "kernel", "否证",
        "自述前提能推出结论的否定", d, status="PROVED", disproved=True)

    # 警告层
    d = base()
    d["premises"].append(prem("P3", "A3", "N", boundary="boundary"))
    add("synthetic_petitio", "negative", "kernel", "循环论证",
        "结论本身被列为前提", d, status="PROVED", warnings=["PETITIO"])

    d = base()
    d["atoms"].append({"id": "A4", "label": "该规则应当维护秩序并且保障自由", "sort": "V"})
    add("synthetic_atom_compound", "negative", "kernel", "原子合并",
        "原子标签把两个可分别否定的主张合并（并且）", d,
        status="PROVED", warnings=["ATOM_COMPOUND"])

    add("synthetic_strawman_rival", "negative", "kernel", "稻草人对手",
        "对手缺 steel_man（弱化对手）", _rival_doc(with_objection=False, with_steel=False),
        status="PROVED", warnings=["STEEL_MAN_MISSING"])

    add("synthetic_rival_source_weak", "negative", "kernel", "稻草人对手",
        "对手来源是作者自己的让步（author_concession）",
        _rival_doc(with_objection=False, source="author_concession"),
        status="PROVED", warnings=["RIVAL_SOURCE_WEAK"])

    add("synthetic_objection_unverified", "negative", "kernel", "反驳未核验",
        "反驳标 argued 但既无 rule 也无同式前提",
        _rival_doc(with_objection=True, obj_support="argued"),
        status="PROVED", warnings=["OBJ_UNVERIFIED"])

    d = _rival_doc(with_objection=True, obj_support="argued", obj_premises=["P5"])
    d["premises"].append(prem("P5", "~D1", "F"))
    add("synthetic_objection_conclusion_only", "negative", "kernel", "反驳未核验",
        "反驳没给 rule，只靠同式明述前提「~D1」核了结论句", d,
        status="PROVED", warnings=["OBJ_CONCLUSION_ONLY"])

    # ---------- 真实编码变异 ----------
    d = _blue()
    d["steps"][3]["conclusion"] = "A1"
    add("mutation_blue_wrong_conclusion", "negative", "kernel", "真实编码变异",
        "蓝学友 S4 把结论换成 A1（mp 不接受）", d, status="REJECTED", errors=["RULE_MISMATCH"])

    d = _blue()
    d["theorem"]["formula"] = "D1"
    add("mutation_blue_theorem_unreachable", "negative", "kernel", "真实编码变异",
        "蓝学友定理改成未推导的 D1（且被 P6 的 ~D1 否证）", d,
        status="UNPROVED", disproved=True)

    d = _paper("张峰铭刑法是后置法吗2023")
    d["rivals"][0].pop("steel_man", None)
    add("mutation_zhang_strawman", "negative", "kernel", "真实编码变异",
        "张峰铭 R1 删掉 steel_man", d, status="PROVED_WITH_GAPS", warnings=["STEEL_MAN_MISSING"])

    d = _paper("马寅翔使用性盗窃的可罚性之否定——兼论法益与构成要件解释的关系2015")
    d["atoms"].append({"id": "A30", "label": "该行为应当受处罚并且应当被禁止", "sort": "V"})
    add("mutation_ma_compound_atom", "negative", "kernel", "真实编码变异",
        "马寅翔加入一个合并两个主张的原子", d, status="PROVED", warnings=["ATOM_COMPOUND"])

    d = _paper("陈璇论受贿罪着手实行的认定标准2026")
    d["steps"][1]["from"] = ["S1", "P99"]
    add("mutation_chen_bad_ref", "negative", "kernel", "真实编码变异",
        "陈璇 S2 引用不存在的 P99", d, status="INVALID", errors=["BAD_REF"])

    # ---------- 引文校验层（audit_validate） ----------
    add("validate_forged_stated_quote", "negative", "validate", "引文校验",
        "蓝学友把 G1 改写成 stated 前提并配假引文——内核单独会放行，引文校验必须拒绝",
        _forge_gap_as_stated(), status="PROVED_WITH_GAPS", exit=1, quote_misses=["P8"])

    d = _blue()
    d["theorem"]["quote"] = d["theorem"]["quote"][:-1]
    add("validate_truncated_theorem_quote", "negative", "validate", "引文校验",
        "蓝学友定理引文截掉句号（引文命中但格式提示）", d,
        status="PROVED_WITH_GAPS", exit=0, quote_warnings=["QUOTE_TRUNCATED"])

    # ---------- 正对照 ----------
    add("positive_subs", "positive", "kernel", "正对照",
        "标准 subs 涵摄：证明成立、无缺口", base(), status="PROVED")
    d = base()
    d["steps"][0]["rule"] = "mp"
    add("positive_mp", "positive", "kernel", "正对照",
        "mp 假言推理：证明成立、无缺口", d, status="PROVED")
    add("positive_gap", "positive", "kernel", "正对照",
        "带一处缺口的前提链：PROVED_WITH_GAPS", _gap_doc(), status="PROVED_WITH_GAPS")
    add("positive_defeasible", "positive", "kernel", "正对照",
        "subs_emp + 批判性问题已回应：DEFENSIBLE", _defeasible_doc(), status="DEFENSIBLE")
    add("positive_standard", "positive", "kernel", "正对照",
        "standard_application + 批判性问题已回应：DEFENSIBLE", _standard_doc(), status="DEFENSIBLE")
    add("positive_term", "positive", "kernel", "正对照",
        "def_sub 术语层等值替代：PROVED", _term_doc(), status="PROVED")
    add("positive_category", "positive", "kernel", "正对照",
        "category_membership 类别归属：PROVED", _category_doc(), status="PROVED")
    add("positive_objection_verified", "positive", "kernel", "正对照",
        "反驳带 rule 经内核核验，对手被击败且无警告",
        _verified_objection_doc(), status="PROVED")

    return cases


def _verified_objection_doc():
    d = _rival_doc(with_objection=True, obj_support="argued",
                   obj_premises=["P3", "P4"], obj_rule="mt")
    d["atoms"].append({"id": "A9", "label": "可被单独占有", "sort": "F"})
    d["premises"] += [prem("P3", "D1 -> A9", "F"), prem("P4", "~A9", "F")]
    return d


CASES = make_cases()


def _synthetic_quote_text(doc, exclude=()):
    """公开仓库不随附受版权保护的论文全文。

    引文校验类测试只需要“一份包含编码内引文的文本”——这里把编码收集到的引文拼成
    合成全文（不包含预期应当 miss 的标签），用来在无本地语料时仍能测试引文命中逻辑。
    """
    parts = [q for tag, q in audit_validate.collect_quotes(doc) if tag not in exclude]
    return "\n".join(parts) + "\n"


def evaluate_case(case):
    """跑一个案例，返回实际结果与是否命中预期。"""
    exp = case["expect"]
    doc = case["doc"]
    if case["stage"] == "validate":
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / f"{doc.get('citekey', 'case')}.json"
            work = copy.deepcopy(doc)
            if audit_validate.resolve_source(work.get("source_file", "")) is None:
                src = Path(tmp) / "synthetic.fulltext.md"
                src.write_text(_synthetic_quote_text(work, exclude=tuple(exp.get("quote_misses", []))),
                               encoding="utf-8")
                work["source_file"] = str(src)
            p.write_text(json.dumps(work, ensure_ascii=False), encoding="utf-8")
            v = audit_validate.validate(p)
        actual = {
            "status": v.get("status"), "exit": v["exit"],
            "errors": [e["code"] for e in v.get("errors", [])],
            "findings": [e["code"] for e in v.get("findings", [])],
            "warnings": [w["code"] for w in v.get("warnings", [])],
            "quote_warnings": [w["code"] for w in v.get("quote_warnings", [])],
            "quote_misses": list(v.get("quote_misses", [])),
        }
    else:
        r = engine.analyze(doc)
        k = r["kernel"]
        actual = {
            "status": r["status"],
            "errors": [e["code"] for e in k["errors"]],
            "warnings": [w["code"] for w in k["warnings"]],
            "disproved": bool(r.get("disproved")),
        }
    mismatches = []
    for key in ("status", "exit", "disproved"):
        if key in exp and actual.get(key) != exp[key]:
            mismatches.append(f"{key}: 期望 {exp[key]!r}，实际 {actual.get(key)!r}")
    for key in ("errors", "warnings", "quote_warnings", "quote_misses"):
        for code in exp.get(key, []):
            if code not in actual.get(key, []):
                mismatches.append(f"缺 {key}:{code}")
    if case["kind"] == "positive":
        if actual.get("errors") or actual.get("warnings") or actual.get("findings"):
            mismatches.append("正对照出现错误/警告/发现（误报）")
    return {"id": case["id"], "kind": case["kind"], "stage": case["stage"],
            "category": case["category"], "note": case["note"], "expect": exp,
            "actual": actual, "ok": not mismatches, "mismatches": mismatches}


REAL_WEAK = [
    {"citekey": "白洁环境监管渎职犯罪相关问题探讨2016", "s4": 5.20,
     "note": "检察实务问题—对策文；教义论证缺席、无具名对手",
     "expect": {"status": "PROVED_WITH_GAPS", "exit": 0, "min_gaps": 1, "max_rivals": 0}},
    {"citekey": "徐忠麟我国离子型稀土开发中环境问题的法律思考2013", "s4": 5.30,
     "note": "环境资源法问题—对策文；立法论替代教义论证、无具名对手",
     "expect": {"status": "PROVED_WITH_GAPS", "exit": 0, "min_gaps": 1, "max_rivals": 0}},
    {"citekey": "胡雅岚论数据犯罪的刑法分级规制2026", "s4": 5.40,
     "note": "数据犯罪立法论；教义推演浅、对手回应蜻蜓点水",
     "expect": {"status": "PROVED_WITH_GAPS", "exit": 0, "min_gaps": 1,
                "min_unverified_defeats": 1, "min_matrix_issues": 1,
                "warnings": ["RIVAL_SOURCE_WEAK", "OBJ_CONCLUSION_ONLY"]}},
]


def _audit_summary(ck):
    p = HERE / "audits" / f"{ck}.json"
    if not p.exists():
        return None
    try:
        a = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {"broken": True}
    items = [x for x in (a.get("items") or []) if isinstance(x, dict)]
    return {"covered": len(items), "total": a.get("total"),
            "unfaithful": sum(1 for x in items if x.get("verdict") == "unfaithful"),
            "coverage_gaps": sum(1 for x in items if x.get("verdict") == "coverage_gap"),
            "reviewer": a.get("reviewer", ""), "date": a.get("date", "")}


def real_weak_panel():
    """真实低分论文画像：不要求出现错误码，只验证低分论证的预期结构特征与审计状态。"""
    rows = []
    for spec in REAL_WEAK:
        ck = spec["citekey"]
        p = HERE / "papers" / f"{ck}.json"
        row = {"citekey": ck, "s4": spec["s4"], "note": spec["note"],
               "audit": _audit_summary(ck), "ok": False, "mismatches": []}
        if not p.exists():
            row["mismatches"].append("编码缺失")
            rows.append(row)
            continue
        d = json.loads(p.read_text(encoding="utf-8"))
        if audit_validate.resolve_source(d.get("source_file", "")) is None:
            # 公开仓库不含受版权保护的全文：用编码内引文拼合成全文测试引文校验逻辑。
            with tempfile.TemporaryDirectory() as tmp:
                src = Path(tmp) / "synthetic.fulltext.md"
                src.write_text(_synthetic_quote_text(d), encoding="utf-8")
                work = copy.deepcopy(d)
                work["source_file"] = str(src)
                q = Path(tmp) / f"{ck}.json"
                q.write_text(json.dumps(work, ensure_ascii=False), encoding="utf-8")
                v = audit_validate.validate(q)
        else:
            v = audit_validate.validate(p)
        r = engine.analyze(d)
        k = r["kernel"]
        deb = r.get("debate") or {}
        warnings = sorted({w["code"] for w in k["warnings"]})
        row.update({
            "status": r["status"], "exit": v["exit"], "quotes": v.get("quotes"),
            "gaps": len(k["closure"]["gaps"]), "necessary_gaps": len(r.get("necessary_gaps") or []),
            "top_gaps": r.get("top_gaps") or [], "rivals": len(k["rivals"]),
            "undefeated_rivals": len(deb.get("undefeated_rivals") or []),
            "unverified_defeats": len(deb.get("unverified_defeats") or []),
            "matrix_issues": engine.matrix_issue_count(r["matrix"]) if r.get("matrix") else 0,
            "warnings": warnings, "confidence": d.get("confidence"),
        })
        exp = spec["expect"]
        mm = row["mismatches"]
        for key in ("status", "exit"):
            if key in exp and row.get(key) != exp[key]:
                mm.append(f"{key}: 期望 {exp[key]!r}，实际 {row.get(key)!r}")
        if row.get("gaps", 0) < exp.get("min_gaps", 0):
            mm.append(f"缺口 {row.get('gaps')} < {exp['min_gaps']}")
        if "max_rivals" in exp and row.get("rivals", 0) > exp["max_rivals"]:
            mm.append(f"对手 {row.get('rivals')} > {exp['max_rivals']}")
        if row.get("unverified_defeats", 0) < exp.get("min_unverified_defeats", 0):
            mm.append(f"未经核验的击败 {row.get('unverified_defeats')} < {exp['min_unverified_defeats']}")
        if row.get("matrix_issues", 0) < exp.get("min_matrix_issues", 0):
            mm.append(f"矩阵问题 {row.get('matrix_issues')} < {exp['min_matrix_issues']}")
        for code in exp.get("warnings", []):
            if code not in warnings:
                mm.append(f"缺警告 {code}")
        audit = row.get("audit")
        if not audit:
            mm.append("缺独立审计记录")
        elif audit.get("broken"):
            mm.append("审计记录无法读取")
        elif audit.get("unfaithful", 0) > 0:
            mm.append(f"审计有 {audit['unfaithful']} 项不忠实")
        elif audit.get("covered", 0) < (audit.get("total") or 0):
            mm.append("审计未覆盖全部可审项")
        row["ok"] = not mm
        rows.append(row)
    return rows


def run(cases=None):
    rows = [evaluate_case(c) for c in (cases or CASES)]
    neg = [r for r in rows if r["kind"] == "negative"]
    pos = [r for r in rows if r["kind"] == "positive"]
    neg_ok = sum(1 for r in neg if r["ok"])
    pos_ok = sum(1 for r in pos if r["ok"])
    by_cat = {}
    for r in rows:
        c = by_cat.setdefault(r["category"], {"total": 0, "ok": 0})
        c["total"] += 1
        c["ok"] += int(r["ok"])
    weak = real_weak_panel()
    summary = {
        "negative_total": len(neg), "negative_detected": neg_ok,
        "detection_rate": neg_ok / len(neg) if neg else None,
        "positive_total": len(pos), "positive_passed": pos_ok,
        "false_positive_rate": (len(pos) - pos_ok) / len(pos) if pos else None,
        "real_weak_total": len(weak), "real_weak_ok": sum(1 for x in weak if x["ok"]),
        "by_category": by_cat,
    }
    return {"rows": rows, "real_weak": weak, "summary": summary}


def _pct(x):
    return "—" if x is None else f"{x * 100:.1f}%"


def report(res):
    s, rows = res["summary"], res["rows"]
    L = ["# 负对照基准", "",
         f"- `rules.json` sha256 `{kernel.rules_sha()[:16]}`",
         f"- 负对照 {s['negative_total']} 例：检出 {s['negative_detected']} 例（{_pct(s['detection_rate'])}）；"
         f"正对照 {s['positive_total']} 例：通过 {s['positive_passed']} 例，"
         f"误报率 {_pct(s['false_positive_rate'])}；"
         f"真实低分论文 {s.get('real_weak_total', 0)} 篇：符合预期画像 "
         f"{s.get('real_weak_ok', 0)}/{s.get('real_weak_total', 0)}",
         "- 用途：已有真实论文编码状态普遍为 PROVED / PROVED_WITH_GAPS，证明层发现为 0；"
         "本表证明工具在该拒绝时确实会拒绝（合成谬误、真实编码变异与引文校验），且对合法证明不误报。",
         "- 口径：负对照所有预期（状态 / 错误码 / 警告 / 退出码 / 引文提示）全中才算检出；"
         "正对照要求状态正确且零错误、零警告、零发现。", ""]
    L += ["| 用例 | 类别 | 预期 | 实际 | 结果 |", "|---|---|---|---|---|"]
    for r in rows:
        exp = r["expect"]
        exp_txt = exp.get("status", "")
        if exp.get("errors"):
            exp_txt += " · " + ",".join(exp["errors"])
        if exp.get("warnings"):
            exp_txt += " · " + ",".join(exp["warnings"])
        if exp.get("exit") is not None:
            exp_txt += f" · exit={exp['exit']}"
        if exp.get("quote_warnings"):
            exp_txt += " · " + ",".join(exp["quote_warnings"])
        if exp.get("quote_misses"):
            exp_txt += " · miss=" + ",".join(exp["quote_misses"])
        if exp.get("disproved"):
            exp_txt += " · disproved"
        act = r["actual"]
        act_txt = str(act.get("status"))
        if act.get("errors"):
            act_txt += " · " + ",".join(act["errors"])
        if act.get("warnings"):
            act_txt += " · " + ",".join(act["warnings"])
        if act.get("exit") is not None and r["stage"] == "validate":
            act_txt += f" · exit={act['exit']}"
        if act.get("quote_warnings"):
            act_txt += " · " + ",".join(act["quote_warnings"])
        if act.get("quote_misses"):
            act_txt += " · miss=" + ",".join(act["quote_misses"])
        if act.get("disproved"):
            act_txt += " · disproved"
        mark = "✓" if r["ok"] else "✗（" + "；".join(r["mismatches"]) + "）"
        L.append(f"| {r['id']} | {r['category']} | {exp_txt} | {act_txt} | {mark} |")
    L += ["", "## 分类汇总", "", "| 类别 | 通过/总数 |", "|---|---|"]
    for cat, c in s["by_category"].items():
        L.append(f"| {cat} | {c['ok']}/{c['total']} |")
    weak = res.get("real_weak") or []
    if weak:
        L += ["", "## 真实低分论文（库内 S4 精评最低分之一）", "",
              "| 编码 | S4 精评 | 状态 | 缺口/必要 | 托着结论 | 对手(未击败/未核验击败) | 矩阵问题 | 警告 | 独立审计 | 结果 |",
              "|---|---|---|---|---|---|---|---|---|---|"]
        for w in weak:
            a = w.get("audit")
            if not a:
                audit_txt = "未审计"
            elif a.get("broken"):
                audit_txt = "无法读取"
            else:
                audit_txt = f"已审 {a.get('covered')}/{a.get('total')}"
                if a.get("unfaithful"):
                    audit_txt += f"（{a['unfaithful']} 不忠实）"
                if a.get("coverage_gaps"):
                    audit_txt += f"（{a['coverage_gaps']} 覆盖不足）"
            top = "、".join(w.get("top_gaps") or []) or "—"
            res_txt = "✓" if w["ok"] else "✗（" + "；".join(w["mismatches"]) + "）"
            L.append(f"| {w['citekey']} | {w['s4']:.2f} | {w.get('status')} | "
                     f"{w.get('gaps')}/{w.get('necessary_gaps')} | {top} | "
                     f"{w.get('rivals')}（{w.get('undefeated_rivals')}/{w.get('unverified_defeats')}） | "
                     f"{w.get('matrix_issues')} | {'、'.join(w.get('warnings') or []) or '—'} | "
                     f"{audit_txt} | {res_txt} |")
        L += ["", "> 这三篇是库内 `paper-eval` S4 精评最低分中有可编码论证中心的中文论文（白洁 5.20、徐忠麟 5.30、"
              "胡雅岚 5.40）。「符合预期」不要求出现某个错误码，只要求编码可评估（exit 0）、结论依赖论文未写出的缺口，"
              "并呈现对应的弱论证画像：无具名对手（白洁、徐忠麟），或对手系作者重构且反驳只核结论句、矩阵缺少选择规则"
              "（胡雅岚）；独立审计必须覆盖全部可审项且无不忠实。本面板验证的是「低分论文在该工具下呈现什么结构特征」，"
              "不是论文质量分。", ""]
    L += ["", "> 本基准覆盖内核与引文校验层（kernel / engine / audit_validate）与 3 篇真实低分论文画像。",
          "> 真实编码中 17 篇高分论文证明层发现为 0；负对照用合成谬误、真实编码变异与引文校验补足「该拒绝时会拒绝」"
          "的证据；低分论文面板补足「弱论证呈现什么结构特征」的样本。", ""]
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description="legal-formal 负对照基准")
    ap.add_argument("--out-dir", default=str(HERE / "reports"), help="输出目录")
    a = ap.parse_args(argv)
    res = run()
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / REPORT_NAME).write_text(report(res), encoding="utf-8", newline="\n")
    (out / JSON_NAME).write_text(json.dumps(res, ensure_ascii=False, indent=1),
                                 encoding="utf-8", newline="\n")
    s = res["summary"]
    print(f"负对照 {s['negative_total']} 例：检出 {s['negative_detected']} 例（{_pct(s['detection_rate'])}）；"
          f"正对照 {s['positive_total']} 例：误报率 {_pct(s['false_positive_rate'])}；"
          f"真实低分论文 {s.get('real_weak_total', 0)} 篇：符合预期 {s.get('real_weak_ok', 0)}"
          f"/{s.get('real_weak_total', 0)}")
    print(f"报告：{out / REPORT_NAME}")
    ok = (s["negative_detected"] == s["negative_total"]
          and s["positive_passed"] == s["positive_total"]
          and s.get("real_weak_ok", 0) == s.get("real_weak_total", 0))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
