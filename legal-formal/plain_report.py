#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把形式化结果翻译成法学研究者能直接读的审稿报告（不出现编号与公式）。"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import checker  # noqa: E402

BLABEL = {"formal": "核验型", "boundary": "论证型", "mixed": "混合"}


def short(s: str, n: int = 34) -> str:
    s = (s or "").replace("\n", "")
    return s if len(s) <= n else s[:n] + "…"


def ft(e, labels) -> str:
    k = e[0]
    if k == "atom":
        return labels.get(e[1], e[1])
    if k == "not":
        return "不（" + ft(e[1], labels) + "）"
    if k == "and":
        return ft(e[1], labels) + " 且 " + ft(e[2], labels)
    if k == "or":
        return ft(e[1], labels) + " 或 " + ft(e[2], labels)
    if k == "imp":
        return "如果 " + ft(e[1], labels) + "，则 " + ft(e[2], labels)
    if k == "iff":
        return ft(e[1], labels) + " 当且仅当 " + ft(e[2], labels)
    return str(e)


def chain(d, labels):
    out = []
    prem = {p["id"]: p for p in d.get("premises", [])}
    step_idx = {s["id"]: i for i, s in enumerate(d.get("steps", []), 1)}
    for i, s in enumerate(d.get("steps", []), 1):
        refs = []
        for r in s.get("from", []):
            if r in prem:
                refs.append("「" + ft(checker.parse_formula(prem[r]["formula"]), labels) + "」")
            elif r in step_idx:
                refs.append(f"第{step_idx[r]}步的结论")
            else:
                refs.append(r)
        concl = ft(checker.parse_formula(s["conclusion"]), labels)
        line = f"{i}. 由" + "、".join(refs) + f"，推出「{concl}」。"
        if not s.get("warrant_declared") and s.get("warrant_formula"):
            rule = ft(checker.parse_formula(s["warrant_formula"]), labels)
            line += f" 这一步的推理规则原文没有写出来：{rule}。"
        out.append(line)
    return out


def debate_table(d, r, labels):
    deb = d.get("debate") or {}
    if not deb.get("rivals"):
        return ["这篇论文没有明确的候选理论比较，未编码对手论证。"]
    af = r.get("af") or {}
    grounded = set(af.get("grounded", []))
    objections = deb.get("objections", [])
    rows = ["| 对手 | 它怎么攻击作者 | 作者的回应 | 论辩结果 |", "|---|---|---|---|"]
    for i, rv in enumerate(deb.get("rivals", [])):
        obj = None
        target = (rv.get("premises") or [None])[0]
        if target:
            obj = next((o for o in objections if o.get("conclusion") in (f"~{target}", f"~({target})")), None)
        if obj is None and i < len(objections):
            obj = objections[i]
        support = (obj or {}).get("support")
        strength = "只有断言" if support == "asserted" else "有展开"
        result = "对手被击败" if rv["id"] not in grounded else "**对手未被击败**"
        if rv["id"] in grounded and r.get("af") and not af.get("accepted_grounded"):
            result += "；作者结论仍被它攻击"
        claim = short(rival_claim(d, rv), 38) or rv.get("label", "")
        rows.append(f"| {rv.get('label', rv['id'])} | 主张「{claim}」 | "
                    f"{obj.get('label', '—') if obj else '—'}（{strength}） | {result} |")
    return rows


def load_bearing(d, r):
    muts = r.get("mutations", [])
    prem = {p["id"]: p for p in d.get("premises", [])}
    flips = [m for m in muts if m["flip"] and m["kind"] == "premise"]
    bflips = [m for m in flips if m["boundary"] in ("boundary", "mixed")]
    contra = [m for m in muts if m["contradiction"] and m["kind"] == "premise"]
    out = ["> 「论证型」= 须作者自己论证；「混合」= 一半可核一半要论证。"
           "工具未检出这些前提的可核辩护，不等于作者一定没论证，需回原文核对。", ""]
    for b in ("boundary", "mixed"):
        group = [m for m in bflips if m["boundary"] == b]
        if not group:
            continue
        out.append(f"**{BLABEL[b]}前提**（否定它，结论不成立）：")
        for m in group:
            p = prem.get(m["id"], {})
            out.append(f"- 「{short(p.get('quote', m['id']), 46)}」")
        out.append("")
    if contra:
        out.append("**与其他前提绑死**（否定它会让前提之间自相矛盾）：")
        for m in contra:
            p = prem.get(m["id"], {})
            out.append(f"- 「{short(p.get('quote', m['id']), 46)}」")
        out.append("")
    if not bflips and not contra:
        out.append("- 没有一条论证型前提在单独否定时会让结论翻转。")
    return out


def unstated(d, r, labels):
    out = []
    nec = set(r.get("necessary_ids", []))
    idx = {s["id"]: i for i, s in enumerate(d.get("steps", []), 1)}
    for s in d.get("steps", []):
        if s.get("warrant_declared") or not s.get("warrant_formula"):
            continue
        rule = ft(checker.parse_formula(s["warrant_formula"]), labels)
        if s["id"] in nec:
            out.append(f"- 第{idx[s['id']]}步用了一条原文没写出来的规则：{rule}。补上它，结论才成立。")
        else:
            out.append(f"- 第{idx[s['id']]}步也有一条没写出来的规则（{rule}），但它不影响最终结论。")
    if not out:
        out.append("- 没有发现必要的未声明推理规则。")
    return out


def rival_claim(d, rv):
    cand = next((c for c in d.get("candidates", []) if c["id"] == rv.get("conclusion")), None)
    return (cand or {}).get("thesis_quote") or rv.get("quote", "")


def weak_rivals(d):
    deb = d.get("debate") or {}
    out = []
    for rv in deb.get("rivals", []):
        target = (rv.get("premises") or [None])[0]
        obj = next((o for o in deb.get("objections", [])
                    if target and o.get("conclusion") in (f"~{target}", f"~({target})")), None)
        if obj and obj.get("support") == "asserted":
            out.append(rv.get("label", rv["id"]))
    return out


def one_liner(d, r):
    af = r.get("af") or {}
    deb = d.get("debate") or {}
    nec = r.get("necessary_unstated", 0)
    mx = r.get("matrix") or {}
    if not deb.get("rivals"):
        base = "这篇论文没有明确的对手比较，结论主要靠正面论证"
        if nec:
            base += f"，并依赖 {nec} 条原文没写出的推理规则"
        return base + "。"
    if af.get("accepted_grounded"):
        n = len(deb["rivals"])
        base = f"结论在论辩中站住了：{n} 个对手提出攻击，作者都接住了"
        if nec:
            base += f"，但仍依赖 {nec} 条原文没写出的推理规则"
        elif mx.get("rule_missing"):
            base += "，但没有把「为什么剩下的这个就是答案」写成规则"
        return base + "。"
    weak = weak_rivals(d)
    if weak:
        return (f"结论没有完全站住：对「{'、'.join(weak)}」的回应只有断言，"
                f"这个对手没有被真正击败。")
    return "结论没有完全站住：至少有一个对手的攻击没有被真正接住。"


def verdict(d, r):
    items = []
    af = r.get("af") or {}
    deb = d.get("debate") or {}
    if deb.get("rivals"):
        if af.get("accepted_grounded"):
            if af.get("attackers"):
                items.append("核心结论在论辩中站住了：对手提出了攻击，但作者的反驳接住了。")
            else:
                items.append("核心结论在论辩中没有受到实质攻击。")
        else:
            weak = weak_rivals(d)
            if weak:
                items.append(f"对「{'、'.join(weak)}」的回应只有断言；按最强版本理解，"
                             f"这个对手没有被击败，结论仍被它攻击。")
            else:
                items.append("核心结论没有完全站住：至少有一个对手的攻击没有被真正接住。")
    nec = r.get("necessary_unstated", 0)
    if nec:
        items.append(f"结论还依赖 {nec} 条原文没有写出来的推理规则。")
    mx = r.get("matrix")
    if mx:
        if mx.get("rule_missing"):
            items.append("作者靠排除对手得出结论，但没有把「为什么剩下的这个就是答案」写成规则。")
        if mx.get("winner_unargued"):
            items.append("作者对自己方案的合规性，有些地方只是断言，没有像对待对手那样展开。")
        if mx.get("unsupported"):
            items.append("作者对个别对手的排除也只有断言，没有逐条论证。")
    if not items:
        items.append("从编码后的论证看，没有发现结构性问题。")
    return items


def render(path):
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    labels = {a["id"]: a.get("label", a["id"]) for a in d.get("atoms", [])}
    r = checker.check_paper(d, verify_source=False)
    _, muts = checker.run_mutations(d, base=r)
    r["mutations"] = muts
    L = [f"## {d.get('title', d['citekey'])}", ""]
    L.append(f"**一句话**：{one_liner(d, r)}")
    L.append("")
    q = d["conclusion"].get("quote", "")
    if len(q) >= 12 and q[-1] in "。！？":
        claim = q
    else:
        claim = labels.get(d["conclusion"].get("formula", ""), q)
    L.append(f"**作者的主张**：{claim}")
    L.append("")
    L.append("**作者的论证链**：")
    L += chain(d, labels)
    L += ["", "**对手与回应**：", ""]
    L += debate_table(d, r, labels)
    L += ["", "**结论压在哪些前提上**："]
    L += load_bearing(d, r)
    L += ["", "**原文没写出来的推理规则**："]
    L += unstated(d, r, labels)
    L += ["", "**总评**：", ""]
    L += [f"- {x}" for x in verdict(d, r)]
    L.append("")
    return "\n".join(L)


def summary_row(path):
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    r = checker.check_paper(d, verify_source=False)
    return d.get("title", d["citekey"]), one_liner(d, r), "、".join(weak_rivals(d)) or "—"


def main(argv):
    paths = argv[1:] or sorted(str(p) for p in Path("legal-formal/papers").glob("*.json"))
    L = ["# 法学论文论证体检（审稿版）", "",
         "> 这份报告把形式化结果翻成法学语言：不出现编号、公式、求解器术语。",
         "> 「对手被击败」= 作者的反驳真正接住了对手的攻击；「未被击败」= 回应只有断言或没有回应。",
         "> 「承重前提」= 否定它，结论就不成立。", ""]
    rows = [summary_row(p) for p in paths]
    L += ["## 一页纸", "", "| 论文 | 一句话 | 最薄的一环 |", "|---|---|---|"]
    for t, o, w in rows:
        L.append(f"| {t} | {o} | {w} |")
    L.append("")
    for p in paths:
        L.append(render(p))
        L.append("---")
        L.append("")
    out = Path("legal-formal/reports/十篇-法学审稿版.md")
    out.write_text("\n".join(L), encoding="utf-8", newline="\n")
    print(f"已写 {out}")


if __name__ == "__main__":
    main(sys.argv)
