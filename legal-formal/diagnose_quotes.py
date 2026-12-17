#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""逐条定位引文未命中的差异（漏字/多字/标点），输出可读报告。"""
import json
import re
import sys
from difflib import SequenceMatcher
from pathlib import Path


def flat(s: str) -> str:
    return re.sub(r"\s+", "", s)


def diag(q: str, src: str):
    qn = flat(q)
    if not qn:
        return None
    if qn in src:
        return None
    for k in (14, 10, 8, 6):
        i = src.find(qn[:k])
        if i >= 0:
            break
    else:
        return "未找到锚点"
    seg = src[i:i + len(qn) + 20]
    ops = []
    for tag, a1, a2, b1, b2 in SequenceMatcher(None, qn, seg).get_opcodes():
        if tag != "equal":
            ops.append(f"{tag}: 引文{qn[a1:a2]!r} -> 原文{seg[b1:b2]!r}")
    return f"锚点@{i}\n- 原文片段：{seg}\n- 差异：" + "；".join(ops)


def main(paths):
    out = ["# 引文差异定位", ""]
    for p in paths:
        d = json.loads(Path(p).read_text(encoding="utf-8"))
        src = flat(Path(d["source_file"]).read_text(encoding="utf-8", errors="replace"))
        items = [("stance", d.get("declared_stance", {}).get("quote", ""))]
        items += [(x["id"], x.get("quote", "")) for x in d.get("premises", [])]
        for s in d.get("steps", []):
            items.append((s["id"], s.get("quote", "")))
            if s.get("warrant_quote"):
                items.append((s["id"] + ".rule", s["warrant_quote"]))
        items.append(("conclusion", d.get("conclusion", {}).get("quote", "")))
        misses = [(tag, diag(q, src)) for tag, q in items if q]
        misses = [(tag, x) for tag, x in misses if x]
        if not misses:
            continue
        out += [f"## {d['citekey']}", ""]
        for tag, x in misses:
            out.append(f"### {tag}")
            out.append(x)
            out.append("")
    Path("legal-formal/reports/_quotes.txt").write_text("\n".join(out), encoding="utf-8", newline="\n")
    print(f"written, {len(out)} lines")


if __name__ == "__main__":
    ps = sys.argv[1:] or [str(x) for x in sorted(Path("legal-formal/papers").glob("*.json"))]
    main(ps)
