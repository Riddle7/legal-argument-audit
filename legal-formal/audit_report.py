#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""报告层：把内核与分析结果写成两份报告。

- 法学审稿版：给法学研究者看，不出现编号、公式与求解器术语；每个判断都能在技术版找到依据。
- 技术版：给复核者看，含公式、ID、内核报错、机器证明、反模型、稳定性与论辩图。

报告里的每一句话都来自 kernel / engine 的结果；本模块不做任何判断。
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import engine
import kernel
import logic

STATUS_LABEL = {
    "PROVED": "前提与规则闭合——仅凭论文自述的前提与明示规则即可推出结论",
    "PROVED_WITH_GAPS": "补齐缺口后结论闭合——依赖论文没有写出来的桥接",
    "DEFENSIBLE": "可废止地成立——依赖可废止的论证图式",
    "UNPROVED": "未能闭合——现有前提推不出结论",
    "REJECTED": "有推理步骤被核验拒绝——按编码，论文的某一步是规则库不接受的推理",
    "INVALID": "编码有误，不能审——先修编码",
}
STATUS_SHORT = {"PROVED": "前提闭合", "PROVED_WITH_GAPS": "补齐缺口后闭合", "DEFENSIBLE": "可废止成立",
                "UNPROVED": "未能闭合", "REJECTED": "步骤被拒", "INVALID": "编码有误"}
SORT_LABEL = dict(kernel.SORT_LABEL)
BIN_LABEL = dict(kernel.BIN_LABEL)
BOUNDARY_LABEL = {"formal": "核验型", "boundary": "论证型", "mixed": "混合"}
ATTACK_LABEL = dict(kernel.ATTACK_LABEL)
ERROR_TEXT = {
    "IS_OUGHT_GAP": "是—应当缺口：从纯事实/经验/定义前提推出规范或价值结论",
    "TERM_MISMATCH": "术语对不上：原文里藏着一条没有写出来的同一性",
    "HARD_CQ_OPEN": "强制批判性问题未回应",
    "BLOCKED_UPSTREAM": "依赖的步骤未被内核接受，本步不参与证明",
    "META_RULE_IN_PROOF": "把冲突元规则用于正面证明",
}
WARN_TEXT = {
    "OUGHT_IS_GAP": "应当—是存疑：事实/经验结论只由规范/价值前提推出",
    "DEONTIC_CONFLICT": "规范冲突：两个道义命题不能同真，须交冲突规则裁决",
    "PETITIO": "循环论证：结论本身被列为前提",
    "CONTRADICTORY_PREMISES": "前提互相否定",
    "STEEL_MAN_MISSING": "对手未按最强版本表述",
    "OBJ_CONCLUSION_ONLY": "有的反驳只核了结论句出自论文，回应展开的论证没有编码、未经核验",
    "OBJ_UNVERIFIED": "有的反驳标了有展开，但内核无法核验其展开的论证（未经核验）",
    "OBJECTION_TYPE_MISMATCH": "有的反驳类型与结论对不上",
    "ATOM_COMPOUND": "有的原子像是合并了几个主张（合并会给机器证明绕过其中一部分的捷径）",
    "THEOREM_ATOM_COMPOUND": "定理原子像合并了几个主张/理由（定理应只写中心主张）",
    "RIVAL_SOURCE_WEAK": "有的对手来自作者重构/作者让步，不是论文对该理论的转述",
    "RIVAL_QUOTE_MISSING": "有的对手缺引文，无法核对它是否论文描述的最强版本",
    "DUP_STATEMENT": "同一命题以两个编号出现（承重统计会重复计数）",
    "DUP_ATOM": "两个原子指同一条命题（标签或术语结构相同）",
}


def parse(s):
    try:
        return logic.parse(s) if isinstance(s, str) and s.strip() else None
    except Exception:
        return None


def provenance_line() -> str:
    """报告头部：判定所依据的规则库版本与生成日期，保证旧报告可复现核对。"""
    return (f"规则库 `rules.json` sha256 `{kernel.rules_sha()[:16]}`；"
            f"报告生成日期 {date.today().isoformat()}。")


def short(s, n=44):
    s = (s or "").replace("\n", " ")
    return s if len(s) <= n else s[:n] + "…"


def _quote_of(d, ref):
    for p in d.get("premises", []) or []:
        if isinstance(p, dict) and p.get("id") == ref:
            return p.get("quote", "")
    return ""


def _formulas(d):
    """ID → 公式：前提、缺口、各步结论。"""
    out = {}
    for p in d.get("premises", []) or []:
        if isinstance(p, dict) and parse(p.get("formula")) is not None:
            out[p["id"]] = parse(p.get("formula"))
    for g in d.get("gaps", []) or []:
        if isinstance(g, dict) and parse(g.get("formula")) is not None:
            out[g["id"]] = parse(g.get("formula"))
    for s in d.get("steps", []) or []:
        if isinstance(s, dict) and parse(s.get("conclusion")) is not None:
            out[s["id"]] = parse(s.get("conclusion"))
    return out


def _distinct_entries(k, entries):
    """按规范化公式去重：同一命题的多个编号只保留第一个（与内核 DUP_STATEMENT 同口径）。"""
    seen, out = set(), []
    for a in entries:
        f = (k.get("known") or {}).get(a["id"], {}).get("f")
        key = logic.canon(f) if f is not None else a["id"]
        if key in seen:
            continue
        seen.add(key)
        out.append(a)
    return out


def claim(d):
    """作者的主张：定理引文（引文已逐字核验）。以逗号等收尾的残片才退回公式渲染。"""
    q = (d.get("theorem") or {}).get("quote", "").strip()
    if len(q) >= 12 and q[-1:] not in "，、；：,;:":
        return q
    f = parse((d.get("theorem") or {}).get("formula"))
    labels = {a["id"]: a.get("label", a["id"]) for a in d.get("atoms", []) or [] if isinstance(a, dict)}
    return logic.render(f, labels) if f is not None else q


def state_lines(d, r, meta) -> list[str]:
    k = r["kernel"]
    conf = {"high": "高", "medium": "中", "low": "低"}.get(d.get("confidence"), "未标")
    q_ok, q_all = meta.get("quotes", (0, 0))
    stab = r.get("stability") or {}
    if stab.get("skipped"):
        stab_txt = "未做（编码有误）"
    else:
        stab_txt = f"{stab['variants']} 种等价改写下状态" + (
            "不变" if not stab["failed"] else "发生变化：" + "、".join(stab["failed"]))
    audit = meta.get("audit")
    if audit is None:
        audit_txt = "**未经独立审计**"
    elif audit.get("broken"):
        audit_txt = "独立审计记录无法读取"
    else:
        gap_txt = (f"、{audit.get('coverage_gaps', 0)} 项覆盖不足"
                   if audit.get("coverage_gaps") else "")
        audit_txt = (f"已独立审计 {audit['covered']}/{audit.get('total', audit['covered'])} 项，"
                     f"{audit['unfaithful']} 项判为不忠实{gap_txt}"
                     if audit["covered"] else "独立审计无记录")
    out = [f"**证明状态**：{STATUS_LABEL.get(r['status'], r['status'])}。",
           f"编码置信度：{conf}；引文命中：{q_ok}/{q_all}；稳定性：{stab_txt}；{audit_txt}。",
           provenance_line()]
    if audit and not audit.get("broken") and audit.get("unfaithful"):
        out.append(f"**独立审计有 {audit['unfaithful']} 项判为不忠实**"
                   f"（见 `legal-formal/audits/{audit.get('source', '')}`）；"
                   "相应编码应修正后重新审计，修正前不得引用为已核。")
    if audit and not audit.get("broken") and audit.get("coverage_gaps"):
        out.append(f"**独立审计有 {audit['coverage_gaps']} 项记为覆盖不足**"
                   f"（见 `legal-formal/audits/{audit.get('source', '')}`）；"
                   "覆盖不足不是不忠实，但未编码的部分不在报告覆盖范围内。")
    if d.get("confidence") == "low":
        out.append("**低置信度**：本报告只能当假设，不作定论。")
    if q_all and q_ok < q_all:
        out.append("**引文未全部命中，本报告不得视为已核。**")
    qw = meta.get("quote_warnings") or []
    if qw:
        out.append("引文格式提示：" + "；".join(f"{w['code']}（{w['where']}）" for w in qw) + "。")
    ne = d.get("not_encoded") or []
    out.append("未编码模块：" + ("；".join(ne) if ne else "**未声明**") + "。")
    census = k.get("statement_census") or {}
    nd = len(census.get("duplicate_groups") or []) + len(census.get("atom_duplicates") or [])
    if nd:
        out.append(f"编码重复陈述 {nd} 处（同一命题以多个编号出现）；承重前提的条数按去重后的命题计。")
    sc = d.get("secondary_claims") or []
    if sc:
        out.append(f"另有 {len(sc)} 项次要主张未纳入证明（见技术版）。")
    return out


def chain_lines(d, r) -> list[str]:
    k = r["kernel"]
    lab, forms, rules = k["labels"], _formulas(d), kernel.load_rules()
    gaps = set(k["closure"]["gaps"])
    out, n = [], 0
    for s in d.get("steps", []) or []:
        if not isinstance(s, dict):
            continue
        rec = next((x for x in k["steps"] if x["id"] == s["id"]), None)
        if rec is None or not rec["ok"] or not rec["load_bearing"]:
            continue
        n += 1
        rule = rules.get(rec["rule"]) or {}
        parts = []
        for ref in rec["roles"]:
            txt = logic.render(forms[ref], lab) if ref in forms else ref
            parts.append(f"「{txt}」" + ("〔缺口〕" if ref in gaps else ""))
        concl = logic.render(forms[s["id"]], lab) if s["id"] in forms else s.get("conclusion", "")
        line = f"{n}. 由" + "、".join(parts) + f"，经【{rule.get('name', rec['rule'])}】，推出「{concl}」。"
        if (s.get("quote") or "").strip():
            line += f"原文：「{short(s['quote'], 50)}」"
        if rec.get("defeasible"):
            open_cqs = [c["text"] for c in k["open_cqs"] if c["step"] == s["id"]]
            line += "（这一步用的是可废止的论证图式"
            if open_cqs:
                line += "；尚未回应：" + "；".join(open_cqs)
            line += "）"
        out.append(line)
    if not out:
        out.append("- 编码里没有通向结论的已核验步骤。")
    return out


def rejected_lines(d, r) -> list[str]:
    forms, lab = _formulas(d), r["kernel"]["labels"]
    out = []
    for e in r["kernel"]["errors"]:
        if e["scope"] != "proof":
            continue
        line = f"- 第 {e['where'][1:]} 步：{e['msg']}"
        if e.get("hint"):
            line += f"〔提示：{e['hint']}〕"
        out.append(line)
    return out


def axiom_lines(d, r) -> list[str]:
    out = ["> 「承重」= 去掉它，结论就证不出来；由机器判定并经内核复核。"]
    prem = _distinct_entries(r["kernel"], [a for a in r["axioms"]
                                           if a["load_bearing"] and a.get("bin") != "gap"])
    norm = [a for a in prem if a.get("sort") in ("N", "V")]
    other = [a for a in prem if a.get("sort") not in ("N", "V")]
    if norm:
        out += ["", f"**结论压在 {len(norm)} 条规范/价值前提上**（这类前提的对错须由作者自己论证，不能靠事实核对解决）："]
        out += [f"- 「{short(_quote_of(d, a['id']), 56)}」" for a in norm]
    if other:
        out += ["", f"另有 {len(other)} 条承重前提（事实/经验/定义，或外在权威渊源）："]
        out += [f"- 「{short(_quote_of(d, a['id']), 56)}」" for a in other]
    gaps = r["kernel"]["closure"]["gaps"]
    if gaps:
        forms, lab = _formulas(d), r["kernel"]["labels"]
        out += ["", f"**{len(gaps)} 处缺口**——论文没有写出来、但结论离不开的东西（{len(r['necessary_gaps'])} 处必要）："]
        for gid in gaps:
            need = "必要" if gid in r["necessary_gaps"] else "非必要"
            txt = logic.render(forms[gid], lab) if gid in forms else gid
            out.append(f"- {txt}〔{need}〕")
    if not norm and not other and not gaps:
        out += ["", "- 结论不依赖任何带来源档的承重前提。"]
    out.append("")
    return out


def debate_lines(d, r) -> list[str]:
    deb = r.get("debate")
    if deb is None:
        return ["这篇论文没有编码对手比较。"]
    objs = r["kernel"]["objections"]
    raw_rv = {x["id"]: x for x in d.get("rivals", []) or [] if isinstance(x, dict)}
    raw_ob = {x["id"]: x for x in d.get("objections", []) or [] if isinstance(x, dict)}
    forms, lab = _formulas(d), r["kernel"]["labels"]
    rows = ["| 对手 | 它怎么攻击 | 作者的回应 | 论辩结果 |", "|---|---|---|---|"]

    def how(rv_id):
        parts = []
        for a in raw_rv.get(rv_id, {}).get("attacks") or []:
            if not isinstance(a, dict):
                continue
            name = ATTACK_LABEL.get(a.get("type"), str(a.get("type", "")))
            tgt = a.get("target")
            if tgt == "T" or tgt not in forms:
                parts.append(name)
            elif a.get("type") == "undermine":
                parts.append(f"攻击作者的前提「{short(logic.render(forms[tgt], lab), 18)}」")
            elif a.get("type") == "undercut":
                parts.append(f"攻击作者的推论「{short(logic.render(forms[tgt], lab), 18)}」")
            else:
                parts.append(f"攻击作者的「{short(logic.render(forms[tgt], lab), 18)}」")
        return "、".join(dict.fromkeys(parts)) or "—"

    for rv in r["kernel"]["rivals"]:
        mine = [o for o in objs if o["target"] == rv["id"]]
        types = how(rv["id"])
        if not mine:
            resp, result = "—", "**未回应**"
        else:
            parts = []
            for o in mine:
                label = short(raw_ob.get(o["id"], {}).get("label", ""), 26)
                if o["support"] != "argued":
                    parts.append(f"{label}（仅断言）")
                elif o.get("basis") == "rule":
                    parts.append(f"{label}（有展开，内核已核验）")
                elif o.get("basis") == "stated":
                    parts.append(f"{label}（有展开；内核只核了结论句出自论文，展开的论证未编码）")
                elif o["verified"] is False:
                    parts.append(f"{label}（自称有展开，内核核不过）")
                else:
                    parts.append(f"{label}（自称有展开，但没有给出可核验的论证）")
            resp = "；".join(parts)
            if rv["id"] in deb["undefeated_rivals"]:
                result = "**未被击败**"
            elif rv["id"] in deb.get("unverified_defeats", []):
                result = "被击败（**未经核验**）"
            else:
                result = "被击败"
        rows.append(f"| {rv.get('label', rv['id'])} | {types} | {resp} | {result} |")
    out = ["对手按最强版本处理；只有断言、内核核不过、或没有给出可核验论证的反驳，不能击败强对手。",
           "「有展开，内核已核验」= 内核核过这条反驳自己的推理；「展开的论证未编码」= 内核只核了结论句出自论文。",
           ""] + rows
    if deb.get("cycles"):
        out += ["", "攻击环：涉及 " + "、".join(deb["cycles"])]
    return out


def _mark(cell):
    if not cell:
        return "—"
    if cell.get("meets") is True:
        return "✓ 论证过" if cell.get("support") == "argued" else "△ 仅断言"
    return "✗ 论证过" if cell.get("support") == "argued" else "✗? 仅断言"


def matrix_lines(d, r) -> list[str]:
    mx = r.get("matrix")
    if not mx:
        return ["论文没有编码候选比较。"]
    kids = mx["criteria"]
    rows = ["| 候选 | " + " | ".join(k["label"] for k in kids) + " |", "|---|" + "---|" * len(kids)]
    rows += [f"| {c.get('label', c['id'])} | " + " | ".join(
        _mark((c.get("cells") or {}).get(k["id"])) for k in kids) + " |" for c in mx["candidates"]]
    probs = matrix_problems(mx)
    out = ["✓ 论证过的满足 / △ 仅断言的满足 / ✗ 论证过的淘汰 / ✗? 仅断言的淘汰 / — 未评估", ""] + rows
    out += ["", "矩阵问题：" + ("；".join(probs) if probs else "无")
            + (f"；另有 {len(mx['missing'])} 格未评估" if mx.get("missing") else "")]
    return out


def matrix_problems(mx) -> list[str]:
    out = []
    if mx.get("winner_fails"):
        out.append("自己的方案也不满足所设标准")
    if mx.get("double_standard"):
        out.append("双重标准——用某条标准淘汰对手，却不拿同一标准要求自己")
    if mx.get("underdetermined"):
        out.append("按所设标准不止一个候选合格")
    if mx.get("winner_unknown"):
        out.append("胜出者不在候选列表中")
    if mx.get("winner_unargued"):
        out.append("对自己方案是否合规，有些地方只是断言")
    if mx.get("unsupported"):
        out.append("对个别对手的排除只有断言")
    if mx.get("rule_missing"):
        out.append("靠排除对手得出结论，却没有把「为什么剩下的这个就是答案」写成规则")
    return out


def claims(d, r, meta) -> dict:
    """本报告允许 / 禁止的声称。

    每条都由 kernel / engine / meta 的状态机械翻译而来，不新增判断。限定语（「按本编码」
    「就已编码的对手而言」「未经独立审计」）是声称的一部分，引用时不得省略；
    evidence / reason 指出该条来自哪个机器字段，供复核。
    """
    k, st = r["kernel"], r["status"]
    gaps = list(k["closure"]["gaps"])
    ng = list(r.get("necessary_gaps") or [])
    tg = list(r.get("top_gaps") or [])
    deb = r.get("debate")
    audit = meta.get("audit")
    q_ok, q_all = meta.get("quotes", (0, 0))
    stab = r.get("stability") or {}
    census = k.get("statement_census") or {}
    dup_n = len(census.get("duplicate_groups") or []) + len(census.get("atom_duplicates") or [])
    allowed, forbidden = [], []

    def al(claim, ev):
        allowed.append({"claim": claim, "evidence": ev})

    def fb(claim, why):
        forbidden.append({"claim": claim, "reason": why})

    # ---- 固定禁止：与状态无关，工具本来就不做这些事 ----
    fb("该论文的结论已被证明为正确。",
       "本工具只核「结论能否由论文自述的前提推出」，不裁判前提真假与结论实体的对错。")
    fb("本工具判定了论文的前提是否为真。", "规范/价值前提的对错须由作者另行论证；内核只核推理结构。")
    fb("内核确认了编码对原文的忠实性。", "内核只核结构与引文命中；编码是否忠实于原文，只能靠独立审计。")
    fb("本报告覆盖论文的全部论证。", "报告只对编码后的论证负责；未编码模块不在内核与报告的范围内。")
    fb("缺口越少或状态越好，说明论文质量越高。", "缺口数随编码粒度变化，不是论文质量的分数。")

    if st == "INVALID":
        n_enc = sum(1 for e in k["errors"] if e["scope"] == "encoding")
        al("编码有误，本报告不能评估该论证。", f"status=INVALID；编码层错误 {n_enc} 处")
        fb("该论文的论证成立或不成立。", "编码层有错误，证明项本身不合法；先修编码再评估。")
        return {"allowed": allowed, "forbidden": forbidden}

    lb = _distinct_entries(k, [a for a in r["axioms"] if a["load_bearing"] and a.get("bin") != "gap"])
    lb_norm = [a for a in lb if a.get("sort") in ("N", "V")]

    # ---- 证明状态 ----
    if st == "PROVED":
        al(f"按本编码，结论由论文陈述或援引的 {len(lb)} 条承重前提与明示规则推出，无缺口。",
           "status=PROVED；closure.premises")
    elif st == "PROVED_WITH_GAPS":
        al(f"按本编码，结论在 {len(gaps)} 处论文未写出的桥接（其中 {len(ng)} 处必要）被接受时可推出。",
           "status=PROVED_WITH_GAPS；closure.gaps；necessary_gaps")
    elif st == "DEFENSIBLE":
        names = sorted({rec.get("rule_name") or rec["rule"] for rec in k["steps"]
                        if rec["ok"] and rec["load_bearing"] and rec["defeasible"]})
        al(f"按本编码，结论依赖可废止的论证图式（{'、'.join(names) or '未标注'}）成立；"
           "其成立以相应批判性问题得到回应为条件。",
           "status=DEFENSIBLE；承重步骤的规则 kind=defeasible")
    elif st == "UNPROVED":
        al("按本编码，结论不能由论文自述的前提推出。", "status=UNPROVED；goals")
    elif st == "REJECTED":
        al(f"按本编码，论文的 {len(k['rejected'])} 个推理步骤不被规则库接受。",
           "status=REJECTED；kernel.errors(scope=proof)")

    # ---- 承重前提与缺口 ----
    if st in engine.PROVED_STATUSES:
        if lb_norm:
            al(f"结论压在 {len(lb_norm)} 条规范/价值型承重前提上；这些前提本身的对错不在核验范围内。",
               "axioms[load_bearing].sort ∈ {N,V}")
        elif lb:
            al("结论不依赖规范/价值型承重前提，只依赖事实/经验/定义前提或外在权威渊源。",
               "axioms[load_bearing].sort")
    if gaps:
        al(f"共 {len(gaps)} 处缺口，其中 {len(ng)} 处必要——去掉任一必要缺口，结论就证不出来。",
           "closure.gaps；necessary_gaps")
    if tg:
        al(f"托着结论的那一步本身就是缺口（{len(tg)} 处）。", "top_gaps")
    if st == "PROVED_WITH_GAPS":
        fb("论文写出了从前提到结论的全部推理。", f"有 {len(gaps)} 处缺口（{len(ng)} 处必要）是论文没有写出来的。")
    if gaps:
        fb("论文的论证链没有跳跃。", f"结论依赖 {len(gaps)} 处论文未写出的桥接。")
    if tg:
        fb("通向结论的那一步已由论文写出。", f"托着结论的缺口有 {len(tg)} 处。")
    if r.get("disproved"):
        al("论文自述的前提还能推出结论的否定——要么前提之间不自洽，要么结论表述过强。",
           "disproved=true；machine.disproved_stated / semantic.negation_entailed_stated")
        fb("论文的前提与结论相容。", "机器从论文自述的前提推出了结论的否定。")

    # ---- 对手层 ----
    if deb:
        total = len(k["rivals"])
        defeated = total - len(deb["undefeated_rivals"])
        unver = len(deb.get("unverified_defeats") or [])
        answered = max(0, defeated - unver)
        unanswered = len(deb["unanswered_rivals"])
        asserted = len(deb["asserted_only_rivals"])
        parts = []
        if defeated:
            parts.append(f"{defeated} 个被击败（其中 {answered} 个的击败经内核核验、{unver} 个未经核验）")
        else:
            parts.append("没有对手被击败")
        if unanswered:
            parts.append(f"{unanswered} 个未被回应")
        if asserted:
            parts.append(f"{asserted} 个仅有断言回应")
        al(f"就已编码的 {total} 个对手而言：" + "，".join(parts) + "。",
           "debate.undefeated_rivals / unverified_defeats / unanswered_rivals / asserted_only_rivals")
        if not deb["author_accepted"]:
            fb("论文的结论在论辩层已被接受。", "接地扩展没有接受作者结论——仍有未被击败的对手或攻击。")
        if unanswered or asserted:
            fb("论文回应并击败了全部对手。",
               f"未回应 {unanswered} 个、仅断言回应 {asserted} 个（已编码对手共 {total} 个）。")
        if unver:
            fb("所有被击败的对手都经过了内核核验。", f"{unver} 个击败只核了结论句，未经内核核验。")

    # ---- 独立审计 / 引文 / 稳定性 / 置信度 ----
    if audit is None:
        fb("本论证已通过独立审计。", "没有审计记录——未经独立审计。")
    elif audit.get("broken"):
        fb("本论证已通过独立审计。", "审计记录无法读取，不能渲染成通过。")
        fb("独立审计未发现问题。", "审计记录无法读取。")
    elif not audit.get("covered"):
        fb("本论证已通过独立审计。", "审计记录里没有任何逐条判定，不能渲染成通过。")
    else:
        total_a = audit.get("total", audit["covered"])
        cg = audit.get("coverage_gaps", 0)
        al(f"独立审计覆盖 {audit['covered']}/{total_a} 项，{audit['unfaithful']} 项判为不忠实"
           + (f"，{cg} 项记为覆盖不足" if cg else "") + "。",
           f"audits/{audit.get('source', '')}")
        if audit["unfaithful"]:
            fb("独立审计未发现问题。", f"{audit['unfaithful']} 项判为不忠实。")
            fb("本报告的编码已可引用为已核。", "审计发现未修正前不得引用为已核。")
        if cg:
            fb("独立审计认为编码已覆盖论文的全部相关论证。", f"有 {cg} 项记为覆盖不足。")
        if audit["covered"] < total_a:
            fb("独立审计已覆盖全部可审项。", f"只覆盖 {audit['covered']}/{total_a} 项。")
    if q_all:
        al(f"引文核验：{q_ok}/{q_all} 逐字命中论文全文。", "verify_evidence")
        if q_ok < q_all:
            fb("引文已全部逐字核验。", f"{q_all - q_ok} 条未命中论文全文。")
    if stab.get("failed"):
        fb("本报告的判定稳定可靠。", "稳定性检查失败：" + "、".join(stab["failed"]) + "。")
    elif stab.get("skipped"):
        fb("本报告已通过稳定性检查。", "编码有误，稳定性未做。")
    else:
        al(f"编码在 {stab.get('variants', 0)} 种与证明无关的等价改写下，证明状态不变。", "stability")
    if d.get("confidence") == "low":
        fb("本报告可作定论。", "编码置信度为低，只能当假设。")

    # ---- 矩阵 / 范围 / 重复陈述 ----
    mx = r.get("matrix")
    if mx and matrix_problems(mx):
        fb("候选比较足以支持该结论。", "；".join(matrix_problems(mx)) + "。")
    if r.get("candidate_rival_mismatch"):
        fb("矩阵候选与论辩对手一一对应。", "候选与攻击作者结论的对手不一致。")
    ne = d.get("not_encoded") or []
    if ne:
        al("本报告覆盖的是编码后的论证；未编码部分不参与结论的证成（范围见报告开头）。", "not_encoded")
    if dup_n:
        al(f"编码中同一命题以多个编号出现 {dup_n} 处；承重前提的条数按去重后的命题计。",
           "statement_census")
        fb("承重前提的条数没有重复计数。", f"有 {dup_n} 处同一命题以多个编号出现（已按命题去重）。")

    return {"allowed": allowed, "forbidden": forbidden}


def claims_lines(d, r, meta) -> list[str]:
    """审稿版的声称清单：只说「可以/不可以这样引用」，不出现编号与公式。"""
    c = claims(d, r, meta)
    out = ["**本报告允许的声称**（限定语是声称的一部分，引用时不得省略）：", ""]
    out += [f"- {x['claim']}" for x in c["allowed"]] or ["- 无。"]
    out += ["", "**本报告禁止的声称**：", ""]
    out += [f"- {x['claim']}" for x in c["forbidden"]] or ["- 无。"]
    out += [""]
    return out


def verdict_items(d, r) -> list[str]:
    """总评条目：全部由内核/引擎结果翻译而来，不新增判断。"""
    k, st = r["kernel"], r["status"]
    if st == "INVALID":
        n = sum(1 for e in k["errors"] if e["scope"] == "encoding")
        return [f"编码有 {n} 处错误，这篇暂不能审：先修编码。"]
    items = [STATUS_LABEL[st] + "。"]
    if r.get("top_gaps"):
        items.append(f"通向结论的那一步本身就依赖缺口（{len(r['top_gaps'])} 处）——论文没有写出从已论证的东西到结论的这一步。")
    if st == "PROVED_WITH_GAPS":
        items.append(f"共 {len(k['closure']['gaps'])} 处缺口，其中 {len(r['necessary_gaps'])} 处必要——去掉任一必要缺口，结论就证不出来。")
        items.append("缺口数随编码的粒度变化，不是论文质量的分数；要看的是每处缺口是什么。")
    soft = [c for c in k["open_cqs"] if not c["hard"]]
    if soft:
        items.append(f"有 {len(soft)} 个批判性问题没有回应，相关结论的成立以此为条件。")
    if r.get("disproved"):
        items.append("论文自述的前提还能推出结论的否定——要么前提之间不自洽，要么结论表述过强。")
    if st == "REJECTED":
        items.append(f"内核拒绝了 {len(k['rejected'])} 个推理步骤，详见「被内核拒绝的推理步骤」。")
    if st in ("UNPROVED", "REJECTED") and r.get("machine", {}).get("proved"):
        items.append("机器能在现有前提（连同缺口）下找到通向结论的证明——问题出在步骤的写法或编码，而不是前提不够。")
    if st == "UNPROVED":
        items.append("还缺什么：" + " ".join(k["goals"]))
    if st in engine.PROVED_STATUSES:
        lb = r.get("load_bearing_normative", [])
        if lb:
            items.append(f"结论压在 {len(lb)} 条规范/价值前提上；这类前提的对错不归逻辑管，须回到学说与权威渊源。")
        else:
            items.append("结论不依赖任何规范/价值型的承重前提。")
    deb = r.get("debate")
    if deb:
        if deb["unanswered_rivals"]:
            items.append(f"对 {len(deb['unanswered_rivals'])} 个对手没有回应，结论仍受其攻击。")
        if deb["asserted_only_rivals"]:
            items.append("对个别对手的回应只有断言、内核核不过、或没有给出可核验的论证，这些对手没有被真正击败。")
        unverified = deb.get("unverified_defeats", [])
        if unverified:
            items.append(f"有 {len(unverified)} 个对手的「被击败」未经核验：内核只核了回应的结论句出自论文，"
                         "回应展开的论证没有编码。")
        if not deb["unanswered_rivals"] and not deb["asserted_only_rivals"] and deb["author_accepted"]:
            items.append("就已编码的对手而言，攻击都被接住了" + ("，但其中有的未经核验。" if unverified else "。"))
    mx = r.get("matrix")
    if mx and matrix_problems(mx):
        items.append("候选比较：" + "；".join(matrix_problems(mx)) + "。")
    if r.get("candidate_rival_mismatch"):
        items.append("矩阵候选与论辩对手没有一一对应。")
    found = [ERROR_TEXT[c] for c in ERROR_TEXT if any(e["code"] == c for e in k["errors"])]
    found += [WARN_TEXT[c] for c in WARN_TEXT if any(w["code"] == c for w in k["warnings"])]
    for t in dict.fromkeys(found):
        items.append("类型检查发现：" + t + "。")
    stab = r.get("stability") or {}
    if stab.get("failed"):
        items.append("稳定性失败：在「" + "、".join(stab["failed"]) + "」这种与证明无关的改写下，证明状态变了——"
                     "这指向编码或内核的缺陷，本报告暂不可信。")
    return items


def one_liner(d, r) -> str:
    st, deb = r["status"], r.get("debate")
    if st == "INVALID":
        return "编码有误，这篇暂不能审。"
    head = STATUS_SHORT.get(st, st)
    if st == "PROVED_WITH_GAPS" and r.get("top_gaps"):
        head += "（托着结论的那一步本身是缺口）"
    if deb and st in engine.PROVED_STATUSES:
        if deb["unanswered_rivals"]:
            head += "，但有对手没有回应"
        elif deb["asserted_only_rivals"]:
            head += "，但有对手没有被真正击败"
        elif deb.get("unverified_defeats"):
            head += "，对手的攻击都接住了，但有的击败未经核验"
        elif deb["author_accepted"]:
            head += "，已编码的对手的攻击都接住了"
    return head + "。"


def plain(d, r, meta) -> str:
    """法学审稿版。"""
    k = r["kernel"]
    L = [f"# 论证体检：{d.get('title', d.get('citekey', ''))}", ""]
    L += [x for line in state_lines(d, r, meta) for x in ("> " + line,)]
    L += ["", f"**一句话**：{one_liner(d, r)}", "", f"**作者的主张**：{claim(d)}", ""]
    L += ["**证明是怎么走的**：", ""] + chain_lines(d, r) + [""]
    if k["rejected"]:
        L += ["**被内核拒绝的推理步骤**：", ""] + rejected_lines(d, r) + [""]
    if k["goals"]:
        L += ["**还缺什么**：", ""] + [f"- {g}" for g in k["goals"]] + [""]
    if st_in_proved(r):
        L += ["**结论压在哪些前提上**：", ""] + axiom_lines(d, r)
    if k["open_cqs"]:
        rules = kernel.load_rules()
        L += ["**未回应的批判性问题**：", ""]
        L += [f"- 【{rules[c['rule']]['name']}】{c['text']}" for c in k["open_cqs"]]
        L.append("")
    L += ["**对手与回应**：", ""] + debate_lines(d, r) + [""]
    L += ["**候选与合格标准**：", ""] + matrix_lines(d, r) + [""]
    L += ["**总评**：", ""] + [f"- {x}" for x in verdict_items(d, r)] + [""]
    L += claims_lines(d, r, meta)
    L += ["> 本报告只对编码后的论证负责；编码是 LLM 对论文论证的一次重建，可被读者推翻。",
          "> 每个判断的技术依据（公式、ID、内核报错、机器证明）见同名 `.tech.md`。", ""]
    return "\n".join(L)


def st_in_proved(r) -> bool:
    return r["status"] in engine.PROVED_STATUSES


# ---------- 技术版 ----------
def _table(title, header, rows) -> list[str]:
    out = [f"## {title}", ""]
    if not rows:
        return out + ["无。", ""]
    out += ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    out += ["| " + " | ".join(str(c).replace("|", "｜").replace("\n", " ") for c in row) + " |" for row in rows]
    return out + [""]


def tech(d, r, meta) -> str:
    """技术版：给复核者看。"""
    k, rules = r["kernel"], kernel.load_rules()
    lab, forms = k["labels"], _formulas(d)
    q_ok, q_all = meta.get("quotes", (0, 0))
    rd = lambda i: logic.render(forms[i], lab) if i in forms else i  # noqa: E731
    L = [f"# 论证体检·技术版：{d.get('title', '')}", "",
         f"- {provenance_line()}",
         f"- citekey：`{d.get('citekey')}`　schema：`{d.get('schema')}`　置信度：{d.get('confidence')}　"
         f"步骤来源：{d.get('steps_source', 'encoder')}",
         f"- 证明状态：**{r['status']}**　内核 ok：{k['ok']}　编码层错误 "
         f"{sum(1 for e in k['errors'] if e['scope'] == 'encoding')} / 证明层发现 "
         f"{sum(1 for e in k['errors'] if e['scope'] == 'proof')}　警告 {len(k['warnings'])}　"
         f"结论被否证：{r['disproved']}",
         f"- 引文核验：{q_ok}/{q_all}" + (f"　未命中：{','.join(meta.get('misses', []))}" if meta.get("misses") else ""),
         f"- 机器证明：{'找到' if r['machine']['proved'] else '未找到'}"
         + (f"（内核复核{'通过' if r['machine']['verified'] else '未通过'}；{len(r['machine']['steps'])} 步；"
            f"用到缺口 {r['machine']['gaps_used']}）" if r["machine"]["proved"] else ""),
         f"- 语义视角：{json.dumps(r['semantic'], ensure_ascii=False)}",
         f"- 稳定性：{json.dumps(r['stability'], ensure_ascii=False)}", ""]
    L += _table("内核报错", ["位置", "代码", "说明", "提示"],
                [[e["where"], e["code"], e["msg"], e.get("hint", "")] for e in k["errors"]])
    L += _table("内核警告", ["位置", "代码", "说明"], [[w["where"], w["code"], w["msg"]] for w in k["warnings"]])
    L += _table("原子表", ["ID", "标签", "排序", "术语结构"], [
        [a["id"], a.get("label", ""), SORT_LABEL.get(a.get("sort"), "?"),
         ("＝".join(a["identity"]) if a.get("identity") else
          f"{a['category'].get('member')} ∈ {a['category'].get('category')}" if a.get("category") else
          f"{a['predication'].get('subject')}：{a['predication'].get('predicate')}" if a.get("predication") else "")]
        for a in d.get("atoms", []) or [] if isinstance(a, dict)])
    L += _table("前提来源档（四档之外即 EXCESS）", ["ID", "公式", "排序", "来源档", "渊源", "边界", "承重", "引文"], [
        [a["id"], rd(a["id"]), SORT_LABEL.get(a.get("sort"), "?"), BIN_LABEL.get(a.get("bin"), a.get("bin")),
         (a.get("source_type") or "") + (f"：{a.get('ref')}" if a.get("ref") else ""),
         BOUNDARY_LABEL.get(a.get("boundary"), "?"), "是" if a["load_bearing"] else "否", short(a.get("quote"), 36)]
        for a in r["axioms"]])
    L += _table("缺口（sorry）", ["ID", "公式", "排序", "必要", "理由"], [
        [g["id"], rd(g["id"]), SORT_LABEL.get(g.get("sort"), "?"),
         "是" if g["id"] in r["necessary_gaps"] else "否", g.get("reason", "")]
        for g in d.get("gaps", []) or [] if isinstance(g, dict)])
    L += _table("推导步骤", ["步", "规则", "规则名", "from", "结论", "内核", "承重", "可废止", "批判性问题", "引文"], [
        [rec["id"], rec["rule"], rules.get(rec["rule"], {}).get("name", ""),
         " | ".join(" + ".join(x) if isinstance(x, list) else x for x in rec.get("role_map", [])) or ", ".join(rec["roles"]),
         rec["conclusion"], "✓" if rec["ok"] else "✗", "是" if rec["load_bearing"] else "否",
         "是" if rec["defeasible"] else "否",
         "; ".join(f"{c}={v}" for c, v in rec["cq"].items()) or "",
         short(next((s.get("quote", "") for s in d.get("steps", []) or []
                     if isinstance(s, dict) and s["id"] == rec["id"]), ""), 32)]
        for rec in k["steps"]])
    th = k["theorem"]
    L += ["## 定理与闭包", "",
          f"- 定理：`{d.get('theorem', {}).get('formula')}`（{logic.render(th['f'], lab) if th['f'] is not None else ''}），"
          f"排序 {SORT_LABEL.get(th['sort'], '?')}",
          f"- 支撑闭包：步骤 {k['closure']['steps']}；前提 {k['closure']['premises']}；缺口 {k['closure']['gaps']}",
          f"- 必要缺口：{r['necessary_gaps']}　最小缺口组：{r['minimal_gap_sets']}",
          f"- 被拒步骤：{k['rejected']}",
          f"- 托着结论的缺口：{r.get('top_gaps', [])}", ""]
    if k["goals"]:
        L += ["未解决目标："] + [f"- {g}" for g in k["goals"]] + [""]
    census = k.get("statement_census") or {}
    dup_rows = [[g["severity"], "、".join(g["ids"]), g["formula"]]
                for g in census.get("duplicate_groups") or []]
    dup_rows += [["warning", "、".join(g["ids"]), f"{g['kind']}：{g['value']}"]
                 for g in census.get("atom_duplicates") or []]
    if dup_rows:
        L += _table("陈述重复普查（只查字面重复；换了说法/粒度查不出来）",
                    ["级别", "编号", "命题"], dup_rows)
    L += _table("机器证明（已经内核复核）", ["步", "规则", "from", "结论"], [
        [s["id"], s["rule"], ", ".join(s["from"]), s["conclusion"]] for s in r["machine"]["steps"]])
    mx = r.get("matrix")
    if mx:
        kids = mx["criteria"]
        L += _table("候选矩阵", ["候选"] + [k_["label"] for k_ in kids], [
            [c.get("label", c["id"])] + [_mark((c.get("cells") or {}).get(k_["id"])) for k_ in kids]
            for c in mx["candidates"]])
        L += _table("候选矩阵·问题", ["胜出者", "排除仅断言", "胜出者不满足", "胜出者仅断言", "双重标准",
                              "多重胜出", "规则未声明", "胜出者未评估", "未评估格"], [
            [mx["winner"], ", ".join(mx["unsupported"]), ", ".join(mx["winner_fails"]),
             ", ".join(mx["winner_unargued"]), ", ".join(mx["double_standard"]), mx["underdetermined"],
             mx["rule_missing"], ", ".join(mx.get("winner_missing", [])), ", ".join(mx["missing"])]])
    deb = r.get("debate")
    if deb:
        L += ["## 论辩图（Dung AF）", "",
              f"- 论证：T（作者结论）；对手 {[x['id'] for x in k['rivals']]}；反驳 {[o['id'] for o in k['objections']]}",
              f"- 攻击：{deb['attacks']}　强弱：{deb['strong']}",
              f"- 接地扩展：{deb['grounded']}　偏好扩展：{deb['preferred']}　攻击环：{deb['cycles']}",
              f"- 作者结论被接受：{deb['author_accepted']}；未击败对手 {deb['undefeated_rivals']}；"
              f"未回应对手 {deb['unanswered_rivals']}；仅断言回应的对手 {deb['asserted_only_rivals']}；"
              f"未经核验的击败 {deb.get('unverified_defeats', [])}", ""]
        L += _table("反驳的核验依据", ["反驳", "目标", "类型", "support", "依据", "核验", "强制问题未回应"], [
            [o["id"], o["target"], o["type"], o["support"], o.get("basis") or "—", o["verified"],
             "是" if o.get("cqs_open_hard") else "否"] for o in k["objections"]])
    audit = meta.get("audit")
    audit_line = ("无记录——本报告未经独立审计。" if audit is None
                  else "记录无法读取。" if audit.get("broken")
                  else f"`{json.dumps(audit, ensure_ascii=False)}`")
    L += ["## 独立审计", "", audit_line, ""]
    ne = d.get("not_encoded") or []
    L += ["## 范围", "", "未编码模块：" + ("；".join(ne) if ne else "未声明"), ""]
    c = claims(d, r, meta)
    L += _table("允许的声称（限定语是声称的一部分）", ["声称", "机器依据"],
                [[x["claim"], x["evidence"]] for x in c["allowed"]])
    L += _table("禁止的声称", ["声称", "原因"], [[x["claim"], x["reason"]] for x in c["forbidden"]])
    sc = d.get("secondary_claims") or []
    if sc:
        L += _table("次要主张（未纳入证明）", ["标签", "引文", "位置"], [
            [x.get("label", "—"), x.get("quote", ""), x.get("section", "—")] for x in sc])
    qw = meta.get("quote_warnings") or []
    if qw:
        L += ["引文格式提示："] + [f"- {w['code']}@{w['where']}：{w['msg']}" for w in qw] + [""]
    L += [f"编码说明：{d.get('notes', '')}", ""]
    return "\n".join(L)


def load_audit(ck: str, audit_dir) -> dict | None:
    """独立审计记录（若有）。没有记录就是没有审计，不得渲染成通过。"""
    name = Path(ck).name
    p = Path(audit_dir) / f"{name}.json"
    if not p.exists():
        return None
    try:
        a = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {"broken": True}
    items = a.get("items", []) if isinstance(a, dict) else []
    items = [x for x in items if isinstance(x, dict)]
    return {"reviewer": a.get("reviewer", ""), "date": a.get("date", ""), "covered": len(items),
            "total": a.get("total", len(items)),
            "unfaithful": sum(1 for x in items if x.get("verdict") == "unfaithful"),
            "coverage_gaps": sum(1 for x in items if x.get("verdict") == "coverage_gap"),
            "source": p.name}


def to_jsonable(x):
    """分析结果里含 AST 元组、集合等，转成可落盘的 JSON 结构。"""
    if isinstance(x, dict):
        return {str(k): to_jsonable(v) for k, v in x.items() if not str(k).startswith("_")}
    if isinstance(x, (list, tuple, set)):
        return [to_jsonable(v) for v in x]
    if isinstance(x, (str, int, float, bool)) or x is None:
        return x
    return str(x)
