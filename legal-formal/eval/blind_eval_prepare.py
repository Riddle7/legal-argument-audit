#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""盲评材料生成：把「本工具审稿版」与「裸模型评审」匿名化为 A/B 两份，按评审者随机排序。

- 输入：legal-formal/reports/论证体检/<citekey>.md（工具审稿版）
        legal-formal/eval/baseline/<model-slug>/<citekey>.md（裸模型评审）
- 输出：legal-formal/eval/blind-eval/packets/reviewer-{1,2}/paper-{1,2,3}/doc-{A,B}.md
        legal-formal/eval/blind-eval/design.json（种子、顺序、映射）
只去掉来源标识（标题行、规则库 sha 行、结尾 .tech.md 指引），其余内容原样保留。

用法：PYTHONDONTWRITEBYTECODE=1 python -B -X utf8 legal-formal/eval/blind_eval_prepare.py
"""
from __future__ import annotations

import json
import random
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent

PAPERS = [
    "蓝学友论法定犯的保护法益2024",
    "彭文华《贪污贿赂案件解释（二）》的意料之外与情理之中—以新司法解释第八条规定的参照标准为切入点2026",
    "胡雅岚论数据犯罪的刑法分级规制2026",
]

DROP_RE = re.compile(
    r"(rules\.json`?\s*sha256|报告生成日期|本报告只对编码后的论证负责|每个判断的技术依据)"
)


def clean_tool(text: str) -> str:
    lines = text.splitlines()
    out = []
    for i, ln in enumerate(lines):
        if i == 0 and ln.startswith("# "):
            out.append("# 论证评审：<论文>")
            continue
        if DROP_RE.search(ln):
            continue
        out.append(ln)
    return "\n".join(out).rstrip() + "\n"


def clean_baseline(text: str) -> str:
    lines = text.splitlines()
    out = []
    for i, ln in enumerate(lines):
        if i == 0 and ln.startswith("# "):
            out.append("# 论证评审：<论文>")
            continue
        if ln.strip().startswith(">") and ("legal-formal" in ln or ".tech.md" in ln or "rules.json" in ln):
            continue
        out.append(ln)
    return "\n".join(out).rstrip() + "\n"


def main() -> int:
    base_dirs = [d for d in sorted((HERE / "baseline").iterdir()) if d.is_dir()]
    if not base_dirs:
        print("没有 baseline/<model>/ 目录")
        return 2
    bdir = base_dirs[0]
    rng = random.Random(20261215)
    design = {"seed": 20261215, "baseline_model": bdir.name,
              "papers": {str(i + 1): ck for i, ck in enumerate(PAPERS)},
              "reviewers": {}}
    for r in (1, 2):
        design["reviewers"][f"reviewer-{r}"] = {}
        for i, ck in enumerate(PAPERS):
            pi = f"paper-{i + 1}"
            tool = (ROOT / "legal-formal" / "reports" / "论证体检" / f"{ck}.md").read_text(encoding="utf-8")
            base = (bdir / f"{ck}.md").read_text(encoding="utf-8")
            docs = {"tool": clean_tool(tool), "baseline": clean_baseline(base)}
            labels = ["A", "B"]
            rng.shuffle(labels)
            mapping = {labels[0]: "tool", labels[1]: "baseline"}
            pdir = HERE / "blind-eval" / "packets" / f"reviewer-{r}" / pi
            pdir.mkdir(parents=True, exist_ok=True)
            for lab in labels:
                src = mapping[lab]
                (pdir / f"doc-{lab}.md").write_text(docs[src], encoding="utf-8", newline="\n")
            design["reviewers"][f"reviewer-{r}"][pi] = {"citekey": ck, "mapping": mapping}
    (HERE / "blind-eval" / "design.json").write_text(
        json.dumps(design, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    print(json.dumps(design, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
