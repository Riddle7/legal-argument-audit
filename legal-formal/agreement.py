#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""两份独立编码的一致性度量（v2）。

单元层：前提 / 步骤 / 对手 / 反驳按**原文跨度**配对——引文先定位到去空白全文的字符区间，
        区间 IoU ≥ 0.5（或包含且短引文 ≥ 12 字）即视为指向同一处。公式不直接比字符串：
        原子先经配对的前提（及定理）对齐，再比规范形；对不齐的记「不可比」。
结论层（主指标）：两份编码各自过内核与引擎后，比较「结论证出没有、未被击败的对手、
        承重规范/价值前提数、必要缺口数」，跨篇汇总 Cohen's κ。

理由：前提 / 步骤的自由切分是论证挖掘公认的难点；本工具对读者承诺的是
「结论级判断不随编码者的切分而变」，就应当度量这一条。单元层 F1 仍报，作参考。

用法：
    python legal-formal/agreement.py                      # legal-formal/papers 对 legal-formal/eval/v2
    python legal-formal/agreement.py --gold DIR --other DIR [--out-dir DIR]
数字全部由脚本产出；未达标如实写进报告，不调阈值。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import audit_validate  # noqa: E402
import engine  # noqa: E402
import logic  # noqa: E402

IOU = 0.5            # 区间重合比例的配对门槛
MIN_CONTAIN = 12     # 「短引文落在长引文之内」时，短引文至少要有这么长（协议的引文下限）
PROVED = ("PROVED", "DEFENSIBLE", "PROVED_WITH_GAPS")
KAPPA_DIMS = ("proved", "undefeated_rivals", "load_bearing_normative", "necessary_gaps")
DIM_LABEL = {
    "status": "证明状态",
    "proved": "结论证出没有",
    "disproved": "结论被否证",
    "author_accepted": "作者在论辩中被接受",
    "undefeated_rivals": "未被击败的对手",
    "unanswered_rivals": "未回应对手",
    "load_bearing_normative": "承重规范/价值前提数",
    "necessary_gaps": "必要缺口数",
    "selection_declared": "选择规则是否声明",
}
LAYER_LABEL = {"premise": "前提", "step": "步骤", "rival": "对手", "objection": "反驳",
               "candidate": "候选", "criterion": "合格标准"}
ATTR_LABEL = {"premise_formula": "前提公式", "premise_sort": "前提排序", "premise_bin": "前提来源档",
              "premise_boundary": "前提边界类型", "step_rule": "步骤所用规则", "step_conclusion": "步骤结论",
              "objection_type": "反驳类型", "objection_support": "反驳支持度", "matrix_meets": "矩阵格（满足与否）"}


def flat(s: str) -> str:
    return re.sub(r"\s+", "", s or "")


def band(n: int) -> str:
    return "0" if n == 0 else ("1–2" if n <= 2 else "3+")


def norm_label(s: str) -> str:
    """标签归一：去掉括号补充说明与空白。"""
    return flat(re.sub(r"[（(][^（）()]*[)）]", "", s or ""))


def crit_key(s: str) -> str:
    """合格标准的键：取冒号前的术语（「说明力：……」与「说明力: ……」视为同一条）。"""
    head = re.split(r"[：:]", s or "", maxsplit=1)[0]
    return norm_label(head) or norm_label(s)


def locate(text: str, quote: str):
    q = flat(quote)
    if not q:
        return None
    i = text.find(q)
    return None if i < 0 else (i, i + len(q))


def spans(d: dict, text: str) -> dict:
    """带引文的单元 → 去空白全文里的字符区间。键：P:编号 / S:编号 / R:编号 / O:编号。"""
    out = {}

    def put(prefix, items, skip=lambda x: False):
        for x in items or []:
            if not isinstance(x, dict) or skip(x):
                continue
            sp = locate(text, x.get("quote", ""))
            if sp:
                out[f"{prefix}:{x.get('id')}"] = sp

    put("P", d.get("premises"), lambda x: x.get("bin") == "gap")
    put("S", d.get("steps"))
    put("R", d.get("rivals"))
    put("O", d.get("objections"))
    return out


def _items(sp):
    return list(sp.items()) if isinstance(sp, dict) else list(sp)


def match_spans(sa, sb) -> list:
    """按区间重合配对，贪心取重合最高的一对，一对一。返回 [(甲编号, 乙编号, 重合度)]。

    sa / sb：{编号: (起, 止)} 或 [(编号, (起, 止)), …]。
    """
    a_items, b_items = _items(sa), _items(sb)
    cands = []
    for ia, (ida, (a0, a1)) in enumerate(a_items):
        for ib, (idb, (b0, b1)) in enumerate(b_items):
            inter = min(a1, b1) - max(a0, b0)
            if inter <= 0:
                continue
            la, lb = a1 - a0, b1 - b0
            iou = inter / (la + lb - inter)
            if iou >= IOU or min(la, lb) >= MIN_CONTAIN:
                cands.append((-iou, str(ida), str(idb), ia, ib))
    cands.sort()
    used_a, used_b, out = set(), set(), []
    for neg_iou, ida, idb, ia, ib in cands:
        if ia in used_a or ib in used_b:
            continue
        used_a.add(ia)
        used_b.add(ib)
        out.append((ida, idb, -neg_iou))
    return out


def bare(f: str):
    """公式是（可带否定的）裸原子时返回 (原子, 是否否定)，否则 None。"""
    try:
        e = logic.parse(f)
    except Exception:
        return None
    neg = False
    while e[0] == "not":
        neg, e = not neg, e[1]
    if e[0] != "atom":
        return None
    return e[1], neg


def translate(f: str, amap: dict):
    """把甲的公式按对齐表改写成乙的原子；有原子没对齐或解析不了就返回 None（不可比）。"""
    try:
        e = logic.parse(f)
    except Exception:
        return None
    if any(a not in amap for a in logic.formula_atoms(e)):
        return None
    return logic.canon(logic.substitute_atoms(e, amap))


def canon_of(f: str):
    try:
        return logic.canon(logic.parse(f))
    except Exception:
        return None


def prf(m, na, nb) -> dict:
    p = m / nb if nb else 0.0
    r = m / na if na else 0.0
    return {"matched": m, "a": na, "b": nb, "p": round(p, 3), "r": round(r, 3),
            "f1": round(2 * p * r / (p + r), 3) if p + r else 0.0}


def kappa(pairs):
    """Cohen's κ。返回 (κ, n, 一致率)；没有可比项时 (None, 0, None)。"""
    vals = [(a, b) for a, b in pairs if a is not None and b is not None]
    n = len(vals)
    if n == 0:
        return None, 0, None
    po = sum(1 for a, b in vals if a == b) / n
    cats = {a for a, _ in vals} | {b for _, b in vals}
    pe = sum((sum(1 for a, _ in vals if a == c) / n) * (sum(1 for _, b in vals if b == c) / n) for c in cats)
    if abs(1 - pe) < 1e-12:
        return (1.0 if po == 1.0 else 0.0), n, po
    return (po - pe) / (1 - pe), n, po


def _by_id(items, uid):
    return next((x for x in items if isinstance(x, dict) and x.get("id") == uid), None)


def _kv(pairs, items_a, items_b):
    return [(_by_id(items_a, ida), _by_id(items_b, idb)) for ida, idb, _ in pairs]


def _excerpt(x) -> str:
    return flat(x.get("quote", ""))[:40] or "（无引文）"


def compare(da: dict, db: dict, title: str = "") -> dict:
    """甲、乙两份编码的一致性。甲为参照（金标），乙为被比的那一份。"""
    ra, rb = engine.analyze(da), engine.analyze(db)
    pa = audit_validate.resolve_source(da.get("source_file", ""))
    pb = audit_validate.resolve_source(db.get("source_file", ""))
    ta = flat(pa.read_text(encoding="utf-8", errors="replace")) if pa else ""
    tb = flat(pb.read_text(encoding="utf-8", errors="replace")) if pb else ""
    sa, sb = spans(da, ta), spans(db, tb)
    res = {"title": title or da.get("citekey", ""), "citekey_a": da.get("citekey"), "citekey_b": db.get("citekey"),
           "invalid": [], "no_source": [s for s, p in (("a", pa), ("b", pb)) if p is None],
           "units": {}, "attrs": {}, "conclusion": {}, "unmatched": {"a": [], "b": []}}
    for side, r in (("a", ra), ("b", rb)):
        if not r["kernel"]["encoding_ok"]:
            res["invalid"].append(side)

    def dicts(key, d):
        return [x for x in d.get(key) or [] if isinstance(x, dict)]

    def layer(name, prefix, items_a, items_b):
        sub_a = {k.split(":", 1)[1]: v for k, v in sa.items() if k.startswith(prefix + ":")}
        sub_b = {k.split(":", 1)[1]: v for k, v in sb.items() if k.startswith(prefix + ":")}
        pairs = match_spans(sub_a, sub_b)
        res["units"][name] = prf(len(pairs), len(items_a), len(items_b))
        res["units"][name]["noquote"] = [len(items_a) - len(sub_a), len(items_b) - len(sub_b)]
        matched_a = {ida for ida, _, _ in pairs}
        matched_b = {idb for _, idb, _ in pairs}
        for side, items, matched in (("a", items_a, matched_a), ("b", items_b, matched_b)):
            for x in items:
                if x.get("id") not in matched:
                    res["unmatched"][side].append({"unit": f"{prefix}:{x.get('id')}",
                                                   "label": x.get("label", ""), "quote": _excerpt(x)})
        return _kv(pairs, items_a, items_b)

    prem_a = [x for x in dicts("premises", da) if x.get("bin") != "gap"]
    prem_b = [x for x in dicts("premises", db) if x.get("bin") != "gap"]
    prem_pairs = layer("premise", "P", prem_a, prem_b)
    step_pairs = layer("step", "S", dicts("steps", da), dicts("steps", db))
    obj_pairs = layer("objection", "O", dicts("objections", da), dicts("objections", db))

    # ---- 原子对齐：同一段原文在两份编码里各是一个裸原子前提 / 定理 ----
    amap: dict = {}
    for xa, yb in prem_pairs:
        fa, fb = bare(xa.get("formula", "")), bare(yb.get("formula", ""))
        if fa and fb and fa[0] not in amap:
            amap[fa[0]] = fb[0]
    tha, thb = (da.get("theorem") or {}), (db.get("theorem") or {})
    spa, spb = locate(ta, tha.get("quote", "")), locate(tb, thb.get("quote", ""))
    fa, fb = bare(tha.get("formula", "")), bare(thb.get("formula", ""))
    if spa and spb and min(spa[1], spb[1]) > max(spa[0], spb[0]) and fa and fb and fa[0] not in amap:
        amap[fa[0]] = fb[0]
    res["atoms_aligned"] = len(amap)

    def same_formula(fsa, fsb):
        x, y = bare(fsa), bare(fsb)
        if x and y:
            return amap.get(x[0]) == y[0] and x[1] == y[1]
        t = translate(fsa, amap)
        return None if t is None else t == canon_of(fsb)

    def tally(name, results):
        res["attrs"][name] = {"agree": sum(1 for x in results if x is True),
                              "comparable": sum(1 for x in results if x is not None)}

    tally("premise_formula", [same_formula(x.get("formula", ""), y.get("formula", "")) for x, y in prem_pairs])
    for name, field in (("premise_sort", "sort"), ("premise_bin", "bin"), ("premise_boundary", "boundary")):
        tally(name, [x.get(field) == y.get(field) for x, y in prem_pairs])
    tally("step_rule", [x.get("rule") == y.get("rule") for x, y in step_pairs])
    tally("step_conclusion", [same_formula(x.get("conclusion", ""), y.get("conclusion", "")) for x, y in step_pairs])
    tally("objection_type", [x.get("type") == y.get("type") for x, y in obj_pairs])
    tally("objection_support", [x.get("support") == y.get("support") for x, y in obj_pairs])

    # ---- 对手：先按理论名，再按引文跨度 ----
    riv_a, riv_b = dicts("rivals", da), dicts("rivals", db)
    riv_pairs, used_b, done_a = [], set(), set()
    for i, x in enumerate(riv_a):
        lx = norm_label(x.get("label", ""))
        for j, y in enumerate(riv_b):
            if j not in used_b and lx and lx == norm_label(y.get("label", "")):
                riv_pairs.append((i, j))
                used_b.add(j)
                done_a.add(i)
                break
    left_a = [i for i in range(len(riv_a)) if i not in done_a and f"R:{riv_a[i].get('id')}" in sa]
    left_b = [j for j in range(len(riv_b)) if j not in used_b and f"R:{riv_b[j].get('id')}" in sb]
    for ida, idb, _ in match_spans({f"R:{riv_a[i].get('id')}": sa[f"R:{riv_a[i].get('id')}"] for i in left_a},
                                   {f"R:{riv_b[j].get('id')}": sb[f"R:{riv_b[j].get('id')}"] for j in left_b}):
        riv_pairs.append((next(i for i in left_a if f"R:{riv_a[i].get('id')}" == ida),
                          next(j for j in left_b if f"R:{riv_b[j].get('id')}" == idb)))
    res["units"]["rival"] = prf(len(riv_pairs), len(riv_a), len(riv_b))
    for side, items, got in (("a", riv_a, {i for i, _ in riv_pairs}), ("b", riv_b, {j for _, j in riv_pairs})):
        for i, x in enumerate(items):
            if i not in got:
                res["unmatched"][side].append({"unit": f"R:{x.get('id')}", "label": x.get("label", ""),
                                               "quote": _excerpt(x)})
    tally("rival_attacks", [sorted({a.get("type") for a in x.get("attacks") or [] if isinstance(a, dict)})
                            == sorted({a.get("type") for a in y.get("attacks") or [] if isinstance(a, dict)})
                            for x, y in _kv([(riv_a[i].get("id"), riv_b[j].get("id"), 0) for i, j in riv_pairs],
                                            riv_a, riv_b)])

    # ---- 候选矩阵：候选与合格标准按名称配对，再比每一格 ----
    cand_a, cand_b = dicts("candidates", da), dicts("candidates", db)
    crit_a, crit_b = dicts("criteria", da), dicts("criteria", db)
    c_pairs = [(i, j) for i, x in enumerate(cand_a) for j, y in enumerate(cand_b)
               if norm_label(x.get("label", "")) and norm_label(x.get("label", "")) == norm_label(y.get("label", ""))]
    k_pairs = [(i, j) for i, x in enumerate(crit_a) for j, y in enumerate(crit_b)
               if crit_key(x.get("label", "")) and crit_key(x.get("label", "")) == crit_key(y.get("label", ""))]
    res["units"]["candidate"] = prf(len(c_pairs), len(cand_a), len(cand_b))
    res["units"]["criterion"] = prf(len(k_pairs), len(crit_a), len(crit_b))
    cells = []
    for i, j in c_pairs:
        for ii, jj in k_pairs:
            ca = (cand_a[i].get("cells") or {}).get(crit_a[ii].get("id"))
            cb = (cand_b[j].get("cells") or {}).get(crit_b[jj].get("id"))
            if isinstance(ca, dict) and isinstance(cb, dict):
                cells.append(bool(ca.get("meets")) == bool(cb.get("meets")))
    tally("matrix_meets", cells)

    # ---- 结论级：各自过内核与引擎之后比判断 ----
    def rival_keys(pairs, items_a, items_b):
        ka = {i: f"M{n}" for n, (i, _) in enumerate(pairs)}
        kb = {j: f"M{n}" for n, (_, j) in enumerate(pairs)}
        for i, x in enumerate(items_a):
            ka.setdefault(i, "仅甲·" + (norm_label(x.get("label", "")) or "未命名"))
        for j, y in enumerate(items_b):
            kb.setdefault(j, "仅乙·" + (norm_label(y.get("label", "")) or "未命名"))
        return ka, kb

    ka, kb = rival_keys(riv_pairs, riv_a, riv_b)

    def view(d, r, keys):
        deb = r.get("debate")
        rivals = dicts("rivals", d)
        pos = {x.get("id"): n for n, x in enumerate(rivals)}

        def names(rival_ids):
            return "、".join(sorted(keys[pos[i]] for i in rival_ids if i in pos)) or "无"

        m = r.get("matrix")
        return {
            "status": r["status"],
            "proved": "已证" if r["status"] in PROVED else "未证",
            "disproved": "是" if r["disproved"] else "否",
            "author_accepted": "无对手" if deb is None else ("是" if deb["author_accepted"] else "否"),
            "undefeated_rivals": "无对手" if deb is None else names(deb["undefeated_rivals"]),
            "unanswered_rivals": "无对手" if deb is None else names(deb["unanswered_rivals"]),
            "load_bearing_normative": band(len(r.get("load_bearing_normative") or [])),
            "necessary_gaps": band(len(r.get("necessary_gaps") or [])),
            "selection_declared": "无矩阵" if not m else ("已声明" if (m.get("selection") or {}).get("declared") else "未声明"),
        }

    va, vb = view(da, ra, ka), view(db, rb, kb)
    res["conclusion"] = {k: {"a": va[k], "b": vb[k], "same": va[k] == vb[k]} for k in DIM_LABEL}
    res["conclusion_all_same"] = all(res["conclusion"][k]["same"] for k in KAPPA_DIMS)
    return res


def _wilson(agree: int, total: int, z: float = 1.96):
    """一致率（原始比例）的 Wilson 95% 区间；样本量小时比 κ 更有信息量。"""
    if not total:
        return None, None
    p = agree / total
    denom = 1 + z * z / total
    center = (p + z * z / (2 * total)) / denom
    half = z * ((p * (1 - p) + z * z / (4 * total)) / total) ** 0.5 / denom
    return round(max(0.0, center - half), 3), round(min(1.0, center + half), 3)


def _pool_stat(pairs):
    k, n, po = kappa(pairs)
    agree = sum(1 for a, b in pairs if a is not None and b is not None and a == b)
    lo, hi = _wilson(agree, n)
    return ({"kappa": None if k is None else round(k, 3), "n": n,
             "po": None if po is None else round(po, 3), "agree": agree,
             "ci95": [lo, hi] if lo is not None else None})


def compare_set(docs: dict) -> dict:
    """docs：{篇名: (甲编码, 乙编码)}。返回逐篇结果 + 跨篇汇总的 κ、原始一致计数与 Wilson 区间。"""
    papers = [compare(a, b, title) for title, (a, b) in docs.items()]

    def pooled(dim):
        return _pool_stat([(p["conclusion"][dim]["a"], p["conclusion"][dim]["b"]) for p in papers])

    out = {"papers": papers, "pooled": {dim: pooled(dim) for dim in KAPPA_DIMS},
           "all_same": sum(1 for p in papers if p["conclusion_all_same"]), "n_papers": len(papers)}
    out["overall"] = _pool_stat([(p["conclusion"][dim]["a"], p["conclusion"][dim]["b"])
                                 for p in papers for dim in KAPPA_DIMS])
    return out


def _f(x):
    return "—" if x is None else f"{x:.2f}"


def report(res: dict) -> str:
    L = ["# 编码一致性报告（v2：原文跨度 + 结论级）", "",
         "> 甲 = 参照编码，乙 = 另一位编码者的独立编码；两份各自由同一内核与引擎分析。",
         "> 单元层按**原文跨度**配对：引文定位到去空白全文，区间 IoU ≥ "
         f"{IOU}（或包含且短引文 ≥ {MIN_CONTAIN} 字）即视为指向同一处；",
         "> 公式不直接比字符串——原子先经配对的前提与定理对齐，再比规范形，对不齐的记「不可比」。",
         "> 结论级（主指标）四维：结论证出没有 / 未被击败的对手 / 承重规范/价值前提数 / 必要缺口数。",
         "> 数字由 `legal-formal/agreement.py` 产出；样本量小时 κ 只作描述，不作达标结论。", ""]
    for p in res["papers"]:
        flags = []
        if p["invalid"]:
            flags.append(f"**{'、'.join('甲' if s == 'a' else '乙' for s in p['invalid'])}的编码有内核错误**")
        if p["no_source"]:
            flags.append("全文缺失，单元层无法配对")
        L += [f"## {p['title']}", "",
              f"结论级四维：{'**全一致**' if p['conclusion_all_same'] else '**有分歧**'}"
              + ("；" + "；".join(flags) if flags else ""), "",
              "| 层 | 甲 | 乙 | 配对 | P | R | F1 |", "|---|---|---|---|---|---|---|"]
        for key, lab in LAYER_LABEL.items():
            if key in p["units"]:
                u = p["units"][key]
                L.append(f"| {lab} | {u['a']} | {u['b']} | {u['matched']} | {_f(u['p'])} | {_f(u['r'])} | {_f(u['f1'])} |")
        L += ["", "配对单元的属性一致率（一致 / 可比）：", ""]
        for key, lab in ATTR_LABEL.items():
            if key in p["attrs"] and p["attrs"][key]["comparable"]:
                a = p["attrs"][key]
                L.append(f"- {lab}：{a['agree']} / {a['comparable']}")
        L += ["", "结论级逐维：", "", "| 维度 | 甲 | 乙 | 一致 |", "|---|---|---|---|"]
        for dim, lab in DIM_LABEL.items():
            c = p["conclusion"][dim]
            mark = "✓" if c["same"] else "✗"
            if dim not in KAPPA_DIMS:
                mark += "（参考）"
            L.append(f"| {lab}{'（主指标）' if dim in KAPPA_DIMS else ''} | {c['a']} | {c['b']} | {mark} |")
        if p["unmatched"]["a"] or p["unmatched"]["b"]:
            L += ["", "未能配对的单元（粒度分歧所在）：", ""]
            for side, name in (("a", "甲"), ("b", "乙")):
                for u in p["unmatched"][side]:
                    L.append(f"- {name} {u['unit']}{'「' + u['label'] + '」' if u['label'] else ''}：{u['quote']}")
        L.append("")
    o = res["overall"]
    L += [f"## 汇总（{res['n_papers']} 篇 × {len(KAPPA_DIMS)} 维 = {o['n']} 项）", "",
          "| 维度 | κ | 一致率 | 一致/总数 | 一致率 95% CI (Wilson) | n |", "|---|---|---|---|---|---|"]
    for dim in KAPPA_DIMS:
        q = res["pooled"][dim]
        ci = f"{_f(q['ci95'][0])}–{_f(q['ci95'][1])}" if q.get("ci95") else "—"
        L.append(f"| {DIM_LABEL[dim]} | {_f(q['kappa'])} | {_f(q['po'])} | "
                 f"{q.get('agree', '—')}/{q['n']} | {ci} | {q['n']} |")
    ci = f"{_f(o['ci95'][0])}–{_f(o['ci95'][1])}" if o.get("ci95") else "—"
    L += ["", f"总体 κ = {_f(o['kappa'])}，一致率 {_f(o['po'])}（一致 {o.get('agree', '—')}/{o['n']} 项，"
          f"95% CI {ci}）；结论级四维全一致的论文 {res['all_same']} / {res['n_papers']}。"
          "样本量小时 κ 只作描述；逐篇结论级判断见上表。", ""]
    return "\n".join(L)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="两份独立编码的一致性（原文跨度 + 结论级 κ）")
    ap.add_argument("--gold", default=str(HERE / "papers"), help="参照编码目录（默认 legal-formal/papers）")
    ap.add_argument("--other", default=str(HERE / "eval" / "v2"), help="被比的独立编码目录（默认 legal-formal/eval/v2）")
    ap.add_argument("--out-dir", default=str(HERE / "reports"), help="报告目录")
    a = ap.parse_args(argv)
    gold, other = Path(a.gold), Path(a.other)
    docs, problems = {}, []
    for p in sorted(gold.glob("*.json")):
        q = other / p.name
        if not q.exists():
            continue
        try:
            da = json.loads(p.read_text(encoding="utf-8"))
            db = json.loads(q.read_text(encoding="utf-8"))
        except Exception as e:
            problems.append(f"{p.stem}：JSON 无法解析（{e}）")
            continue
        if audit_validate.resolve_source(da.get("source_file", "")) is None:
            problems.append(f"{p.stem}：全文缺失，无法比较")
            continue
        docs[p.stem] = (da, db)
    if not docs:
        print("没有可比较的配对（两目录下同名的编码）")
        return 2
    res = compare_set(docs)
    txt = report(res)
    if problems:
        txt += "\n未能比较：\n" + "\n".join(f"- {x}" for x in problems) + "\n"
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "编码一致性报告-v2.md").write_text(txt, encoding="utf-8", newline="\n")
    (other / "agreement.json").write_text(json.dumps(res, ensure_ascii=False, indent=1),
                                           encoding="utf-8", newline="\n")
    o = res["overall"]
    print(f"比较 {res['n_papers']} 篇：结论级四维全一致 {res['all_same']} 篇；"
          f"总体 κ {_f(o['kappa'])}（一致率 {_f(o['po'])}，{o.get('agree', '—')}/{o['n']} 项）")
    for p in res["papers"]:
        u = p["units"]
        print(f"  {p['title']}：前提 F1 {_f(u['premise']['f1'])} / 步骤 {_f(u['step']['f1'])} / "
              f"对手 {_f(u['rival']['f1'])} / 反驳 {_f(u['objection']['f1'])}；"
              f"结论级{'一致' if p['conclusion_all_same'] else '有分歧'}")
    for x in problems:
        print("  ", x)
    print(f"报告：{out / '编码一致性报告-v2.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
