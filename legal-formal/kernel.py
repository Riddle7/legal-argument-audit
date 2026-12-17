#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""可信内核：只核验，不搜索。

输入一份 lfa/2 编码与规则库，输出 errors / warnings / 证明状态 / 未解决目标 / 支撑闭包。
内核不读全文、不知道引文是否命中——那是 audit_validate.py 的事；两道都过才允许标「已核」。

核验五件事：
  1. 结构：ID 命名空间、公式可解析、原子表完整、排序合法。
  2. 前提来源档：stated / standing / definitional / gap 四档之外一律 fail（EXCESS）。
  3. 类型：裸原子前提的排序须等于原子排序；规范/价值结论须有规范/价值输入（是—应当）。
  4. 逐步核验：每步引用的规则必须接受其前提与结论（结构匹配；术语规则按主词/谓词核验）。
  5. 可废止图式：批判性问题逐条有状态；hard 的未回应即 fail。

证明状态：
  INVALID             编码错误——不能审，先修编码
  REJECTED            有步骤被内核拒绝——论文（按编码）确有规则库不接受的推理
  UNPROVED            步骤都合法，但证不到结论
  PROVED              仅凭有来源档的前提与严格规则证出
  PROVED_WITH_GAPS    证出，但依赖缺口
  DEFENSIBLE          证出且无缺口，但依赖可废止图式
"""
from __future__ import annotations

import difflib
import hashlib
import itertools
import json
import re
from pathlib import Path

import logic

SORTS = ("F", "N", "V", "D", "E")
SORT_LABEL = {"F": "事实", "N": "规范", "V": "价值", "D": "定义", "E": "经验概括"}
SORT_RANK = {"D": 0, "F": 1, "E": 2, "V": 3, "N": 4}
NORMATIVE = ("N", "V")
DESCRIPTIVE = ("F", "E")
BINS = ("stated", "standing", "definitional", "gap")
BIN_LABEL = {"stated": "论文明述", "standing": "外在权威渊源",
             "definitional": "论文的定义", "gap": "缺口（sorry）"}
BOUNDARIES = ("formal", "boundary", "mixed")
MAX_ATOMS = 24
ID_RE = {"premise": r"P\d+", "gap": r"G\d+", "step": r"S\d+", "rival": r"R\d+",
         "objection": r"O\d+", "criterion": r"K\d+", "candidate": r"C\d+"}
ATTACK_TYPES = ("rebut", "undercut", "undermine")
ATTACK_LABEL = {"rebut": "反驳其结论", "undercut": "攻击其推论链", "undermine": "攻击其前提"}
CQ_STATUS = ("answered", "open", "na")
SOURCE_TYPES = ("self", "statute", "judicial_interpretation", "guiding_case", "case", "doctrine", "empirical")
STANDING_TYPES = ("statute", "judicial_interpretation", "guiding_case")
# 对手层：theory = 具名理论；judicial_path = 裁判路径/案例思路；practice = 制度实践/技术
RIVAL_KINDS = ("theory", "judicial_path", "practice")
# 对手的来源：论文描述/转述、作者重构、作者自己的让步（后两者是审计重点）
RIVAL_SOURCES = ("paper_description", "author_reconstruction", "author_concession")


def _compound_label(label: str) -> bool:
    """标签是否像把两个可分别成立/否定的主张合并了（启发式，只报警告）。"""
    core = re.sub(r"[（(][^（）()]*[)）]", "", label if isinstance(label, str) else "")
    if re.search(r"且|并且|以及|而又", core) or len(core) > 60:
        return True
    pred = re.compile(r"应当|应该|应受|应予|可以|可能|能够|不得|必须|需要|要求|属于|导致|构成|主张"
                      r"|意味着|允许|禁止|具有|负有|取决于|存在|缺乏|违背|符合"
                      r"|武断|模糊|明确|合理|失衡|均衡|等同|不同|相同|不可欲|可欲|不可取|可取|正当|不当")
    for sep in ("和", "与", "并"):
        for m in re.finditer(sep, core):
            left, right = core[:m.start()], core[m.end():]
            if len(left) >= 4 and len(right) >= 4 and pred.search(left) and pred.search(right):
                return True
    return False
# 证明层错误（proof）：是审计发现——论文的某一步过不了内核，编码层无误时照常出报告。
# 其余错误是编码层错误（encoding）：证明项本身不合法，必须先修。
PROOF_CODES = {"RULE_MISMATCH", "IS_OUGHT_GAP", "TERM_MISMATCH", "HARD_CQ_OPEN",
               "BLOCKED_UPSTREAM"}
RULES_PATH = Path(__file__).resolve().parent / "rules.json"
_RULES: dict[str, dict] = {}


def load_rules(path=None) -> dict[str, dict]:
    """读规则库并把模式解析成 AST；按路径缓存。"""
    path = Path(path) if path else RULES_PATH
    key = str(path)
    if key in _RULES:
        return _RULES[key]
    data = json.loads(path.read_text(encoding="utf-8"))
    out = {}
    for r in data["rules"]:
        rule = dict(r)
        rule["_pats"] = [logic.parse(p) for p in r.get("premises", [])]
        rule["_concl"] = logic.parse(r["conclusion"]) if r.get("conclusion") else None
        bound: set = set()
        for p in rule["_pats"]:
            bound |= logic.pattern_vars(p)
        c = rule["_concl"]
        # 结论自由 = 结论模式里有前提模式没绑定的元变量。mp 的结论模式虽是单个元变量 ψ，
        # 但 ψ 已被前提模式绑定，所以不是自由结论——这一点错了会放行换了结论的伪造证明。
        rule["free_conclusion"] = c is not None and not rule.get("term_rule") and (
            bool(r.get("free_conclusion")) or bool(logic.pattern_vars(c) - bound))
        rule["unbound_conclusion"] = c is not None and bool(logic.pattern_vars(c) - bound)
        out[r["id"]] = rule
    _RULES[key] = out
    return out


def rule_table(rules=None) -> list[dict]:
    """给报告与文档生成用的规则表（不含下划线开头的缓存字段）。"""
    rules = rules or load_rules()
    return [{k: v for k, v in r.items() if not k.startswith("_")} for r in rules.values()]


def rules_sha(path=None) -> str:
    """规则库文件 sha256（全 64 位十六进制）。报告头部用它标明判定依据的规则库版本。"""
    p = Path(path) if path else RULES_PATH
    return hashlib.sha256(p.read_bytes()).hexdigest()


def suggest_rules(name, rules=None) -> list[str]:
    """规则名写错时，按 ID、名称、别名找最接近的几条规则（「你是不是想写……」）。"""
    rules = rules or load_rules()
    key = re.sub(r"[\s_\-·]", "", str(name or "")).lower()
    if not key:
        return []
    index: dict[str, str] = {}
    for rid, r in rules.items():
        for alias in [rid, r.get("name", "")] + list(r.get("aka") or []):
            a = re.sub(r"[\s_\-·]", "", str(alias)).lower()
            if a:
                index.setdefault(a, rid)
    hit = [index[a] for a in difflib.get_close_matches(key, list(index), n=3, cutoff=0.6)]
    hit += [index[a] for a in index if index[a] not in hit and len(a) > 2 and (key in a or a in key)]
    return list(dict.fromkeys(hit))[:3]


def _unknown_rule_msg(name, rules) -> str:
    sug = suggest_rules(name, rules)
    return f"规则 {name!r} 不在规则库中" + (f"；你是不是想写 {' / '.join(sug)}" if sug else "")


def _norm_term(s) -> str:
    return re.sub(r"[\s“”\"「」『』']", "", str(s or ""))


def _text(s) -> str:
    return s.strip() if isinstance(s, str) else ""


def _as_list(x) -> list:
    return x if isinstance(x, list) else []


def _unwrap(e):
    """去掉最外层否定，返回 (是否否定, 内式)。"""
    return (True, e[1]) if e[0] == "not" else (False, e)


def match_step(rule: dict, items: list, concl):
    """规则是否接受「items → concl」。items 是 [(ref, 公式)]。

    返回各角色对应的 from 下标（split 角色为下标列表），不接受返回 None。
    前提顺序无关：逐一尝试排列。规则带 split_antecedent 时，该角色可由多条前提分担，
    条件是它们的合取恰好等于被捕获的前件。
    """
    pats = rule["_pats"]
    n = len(pats)
    if n == 0 or rule.get("term_rule"):
        return None

    def concl_ok(env):
        if not rule.get("free_conclusion"):
            return logic.instantiate(rule["_concl"], env) == concl
        if rule["id"] == "or_i":
            return concl[0] == "or" and env["φ"] in logic.disjuncts(concl)
        if rule["id"] == "and_e":
            return concl in (env["φ"], env["ψ"])
        return True

    split = rule.get("split_antecedent")
    if split is None:
        if len(items) != n:
            return None
        for perm in itertools.permutations(range(len(items))):
            env: dict = {}
            good = True
            for k in range(n):
                env = logic.match(pats[k], items[perm[k]][1], env)
                if env is None:
                    good = False
                    break
            if good and concl_ok(env):
                return list(perm)
        return None

    if len(items) < n:
        return None
    fixed = [k for k in range(n) if k != split]
    for perm in itertools.permutations(range(len(items)), len(fixed)):
        env = {}
        good = True
        for pos, k in enumerate(fixed):
            env = logic.match(pats[k], items[perm[pos]][1], env)
            if env is None:
                good = False
                break
        if not good:
            continue
        rest = [i for i in range(len(items)) if i not in perm]
        want = sorted(logic.canon(c) for c in logic.conjuncts(env[pats[split][1]]))
        got = sorted(logic.canon(items[i][1]) for i in rest)
        if want == got and concl_ok(env):
            roles = [None] * n
            for pos, k in enumerate(fixed):
                roles[k] = perm[pos]
            roles[split] = rest
            return roles
    return None


def match_term(rule: dict, items: list, concl, atoms: dict):
    """术语层规则的核验：恒等式、类别归属与述谓按字符串比对。

    返回 (roles, None) 或 (None, "TERM_STRUCTURE: …" / "TERM_MISMATCH: …")。
    """
    def ident(idx):
        f = items[idx][1]
        if f[0] != "atom" or not atoms.get(f[1], {}).get("identity"):
            return None
        return [_norm_term(t) for t in atoms[f[1]]["identity"]]

    def category(idx):
        f = items[idx][1]
        if f[0] != "atom" or not atoms.get(f[1], {}).get("category"):
            return None
        c = atoms[f[1]]["category"]
        return _norm_term(c.get("member")), _norm_term(c.get("category"))

    def pred(idx):
        f = items[idx][1]
        if f[0] != "atom" or not atoms.get(f[1], {}).get("predication"):
            return None
        p = atoms[f[1]]["predication"]
        return _norm_term(p.get("subject")), _norm_term(p.get("predicate"))

    def concl_identity():
        neg, inner = _unwrap(concl)
        if neg or inner[0] != "atom" or not atoms.get(inner[1], {}).get("identity"):
            return None
        return [_norm_term(t) for t in atoms[inner[1]]["identity"]]

    def concl_pred():
        neg, inner = _unwrap(concl)
        if neg or inner[0] != "atom" or not atoms.get(inner[1], {}).get("predication"):
            return None
        p = atoms[inner[1]]["predication"]
        return _norm_term(p.get("subject")), _norm_term(p.get("predicate"))

    kind = rule["term_rule"]
    if kind == "sym_eq":
        if len(items) != 1:
            return None, "TERM_STRUCTURE: sym_eq 需要一条恒等式前提"
        i = ident(0)
        if not i:
            return None, "TERM_STRUCTURE: 前提不是带 identity 的原子"
        out = concl_identity()
        if not out:
            return None, "TERM_STRUCTURE: 结论不是带 identity 的原子"
        if out != [i[1], i[0]]:
            return None, f"TERM_MISMATCH: 由「{i[0]} = {i[1]}」应得「{i[1]} = {i[0]}」，结论写的是「{out[0]} = {out[1]}」"
        return [0], None

    if kind == "trans_eq":
        if len(items) != 2:
            return None, "TERM_STRUCTURE: trans_eq 需要两条恒等式前提"
        i, j = ident(0), ident(1)
        if not i or not j:
            return None, "TERM_STRUCTURE: 前提不是带 identity 的原子"
        shared = [t for t in i if t in j]
        if len(shared) != 1:
            return None, f"TERM_MISMATCH: 「{i[0]} = {i[1]}」与「{j[0]} = {j[1]}」没有恰好一个共同项，接不上"
        rest = [t for t in i if t != shared[0]] + [t for t in j if t != shared[0]]
        out = concl_identity()
        if not out:
            return None, "TERM_STRUCTURE: 结论不是带 identity 的原子"
        if sorted(out) != sorted(rest):
            return None, f"TERM_MISMATCH: 由「{i[0]} = {i[1]}」与「{j[0]} = {j[1]}」应得「{rest[0]} = {rest[1]}」"
        return [0, 1], None

    if kind == "subst":
        if len(items) != 2:
            return None, "TERM_STRUCTURE: def_sub 需要一条恒等式与一条述谓"
        ii = [a for a in range(2) if ident(a)]
        pp = [a for a in range(2) if pred(a)]
        if len(ii) != 1 or len(pp) != 1:
            miss = "恒等式（带 identity 的原子）" if len(ii) != 1 else "述谓（带 predication 的原子）"
            return None, f"TERM_STRUCTURE: 缺{miss}"
        i, q = ident(ii[0]), pred(pp[0])
        if q[0] == i[0]:
            new = i[1]
        elif q[0] == i[1]:
            new = i[0]
        else:
            return None, (f"TERM_MISMATCH: 述谓的主词「{q[0]}」既不是「{i[0]}」也不是「{i[1]}」，"
                          "恒等式与述谓对不上——原文里还藏着一条没有写出来的同一性")
        out = concl_pred()
        if not out:
            if _unwrap(concl)[0]:
                return None, "TERM_MISMATCH: 定义置换只能推出肯定式述谓，结论不得是否定式"
            return None, "TERM_STRUCTURE: 结论不是带 predication 的原子"
        if out[1] != q[1]:
            return None, (f"TERM_MISMATCH: 结论的谓词「{out[1]}」与前提的谓词「{q[1]}」不同"
                          "——等值替代只能换主词，不能换谓词")
        if out[0] != new:
            return None, f"TERM_MISMATCH: 替换后主词应是「{new}」，结论写的是「{out[0]}」"
        return [ii[0], pp[0]], None

    if kind == "category":
        if len(items) != 2:
            return None, "TERM_STRUCTURE: category_membership 需要一条类别归属与一条述谓"
        cc = [a for a in range(2) if category(a)]
        pp = [a for a in range(2) if pred(a)]
        if len(cc) != 1 or len(pp) != 1:
            miss = "类别归属（带 category 的原子）" if len(cc) != 1 else "述谓（带 predication 的原子）"
            return None, f"TERM_STRUCTURE: 缺{miss}"
        member, cat = category(cc[0])
        subj, pred0 = pred(pp[0])
        if subj != cat:
            return None, (f"TERM_MISMATCH: 述谓的主词「{subj}」不是类别归属里的类别「{cat}」，"
                          "类别归属与上位属性对不上——论文可能混淆了不同类别")
        out = concl_pred()
        if not out:
            if _unwrap(concl)[0]:
                return None, "TERM_MISMATCH: 类别归属只能推出肯定式述谓，结论不得是否定式"
            return None, "TERM_STRUCTURE: 结论不是带 predication 的原子"
        if out[1] != pred0:
            return None, (f"TERM_MISMATCH: 结论的谓词「{out[1]}」与前提的谓词「{pred0}」不同"
                          "——类别归属只能换主词，不能换谓词")
        if out[0] != member:
            return None, (f"TERM_MISMATCH: 由「{member} 属于 {cat}」与「{cat} {pred0}」"
                          f"应得「{member} {pred0}」，结论写的是「{out[0]} {out[1]}」")
        return [cc[0], pp[0]], None

    return None, f"TERM_STRUCTURE: 未知术语规则 {kind}"


def _hint(rule: dict, items: list, concl, labels: dict) -> str:
    """规则不接受时的谬误提示。三类已知谬误一律探测，不看被引规则声明了哪些提示。"""
    fs = [f for _, f in items]
    out = []
    for f in fs:
        if f[0] == "imp" and concl == f[1] and any(g == f[2] for g in fs):
            out.append("affirming_consequent（肯定后件：由「如果φ则ψ」与ψ推不出φ）")
    for f in fs:
        if f[0] == "imp" and concl == logic.neg(f[2]) and any(g == logic.neg(f[1]) for g in fs):
            out.append("denying_antecedent（否定前件：仅有「如果φ则ψ」时，由「非φ」推不出「非ψ」；"
                       "反对解释须另备「只有φ才ψ」这一封闭性前提）")
    if "incomplete_cases" in rule.get("hints", []):
        covered = {logic.canon(g[1]) for g in fs if g[0] == "imp"}
        for f in fs:
            if f[0] == "or":
                missing = [logic.render(x, labels) for x in logic.disjuncts(f)
                           if logic.canon(x) not in covered]
                if missing:
                    out.append("incomplete_cases（选言未穷尽，以下选言肢没有对应的条件句：" + "、".join(missing) + "）")
    return "；".join(out)


def check(d: dict, rules=None) -> dict:
    """核验一份编码。输入再坏也只返回 errors，不抛异常。"""
    rules = rules or load_rules()
    errors: list[dict] = []
    warnings: list[dict] = []

    def err(code, where, msg, hint=""):
        errors.append({"code": code, "where": where, "msg": msg, "hint": hint,
                       "scope": "proof" if code in PROOF_CODES else "encoding"})

    def warn(code, where, msg):
        warnings.append({"code": code, "where": where, "msg": msg})

    out = {"ok": False, "errors": errors, "warnings": warnings, "status": "INVALID",
           "goals": [], "steps": [], "closure": {"steps": [], "premises": [], "gaps": []},
           "open_cqs": [], "bins": [], "objections": [], "rivals": [], "rejected": [],
           "secondary_claims": [], "statement_census": {}}
    if not isinstance(d, dict):
        err("STRUCT", "-", "编码不是 JSON 对象")
        return out
    if d.get("schema") != "lfa/2":
        err("SCHEMA", "schema", f"schema 须为 lfa/2，实为 {d.get('schema')!r}")
    for field in ("atoms", "premises", "gaps", "steps", "rivals", "objections"):
        if field in d and d[field] is not None and not isinstance(d[field], list):
            err("STRUCT", field, f"{field} 须为列表")

    def formula(s, where):
        if not isinstance(s, str) or not s.strip():
            err("FORMULA", where, "公式缺失")
            return None
        try:
            e = logic.parse(s)
        except Exception as ex:
            err("FORMULA", where, f"公式无法解析：{s!r}（{ex}）")
            return None
        if logic.pattern_vars(e):
            err("FORMULA", where, f"编码公式里不得出现元变量：{s!r}")
            return None
        return e

    # ---------- 原子表 ----------
    atoms: dict[str, dict] = {}
    raw_atoms = d.get("atoms")
    if not isinstance(raw_atoms, list):
        err("STRUCT", "atoms", "atoms 须为列表")
        raw_atoms = []
    if len(raw_atoms) > MAX_ATOMS:
        err("ATOM_LIMIT", "atoms", f"原子 {len(raw_atoms)} 个，超过上限 {MAX_ATOMS}")
    for a in raw_atoms:
        if not isinstance(a, dict) or not isinstance(a.get("id"), str):
            err("STRUCT", "atoms", "原子项缺 id")
            continue
        aid = a["id"]
        if not re.fullmatch(r"[ADC]\d+", aid):
            err("ATOM_ID", aid, "原子 ID 只能是 A编号（作者方）/ D编号（对手前提）/ C编号（对手主张）")
            continue
        if aid in atoms:
            err("DUP_ID", aid, "原子 ID 重复")
            continue
        if not _text(a.get("label")):
            err("STRUCT", aid, "原子缺 label")
        s = a.get("sort")
        if s not in SORTS:
            err("SORT_MISSING" if s is None else "SORT_ILLEGAL", aid,
                f"原子排序须为 {'/'.join(SORTS)}，实为 {s!r}")
        elif a.get("identity") and s != "D":
            err("TERM_STRUCTURE", aid, "带 identity 的原子排序必须是 D")
        if "identity" in a and not (isinstance(a["identity"], list) and len(a["identity"]) == 2
                                    and all(_text(t) for t in a["identity"])):
            err("TERM_STRUCTURE", aid, "identity 须是两个非空术语的列表 [x, y]")
        if "predication" in a and not (isinstance(a["predication"], dict)
                                       and _text(a["predication"].get("subject"))
                                       and _text(a["predication"].get("predicate"))):
            err("TERM_STRUCTURE", aid, "predication 须含非空的 subject 与 predicate")
        if "category" in a and not (isinstance(a["category"], dict)
                                    and _text(a["category"].get("member"))
                                    and _text(a["category"].get("category"))):
            err("TERM_STRUCTURE", aid, "category 须含非空的 member 与 category")
        if _compound_label(a.get("label") or ""):
            warn("ATOM_COMPOUND", aid,
                 "原子标签像是由几个主张合并而成——论文分别论证的主张请分列成不同原子；"
                 "合并会给机器证明一条绕过其中一部分的捷径")
        atoms[aid] = a
    # 原子层的字面重复：标签完全相同，或术语结构（恒等式/述谓）相同——两个编号指同一条命题。
    # 只查字面；换了说法、换了粒度的重复查不出来（与 Lean 的陈述重复普查同一口径：零只说明没有逐字重复）。
    atom_dups = []
    seen_atom_label: dict[str, str] = {}
    seen_atom_struct: dict[tuple, str] = {}
    for aid, a in atoms.items():
        lab = _text(a.get("label"))
        if lab:
            if lab in seen_atom_label:
                atom_dups.append({"ids": [seen_atom_label[lab], aid], "kind": "label", "value": lab})
                warn("DUP_ATOM", aid,
                     f"与 {seen_atom_label[lab]} 的标签完全相同——同一主张不要声明成两个原子；"
                     "合并后重编引用它的步骤，否则承重统计会重复计数")
            else:
                seen_atom_label[lab] = aid
        key = None
        if isinstance(a.get("identity"), list) and len(a["identity"]) == 2:
            key = ("identity",) + tuple(sorted(_norm_term(t) for t in a["identity"]))
        elif isinstance(a.get("category"), dict):
            key = ("category", _norm_term(a["category"].get("member")),
                   _norm_term(a["category"].get("category")))
        elif isinstance(a.get("predication"), dict):
            key = ("predication", _norm_term(a["predication"].get("subject")),
                   _norm_term(a["predication"].get("predicate")))
        if key is not None:
            if key in seen_atom_struct:
                atom_dups.append({"ids": [seen_atom_struct[key], aid], "kind": key[0], "value": list(key[1:])})
                warn("DUP_ATOM", aid,
                     f"与 {seen_atom_struct[key]} 的术语结构相同——两个编号指的是同一条命题；"
                     "合并后重编引用它的步骤")
            else:
                seen_atom_struct[key] = aid
    labels = {k: (_text(v.get("label")) or k) for k, v in atoms.items()}

    def need_atom(e, where):
        if e is not None:
            for x in sorted(logic.formula_atoms(e)):
                if x not in atoms:
                    err("ATOM_UNDECLARED", where, f"公式用到未声明的原子 {x}")

    def sort_of(e):
        """公式的排序：裸原子（或其否定）取原子排序；道义式为 N；
        顶层合取/析取取各肢最高（与复合定理同一规则）；条件句/充要式等其它复合式为 None（排序由编码者声明）。"""
        if e is None:
            return None
        _, inner = _unwrap(e)
        if inner[0] == "atom":
            s = atoms.get(inner[1], {}).get("sort")
            return s if s in SORTS else None
        if inner[0] in logic.DEONTIC:
            return "N"
        if inner[0] in ("and", "or"):
            limbs = [sort_of(x) for x in (inner[1], inner[2])]
            limbs = [x for x in limbs if x in SORTS]
            return max(limbs, key=lambda x: SORT_RANK[x]) if limbs else None
        return None

    # ---------- 定理 ----------
    th = d.get("theorem") if isinstance(d.get("theorem"), dict) else {}
    thf = formula(th.get("formula"), "theorem")
    need_atom(thf, "theorem")
    th_sort = th.get("sort")
    if th_sort not in SORTS:
        err("SORT_MISSING" if th_sort is None else "SORT_ILLEGAL", "theorem",
            f"定理排序须为 {'/'.join(SORTS)}")
    else:
        own = sort_of(thf)
        if own is not None and own != th_sort:
            err("SORT_MISMATCH", "theorem",
                f"定理排序标为 {SORT_LABEL[th_sort]}，但原子排序是 {SORT_LABEL.get(own, own)}")
        elif own is None and thf is not None:
            # 复合定理（如「实然 ∧ 应然」）：排序取各肢里最高的，两位编码者才标得一致
            limbs = [atoms[x].get("sort") for x in sorted(logic.formula_atoms(thf))
                     if atoms.get(x, {}).get("sort") in SORTS]
            if limbs:
                top = max(limbs, key=lambda x: SORT_RANK[x])
                if top != th_sort:
                    err("SORT_MISMATCH", "theorem",
                        f"复合定理的排序应取各肢里最高的 {SORT_LABEL[top]}，实为 {SORT_LABEL[th_sort]}")
    if thf is not None and thf[0] == "atom" and _compound_label(_text(atoms.get(thf[1], {}).get("label"))):
        warn("THEOREM_ATOM_COMPOUND", "theorem",
             "定理原子的标签像合并了几个主张/理由——定理只写中心主张，理由放到前提与步骤；"
             "把理由并进定理会让证明绕过其中一部分")
    if not isinstance(d.get("declared_stance"), dict):
        err("STRUCT", "declared_stance", "缺 declared_stance")
    if d.get("confidence") not in ("high", "medium", "low"):
        err("STRUCT", "confidence", "confidence 须为 high / medium / low")
    sc = d.get("secondary_claims")
    if sc is not None:
        if not isinstance(sc, list):
            err("SECONDARY_CLAIMS", "secondary_claims", "secondary_claims 须为列表")
        else:
            for i, x in enumerate(sc):
                if not isinstance(x, dict):
                    err("SECONDARY_CLAIMS", f"secondary_claims[{i}]", "次要主张须是对象")
                    continue
                if not _text(x.get("quote")):
                    err("SECONDARY_CLAIMS", f"secondary_claims[{i}]", "次要主张须带逐字引文")
                out["secondary_claims"].append({"label": x.get("label", ""), "quote": x.get("quote", ""),
                                                "section": x.get("section", "")})

    # ---------- 前提 / 缺口 ----------
    known: dict[str, dict] = {}
    order: list[str] = []
    prem_raw: dict[str, dict] = {}

    def register(iid, f, s, kind, raw, blocked=False):
        # blocked=True：证明层未接受的步骤也登记公式，供后续步骤引用；
        # 但它不进 order / 证明闭包，也不再让下游引用变成编码层 BAD_REF。
        known[iid] = {"f": f, "sort": s, "kind": kind, "raw": raw, "blocked": blocked}
        if not blocked:
            order.append(iid)

    for p in _as_list(d.get("premises")):
        if not isinstance(p, dict) or not isinstance(p.get("id"), str):
            err("STRUCT", "premises", "前提项缺 id")
            continue
        pid = p["id"]
        if not re.fullmatch(ID_RE["premise"], pid):
            err("ID_NAMESPACE", pid, "前提 ID 只能是 P编号（原子 A/D/C，缺口 G，步骤 S）")
            continue
        if pid in known or pid in atoms:
            err("DUP_ID", pid, "前提 ID 重复或与原子撞名")
            continue
        f = formula(p.get("formula"), pid)
        need_atom(f, pid)
        s = p.get("sort")
        if s not in SORTS:
            err("SORT_MISSING" if s is None else "SORT_ILLEGAL", pid,
                f"前提排序须为 {'/'.join(SORTS)}，实为 {s!r}")
        own = sort_of(f)
        if s in SORTS and own is not None and own != s:
            err("SORT_MISMATCH", pid,
                f"前提排序标为 {SORT_LABEL[s]}，但公式里的原子排序是 {SORT_LABEL.get(own, own)}")
        b = p.get("bin")
        src = p.get("source") if isinstance(p.get("source"), dict) else {}
        has_q = bool(_text(p.get("quote")))
        stype = src.get("type")
        if b != "gap":
            if stype not in SOURCE_TYPES:
                err("SOURCE_TYPE", pid,
                    f"source.type 须为 {' / '.join(SOURCE_TYPES)}，实为 {stype!r}")
            elif b == "standing" and stype not in STANDING_TYPES:
                err("SOURCE_TYPE", pid,
                    f"standing 档只收外在权威渊源（{' / '.join(STANDING_TYPES)}），实为 {stype!r}"
                    "——论文明述或转述的观点归 stated")
        if b is None:
            err("BIN_MISSING", pid, "前提缺来源档 bin（stated / standing / definitional / gap）")
        elif b not in BINS:
            err("BIN_ILLEGAL", pid,
                f"来源档 {b!r} 不在四档之内——论文没有提供的前提只能写成 gap 并说明理由")
        else:
            if b != "gap" and not has_q:
                err("QUOTE_MISSING", pid, f"{BIN_LABEL[b]}的前提必须带原文引文")
            if b == "standing" and not _text(src.get("ref")):
                err("SOURCE_REF_MISSING", pid, "外在权威渊源的前提必须写 source.ref（如《刑法》第264条）")
            if b == "gap":
                if has_q:
                    err("GAP_HAS_QUOTE", pid, "缺口是论文没有写出的东西，不得带引文；有引文就不是缺口")
                if not _text(p.get("reason")):
                    err("GAP_REASON_MISSING", pid, "缺口必须写 reason：论文为什么需要它、原文为什么没有")
            if b == "definitional" and s != "D":
                err("BIN_SORT_MISMATCH", pid, "definitional 档的前提排序必须是 D")
            if b == "stated" and s == "D":
                warn("BIN_SORT_HINT", pid, "排序为定义的前提通常应归 definitional 档")
        bd = p.get("boundary")
        if bd not in BOUNDARIES:
            err("BOUNDARY_MISSING" if bd is None else "BOUNDARY_ILLEGAL", pid,
                "boundary 须为 formal / boundary / mixed")
        elif bd != "formal" and not _text(p.get("boundary_reason")):
            warn("BOUNDARY_REASON", pid, "论证型/混合前提宜写 boundary_reason")
        if f is not None and s in SORTS and b in BINS:
            prem_raw[pid] = p
            register(pid, f, s, "gap" if b == "gap" else "premise", p)

    for g in _as_list(d.get("gaps")):
        if not isinstance(g, dict) or not isinstance(g.get("id"), str):
            err("STRUCT", "gaps", "缺口项缺 id")
            continue
        gid = g["id"]
        if not re.fullmatch(ID_RE["gap"], gid):
            err("ID_NAMESPACE", gid, "缺口 ID 只能是 G编号")
            continue
        if gid in known:
            err("DUP_ID", gid, "缺口 ID 重复")
            continue
        f = formula(g.get("formula"), gid)
        need_atom(f, gid)
        s = g.get("sort")
        if s not in SORTS:
            err("SORT_MISSING" if s is None else "SORT_ILLEGAL", gid,
                f"缺口排序须为 {'/'.join(SORTS)}，实为 {s!r}")
        if not _text(g.get("reason")):
            err("GAP_REASON_MISSING", gid, "缺口必须写 reason：论文为什么需要它、原文为什么没有")
        if _text(g.get("quote")):
            err("GAP_HAS_QUOTE", gid, "缺口是论文没有写出的东西，不得带引文；有引文就不是缺口")
        if f is not None and s in SORTS:
            register(gid, f, s, "gap", g)

    # ---------- 陈述重复普查 ----------
    # 只查字面重复（logic.canon 相同）：同一命题以两个编号出现。
    # 跨前提/缺口 = 编码自相矛盾（一条说「论文写了」、一条说「论文没写」），按编码层错误处理；
    # 同类之间只是冗余，报警告——报告的承重条数会按命题去重。
    statement_census = {"statements": 0, "distinct": 0, "duplicate_groups": [],
                        "atom_duplicates": atom_dups}
    seen_stmt: dict[str, str] = {}
    for rid in order:
        node = known[rid]
        ckey = logic.canon(node["f"])
        statement_census["statements"] += 1
        if ckey not in seen_stmt:
            seen_stmt[ckey] = rid
            continue
        first = seen_stmt[ckey]
        first_kind = known[first]["kind"]
        cross = (first_kind == "gap") != (node["kind"] == "gap")
        statement_census["duplicate_groups"].append({
            "formula": ckey, "ids": [first, rid], "kinds": [first_kind, node["kind"]],
            "severity": "error" if cross else "warning"})
        shown = logic.render(node["f"], labels)
        if cross:
            err("DUP_STATEMENT", rid,
                f"与 {first} 是同一命题（{shown}），却一条标为论文已写、一条标为缺口"
                "——同一句话不能既在原文里、又是论文没写出来的桥接；删掉一条并改正来源档")
        else:
            warn("DUP_STATEMENT", rid,
                 f"与 {first} 是同一命题（{shown}）——同一命题以两个编号出现，"
                 "承重前提/缺口的条数会重复计数；保留一条即可")
    statement_census["distinct"] = len(seen_stmt)

    # ---------- 步骤 ----------
    step_by_id: dict[str, dict] = {}
    for s in _as_list(d.get("steps")):
        if not isinstance(s, dict) or not isinstance(s.get("id"), str):
            err("STRUCT", "steps", "步骤项缺 id")
            continue
        sid = s["id"]
        if not re.fullmatch(ID_RE["step"], sid):
            err("ID_NAMESPACE", sid, "步骤 ID 只能是 S编号")
            continue
        if sid in step_by_id or sid in known:
            err("DUP_ID", sid, "步骤 ID 重复")
            continue
        step_by_id[sid] = s

    def show(r):
        return f"{r}（{logic.render(known[r]['f'], labels)}）"

    def check_cqs(rule, given, where, rec_cq, what):
        """可废止图式的批判性问题。状态写进 rec_cq；返回是否有强制问题未回应。"""
        cqs = rule.get("cqs") or []
        given = given if isinstance(given, dict) else {}
        for key in given:
            if key not in {c["id"] for c in cqs}:
                warn("CQ_UNKNOWN", where, f"{what}标注了规则「{rule['name']}」没有的批判性问题 {key}")
        hard_open = False
        for c in cqs:
            st = given.get(c["id"]) if isinstance(given.get(c["id"]), dict) else {}
            status = st.get("status", "open")
            if status not in CQ_STATUS:
                err("CQ_STATUS", where, f"批判性问题 {c['id']} 的状态须为 answered / open / na")
                status = "open"
            rec_cq[c["id"]] = status
            if status == "answered" and not _text(st.get("ref")) and not _text(st.get("quote")):
                warn("CQ_UNANCHORED", where, f"批判性问题 {c['id']} 标为已回应，但没有 ref 或引文")
            if status == "open":
                out["open_cqs"].append({"step": where, "rule": rule["id"], "cq": c["id"],
                                        "text": c["text"], "hard": bool(c.get("hard"))})
                if c.get("hard"):
                    hard_open = True
                else:
                    warn("OPEN_CQ", where, f"规则「{rule['name']}」的批判性问题未回应：{c['text']}")
        if hard_open:
            err("HARD_CQ_OPEN", where,
                f"规则「{rule['name']}」的强制批判性问题未回应：" + "；".join(
                    c["text"] for c in cqs if c.get("hard") and rec_cq.get(c["id"]) == "open"))
        return hard_open

    for s in step_by_id.values():
        sid = s["id"]
        raw_rule = s.get("rule")
        rname = raw_rule if isinstance(raw_rule, str) else ""
        rule = rules.get(rname)
        rec = {"id": sid, "rule": rname, "ok": False, "roles": [], "defeasible": False,
               "cq": {}, "load_bearing": False, "conclusion": s.get("conclusion"), "sort": None}
        out["steps"].append(rec)
        concl = formula(s.get("conclusion"), sid)
        if concl is None or rule is None:
            if rule is None:
                err("UNKNOWN_RULE", sid, _unknown_rule_msg(rname, rules))
            continue
        rec["rule_name"] = rule.get("name")
        if rule.get("kind") == "meta":
            err("META_RULE_IN_PROOF", sid,
                f"{rule.get('name')} 是冲突元规则，只能用在论辩层，不能用于正面证明")
            continue
        refs = s.get("from")
        if not isinstance(refs, list) or not refs:
            err("STRUCT", sid, "步骤缺 from（前提引用列表）")
            continue
        items = []
        for r in refs:
            if not isinstance(r, str) or r not in known:
                err("BAD_REF", sid,
                    f"from 引用了不存在的或更晚的节点 {r!r}（只能引用前提 P、缺口 G 或更早的步骤 S）")
            else:
                items.append((r, known[r]["f"]))
        if len(items) != len(refs):
            continue
        in_sorts = [known[r]["sort"] for r, _ in items]
        cs = sort_of(concl)
        if cs is None:
            cs = max(in_sorts, key=lambda x: SORT_RANK[x])
        rec["sort"] = cs
        upstream_blocked = [r for r, _ in items if known[r].get("blocked")]

        def block_step():
            """证明层拒绝的步骤：登记公式（blocked），供下游引用时给出证明层发现而不是 BAD_REF。"""
            if concl is not None and cs in SORTS and sid not in known:
                register(sid, concl, cs, "step", s, blocked=True)

        def roles_sorts_ok(perm, of_rule, quiet=False):
            """角色排序与结论排序约束；quiet 时只回答是否可行（用于列可用规则）。"""
            good = True
            for k, idx in enumerate(perm):
                allow = of_rule.get("role_sorts", {}).get(str(k))
                for i in (idx if isinstance(idx, list) else [idx]):
                    if allow and known[items[i][0]]["sort"] not in allow:
                        good = False
                        if not quiet:
                            role = of_rule.get("roles", [""] * len(perm))[k]
                            err("ROLE_SORT", sid,
                                f"规则「{of_rule['name']}」的角色「{role}」排序须为 "
                                f"{'/'.join(SORT_LABEL[x] for x in allow)}，"
                                f"而 {items[i][0]} 的排序是 {SORT_LABEL.get(known[items[i][0]]['sort'], '?')}")
            allow = of_rule.get("conclusion_sorts")
            if allow and cs not in allow:
                good = False
                if not quiet:
                    err("CONCLUSION_SORT", sid,
                        f"规则「{of_rule['name']}」要求结论排序为 {'/'.join(SORT_LABEL[x] for x in allow)}，"
                        f"本步结论排序是 {SORT_LABEL.get(cs, '?')}")
            return good

        if rule.get("term_rule"):
            perm, term_msg = match_term(rule, items, concl, atoms)
            if perm is None:
                code, _, text = (term_msg or "").partition(": ")
                code = code or "TERM_MISMATCH"
                err(code, sid, text, _hint(rule, items, concl, labels))
                if code in PROOF_CODES:
                    block_step()
                continue
        else:
            perm = match_step(rule, items, concl)
        if perm is None:
            # 可用规则只列有结构模式的规则；结论自由的图式对任何前提都「匹配」，列出来没有信息量
            alts = [o["id"] for o in rules.values()
                    if o["id"] != rule["id"] and o.get("kind") != "meta" and not o.get("term_rule")
                    and not o.get("unbound_conclusion")
                    and (p := match_step(o, items, concl)) is not None and roles_sorts_ok(p, o, quiet=True)]
            err("RULE_MISMATCH", sid,
                f"规则「{rule['name']}」不接受由 {'、'.join(show(r) for r, _ in items)} 推出"
                f"「{logic.render(concl, labels)}」"
                + (f"。可用规则：{'、'.join(alts)}" if alts else "；规则库里没有能接受这一步的规则"),
                _hint(rule, items, concl, labels))
            block_step()
            continue
        if not roles_sorts_ok(perm, rule):
            continue
        rec["defeasible"] = rule.get("kind") == "defeasible"
        rec["role_map"] = [[items[i][0] for i in x] if isinstance(x, list) else items[x][0] for x in perm]
        rec["roles"] = [r for x in rec["role_map"] for r in (x if isinstance(x, list) else [x])]
        if upstream_blocked:
            err("BLOCKED_UPSTREAM", sid,
                f"依赖的步骤 {'、'.join(upstream_blocked)} 未被内核接受（其自身有证明层问题）——"
                "本步不参与证明，也不作为编码层错误处理")
            block_step()
            continue
        if cs in NORMATIVE and not any(x in NORMATIVE for x in in_sorts):
            err("IS_OUGHT_GAP", sid,
                f"结论「{logic.render(concl, labels)}」是{SORT_LABEL[cs]}命题，但这一步的输入里没有任何规范或价值前提"
                "——从纯事实/经验/定义前提推不出应当或好坏")
            block_step()
            continue
        if cs in DESCRIPTIVE and in_sorts and all(x in NORMATIVE for x in in_sorts):
            warn("OUGHT_IS_GAP", sid,
                 f"结论「{logic.render(concl, labels)}」是{SORT_LABEL[cs]}命题，却只由规范/价值前提推出——"
                 "请核对：要么结论其实是规范判断，要么缺一条事实/经验前提")
        if check_cqs(rule, s.get("cq"), sid, rec["cq"], "步骤"):
            block_step()
            continue
        rec["ok"] = True
        register(sid, concl, cs, "step", s)

    out["rejected"] = [s["id"] for s in out["steps"] if not s["ok"] and
                       any(e["where"] == s["id"] for e in errors)]

    # ---------- 闭包与状态 ----------
    enc_errors = [e for e in errors if e["scope"] == "encoding"]
    if thf is not None and not enc_errors:
        th_key = logic.canon(thf)
        # 结论本身是不是被当成了前提——与结论是否另有证明无关
        if any(known[r]["kind"] == "premise" and logic.canon(known[r]["f"]) == th_key for r in order):
            warn("PETITIO", "theorem", "结论本身被列为前提——这不是被证明的，是被断言的")
        holders = [sid for sid in step_by_id if sid in known and not known[sid].get("blocked")
                   and logic.canon(known[sid]["f"]) == th_key]
        load_steps, load_prem, load_gaps = [], [], []
        if holders:
            queue = list(holders)
            while queue:
                sid = queue.pop()
                if sid in load_steps:
                    continue
                load_steps.append(sid)
                for r in step_by_id[sid].get("from", []):
                    if r in step_by_id and r in known:
                        queue.append(r)
                    elif r in known:
                        if known[r]["kind"] == "gap":
                            load_gaps.append(r)
                        else:
                            load_prem.append(r)
            rank = {r: i for i, r in enumerate(order)}
            load_steps.sort(key=rank.get)
            load_prem = sorted(set(load_prem), key=rank.get)
            load_gaps = sorted(set(load_gaps), key=rank.get)
            for rec in out["steps"]:
                rec["load_bearing"] = rec["id"] in load_steps
            out["closure"] = {"steps": load_steps, "premises": load_prem, "gaps": load_gaps}
            out["status"] = ("PROVED_WITH_GAPS" if load_gaps else
                             "DEFENSIBLE" if any(r["defeasible"] for r in out["steps"] if r["id"] in load_steps)
                             else "PROVED")
        else:
            if out["rejected"]:
                out["status"] = "REJECTED"
            else:
                out["status"] = "UNPROVED"
            if out["rejected"]:
                out["status"] = "REJECTED"
            else:
                out["status"] = "UNPROVED"
            gap_hit = [r for r in order if known[r]["kind"] == "gap" and logic.canon(known[r]["f"]) == th_key]
            if gap_hit:
                out["status"] = "PROVED_WITH_GAPS"
                out["closure"] = {"steps": [], "premises": [], "gaps": gap_hit}
            if not gap_hit and not any(known[r]["kind"] == "premise" and logic.canon(known[r]["f"]) == th_key
                                       for r in order):
                out["goals"] = _goals(thf, known, order, labels)
        # 反驳层和批判性问题引用到的缺口也算「被用到」——它们不承重证明，但不是没用的声明
        refs_used: set[str] = set()
        for ob in _as_list(d.get("objections")):
            if not isinstance(ob, dict):
                continue
            refs_used |= {r for r in _as_list(ob.get("premises")) if isinstance(r, str)}
            cq = ob.get("cq") if isinstance(ob.get("cq"), dict) else {}
            refs_used |= {st.get("ref") for st in cq.values()
                          if isinstance(st, dict) and isinstance(st.get("ref"), str)}
        for s in _as_list(d.get("steps")):
            cq = s.get("cq") if isinstance(s, dict) and isinstance(s.get("cq"), dict) else {}
            refs_used |= {st.get("ref") for st in cq.values()
                          if isinstance(st, dict) and isinstance(st.get("ref"), str)}
        unused = [g for g in gap_raw_ids(d)
                  if g in known and g not in out["closure"]["gaps"] and g not in refs_used]
        for gid in unused:
            warn("GAP_UNUSED", gid, "缺口声明了但没有被证明或反驳引用（非承重缺口）")
    out["labels"] = labels
    out["statement_census"] = statement_census
    out["atoms"] = atoms
    out["theorem"] = {"f": thf, "sort": th_sort}
    out["known"] = known
    out["order"] = order

    for pid, p in prem_raw.items():
        src = p.get("source") if isinstance(p.get("source"), dict) else {}
        out["bins"].append({"id": pid, "bin": p.get("bin"), "sort": p.get("sort"),
                            "source_type": src.get("type"), "ref": src.get("ref"),
                            "boundary": p.get("boundary"), "quote": p.get("quote")})

    _conflicts(out, known, order, labels, warn)

    # ---------- 论辩层结构 ----------
    targets = {"T"} | {r for r in order if known[r]["kind"] != "gap"}
    rival_ids: list[str] = []
    for rv in _as_list(d.get("rivals")):
        if not isinstance(rv, dict) or not isinstance(rv.get("id"), str):
            err("STRUCT", "rivals", "对手项缺 id")
            continue
        rid = rv["id"]
        if not re.fullmatch(ID_RE["rival"], rid):
            err("ID_NAMESPACE", rid, "对手 ID 只能是 R编号")
            continue
        if rid in rival_ids:
            err("DUP_ID", rid, "对手 ID 重复")
            continue
        rival_ids.append(rid)
        kind = rv.get("kind")
        if kind is not None and kind not in RIVAL_KINDS:
            err("RIVAL_KIND", rid, f"对手 kind 须为 {' / '.join(RIVAL_KINDS)}，实为 {kind!r}")
        source = rv.get("source")
        if source is not None and source not in RIVAL_SOURCES:
            err("RIVAL_SOURCE", rid, f"对手 source 须为 {' / '.join(RIVAL_SOURCES)}，实为 {source!r}")
        if source in ("author_reconstruction", "author_concession"):
            warn("RIVAL_SOURCE_WEAK", rid,
                 "对手来自作者重构/作者让步，不是论文对该理论的转述——steel_man 与 D 是否最强版本须重点审计")
        if not _text(rv.get("quote")):
            warn("RIVAL_QUOTE_MISSING", rid, "对手缺引文——报告无法核对它是否论文描述的最强版本")
        c = formula(rv.get("conclusion"), rid)
        need_atom(c, rid)
        if c is not None and (c[0] != "atom" or not re.fullmatch(r"C\d+", c[1])):
            err("STRUCT", rid, "对手的 conclusion 须是 C编号原子")
        ps = []
        for x in _as_list(rv.get("premises")):
            xid = x.get("id") if isinstance(x, dict) else x
            if not isinstance(xid, str) or xid not in atoms or not re.fullmatch(r"D\d+", xid):
                err("ATOM_UNDECLARED", rid, f"对手前提 {xid!r} 须是已声明的 D编号原子")
            else:
                ps.append(xid)
        for at in _as_list(rv.get("attacks")):
            if not isinstance(at, dict) or at.get("type") not in ATTACK_TYPES:
                err("ATTACK_TYPE", rid, f"攻击类型须为 {' / '.join(ATTACK_TYPES)}")
            elif not (isinstance(at.get("target"), str) and at.get("target") in targets):
                err("BAD_REF", rid, f"攻击目标 {at.get('target')!r} 不存在（T、步骤或前提）")
        if not _text(rv.get("steel_man")):
            warn("STEEL_MAN_MISSING", rid, "对手缺 steel_man（最强版本的表述）——不按最强版本处理就是稻草人")
        out["rivals"].append({"id": rid, "label": rv.get("label", rid), "premises": ps,
                              "conclusion": rv.get("conclusion"), "steel_man": rv.get("steel_man", ""),
                              "kind": kind or "theory", "source": source or "paper_description"})

    for ob in _as_list(d.get("objections")):
        if not isinstance(ob, dict) or not isinstance(ob.get("id"), str):
            err("STRUCT", "objections", "反驳项缺 id")
            continue
        oid = ob["id"]
        if not re.fullmatch(ID_RE["objection"], oid):
            err("ID_NAMESPACE", oid, "反驳 ID 只能是 O编号")
            continue
        typ = ob.get("type")
        if typ not in ATTACK_TYPES:
            err("ATTACK_TYPE", oid, f"攻击类型须为 {' / '.join(ATTACK_TYPES)}")
        if not (isinstance(ob.get("target"), str) and (ob.get("target") in rival_ids or ob.get("target") in targets)):
            err("BAD_REF", oid, f"反驳目标 {ob.get('target')!r} 不存在")
        support = ob.get("support")
        if support not in ("argued", "asserted"):
            err("STRUCT", oid, "support 须为 argued / asserted")
        c = formula(ob.get("conclusion"), oid)
        refs = ob.get("premises")
        raw_rule = ob.get("rule")
        rule = rules.get(raw_rule) if isinstance(raw_rule, str) and raw_rule else None
        verified, basis, hard_open, rec_cq = None, None, False, {}
        if raw_rule and rule is None:
            err("UNKNOWN_RULE", oid, _unknown_rule_msg(raw_rule, rules))
        if refs is not None and not isinstance(refs, list):
            err("STRUCT", oid, "反驳的 premises 须为前提/步骤编号列表")
            refs = None
        bad = [r for r in (refs or []) if not (isinstance(r, str) and r in known)]
        if bad:
            err("BAD_REF", oid, f"反驳的 premises 引用了不存在的节点 {bad}——只能引用前提 P 或更早的步骤 S")
        items = [(r, known[r]["f"]) for r in (refs or []) if not bad]
        if support == "argued" and not bad:
            if rule is not None:
                # 带 rule：内核核验反驳自身的推理
                verified = False
                if c is not None and items:
                    if rule.get("kind") == "meta":
                        err("META_RULE_IN_PROOF", oid,
                            f"{rule.get('name')} 是冲突元规则，只能用在论辩层，不能用来核验反驳自身的论证")
                    else:
                        if rule.get("term_rule"):
                            perm, _msg = match_term(rule, items, c, atoms)
                        else:
                            perm = match_step(rule, items, c)
                        verified = perm is not None
                        if verified:
                            basis = "rule"
                            hard_open = check_cqs(rule, ob.get("cq"), oid, rec_cq, "反驳")
                if not verified:
                    shown = "、".join(show(r) if r in known else str(r) for r in (refs or []))
                    err("OBJECTION_INVALID", oid,
                        f"反驳自带的论证过不了内核：规则「{ob.get('rule')}」不接受由「{shown}」推出"
                        f"「{logic.render(c, labels) if c is not None else ob.get('conclusion')}」"
                        "——要么改正规则/前提，要么去掉 rule 并给出与结论同公式的明述前提，要么把 support 降为 asserted")
            elif items:
                # 不带 rule：只能核「结论句出自论文」（作者用整节论证后直接断言）；展开的论证没有编码。
                # 例外：引用的是内核已核验的步骤——依据就是那条步骤的 rule。
                step_ok = {rec["id"] for rec in out["steps"] if rec["ok"]}
                same = [r for r, f in items if f == c and known[r]["kind"] != "gap"]
                if c is not None and any(r in step_ok for r in same):
                    verified, basis = True, "rule"
                elif c is not None and same:
                    verified, basis = True, "stated"
                    warn("OBJ_CONCLUSION_ONLY", oid,
                         f"反驳标为「有展开」，但只给出了与结论同公式的明述前提（{same[0]}）、没有 rule"
                         "——内核只核了这句话出自论文，其展开的论证未编码，无法核验")
                elif any(f == c and known[r]["kind"] == "gap" for r, f in items):
                    err("OBJECTION_INVALID", oid, "反驳的结论只由缺口支撑——论文没有说过这句话，support 不能标 argued")
                else:
                    # 协议 §10：没有 rule 的反驳只能核到「结论句是否出自论文」。
                    # 给了 premises 但没有 rule、也没有同公式明述前提时，展开的论证无法核验，
                    # 记证明层警告（反驳仍是弱论证），而不是把整份编码判成非法。
                    warn("OBJ_UNVERIFIED", oid,
                         f"反驳标为「有展开」并给了 premises，但没有 rule，也没有一条明述前提的公式等于结论"
                         f"「{logic.render(c, labels) if c is not None else ob.get('conclusion')}」"
                         "——内核无法核验其展开的论证（已视为未经核验；想让它算数：补 rule，"
                         "或补上论文说出这句话的明述前提）")
            else:
                warn("OBJ_UNVERIFIED", oid, "反驳标为「有展开」但未提供 premises（+ rule），内核无法核验其自身论证")
        # asserted：premises（若有）只作出处标注，不核验；这种反驳不能击败强对手
        if c is not None and typ in ATTACK_TYPES:
            target_rv = next((x for x in _as_list(d.get("rivals")) if isinstance(x, dict)
                              and x.get("id") == ob.get("target")), None)
            if target_rv is not None:
                d_atoms = [x for x in _as_list(target_rv.get("premises")) if isinstance(x, str) and x in atoms]
                ccl = parse_of(target_rv.get("conclusion"))
                if typ == "undermine":
                    wanted, form = {logic.neg(("atom", x)) for x in d_atoms}, "undermine ⇒ ~对手前提"
                elif typ == "rebut":
                    wanted, form = ({logic.neg(ccl)} if ccl is not None else set()), "rebut ⇒ ~对手主张"
                else:
                    wanted = {logic.neg(("imp", ("atom", x), ccl)) for x in d_atoms if ccl is not None}
                    form = "undercut ⇒ ~(对手前提 → 对手主张)"
                if wanted and c not in wanted:
                    warn("OBJECTION_TYPE_MISMATCH", oid,
                         f"反驳类型是「{ATTACK_LABEL[typ]}」，但结论「{logic.render(c, labels)}」"
                         f"与该类型应对应的否定式不一致（{form}）")
        out["objections"].append({"id": oid, "target": ob.get("target"), "type": typ, "support": support,
                                  "conclusion": ob.get("conclusion"), "verified": verified, "basis": basis,
                                  "cqs_open_hard": hard_open, "cq": rec_cq,
                                  "premises": list(refs or []), "rule": raw_rule})
    # ok 必须最后算：论辩层的结构错误也是错误
    out["ok"] = not errors
    out["encoding_ok"] = not any(e["scope"] == "encoding" for e in errors)
    return out


def parse_of(s):
    try:
        return logic.parse(s) if isinstance(s, str) and s.strip() else None
    except Exception:
        return None


def gap_raw_ids(d: dict) -> list:
    return [g.get("id") for g in _as_list(d.get("gaps")) if isinstance(g, dict)]


def _conflicts(out, known, order, labels, warn):
    """道义冲突不爆炸；前提之间语法层面的互相否定。"""
    deon = []
    stated = {}
    for r in order:
        if known[r]["kind"] == "step":
            continue
        for c in logic.conjuncts(known[r]["f"]):
            if c[0] in logic.DEONTIC:
                deon.append((r, c))
            else:
                n = logic.strip_neg(c)
                if n is not None and logic.canon(n) in stated and stated[logic.canon(n)] != r:
                    warn("CONTRADICTORY_PREMISES", f"{stated[logic.canon(n)]}/{r}",
                         f"前提 {stated[logic.canon(n)]} 与 {r} 互相否定：{logic.render(n, labels)}")
                if n is None:
                    stated.setdefault(logic.canon(c), r)
    for (r1, c1), (r2, c2) in itertools.combinations(deon, 2):
        same = logic.equiv(c1[1], c2[1])
        opposite = logic.equiv(c1[1], logic.neg(c2[1]))
        hit = (same and {c1[0], c2[0]} in ({"O", "F"}, {"P", "F"})) or (opposite and c1[0] == c2[0] == "O")
        if hit:
            warn("DEONTIC_CONFLICT", f"{r1}/{r2}",
                 f"规范冲突：{logic.render(c1, labels)} 且 {logic.render(c2, labels)}"
                 "——这是要交冲突规则裁决的冲突，不能当作矛盾推出任意结论")


def _goals(thf, known, order, labels):
    """UNPROVED 时的未解决目标：优先指出「还缺哪条前提」。"""
    goals = [f"结论「{logic.render(thf, labels)}」尚未由任何一步推出。"]
    have = {logic.canon(known[r]["f"]) for r in order}
    th_key = logic.canon(thf)
    for r in order:
        f = known[r]["f"]
        if f[0] == "imp" and logic.canon(f[2]) == th_key:
            missing = [c for c in logic.conjuncts(f[1]) if logic.canon(c) not in have]
            if missing:
                goals.append(f"已有 {r}（{logic.render(f, labels)}）；要由它推出结论，还缺前提：" + "、".join(
                    f"「{logic.render(c, labels)}」" for c in missing)
                    + "——论文若说过，写成带引文的前提；没说过，写成 gap 并给 reason。")
            else:
                goals.append(f"已有 {r}（{logic.render(f, labels)}），小前提也齐备——补一步 mp（或 subs）即可推出结论。")
        if f[0] == "iff" and th_key in (logic.canon(f[1]), logic.canon(f[2])):
            goals.append(f"已有充要条件 {r}（{logic.render(f, labels)}），它已直接指向结论——核对方向后补一步 iff_mp。")
    if len(goals) == 1:
        goals.append("现有前提与结论之间找不到直接通路：需要补中间步骤，或补前提（写成 gap 并给出 reason）。")
    return goals
