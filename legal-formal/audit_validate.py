#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v2 编码的落盘前体检：内核核验 + 引文逐字命中 + 文件级约定。

两道都过才允许标「已核」：内核不知道引文是否命中，本脚本不核验证明。

退出码：0 = 可评估（可能有审计发现）；1 = 有编码/引文错误；2 = 无法评估（文件缺失、无法解析）。
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import kernel  # noqa: E402

ROOT = HERE.parent


def flat(s: str) -> str:
    return re.sub(r"\s+", "", s or "")


def resolve_source(src: str):
    if not isinstance(src, str) or not src:
        return None
    p = Path(src)
    for cand in (p, HERE / p, ROOT / p):
        if cand.exists() and cand.is_file():
            return cand
    return None


def collect_quotes(d: dict) -> list[tuple[str, str]]:
    """(标签, 引文)。缺口不得带引文，内核已拦，这里只收该核的。"""
    def lst(key):
        v = d.get(key)
        return v if isinstance(v, list) else []

    def dct(key):
        v = d.get(key)
        return v if isinstance(v, dict) else {}

    out = [("theorem", dct("theorem").get("quote", "")),
           ("stance", dct("declared_stance").get("quote", ""))]
    for i, x in enumerate(lst("secondary_claims")):
        if isinstance(x, dict):
            out.append((f"secondary:{i}", x.get("quote", "")))
    for p in lst("premises"):
        if isinstance(p, dict) and p.get("bin") != "gap":
            out.append((p.get("id", "?"), p.get("quote", "")))
    for s in lst("steps"):
        if isinstance(s, dict):
            out.append((s.get("id", "?"), s.get("quote", "")))
            cq = s.get("cq") if isinstance(s.get("cq"), dict) else {}
            for key, st in cq.items():
                if isinstance(st, dict) and st.get("quote"):
                    out.append((f"{s.get('id')}.cq.{key}", st["quote"]))
    for rv in lst("rivals"):
        if isinstance(rv, dict):
            out.append((rv.get("id", "?"), rv.get("quote", "")))
            for x in (rv.get("premises") if isinstance(rv.get("premises"), list) else []):
                if isinstance(x, dict) and x.get("quote"):
                    out.append((f"{rv.get('id')}.{x.get('id')}", x["quote"]))
    for ob in lst("objections"):
        if isinstance(ob, dict):
            out.append((ob.get("id", "?"), ob.get("quote", "")))
    for k in lst("criteria"):
        if isinstance(k, dict):
            out.append(("K:" + str(k.get("id", "?")), k.get("quote", "")))
    for c in lst("candidates"):
        if isinstance(c, dict) and isinstance(c.get("cells"), dict):
            for kid, cell in c["cells"].items():
                if isinstance(cell, dict):
                    out.append((f"{c.get('id')}×{kid}", cell.get("quote", "")))
    out.append(("selection", dct("selection").get("quote", "")))
    return [(t, q) for t, q in out if isinstance(q, str) and q]


def quote_warnings(d: dict) -> list[dict]:
    """引文格式/定理取源的提示（不改变 exit）：定理完整句、摘要取源与过短引文。"""
    out = []
    terminal = set("。！？!?；;：:”』）】…ꎮ")
    th0 = d.get("theorem") if isinstance(d.get("theorem"), dict) else {}
    q0 = th0.get("quote")
    q = q0.strip() if isinstance(q0, str) else ""
    if q and q[-1] not in terminal:
        out.append({"code": "QUOTE_TRUNCATED", "where": "theorem",
                    "msg": f"定理引文结尾是「{q[-1]}」，不是句末标点——可能截在词/句中间；找连续完整句，宁可短"})
    # 过短引文容易在全文中歧义命中（例如「法益」「。」），不能证明它支持该公式。
    # 阈值 8 个去空白字符：现有实编最短引文 13 字，不误伤；短引文只提示，不改变退出码。
    for tag, text in collect_quotes(d):
        if tag in ("theorem", "stance"):
            continue
        if text and len(flat(text)) < 8:
            out.append({"code": "QUOTE_SHORT", "where": tag,
                        "msg": f"引文只有 {len(flat(text))} 个去空白字符，过短——可能歧义命中全文；"
                               "找更长、能支持该公式的连续片段"})
    th = d.get("theorem") if isinstance(d.get("theorem"), dict) else {}
    st = d.get("declared_stance") if isinstance(d.get("declared_stance"), dict) else {}
    th_sec = th.get("section") if isinstance(th.get("section"), str) else ""
    st_sec = st.get("section") if isinstance(st.get("section"), str) else ""
    if any(k in th_sec for k in ("摘要", "内容提要")) and \
            any(k in st_sec for k in ("结论", "结语")):
        out.append({"code": "THEOREM_FROM_ABSTRACT", "where": "theorem",
                    "msg": "定理引文取自摘要/内容提要，而结论另有表述——协议 A 步要求取结论部分对标题的回答；"
                           "请核对两者强度，摘要更强的表述放 declared_stance 并说明"})
    return out


def validate(path, rules=None) -> dict:
    path = Path(path)
    res = {"path": path.name, "citekey": path.stem, "exit": 2, "issues": [], "quote_warnings": []}
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:
        res["issues"].append(f"JSON 无法解析：{e}")
        return res
    if not isinstance(d, dict):
        res["issues"].append("编码不是 JSON 对象")
        return res
    ck = d.get("citekey", "")
    if not isinstance(ck, str):
        res["issues"].append("citekey 须为字符串")
        ck = ""
    if ck and Path(ck).name == ck and path.stem != ck:
        res["issues"].append(f"文件名与 citekey 不一致：{path.stem} ≠ {ck}")
    if not (d.get("not_encoded") or []):
        res["issues"].append("缺 not_encoded（未编码模块未声明）")
    title = d.get("title")
    if not (isinstance(title, str) and title.strip()):
        res["issues"].append("缺 title")
    res["quote_warnings"] = quote_warnings(d)

    k = kernel.check(d, rules)
    res["kernel"] = k
    res["status"] = k["status"]
    # 编码层错误：证明项本身不合法，必须先修（退出码 1）。
    # 证明层发现：论文的某一步过不了内核——这是审计结果，照常出报告（退出码 0）。
    res["errors"] = [e for e in k["errors"] if e["scope"] == "encoding"]
    res["findings"] = [e for e in k["errors"] if e["scope"] == "proof"]
    res["warnings"] = k["warnings"]

    src = resolve_source(d.get("source_file", ""))
    if not isinstance(d.get("source_file"), str):
        res["issues"].append("source_file 须为字符串路径")
    if src is None:
        res["issues"].append(f"全文不存在，无法核验引文：{d.get('source_file')!r}")
        res["quotes"] = (0, 0)
        res["exit"] = 2
        return res
    text = flat(src.read_text(encoding="utf-8", errors="replace"))
    quotes = collect_quotes(d)
    misses = [t for t, q in quotes if flat(q) not in text]
    res["quotes"] = (len(quotes) - len(misses), len(quotes))
    res["quote_misses"] = misses
    if misses:
        res["issues"].append(f"引文未命中 {len(misses)}/{len(quotes)}：{','.join(misses[:8])}")
    if res["errors"] or res["issues"]:
        res["exit"] = 1
    else:
        res["exit"] = 0
    return res


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    root = Path(__file__).resolve().parent
    paths = [Path(a) if Path(a).exists() else root / "papers" / f"{a}.json" for a in argv]
    paths = paths or sorted((root / "papers").glob("*.json"))
    if not paths:
        print("legal-formal/papers/ 下没有编码")
        return 2
    rules = kernel.load_rules()
    rows = [validate(p, rules) for p in paths]
    print(f"{'文件':<40}{'状态':<20}{'引文':>8}  问题")
    worst = 0
    for r in rows:
        q_ok, q_all = r.get("quotes", (0, 0))
        extra = r["issues"] + [f"{e['code']}@{e['where']}" for e in r.get("errors", [])]
        extra += [f"发现 {e['code']}@{e['where']}" for e in r.get("findings", [])]
        extra += [f"引文提示 {w['code']}@{w['where']}" for w in r.get("quote_warnings", [])]
        print(f"{r['path'][:38]:<40}{str(r.get('status')):<20}{f'{q_ok}/{q_all}':>8}  "
              f"{'；'.join(extra[:4]) if extra else '—'}")
        worst = max(worst, r["exit"])
    print(f"\n{len(rows)} 篇：可评估 {sum(1 for r in rows if r['exit'] == 0)}，"
          f"有错误 {sum(1 for r in rows if r['exit'] == 1)}，无法评估 {sum(1 for r in rows if r['exit'] == 2)}")
    return worst


if __name__ == "__main__":
    sys.exit(main())
