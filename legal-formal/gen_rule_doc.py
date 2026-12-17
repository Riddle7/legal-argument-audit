#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""由 legal-formal/rules.json（单一事实源）生成技能的人读规则文档。

    PYTHONDONTWRITEBYTECODE=1 python -B -X utf8 legal-formal/gen_rule_doc.py
        [--rules PATH] [--anchors PATH] [--out PATH]

--anchors 指向 corpus_ground.py 产出的 corpus-anchors.json。该文件不存在，或某条规则在里面
查不到时，对应的语料锚点写「未锚定」。纯标准库；只写 --out 指定的那一个文件。
"""
from __future__ import annotations

import argparse
import datetime
import json
import sys
from pathlib import Path

DEFAULT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_RULES = Path("legal-formal") / "rules.json"
DEFAULT_ANCHORS = Path("legal-formal") / "reports" / "corpus-anchors.json"
DEFAULT_OUT = Path(".agents") / "skills" / "legal-argument-audit" / "references" / "rule-library.md"

HEADER_NOTE = "本文件由 `python -B -X utf8 legal-formal/gen_rule_doc.py` 生成，勿手改；改规则请改 `legal-formal/rules.json`"
UNANCHORED = "未锚定"
ANCHOR_NOTE = "语料锚点来自标记词频，标记词出现 ≠ 该规则被实际使用。"
GROUPS = ("all", "high", "low")

FAMILY_ZH = {
    "deductive": "演绎", "subsumption": "涵摄", "term": "术语", "interpretation": "解释",
    "defeasible": "可推翻", "deontic": "道义", "meta": "元规则",
}
KIND_ZH = {
    "strict": "strict（严格：前提成立则结论成立）",
    "defeasible": "defeasible（可推翻：结论只是初步成立，要过批判性问题）",
    "meta": "meta（元规则：只用在论辩层，不作正面证明）",
}
LEGEND = (
    "φ ψ χ ξ ρ 是元变量；→ 蕴涵，↔ 等值，∧ 合取，∨ 析取，¬ 否定；"
    "O 应当、F 禁止、P 允许是道义算子。"
)


def _cell(value) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def pretty(pattern: str) -> str:
    """把 rules.json 的写法换成更易读的符号；只做字符替换并把空白压成单个空格，不解析公式。"""
    text = (pattern.replace("<->", "↔").replace("->", "→").replace("~", "¬")
            .replace("&", "∧").replace("|", "∨"))
    return " ".join(text.split())


def form_line(rule: dict) -> str:
    premises = rule.get("premises") or []
    conclusion = rule.get("conclusion") or ""
    if not premises and not conclusion:
        return "无形式模式（元规则，只在论辩层使用）"
    if len(premises) == 1:
        left = f"前提：{pretty(premises[0])}"
    else:
        left = "；".join(f"前提{i}：{pretty(p)}" for i, p in enumerate(premises, 1))
    text = f"{left} ⇒ 结论：{pretty(conclusion)}"
    if rule.get("term_rule"):
        text += f"（术语规则 `{rule['term_rule']}`，内核按术语结构（identity / category / 主词·谓词）字符串核验）"
    return text


def role_lines(rule: dict, sorts: dict) -> list:
    roles = rule.get("roles") or []
    if not roles:
        return ["- 角色：无"]
    role_sorts = rule.get("role_sorts") or {}
    split = rule.get("split_antecedent")
    out = ["- 角色："]
    for i, role in enumerate(roles):
        notes = []
        allowed = role_sorts.get(str(i))
        if allowed and "排序" not in role:            # 角色文字里已经写了排序的，不再重复
            notes.append(f"排序须为：{sort_names(allowed, sorts)}")
        if split is not None and i == split and "分担" not in role and "合取" not in role:
            notes.append("可由多条前提分担")
        out.append(f"  {i + 1}. {role}" + (f"（{'；'.join(notes)}）" if notes else ""))
    if rule.get("conclusion_sorts"):
        out.append(f"- 结论排序：{sort_names(rule['conclusion_sorts'], sorts)}")
    return out


def sort_names(letters, sorts: dict) -> str:
    return "、".join(str(sorts.get(x, x)) for x in letters)


def cq_lines(rule: dict) -> list:
    cqs = rule.get("cqs") or []
    if not cqs:
        return ["- 批判性问题：无"]
    out = ["- 批判性问题："]
    for i, cq in enumerate(cqs, 1):
        mark = "【hard】" if cq.get("hard") else ""
        out.append(f"  {i}. {mark}{cq.get('text', '')}")
    return out


def _slash(entry: dict, key: str) -> str:
    return "/".join(str(entry[g][key]) for g in GROUPS)


def anchor_line(entry, rule: dict) -> str:
    """entry 是 corpus-anchors.json 里这条规则的记录（None 表示未锚定）。"""
    if entry is None:
        return f"- 语料锚点：{UNANCHORED}。"
    if not entry.get("markers"):
        head = "无标记词"
    elif entry["marker_any"]["all"]["count"] == 0:
        head = "标记词全库无命中"
    else:
        ma = entry["marker_any"]
        head = f"标记词 df 高 {ma['high']['df']} / 低 {ma['low']['df']}（全库 {ma['all']['df']}；共 {ma['all']['count']} 次）"
    parts = [head]
    mv = entry.get("moves") or {}
    if mv:
        parts.append(f"动作 {mv['all']['count']} 次（高 {mv['high']['count']} / 低 {mv['low']['count']}）")
    if entry.get("markers"):
        example = next((ex for m in entry["markers"] for ex in m["examples"]), None)
        if example:
            func = example.get("function") or "节前文字/未定位"
            if example.get("section_inferred"):
                func += "，推定"
            parts.append(f"例句：「{_cell(example['text'])}」（{example['citekey']}，节功能：{func}）")
        elif entry["marker_any"]["all"]["count"] > 0:
            parts.append("例句：无合格例句")
    return "- 语料锚点：" + "；".join(parts) + "。"


def render(rules_doc: dict, anchors) -> str:
    rules = rules_doc.get("rules") or []
    sorts = (rules_doc.get("_meta") or {}).get("sorts") or {}
    by_id = {}
    if anchors:
        by_id = {r["id"]: r for r in anchors.get("rules") or [] if isinstance(r, dict) and "id" in r}
    families = []
    for rule in rules:
        fam = rule.get("family") or ""
        if fam not in families:
            families.append(fam)

    lines = []
    a = lines.append
    a(f"> {HEADER_NOTE}")
    a("")
    a("# 法学论证规则库")
    a("")
    a(f"- 规则库：`legal-formal/rules.json`（规则 {len(rules)} 条）")
    if anchors:
        meta, corpus = anchors.get("_meta") or {}, anchors.get("corpus") or {}
        a(f"- 语料锚点：`legal-formal/reports/corpus-anchors.json`（生成于 {meta.get('generated_at', '?')}；"
          f"语料 deep {corpus.get('n_deep', '?')} 篇 / 中文 {corpus.get('n_zh', '?')} 篇 / "
          f"高分 {corpus.get('n_high', '?')} / 低分 {corpus.get('n_low', '?')}）")
    else:
        a(f"- 语料锚点：{UNANCHORED}（没有 corpus-anchors.json；先跑 "
          "`PYTHONDONTWRITEBYTECODE=1 python -B -X utf8 legal-formal/corpus_ground.py`）")
    a(f"- 生成日期：{datetime.date.today().isoformat()}")
    a("")
    a("## 怎么读")
    a("")
    a(f"- 符号：{LEGEND}")
    a("- 「形式」是模式：元变量处代入具体命题或词项。带 `split_antecedent` 的角色可由多条前提分担。")
    a(f"- 批判性问题里标【hard】的是硬约束（见文末清单）；其余是可推翻点。")
    a(f"- {ANCHOR_NOTE}")
    a("")
    n = 1
    for fam in families:
        zh = FAMILY_ZH.get(fam, fam)
        title = f"{zh}（{fam}）" if zh != fam else (fam or "未分类")
        a(f"## {cn_num(n)}、{title}")
        n += 1
        a("")
        for rule in rules:
            if (rule.get("family") or "") != fam:
                continue
            name = rule.get("name") or rule["id"]
            a(f"### {rule['id']} {name}")
            a("")
            aka = rule.get("aka") or []
            a(f"- 别名：{'、'.join(aka) if aka else '无'}")
            kind = rule.get("kind") or ""
            a(f"- kind：{KIND_ZH.get(kind, kind)}")
            a(f"- 形式：{form_line(rule)}")
            lines.extend(role_lines(rule, sorts))
            lines.extend(cq_lines(rule))
            a(f"- 说明：{rule.get('summary', '')}")
            a(f"- 出处：{rule.get('source', '')}")
            a(anchor_line(by_id.get(rule["id"]), rule))
            a("")

    cqs = [(rule, cq) for rule in rules for cq in (rule.get("cqs") or [])]
    hard = [(rule, cq) for rule, cq in cqs if cq.get("hard")]
    a(f"## {cn_num(n)}、批判性问题总表")
    n += 1
    a("")
    a(f"共 {len(cqs)} 条，分属 {len({r['id'] for r, _ in cqs})} 条规则。")
    a("")
    a("| 规则 | 编号 | 批判性问题 | hard |")
    a("|---|---|---|---|")
    for rule, cq in cqs:
        name = rule.get("name") or rule["id"]
        a(f"| {_cell(rule['id'])} {_cell(name)} | {_cell(cq.get('id', ''))} | {_cell(cq.get('text', ''))} | "
          f"{'是' if cq.get('hard') else ''} |")
    a("")
    a(f"## {cn_num(n)}、hard 批判性问题清单")
    a("")
    a(f"共 {len(hard)} 条，分属 {len({r['id'] for r, _ in hard})} 条规则。")
    a("")
    if hard:
        a("| 规则 | 编号 | 批判性问题 |")
        a("|---|---|---|")
        for rule, cq in hard:
            name = rule.get("name") or rule["id"]
            a(f"| {_cell(rule['id'])} {_cell(name)} | {_cell(cq.get('id', ''))} | {_cell(cq.get('text', ''))} |")
    else:
        a("无。")
    a("")
    return "\n".join(lines) + "\n"


def cn_num(n: int) -> str:
    digits = "零一二三四五六七八九"
    if n < 10:
        return digits[n]
    if n < 20:
        return "十" + (digits[n % 10] if n % 10 else "")
    if n < 100:
        return digits[n // 10] + "十" + (digits[n % 10] if n % 10 else "")
    return str(n)


def load_anchors(path: Path):
    """读锚定文件；不存在返回 None，内容坏掉时抛错。"""
    if not path.is_file():
        return None
    doc = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(doc, dict) or not isinstance(doc.get("rules"), list):
        raise SystemExit(f"锚定文件格式不对（缺 rules[]）：{path}")
    return doc


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    ap = argparse.ArgumentParser(description="由 rules.json 生成技能的人读规则文档。")
    ap.add_argument("--rules", default=str(DEFAULT_ROOT / DEFAULT_RULES), help="规则库（默认：legal-formal/rules.json）")
    ap.add_argument("--anchors", default=str(DEFAULT_ROOT / DEFAULT_ANCHORS),
                    help="语料锚定 JSON（默认：legal-formal/reports/corpus-anchors.json；不存在则写「未锚定」）")
    ap.add_argument("--out", default=str(DEFAULT_ROOT / DEFAULT_OUT),
                    help="输出文件（默认：.agents/skills/legal-argument-audit/references/rule-library.md）")
    ns = ap.parse_args(argv)
    rules_path, out_path = Path(ns.rules), Path(ns.out)
    if not rules_path.is_file():
        print(f"找不到规则库：{rules_path}", file=sys.stderr)
        return 2
    rules_doc = json.loads(rules_path.read_text(encoding="utf-8-sig"))
    anchors = load_anchors(Path(ns.anchors))
    text = render(rules_doc, anchors)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(text, encoding="utf-8", newline="\n")
    print(f"规则 {len(rules_doc.get('rules') or [])} 条 → {out_path}"
          + ("（语料锚点：未锚定）" if anchors is None else f"（语料锚点：{Path(ns.anchors)}）"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
