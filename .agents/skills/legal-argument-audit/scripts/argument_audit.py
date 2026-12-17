#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""legal-argument-audit CLI：校验 → 内核 → 分析引擎 → 报告。

LLM 只产出编码（证明项）；本工具核验并出报告。结论只来自 kernel / engine，不来自模型。

用法：
    python argument_audit.py <citekey|json> [--out-dir DIR] [--json]
    python argument_audit.py --batch [--out-dir DIR]        # 跑 legal-formal/papers 下全部
    python argument_audit.py --library                      # 列规则库

退出码：0 = 可评估（可以带审计发现）；1 = 编码或引文有错，不出报告；2 = 无法评估（文件/全文缺失）。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path


def find_root() -> Path:
    env = os.environ.get("CCB_ROOT")
    if env and (Path(env) / "legal-formal" / "kernel.py").exists():
        return Path(env)
    for start in (Path.cwd(), Path(__file__).resolve()):
        for p in [start, *start.parents]:
            if (p / "legal-formal" / "kernel.py").exists():
                return p
    raise SystemExit("找不到 ccb 根目录（legal-formal/kernel.py）；请设置 CCB_ROOT")


def resolve_paper(root: Path, arg: str) -> Path:
    p = Path(arg)
    if p.exists():
        return p
    q = root / "legal-formal" / "papers" / f"{Path(arg).name}.json"
    if q.exists():
        return q
    raise SystemExit(f"找不到论文编码：{arg}（既不是路径，也不是 citekey）")


def run_one(root: Path, path: Path, out_dir: Path, want_json=False, quiet=False) -> int:
    sys.path.insert(0, str(root / "legal-formal"))
    import audit_report
    import audit_validate
    import engine

    v = audit_validate.validate(path)
    ck = path.stem
    if v["exit"] == 2:
        if not quiet:
            print(f"[无法评估] {ck}：{'；'.join(v['issues'])}")
        return 2
    if v["exit"] == 1:
        if not quiet:
            print(f"[编码/引文有错，不出报告] {ck}")
            for x in v["issues"]:
                print("  -", x)
            for e in v["errors"]:
                print(f"  - {e['code']}@{e['where']}：{e['msg']}" + (f"〔{e['hint']}〕" if e.get("hint") else ""))
        return 1

    d = json.loads(path.read_text(encoding="utf-8"))
    r = engine.analyze(d)
    meta = {"quotes": v["quotes"], "misses": v["quote_misses"],
            "quote_warnings": v.get("quote_warnings", []),
            "audit": audit_report.load_audit(ck, root / "legal-formal" / "audits")}
    cl = audit_report.claims(d, r, meta)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / f"{ck}.md").write_text(audit_report.plain(d, r, meta), encoding="utf-8", newline="\n")
    (out_dir / f"{ck}.tech.md").write_text(audit_report.tech(d, r, meta), encoding="utf-8", newline="\n")
    if want_json:
        summary = {k: audit_report.to_jsonable(v2) for k, v2 in r.items() if k != "kernel"}
        summary["kernel"] = audit_report.to_jsonable({
            k: v2 for k, v2 in r["kernel"].items() if k not in ("known", "atoms", "labels")})
        summary["claims"] = cl
        (out_dir / f"{ck}.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    if not quiet:
        k = r["kernel"]
        print(f"[{audit_report.STATUS_SHORT.get(r['status'], r['status'])}] {ck}")
        print(f"  证明状态：{audit_report.STATUS_LABEL.get(r['status'], r['status'])}")
        print(f"  缺口 {len(k['closure']['gaps'])}（必要 {len(r['necessary_gaps'])}）"
              + (f"；托着结论的缺口 {r['top_gaps']}" if r.get("top_gaps") else "")
              + f"；承重规范/价值前提 {len(r.get('load_bearing_normative', []))}；结论被否证：{r['disproved']}；"
                f"稳定性失败：{r['stability'].get('failed') or '无'}")
        deb = r.get("debate")
        if deb:
            print(f"  论辩：作者{'被接受' if deb['author_accepted'] else '未被接受'}；未回应对手 {deb['unanswered_rivals']}；"
                  f"仅断言或未核验回应的对手 {deb['asserted_only_rivals']}"
                  + (f"；未经核验的击败 {deb['unverified_defeats']}" if deb.get("unverified_defeats") else ""))
        for e in v.get("findings", []):
            print(f"  审计发现 {e['code']}@{e['where']}：{e['msg']}" + (f"〔{e['hint']}〕" if e.get("hint") else ""))
        for w in v.get("quote_warnings", []):
            print(f"  引文提示 {w['code']}@{w['where']}：{w['msg']}")
        for g in k["goals"]:
            print("  目标：", g)
        if r["machine"]["proved"] and r["status"] in ("UNPROVED", "REJECTED"):
            print("  机器证明（可参考的步骤）：")
            for s in r["machine"]["steps"]:
                print(f"    {s['id']} {s['rule']} <- {', '.join(s['from'])} => {s['conclusion']}")
        for w in k["warnings"]:
            if w["code"] in audit_report.WARN_TEXT:
                print(f"  提示 {w['code']}@{w['where']}：{w['msg']}")
        print(f"  声称清单：允许 {len(cl['allowed'])} 条 / 禁止 {len(cl['forbidden'])} 条（见报告）")
        print(f"  报告：{out_dir / (ck + '.md')}")
    return 0


def show_library(root: Path) -> int:
    sys.path.insert(0, str(root / "legal-formal"))
    import kernel
    rules = kernel.rule_table()
    print(f"规则库 {len(rules)} 条（改规则请改 legal-formal/rules.json，人读文档用 gen_rule_doc.py 生成）")
    print(f"{'ID':<16}{'名称':<20}{'族':<16}{'类型':<11}{'批判性问题'}")
    for r in sorted(rules, key=lambda x: (x["family"], x["id"])):
        hard = sum(1 for c in r.get("cqs", []) if c.get("hard"))
        cq = f"{len(r.get('cqs', []))}（强制 {hard}）" if r.get("cqs") else "—"
        print(f"{r['id']:<16}{r['name']:<20}{r['family']:<16}{r['kind']:<11}{cq}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="法学论文论证的形式化体检（证明承载论证）")
    ap.add_argument("paper", nargs="?", help="citekey 或 JSON 路径")
    ap.add_argument("--batch", action="store_true", help="跑 legal-formal/papers 下全部编码")
    ap.add_argument("--out-dir", default=None, help="报告目录（默认 legal-formal/reports/论证体检）")
    ap.add_argument("--json", action="store_true", help="同时落盘分析结果 JSON")
    ap.add_argument("--library", action="store_true", help="列出规则库后退出")
    a = ap.parse_args(argv)
    root = find_root()
    if a.library:
        return show_library(root)
    out_dir = Path(a.out_dir) if a.out_dir else root / "legal-formal" / "reports" / "论证体检"
    if a.batch:
        paths = sorted((root / "legal-formal" / "papers").glob("*.json"))
        if not paths:
            print("legal-formal/papers/ 下没有编码")
            return 2
        worst = 0
        for p in paths:
            worst = max(worst, run_one(root, p, out_dir, a.json, quiet=False))
        return worst
    if not a.paper:
        ap.print_help()
        return 2
    return run_one(root, resolve_paper(root, a.paper), out_dir, a.json)


if __name__ == "__main__":
    sys.exit(main())
