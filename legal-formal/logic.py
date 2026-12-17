#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""公式层：AST、解析、结构匹配、求值。纯 stdlib，无 I/O。

AST 是嵌套元组：
    ("atom", "A1")  ("not", e)  ("and", a, b)  ("or", a, b)  ("imp", a, b)  ("iff", a, b)
    ("O", e) 应当   ("F", e) 禁止   ("P", e) 允许        —— 道义算子只接受带括号的一元式
    ("var", "φ")    —— 元变量，只出现在规则模式里
`&` 与 `|` 规范为右结合，`(A & B) & C` 与 `A & (B & C)` 得到同一棵树，AST 等值即可做结构比较。
"""
from __future__ import annotations

import itertools
import re

TOKEN = re.compile(
    r"\s*(<->|->|~|&|\||\(|\)|[A-Za-z_\u0370-\u03ff][A-Za-z0-9_\u0370-\u03ff]*|[\u4e00-\u9fff]+)")
DEONTIC = ("O", "F", "P")
BINARY = ("iff", "imp", "or", "and")
OP_TEXT = {"and": "且", "or": "或", "imp": "如果", "iff": "当且仅当"}
DEONTIC_TEXT = {"O": "应当", "F": "禁止", "P": "允许"}


def _is_meta(tok: str) -> bool:
    return "\u0370" <= tok[0] <= "\u03ff"


def tokenize(s: str) -> list[str]:
    pos, out = 0, []
    while pos < len(s):
        m = TOKEN.match(s, pos)
        if m and m.end() == pos or (not m and s[pos:].strip()):
            raise ValueError(f"无法解析: {s[pos:pos + 20]!r}")
        if not m:
            break
        out.append(m.group(1))
        pos = m.end()
    return out


class Parser:
    def __init__(self, toks: list[str]):
        self.t, self.i = toks, 0

    def peek(self):
        return self.t[self.i] if self.i < len(self.t) else None

    def eat(self, want=None):
        tok = self.peek()
        if tok is None or (want is not None and tok != want):
            raise ValueError(f"期望 {want!r}，得到 {tok!r}")
        self.i += 1
        return tok

    def parse(self):
        if not self.t:
            raise ValueError("空公式")
        e = self.iff()
        if self.peek() is not None:
            raise ValueError(f"多余 token: {self.peek()!r}")
        return e

    def iff(self):
        left = self.imp()
        if self.peek() == "<->":
            self.eat()
            return ("iff", left, self.iff())
        return left

    def imp(self):
        left = self.or_()
        if self.peek() == "->":
            self.eat()
            return ("imp", left, self.imp())
        return left

    def or_(self):
        left = self.and_()
        if self.peek() == "|":
            self.eat()
            return ("or", left, self.or_())
        return left

    def and_(self):
        left = self.unary()
        if self.peek() == "&":
            self.eat()
            return ("and", left, self.and_())
        return left

    def unary(self):
        if self.peek() == "~":
            self.eat()
            return ("not", self.unary())
        return self.atom()

    def atom(self):
        tok = self.eat()
        if tok == "(":
            e = self.iff()
            self.eat(")")
            return e
        if tok in ("&", "|", "->", "<->", ")"):
            raise ValueError(f"意外的 {tok!r}")
        if tok in DEONTIC:
            if self.peek() != "(":
                raise ValueError(f"{tok} 是道义算子，须写成 {tok}(…)")
            self.eat("(")
            e = self.iff()
            self.eat(")")
            return (tok, e)
        if _is_meta(tok):
            return ("var", tok)
        return ("atom", tok)


def _norm(e):
    """把 & 与 | 旋转成右结合：显式写的 (A & B) & C 与 A & (B & C) 归为同一棵树。"""
    k = e[0]
    if k in ("atom", "var"):
        return e
    if k in ("not",) + DEONTIC:
        return (k, _norm(e[1]))
    a, b = _norm(e[1]), _norm(e[2])
    if k in ("and", "or") and a[0] == k:
        return (k, a[1], _norm((k, a[2], b)))
    return (k, a, b)


def parse(s: str):
    """解析公式或规则模式（希腊字母解析为元变量）。"""
    return _norm(Parser(tokenize(s)).parse())


def formula_atoms(e) -> set:
    """公式里出现的原子 ID（含道义算子内部的）。"""
    k = e[0]
    if k == "atom":
        return {e[1]}
    if k in ("not",) + DEONTIC or k == "var":
        return formula_atoms(e[1])
    return formula_atoms(e[1]) | formula_atoms(e[2])


def pattern_vars(e) -> set:
    if e[0] == "atom":
        return set()
    if e[0] == "var":
        return {e[1]}
    if e[0] in ("not",) + DEONTIC:
        return pattern_vars(e[1])
    return pattern_vars(e[1]) | pattern_vars(e[2])


def leaves(e) -> list:
    """真值表的赋值单位：普通原子，以及整个道义式（当作不透明命题）。"""
    k = e[0]
    if k == "atom":
        return [e[1]]
    if k in DEONTIC:
        return [e]
    if k == "not":
        return leaves(e[1])
    return leaves(e[1]) + leaves(e[2])


def conjuncts(e) -> list:
    return conjuncts(e[1]) + conjuncts(e[2]) if e[0] == "and" else [e]


def disjuncts(e) -> list:
    return disjuncts(e[1]) + disjuncts(e[2]) if e[0] == "or" else [e]


def neg(e):
    return ("not", e)


def strip_neg(e):
    return e[1] if e[0] == "not" else None


def deontic_parts(e):
    return (e[0], e[1]) if e[0] in DEONTIC else None


def substitute_atoms(e, mapping: dict):
    k = e[0]
    if k == "atom":
        return ("atom", mapping.get(e[1], e[1]))
    if k in ("not", "var") + DEONTIC:
        return (k, substitute_atoms(e[1], mapping))
    return (k, substitute_atoms(e[1], mapping), substitute_atoms(e[2], mapping))


def match(pat, f, env: dict | None = None):
    """结构匹配：元变量捕获任意子式；同一元变量必须绑定到同一棵树。不匹配返回 None。"""
    env = {} if env is None else env
    if pat[0] == "var":
        bound = env.get(pat[1])
        if bound is None:
            env[pat[1]] = f
            return env
        return env if bound == f else None
    if pat[0] != f[0]:
        return None
    if pat[0] in ("atom", "var"):
        return env if pat[1] == f[1] else None
    if pat[0] in ("not",) + DEONTIC:
        return match(pat[1], f[1], env)
    left = match(pat[1], f[1], env)
    return None if left is None else match(pat[2], f[2], left)


def instantiate(pat, env: dict):
    k = pat[0]
    if k == "var":
        return env[pat[1]]
    if k == "atom":
        return pat
    if k in ("not",) + DEONTIC:
        return (k, instantiate(pat[1], env))
    return (k, instantiate(pat[1], env), instantiate(pat[2], env))


def evaluate(e, a: dict) -> bool:
    k = e[0]
    if k in ("atom",) + DEONTIC:
        return bool(a[e[1] if k == "atom" else e])
    if k == "not":
        return not evaluate(e[1], a)
    if k == "and":
        return evaluate(e[1], a) and evaluate(e[2], a)
    if k == "or":
        return evaluate(e[1], a) or evaluate(e[2], a)
    if k == "imp":
        return (not evaluate(e[1], a)) or evaluate(e[2], a)
    return evaluate(e[1], a) == evaluate(e[2], a)


def models(formulas: list, units: list, limit: int = 0) -> list[dict]:
    out = []
    for bits in itertools.product([False, True], repeat=len(units)):
        a = dict(zip(units, bits))
        if all(evaluate(p, a) for p in formulas):
            out.append(a)
            if limit and len(out) >= limit:
                break
    return out


def entails(premises: list, concl, limit_units: int = 20):
    """前提是否语义蕴涵结论；否则给出第一个反模型。单位过多时不评估，返回 (None, None)。"""
    units = sorted(set(u for p in premises for u in leaves(p)) | set(leaves(concl)), key=str)
    if len(units) > limit_units:
        return None, None
    for a in models(premises, units):
        if not evaluate(concl, a):
            return False, a
    return True, None


def consistent(formulas: list, limit_units: int = 20) -> bool:
    units = sorted(set(u for p in formulas for u in leaves(p)), key=str)
    if len(units) > limit_units:
        return True
    return bool(models(formulas, units, limit=1))


def equiv(e1, e2, limit_units: int = 20) -> bool:
    ok1, _ = entails([e1], e2, limit_units)
    ok2, _ = entails([e2], e1, limit_units)
    return bool(ok1 and ok2)


def _wrap(child: str, e, parent: str) -> str:
    if e[0] not in BINARY:
        return child
    if parent in ("and", "or"):
        return f"({child})" if e[0] != parent else child
    if parent == "iff":
        return f"({child})"
    return f"({child})" if e[0] in ("imp", "iff") else child


def canon(e) -> str:
    """公式的规范字符串；AST 规范化后相同逻辑形式得到相同字符串，用作多重集比较的键。"""
    k = e[0]
    if k in ("atom", "var"):
        return e[1]
    if k in DEONTIC:
        return f"{k}({canon(e[1])})"
    if k == "not":
        return "~" + (f"({canon(e[1])})" if e[1][0] in BINARY else canon(e[1]))
    sym = {"and": "&", "or": "|", "imp": "->", "iff": "<->"}[k]
    left = f"({canon(e[1])})" if e[1][0] in BINARY else canon(e[1])
    right = f"({canon(e[2])})" if e[2][0] in BINARY else canon(e[2])
    return f"{left} {sym} {right}"


def render(e, labels: dict | None = None) -> str:
    """把公式写成中文；原子用标签，没有标签就用 ID。"""
    labels = labels or {}
    k = e[0]
    if k == "atom":
        return labels.get(e[1], e[1])
    if k in DEONTIC:
        return f"{DEONTIC_TEXT[k]}（{render(e[1], labels)}）"
    if k == "not":
        return "不（" + render(e[1], labels) + "）"
    left = _wrap(render(e[1], labels), e[1], k)
    right = _wrap(render(e[2], labels), e[2], k)
    if k == "imp":
        return f"如果 {left}，则 {right}"
    return f"{left} {OP_TEXT[k]} {right}"
