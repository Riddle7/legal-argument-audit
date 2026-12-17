#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""规则库语料锚定：把 legal-formal/rules.json 里的标记词（markers）与论证动作（moves）
落到 paper-eval 的 deep.json 语料上，统计出现频次并抽取逐字例句。

纯标准库；除 legal-formal/reports/ 下的两份产物外不写任何文件。

    PYTHONDONTWRITEBYTECODE=1 python -B -X utf8 legal-formal/corpus_ground.py [--root REPO] [--out-dir DIR]

产物：
    reports/corpus-anchors.json       机器可读（全部数字 + 例句）
    reports/规则库语料锚定报告.md     人读

这些是标记词频，不是推理类型的识别结果；标记词出现 ≠ 该规则被实际使用。
"""
from __future__ import annotations

import argparse
import bisect
import datetime
import hashlib
import json
import re
import sys
from pathlib import Path

SCRIPT = "legal-formal/corpus_ground.py"
DEFAULT_ROOT = Path(__file__).resolve().parent.parent
ANCHORS_NAME = "corpus-anchors.json"
REPORT_NAME = "规则库语料锚定报告.md"
DEEP_SUFFIX = ".deep.json"

# ---- 口径常量（报告里的数字一律从这里取，不手写） ----
DIM_WEIGHTS = (
    ("problem_awareness", 0.20), ("doctrinal_depth", 0.25), ("innovation", 0.20),
    ("opponent_handling", 0.15), ("structure_rhythm", 0.10), ("language_norm", 0.10),
)
DIM_ZH = {
    "problem_awareness": "问题意识", "doctrinal_depth": "教义学论证深度", "innovation": "学术创新",
    "opponent_handling": "对手处理", "structure_rhythm": "结构节奏", "language_norm": "语言规范",
}
HIGH_BAR = 8.0
LOW_BAR = 7.0
CJK_HEAD_CHARS = 3000
CJK_MIN_RATIO = 0.5
GAP_MAX = 30              # 含「…」的标记词：两段字面之间允许的最大间隔（字符数）
GAP_SEP = "…"
EXAMPLE_MIN_LEN = 12
EXAMPLE_MAX_LEN = 120
EXAMPLES_PER_MARKER = 2
FLAT_TOLERANCE = 0.10     # 高/低每万字出现率的相对差小于此值记「持平」
GROUPS = ("all", "high", "low")
BANDS = ("high", "mid", "low", "noscore")
BAND_ZH = {"high": "高分", "mid": "中间档", "low": "低分", "noscore": "无总分"}
EXAMPLE_BAND_ORDER = ("high", "mid", "low")   # 例句取用顺序：优先高分篇
DISCLAIMER = "这些是标记词频，不是推理类型的识别结果；标记词出现 ≠ 该规则被实际使用。"

# ---- 文本工具 ----
WS_RE = re.compile(r"\s+")
CJK_RE = re.compile(r"[\u4e00-\u9fff]")
FRONTMATTER_RE = re.compile(r"\A---[ \t]*\r?\n.*?\r?\n---[ \t]*(?:\r?\n|\Z)", re.S)
FULL_TERM = "。！？；"
_HALF_NEXT = "\u4e00-\u9fff“‘《«（(「『"
# 句读：全角 。！？； 一律算；半角 . ; ! ? 只在紧接汉字或开引号/开括号时算（避开小数点、缩写）
TERM_RE = re.compile(f"[{FULL_TERM}]|[.;!?](?=[{_HALF_NEXT}])")
GAP_CLASS = f"[^{FULL_TERM}]"
# 段首粘连的序号标题（如「五结语」），或节标题前的序号
_ORDINAL_RE = re.compile(
    r"^(?:[一二三四五六七八九十]{1,3}[、.．，,：:]|[（(][一二三四五六七八九十]{1,3}[）)]|第[一二三四五六七八九十]{1,3}[部章节])"
)
_PAREN_TAIL_RE = re.compile(r"[（(][^（）()]*[）)]$")
# 启发式：fulltext 来自本地稿件而非期刊 PDF
MANUSCRIPT_SOURCE_RE = re.compile(r"^(?:studio-draft|docx)")
# 例句选取的洁净判据（只影响取哪句作例句，不影响计数与逐字性）：
#   句首必须是文字或开引号/开括号——排除以闭引号、逗号、脚注号开头的残片（多为脚注或标点错位）
_OPENERS = "“‘《«（(「『"
#   连续标点碎屑（知网 PDF 把标点做成独立文本对象后错位）、空引号/空括号、连写的闭引号、
#   开引号或脚注括号开在标点之前（标点错位）、单字起头即停顿的残片、页眉里夹点的页码（如「·172·」）、
#   脚注括号后面直接粘着页码（如「［１５］３３８」）
_DIRTY_RE = re.compile(
    r"[，。；、]{2,}|[,;]{2,}|[.]{2,}|“”|‘’|\(\)|（）|《》|””|’’|『』|「」"
    r"|[" + re.escape("“‘（《「『【〔[(") + r"][，。；：、]"
    r"|^[\u4e00-\u9fff][，,；;]|[·•][0-9０-９]{1,4}[·•]"
    r"|[〕］\]][0-9０-９]{2,}"
)
#   引注特征（脚注与参考文献条目）：参见 / 载《 / 作者:《 / 前引注 / 第N页 / 刊名年期 / 卷(期) / 文献类型码 / 案号
_CITE_RE = re.compile(
    r"参见|载《|:《|前[掲引][注註]|第[0-9０-９一二三四五六七八九十百]+[页頁]"
    r"|\d{4}年第[0-9０-９]+期|\d{4}[(（][0-9０-９]+[)）]|\[[JMDCN]\]"
    r"|刑事判决书|刑事裁定书|刑初|刑终"
)
#   片段开头粘着的脚注号 / 列表序号：先剥掉再判是否可作例句（剥掉后仍是全文的连续片段）。
#   纯数字后面若紧跟量词、时间单位等，说明是正文里的数量（「3名被告人」「1997年」），不动。
_NUM_SUFFIX = "年月日时秒个名位人种类条款项倍成余层要件次百分点%‰元万亿岁家所章节部册篇句行列样步轮批组座学校点件"
_LEAD_MARK_RES = (
    re.compile(r"^[Ii] ?[0-9０-９]{1,2}(?![0-9０-９])"),        # 字体损坏的圈码脚注号（①②… 被提成 I1、I2…）
    re.compile(r"^[〔\[【（(][0-9０-９]{1,3}[〕\]】）)]"),      # 〔12〕 [12] (12)：脚注号或列表序号
    re.compile(r"^[①-⑳㈠-㈩⑴-⒇]+"),                             # 圈码脚注号
    re.compile(r"^[a-z](?=[\u4e00-\u9fff“])"),                  # 字母脚注号（a、b、c）
    re.compile(r"^[0-9０-９]{1,2}(?![0-9０-９])(?![" + re.escape(_NUM_SUFFIX) + r"])"),
)
#   三位数字起头：页码（「128通州案中，」）与数量（「100件」）难以区分，整句不作例句
_LEAD_PAGE_RE = re.compile(r"^[0-9０-９]{3}(?![0-9０-９])(?![" + re.escape(_NUM_SUFFIX) + r"])")
#   连续 LONG_RUN 个以上汉字没有任何停顿：标点丢失或栏序错乱的文本
LONG_RUN = 40
_LONG_RUN_RE = re.compile(f"[\\u4e00-\\u9fff]{{{LONG_RUN},}}")
#   题头区块（标题、摘要、关键词）：第一个含「关键词/关键字」的片段为止；只在全文开头找
_FRONT_BLOCK_RE = re.compile(r"关键词|关键字")
FRONT_BLOCK_MAX_POS = 6000
#   首节标题属于引言一类：正文里往往没有这个字面标题，按位置推定
_INTRO_RE = re.compile(r"引言|导言|绪言|绪论|导论|序言|前言")
#   「真正的句首」判据：片段紧跟句读之后，或位于段首且上一段以句读收尾、或本身是标题样的段。
#   上一段是正文却不以句读收尾，说明这里文本流被打断（跨页页眉块吞掉句首、标点丢失），其后片段是残片。
_CLOSERS = "”’》」』）)]"
_ORDINAL_HEAD_RE = re.compile(
    r"^(?:[（(][一二三四五六七八九十0-9０-９]{1,3}[）)]|[一二三四五六七八九十]{1,3}[、.．]"
    r"|[0-9０-９]{1,2}(?:[.．、][0-9０-９]{1,2}){0,2}[.．、]?)?"
)
_HEAD_INNER_RE = re.compile(r"[，,。；;！!…]|[0-9０-９]")
HEADING_MAX_LEN = 60
GLUED_HEADING_MAX_LEN = 30   # 剥粘连标题只对短行有把握：正文排版行也可能没有标点，长了宁可漏剥
#   整行只是一个序号（「1.」「（一）」）：其后换行前的那一截才是带序号的标题
_ORDINAL_LINE_RE = re.compile(
    r"^(?:[（(][一二三四五六七八九十0-9０-９]{1,3}[）)]|[0-9０-９]{1,2}[.．、]?|[一二三四五六七八九十]{1,3}[、.．])$"
)
# 启发式：涉性主题的论文（按标题关键词判定）——例句排后，尽量不在报告里成段引用这类句子
SENSITIVE_TITLE_RE = re.compile(r"淫秽|色情|性侵|猥亵|强奸|性剥削|性犯罪(?!化)|性贿赂|卖淫|嫖|儿童性|涉性")

# 例句允许出现的字符区段；区段外（私用区、字体伪字符、制表符线等）视为提取污染，不取作例句
_OK_RANGES = (
    (0x20, 0x7E), (0xA0, 0x24F), (0x250, 0x36F), (0x370, 0x3FF),
    (0x2010, 0x205F), (0x2070, 0x209F), (0x2100, 0x218F), (0x2190, 0x22FF),
    (0x2460, 0x24FF), (0x3000, 0x303F), (0x3200, 0x32FF),
    (0x3400, 0x4DBF), (0x4E00, 0x9FFF), (0xF900, 0xFAFF),
    (0xFE30, 0xFE4F), (0xFF00, 0xFFEF), (0x20000, 0x2A6DF),
)
_OK_BMP = bytearray(65536)
_OK_HIGH = []
for _lo, _hi in _OK_RANGES:
    if _hi < 65536:
        for _o in range(_lo, _hi + 1):
            _OK_BMP[_o] = 1
    else:
        _OK_HIGH.append((_lo, _hi))
del _lo, _hi, _o


def strip_ws(text: str) -> str:
    return WS_RE.sub("", text)


def cjk_ratio_head(text: str) -> float:
    """全文去空白后前 CJK_HEAD_CHARS 个字符里的汉字占比。"""
    head = strip_ws(text)[:CJK_HEAD_CHARS]
    if not head:
        return 0.0
    return len(CJK_RE.findall(head)) / len(head)


def weighted_total(deep: dict) -> float | None:
    """六维加权总分；任一维缺分记 None。先四舍五入到 4 位，避免 8.0 被浮点算成 7.999…。"""
    scores = deep.get("qualitative_scores") or {}
    total = 0.0
    for dim, weight in DIM_WEIGHTS:
        entry = scores.get(dim)
        value = entry.get("score") if isinstance(entry, dict) else entry
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        total += value * weight
    return round(total, 4)


def band_of(total: float | None) -> str:
    if total is None:
        return "noscore"
    if total >= HIGH_BAR:
        return "high"
    if total < LOW_BAR:
        return "low"
    return "mid"


def classify_paper(deep: dict, raw: str) -> dict:
    ratio = cjk_ratio_head(raw)
    is_zh = ratio >= CJK_MIN_RATIO
    total = weighted_total(deep)
    return {
        "cjk_ratio": round(ratio, 4),
        "is_zh": is_zh,
        "total": total,
        "band": band_of(total) if is_zh else "nonzh",
    }


def frontmatter_field(raw: str, key: str) -> str:
    m = FRONTMATTER_RE.match(raw)
    if not m:
        return ""
    prefix = key + ":"
    for line in m.group(0).splitlines():
        if line.startswith(prefix):
            return line[len(prefix):].strip().strip('"')
    return ""


def frontmatter_end(raw: str) -> int:
    """frontmatter 在去空白文本里占的长度（例句从这之后取）。"""
    m = FRONTMATTER_RE.match(raw)
    return len(strip_ws(m.group(0))) if m else 0


def sections_of(deep: dict) -> list:
    return (deep.get("structure") or {}).get("sections") or []


def move_counter(deep: dict) -> dict:
    """deep.json 的 structure.sections[].moves[].move 计数。"""
    out: dict = {}
    for sec in sections_of(deep):
        if not isinstance(sec, dict):
            continue
        for mv in sec.get("moves") or []:
            name = mv.get("move") if isinstance(mv, dict) else mv
            if name:
                out[name] = out.get(name, 0) + 1
    return out


# ---- 标记词 ----
def marker_mode(marker: str) -> str:
    return "gap" if GAP_SEP in marker else "literal"


def marker_regex(marker: str) -> re.Pattern:
    """含「…」的标记词按间隔匹配：各段字面之间允许至多 GAP_MAX 个非句读字符。

    量词用惰性（就近配对）：「既A又B既C又D」算两次；贪婪量词会从第一个「既」配到最远的「又」，只算一次。
    """
    parts = [re.escape(p) for p in marker.split(GAP_SEP)]
    return re.compile(f"{GAP_CLASS}{{0,{GAP_MAX}}}?".join(parts))


def count_hits(stripped: str, marker: str, rx: re.Pattern | None = None) -> int:
    if GAP_SEP in marker:
        return sum(1 for _ in (rx or marker_regex(marker)).finditer(stripped))
    return stripped.count(marker)


def unique_markers(rules: list) -> list[str]:
    out, seen = [], set()
    for rule in rules:
        for marker in rule.get("markers") or []:
            if marker not in seen:
                seen.add(marker)
                out.append(marker)
    return out


def shared_map(rules: list) -> dict:
    """标记词 → 出现它的规则 id 列表。"""
    out: dict = {}
    for rule in rules:
        for marker in rule.get("markers") or []:
            out.setdefault(marker, [])
            if rule["id"] not in out[marker]:
                out[marker].append(rule["id"])
    return out


# ---- 切句与例句 ----
def paragraph_cuts(raw: str) -> list:
    """去空白坐标系里的段落边界（空行处）位置。"""
    cuts, cum, prev_nonblank = [], 0, False
    for line in raw.split("\n"):
        n = len(WS_RE.sub("", line))
        if n:
            cum += n
            prev_nonblank = True
        elif prev_nonblank:
            cuts.append(cum)
            prev_nonblank = False
    return cuts


def split_segments(stripped: str, cuts) -> list:
    """按句读与段落边界切成连续片段 [(start, end)]。"""
    bounds = {c for c in cuts if 0 < c < len(stripped)}
    bounds.update(m.end() for m in TERM_RE.finditer(stripped))
    bs = sorted(bounds)
    segs, prev = [], 0
    for b in bs:
        segs.append((prev, b))
        prev = b
    if prev < len(stripped):
        segs.append((prev, len(stripped)))
    return segs


def ends_with_terminator(stripped: str, end: int) -> bool:
    if end <= 0 or end > len(stripped):
        return False
    ch = stripped[end - 1]
    if ch in FULL_TERM:
        return True
    if ch in ".;!?":
        return end < len(stripped) and TERM_RE.match(stripped, end - 1) is not None
    return False


def has_odd_char(seg: str) -> bool:
    for ch in seg:
        o = ord(ch)
        if o < 65536:
            if not _OK_BMP[o]:
                return True
        elif not any(lo <= o <= hi for lo, hi in _OK_HIGH):
            return True
    return False


def sentence_ok(seg: str) -> bool:
    return (
        EXAMPLE_MIN_LEN <= len(seg) <= EXAMPLE_MAX_LEN
        and (seg[0].isalnum() or seg[0] in _OPENERS)
        and _ORDINAL_RE.match(seg) is None
        and _DIRTY_RE.search(seg) is None
        and _CITE_RE.search(seg) is None
        and _LONG_RUN_RE.search(seg) is None
        and not has_odd_char(seg)
    )


def _raw_index(runs, cum, k: int) -> int:
    """去空白坐标 k 对应的原文下标。"""
    i = bisect.bisect_right(cum, k) - 1
    return runs[i][0] + (k - cum[i])


def glued_heading_len(raw: str, runs, cum, start: int, end: int) -> int:
    """片段开头粘着的标题行长度（去空白后的字符数）；不是粘连标题则返回 0。

    句子常起于排版行的行中，其「首行」只是该行的剩余部分，本来就短、也可能没有标点，
    所以不能仅凭首行短就当标题。只在两种情形下认定：
      · 起点前同一行上只有一个序号（「1.比例原则⏎比例原则起源于…」）；
      · 起点在行首、标题前是空行、标题后不空行就直接接正文。
    """
    a = _raw_index(runs, cum, start)
    nl = raw.find("\n", a)
    if nl < 0:
        return 0
    line = WS_RE.sub("", raw[a:nl])
    if (not line or len(line) > GLUED_HEADING_MAX_LEN or not heading_like(line)
            or start + len(line) >= end):
        return 0
    ls = raw.rfind("\n", 0, a) + 1                     # 这一行的行首
    before = raw[ls:a]
    if before.strip():
        return len(line) if _ORDINAL_LINE_RE.match(before.strip()) else 0
    if ls == 0:
        return 0
    prev_nl = ls - 1                                   # 上一行的换行符
    if raw[raw.rfind("\n", 0, prev_nl) + 1:prev_nl].strip():
        return 0
    return len(line)


def trim_head(raw: str, runs, cum, stripped: str, start: int, end: int) -> tuple:
    """剥掉片段开头粘着的标题行与脚注号/列表序号，返回 (新起点, 新片段)；剩余太短或页码起头时返回 (None, None)。"""
    start += glued_heading_len(raw, runs, cum, start, end)
    seg = stripped[start:end]
    for rx in _LEAD_MARK_RES:
        m = rx.match(seg)
        if m:
            start += m.end()
            seg = stripped[start:end]
            break
    if len(seg) < EXAMPLE_MIN_LEN or _LEAD_PAGE_RE.match(seg):
        return None, None
    return start, seg


def heading_like(para: str) -> bool:
    """这一段看起来是不是标题：去掉序号前缀后不长、没有停顿与句读、没有数字。"""
    body = _ORDINAL_HEAD_RE.sub("", para.lstrip("#"))
    if body.endswith("？") or body.endswith("?"):
        body = body[:-1]
    return bool(body) and len(body) <= HEADING_MAX_LEN and _HEAD_INNER_RE.search(body) is None


def para_ending_ok(tail: str) -> bool:
    """上一段的结尾是不是句读（允许后面再跟闭引号、闭括号）。"""
    return ends_with_terminator(tail, len(tail.rstrip(_CLOSERS)))


def real_sentence_start(stripped: str, cuts: list, cut_set: set, start: int) -> bool:
    """片段起点是否是真正的句首（见 _CLOSERS 上方的说明）。"""
    if start == 0 or start not in cut_set:
        return True
    k = bisect.bisect_left(cuts, start) - 1
    prev = stripped[(cuts[k] if k >= 0 else 0):start]
    return not prev or para_ending_ok(prev) or heading_like(prev)


def raw_runs(raw: str) -> tuple:
    """全文按非空白字符游程切分，返回 (游程的原文起止, 去空白坐标的累计长度)。

    去空白文本的第 k 个字符 = 原文第 i 个游程里的第 k - cum[i] 个字符。
    """
    runs = [(m.start(), m.end()) for m in re.finditer(r"\S+", raw)]
    cum = [0]
    for s, e in runs:
        cum.append(cum[-1] + (e - s))
    return runs, cum


def _is_ascii_word(ch: str) -> bool:
    return ch.isascii() and ch.isalnum()


def display_sentence(raw: str, runs, cum, start: int, end: int) -> str:
    """把去空白片段 [start, end) 还原成显示形式：只保留拉丁词之间的空格。

    显示形式去空白后与原片段完全相同，逐字校验仍按去空白形式做。
    """
    i0 = bisect.bisect_right(cum, start) - 1
    i1 = bisect.bisect_right(cum, end - 1) - 1
    a = runs[i0][0] + (start - cum[i0])
    b = runs[i1][0] + (end - 1 - cum[i1]) + 1
    out = ""
    for i in range(i0, i1 + 1):
        rs, re_ = runs[i]
        piece = raw[max(rs, a):min(re_, b)]
        if out and _is_ascii_word(out[-1]) and _is_ascii_word(piece[:1]):
            out += " "
        out += piece
    return out


def _skeleton(text: str) -> str:
    return "".join(ch for ch in text if ch.isalnum())


def heading_candidates(heading) -> list:
    """节标题的匹配候选：原样 → 去尾部括注（如「引言(未编号)」）→ 再去序号 → 前 8 个实字符。"""
    h = strip_ws(str(heading or ""))
    out = [h]
    no_tail = _PAREN_TAIL_RE.sub("", h)
    no_ord = _ORDINAL_RE.sub("", no_tail)
    for cand in (no_tail, no_ord):
        if cand and cand not in out:
            out.append(cand)
    sk = _skeleton(no_tail)
    if len(sk) >= 8:
        out.append(sk[:8])
    return out


def front_block_end(stripped: str, segs: list, fm_end: int) -> int:
    """题头区块（标题、摘要、关键词）的结束位置：第一个含「关键词/关键字」的片段的末尾，
    其后以分号隔开的各关键词一并跳过；找不到则从 frontmatter 之后算起。"""
    for n, (start, end) in enumerate(segs):
        if start >= FRONT_BLOCK_MAX_POS:
            break
        if _FRONT_BLOCK_RE.search(stripped[start:end]):
            while (n + 1 < len(segs) and stripped[segs[n][1] - 1] in "；;"
                   and len(stripped[segs[n + 1][0]:segs[n + 1][1]]) <= 40):
                n += 1
            return segs[n][1]
    return fm_end


def locate_sections(stripped: str, body_start: int, sections: list) -> list:
    """按节标题在全文中的先后出现位置定位各节；找不到的节不计。

    首节是「引言」一类而正文没有这个字面标题时，把 body_start（题头区块之后）
    到首个已定位节之间的文字推定为首节，标 inferred。
    """
    chars, idx = [], []
    for i, ch in enumerate(stripped[body_start:], body_start):
        if ch.isalnum():
            chars.append(ch)
            idx.append(i)
    sk = "".join(chars)
    secs = [sec for sec in sections if isinstance(sec, dict)]
    out, cur, located = [], 0, set()
    for n, sec in enumerate(secs):
        found, key = -1, ""
        for cand in heading_candidates(sec.get("heading")):
            k = _skeleton(cand)
            if len(k) < 2:
                continue
            i = sk.find(k, cur)
            if i >= 0:
                found, key = i, k
                break
        if found < 0:
            continue
        cur = found + len(key)
        located.add(n)
        out.append({
            "pos": idx[found],
            "end": idx[cur - 1] + 1,
            "heading": str(sec.get("heading") or ""),
            "function": sec.get("function"),
            "inferred": False,
        })
    if out and secs and 0 not in located and _INTRO_RE.search(str(secs[0].get("heading") or "")):
        out.insert(0, {"pos": body_start, "end": body_start, "heading": str(secs[0].get("heading") or ""),
                       "function": secs[0].get("function"), "inferred": True})
    return out


def example_sentences(raw: str, sections: list, markers: dict) -> dict:
    """在一篇全文里为每个标记词取第一条合格例句。

    markers: {标记词: 已编译正则（间隔式）或 None（字面匹配）}。返回 {标记词: 例句 dict}。
    例句 text 是全文去空白后的连续片段（仅补回拉丁词之间的空格），只从题头区块之后取。
    优先取能定位到节的句子；某标记词在本篇只有定位不到节的合格句时，才退而用它。
    """
    stripped = strip_ws(raw)
    cuts = paragraph_cuts(raw)
    segs = split_segments(stripped, cuts)
    cut_set = set(cuts)
    body_start = front_block_end(stripped, segs, frontmatter_end(raw))
    heads = locate_sections(stripped, body_start, sections)
    positions = [h["pos"] for h in heads]
    runs, cum = raw_runs(raw)
    found: dict = {}
    fallback: dict = {}
    for start, end in segs:
        if len(found) == len(markers):
            break
        if start < body_start or not ends_with_terminator(stripped, end):
            continue
        if not real_sentence_start(stripped, cuts, cut_set, start):
            continue
        start, seg = trim_head(raw, runs, cum, stripped, start, end)
        if seg is None or not sentence_ok(seg):
            continue
        i = bisect.bisect_right(positions, start) - 1
        head = heads[i] if i >= 0 else None
        for marker, rx in markers.items():
            if marker in found:
                continue
            if (rx.search(seg) if rx is not None else marker in seg):
                ex = {
                    "citekey": "",
                    "band": "",
                    "function": head["function"] if head else None,
                    "heading": head["heading"] if head else None,
                    "section_inferred": bool(head and head["inferred"]),
                    "text": display_sentence(raw, runs, cum, start, end),
                }
                if head:
                    found[marker] = ex
                else:
                    fallback.setdefault(marker, ex)
    for marker, ex in fallback.items():
        found.setdefault(marker, ex)
    return found


def check_example(example: dict, stripped_fulltext: str) -> bool:
    """例句去空白后必须是全文去空白后的逐字子串，且长度合规（按去空白后的字数计）。"""
    core = strip_ws(example["text"])
    return (
        isinstance(example["text"], str)
        and EXAMPLE_MIN_LEN <= len(core) <= EXAMPLE_MAX_LEN
        and core in stripped_fulltext
    )


def verify_examples(examples_by_marker: dict, read_fulltext) -> int:
    """独立复核全部例句（重新读盘），返回条数；任何一条不命中即抛错。"""
    n = 0
    for marker, examples in examples_by_marker.items():
        for ex in examples:
            if Path(ex["citekey"]).name != ex["citekey"]:
                raise AssertionError(f"citekey 不是纯文件名：{ex['citekey']!r}")
            if not check_example(ex, strip_ws(read_fulltext(ex["citekey"]))):
                raise AssertionError(f"例句未逐字命中全文：{marker!r} / {ex['citekey']}")
            n += 1
    return n


# ---- 汇总 ----
def hit_stats(papers: list, chars: int, getter) -> dict:
    count = df = 0
    for p in papers:
        c = getter(p)
        if c > 0:
            df += 1
            count += c
    rate = count / chars * 10000 if chars else 0.0
    return {"df": df, "papers": len(papers), "count": count, "per_10k": round(rate, 4)}


def direction(hi: dict, lo: dict) -> tuple:
    """按高/低每万字出现率判方向；返回 (方向, 高÷低 倍数或 None)。"""
    a, b = hi["per_10k"], lo["per_10k"]
    if a == 0 and b == 0:
        return "持平", None
    if min(a, b) == 0:
        return ("高>低" if a > 0 else "低>高"), None
    ratio = round(a / b, 3)
    if abs(a - b) / max(a, b) < FLAT_TOLERANCE:
        return "持平", ratio
    return ("高>低" if a > b else "低>高"), ratio


def group_stats(group_papers: dict, chars: dict, getter) -> dict:
    st = {g: hit_stats(group_papers[g], chars[g], getter) for g in GROUPS}
    d, ratio = direction(st["high"], st["low"])
    return {"direction": d, "rate_ratio_high_low": ratio, **st}


def load_rules(path: Path) -> dict:
    doc = json.loads(path.read_text(encoding="utf-8-sig"))
    rules = doc.get("rules")
    if not isinstance(rules, list) or not rules:
        raise SystemExit(f"规则库没有 rules[]：{path}")
    seen = set()
    for rule in rules:
        rid = rule.get("id") if isinstance(rule, dict) else None
        if not rid:
            raise SystemExit(f"规则缺 id：{path}")
        if rid in seen:
            raise SystemExit(f"规则 id 重复：{rid}")
        seen.add(rid)
    return doc


def fulltext_path(root: Path, citekey: str) -> Path:
    if Path(citekey).name != citekey:
        raise ValueError(f"citekey 不是纯文件名：{citekey!r}")
    return root / "Obsidian-Vault" / "03-Sources" / f"{citekey}.fulltext.md"


def iter_papers(root: Path, diag: dict):
    """逐篇读取有 deep.json 的论文（全文用后即弃）；诊断信息写进 diag。"""
    for path in sorted((root / "paper-eval" / "papers").glob(f"*{DEEP_SUFFIX}")):
        diag["n_deep"] += 1
        try:
            deep = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as exc:
            diag["unreadable"].append(f"{path.name}: {exc}")
            continue
        if not isinstance(deep, dict):
            diag["unreadable"].append(f"{path.name}: 顶层不是对象")
            continue
        stem = path.name[: -len(DEEP_SUFFIX)]
        citekey = deep.get("citekey") or stem
        if Path(citekey).name != citekey:
            diag["bad_citekey"].append(citekey)
            continue
        full = fulltext_path(root, citekey)
        if not full.is_file() and citekey != stem:
            citekey = stem
            full = fulltext_path(root, citekey)
        if not full.is_file():
            diag["missing_fulltext"].append(citekey)
            continue
        try:
            raw = full.read_text(encoding="utf-8")
        except (OSError, ValueError) as exc:
            diag["unreadable"].append(f"{full.name}: {exc}")
            continue
        diag["n_with_fulltext"] += 1
        if MANUSCRIPT_SOURCE_RE.match(frontmatter_field(raw, "source")):
            # 本地稿件（产线稿、自稿）是写作技能自己的产物，进语料等于自证
            diag["self_drafts"].append(citekey)
            continue
        yield {"citekey": citekey, "deep": deep, "raw": raw, "stripped": strip_ws(raw)}


def build_anchors(root: Path, rules_path: Path) -> dict:
    root = Path(root)
    rules_doc = load_rules(rules_path)
    rules = rules_doc["rules"]
    markers = unique_markers(rules)
    regexes = {m: (marker_regex(m) if marker_mode(m) == "gap" else None) for m in markers}
    shared = shared_map(rules)
    diag = {"n_deep": 0, "n_with_fulltext": 0, "missing_fulltext": [], "bad_citekey": [], "unreadable": [],
            "self_drafts": []}

    # 第一遍：逐篇分类并计数，只保留摘要
    zh: list = []
    for paper in iter_papers(root, diag):
        info = classify_paper(paper["deep"], paper["raw"])
        if not info["is_zh"]:
            continue
        hits = {m: count_hits(paper["stripped"], m, regexes[m]) for m in markers}
        zh.append({
            "citekey": paper["citekey"],
            "source": frontmatter_field(paper["raw"], "source"),
            "title": frontmatter_field(paper["raw"], "title"),
            "chars": len(paper["stripped"]),
            "hits": {m: c for m, c in hits.items() if c},
            "moves": move_counter(paper["deep"]),
            **info,
        })
    zh.sort(key=lambda p: p["citekey"])
    bands = {b: [p for p in zh if p["band"] == b] for b in BANDS}
    group_papers = {"all": zh, "high": bands["high"], "low": bands["low"]}
    chars = {g: sum(p["chars"] for p in ps) for g, ps in group_papers.items()}

    by_marker: dict = {}
    for m in markers:
        st = group_stats(group_papers, chars, lambda p, m=m: p["hits"].get(m, 0))
        by_marker[m] = {"marker": m, "mode": marker_mode(m), **st, "examples": []}

    rules_out = []
    for rule in rules:
        ms = list(rule.get("markers") or [])
        mv = list(rule.get("moves") or [])
        own = []
        for m in ms:
            entry = dict(by_marker[m])
            entry["shared_with"] = [r for r in shared[m] if r != rule["id"]]
            own.append(entry)
        any_stats = None
        if ms:
            any_stats = group_stats(group_papers, chars, lambda p, ms=ms: sum(p["hits"].get(m, 0) for m in ms))
        mv_stats = {}
        if mv:
            mv_stats = group_stats(group_papers, chars, lambda p, mv=mv: sum(p["moves"].get(x, 0) for x in mv))
            mv_stats["by_move"] = {
                x: {g: hit_stats(group_papers[g], chars[g], lambda p, x=x: p["moves"].get(x, 0)) for g in GROUPS}
                for x in mv
            }
        rules_out.append({
            "id": rule["id"], "name": rule.get("name", ""), "family": rule.get("family", ""),
            "kind": rule.get("kind", ""), "n_markers": len(ms), "n_moves": len(mv),
            "marker_any": any_stats, "markers": own, "moves": mv_stats,
        })

    # 第二遍：取例句。按 高分 → 中间档 → 低分 扫论文，每个标记词至多 EXAMPLES_PER_MARKER 条，每篇至多 1 条。
    # 标题含涉性主题关键词的论文只计数、不取例句（例句会进规则库文档，交给编码者当范本）。
    sensitive = [p["citekey"] for p in zh if SENSITIVE_TITLE_RE.search(p["title"])]
    order = [p for b in EXAMPLE_BAND_ORDER for p in bands[b] if p["citekey"] not in sensitive]
    need = {m for m in markers if by_marker[m]["all"]["count"] > 0}

    def read_full(citekey):
        return fulltext_path(root, citekey).read_text(encoding="utf-8")

    for p in order:
        if not need:
            break
        todo = {m: regexes[m] for m in need if m in p["hits"]}
        if not todo:
            continue
        deep = json.loads((root / "paper-eval" / "papers" / f"{p['citekey']}{DEEP_SUFFIX}").read_text(encoding="utf-8-sig"))
        for m, ex in example_sentences(read_full(p["citekey"]), sections_of(deep), todo).items():
            ex["citekey"], ex["band"] = p["citekey"], p["band"]
            by_marker[m]["examples"].append(ex)
            if len(by_marker[m]["examples"]) >= EXAMPLES_PER_MARKER:
                need.discard(m)
    n_verified = verify_examples({m: by_marker[m]["examples"] for m in markers}, read_full)

    zero_hit = [m for m in markers if by_marker[m]["all"]["count"] == 0]
    no_example = [m for m in markers if by_marker[m]["all"]["count"] > 0 and not by_marker[m]["examples"]]
    weights = " / ".join(f"{DIM_ZH[k]} {w:.2f}" for k, w in DIM_WEIGHTS)
    meta = {
        "generator": f"PYTHONDONTWRITEBYTECODE=1 python -B -X utf8 {SCRIPT}",
        "generated_at": datetime.date.today().isoformat(),
        "rules_file": "legal-formal/rules.json",
        "rules_sha256": hashlib.sha256(Path(rules_path).read_bytes()).hexdigest(),
        "n_rules": len(rules),
        "n_marker_entries": sum(len(r.get("markers") or []) for r in rules),
        "n_markers_unique": len(markers),
        "gap_markers": [m for m in markers if marker_mode(m) == "gap"],
        "n_examples_verified": n_verified,
        "disclaimer": DISCLAIMER,
        "caliber": [
            f"语料：有 deep.json 且 Obsidian-Vault/03-Sources/<citekey>.fulltext.md 存在的论文；只统计中文篇"
            f"（全文去空白后前 {CJK_HEAD_CHARS} 字符里汉字 U+4E00–U+9FFF 占比 ≥ {CJK_MIN_RATIO}）。",
            f"分组：六维加权总分（{weights}）≥ {HIGH_BAR} 为高分篇，< {LOW_BAR} 为低分篇，"
            f"{LOW_BAR}–{HIGH_BAR} 为中间档（计入全库，不进高/低对照）；「全库」= 全部中文篇，不含非中文篇。",
            "标记词命中：在全文去空白后的文本里做子串计数；含「…」的标记词按间隔匹配，"
            f"两段字面之间允许至多 {GAP_MAX} 个非句读字符（不含 。！？；）。"
            "计数范围是整个 fulltext.md 文件（含 frontmatter、脚注与参考文献，未剔除）。",
            "每万字出现率 = 组内总次数 ÷ 组内总字数 × 10000（合并口径，不是逐篇中位数）；"
            "字数 = 全文去空白后的字符数（含标点）。",
            f"方向：按高/低两组每万字出现率比较；两组均为 0、或相对差 < {int(FLAT_TOLERANCE * 100)}% 记「持平」。"
            "只是描述性方向，未做显著性检验。",
            "动作（moves）：按规则 moves 字段汇总 deep.json structure.sections[].moves[].move 的出现次数；"
            "同一动作可挂在多条规则上，跨规则不可相加。",
            f"例句：按句读（。！？；，以及紧接汉字或开引号的半角 . ; ! ?）与段落边界切句，取含该标记词、"
            f"长度 {EXAMPLE_MIN_LEN}–{EXAMPLE_MAX_LEN} 字、以句读结尾的片段，去空白后记录（只补回拉丁词之间的空格）；"
            "只从题头区块（标题、摘要、关键词）之后取，按 高分 → 中间档 → 低分 的顺序取用"
            "（同档内涉性主题论文与本地稿件排后，均属启发式判定），每篇至多 1 条，并优先取能定位到节的句子。",
            "例句的洁净过滤（只影响取哪一句，不影响计数与逐字性）：只取真正的句首"
            "（紧跟句读之后，或段首且上一段以句读收尾、或是标题样的段——上一段是正文却不以句读收尾的，"
            "说明跨页页眉块吞掉了句首）；片段开头粘着的标题行、脚注号或列表序号先剥掉"
            "（剥掉后仍是全文的连续片段；三位数字起头的页码与数量难以区分，整句不要）；"
            "再跳过以闭引号、逗号或脚注号开头的残片，含连续标点碎屑、空引号或空括号的片段，"
            "带引注特征的脚注与参考文献条目，"
            f"连续 {LONG_RUN} 个以上汉字无停顿的片段，以及含私用区或字体伪字符等异常字符的片段。",
            "节功能：按 deep.json 的节标题在全文中的先后位置判定；首节是「引言」一类而正文没有这个字面标题时，"
            "把题头区块之后、首个可定位节之前的文字推定给它（标「推定」）；其余定位不到的记为空。",
        ],
    }
    corpus = {
        "n_deep": diag["n_deep"],
        "n_with_fulltext": diag["n_with_fulltext"],
        "n_zh": len(zh),
        "n_high": len(bands["high"]),
        "n_mid": len(bands["mid"]),
        "n_low": len(bands["low"]),
        "n_noscore": len(bands["noscore"]),
        "n_nonzh": diag["n_with_fulltext"] - len(diag["self_drafts"]) - len(zh),
        "chars": chars,
        "missing_fulltext": diag["missing_fulltext"],
        "bad_citekey": diag["bad_citekey"],
        "unreadable": diag["unreadable"],
        "excluded_self_drafts": diag["self_drafts"],
        "sensitive_topic_like": sensitive,
        "papers": [
            {"citekey": p["citekey"], "band": p["band"], "total": p["total"],
             "cjk_ratio": p["cjk_ratio"], "chars": p["chars"]}
            for p in zh
        ],
    }
    return {
        "_meta": meta,
        "corpus": corpus,
        "rules": rules_out,
        "shared_markers": {m: ids for m, ids in shared.items() if len(ids) > 1},
        "zero_hit_markers": zero_hit,
        "markers_without_examples": no_example,
    }


# ---- 人读报告 ----
def _cell(value) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def _r3(value) -> str:
    return f"{value:.3f}" if value is not None else "—"


def _slash(st: dict, key: str) -> str:
    return "/".join(str(st[g][key]) for g in GROUPS)


def _rule_label(rule: dict) -> str:
    return f"{rule['id']} {_cell(rule.get('name') or '')}".strip()


def render_report(result: dict) -> str:
    meta, corpus = result["_meta"], result["corpus"]
    rules_out = result["rules"]
    lines: list = []
    a = lines.append
    a("# 规则库语料锚定报告")
    a("")
    a(f"- 生成命令：`{meta['generator']}`")
    a(f"- 生成日期：{meta['generated_at']}")
    a(f"- 规则库：`{meta['rules_file']}`（sha256 `{meta['rules_sha256'][:16]}`；规则 {meta['n_rules']} 条；"
      f"标记词 {meta['n_marker_entries']} 个，去重后 {meta['n_markers_unique']} 个，"
      f"其中含「…」的间隔式 {len(meta['gap_markers'])} 个）")
    a(f"- 语料规模：deep {corpus['n_deep']} 篇 / 中文 {corpus['n_zh']} 篇 / 高分 {corpus['n_high']} / 低分 {corpus['n_low']}"
      f"（中间档 {corpus['n_mid']} 篇计入全库、不进对照；非中文 {corpus['n_nonzh']} 篇排除）")
    a(f"- 语料字数（全文去空白后的字符数）：全库 {corpus['chars']['all']} / 高分 {corpus['chars']['high']} / "
      f"低分 {corpus['chars']['low']}")
    if corpus["n_deep"] != corpus["n_with_fulltext"]:
        a(f"- 有 deep.json 但全文缺失、未计入的论文：{len(corpus['missing_fulltext'])} 篇")
    if corpus["n_noscore"]:
        a(f"- 六维缺分、无法分组的中文篇：{corpus['n_noscore']} 篇（只计入全库）")
    if corpus["excluded_self_drafts"]:
        a(f"- 已排除 {len(corpus['excluded_self_drafts'])} 篇本地稿件（frontmatter `source` 为 studio-draft 或以 docx 开头）："
          "产线稿与自稿是写作技能自己的产物，进语料等于自证。" + "、".join(corpus["excluded_self_drafts"]))
    if corpus.get("sensitive_topic_like"):
        a(f"- 另有 {len(corpus['sensitive_topic_like'])} 篇标题含涉性主题关键词的中文篇"
          f"（按标题关键词启发式判定）：计数照常，但不取例句。")
    a("")
    a(f"> **{DISCLAIMER}**")
    a(">")
    a("> 标记词是 rules.json 里人工填的中文提示词。某篇出现「因此」，只说明作者用了这个词，"
      "不说明作者在这里做了一次假言推理；没用标记词的论证同样可能是在做假言推理。"
      "下面的数字只能用来判断「这个标记词在语料里常不常见、高分篇是否更爱用」，"
      "不能当作各推理规则在语料中的分布。")
    a("")
    a("## 一、口径")
    a("")
    for note in meta["caliber"]:
        a(f"- {note}")
    a("")
    a("## 二、规则×指标总表")
    a("")
    a("「标记词」各列是该规则任一标记词命中的合并数（共用的标记词会在每条规则下各计一次）；"
      "「动作」两列来自 deep.json 的 moves 标注。")
    a("")
    a("| 规则 | 族 | kind | 标记词 | 命中篇 全库/高/低 | 总次数 全库/高/低 | 每万字 全库/高/低 | 方向 | "
      "动作篇 全库/高/低 | 动作次数 全库/高/低 |")
    a("|---|---|---|---|---|---|---|---|---|---|")
    for rule in rules_out:
        ma, mv = rule["marker_any"], rule["moves"]
        cells = [_rule_label(rule), _cell(rule["family"]), _cell(rule["kind"])]
        cells.append(_cell("、".join(m["marker"] for m in rule["markers"])) or "—")
        cells += [_slash(ma, "df"), _slash(ma, "count"),
                  "/".join(_r3(ma[g]["per_10k"]) for g in GROUPS), ma["direction"]] if ma else ["—"] * 4
        cells += [_slash(mv, "df"), _slash(mv, "count")] if mv else ["—"] * 2
        a("| " + " | ".join(cells) + " |")
    a("")
    a("## 三、逐规则明细")
    a("")
    for rule in rules_out:
        a(f"### {_rule_label(rule)}")
        a("")
        a(f"family：`{_cell(rule['family'])}`；kind：`{_cell(rule['kind'])}`；"
          f"标记词 {rule['n_markers']} 个；动作 {rule['n_moves']} 个。")
        a("")
        if rule["markers"]:
            a("| 标记词 | 匹配 | df 全库 | df 高 | df 低 | 次数 全库 | 次数 高 | 次数 低 | "
              "每万字 全库 | 高 | 低 | 方向 | 共用于 |")
            a("|---|---|---|---|---|---|---|---|---|---|---|---|---|")
            for entry in rule["markers"]:
                a(f"| {_cell(entry['marker'])} | {'间隔式' if entry['mode'] == 'gap' else '字面'} | "
                  f"{entry['all']['df']} | {entry['high']['df']} | {entry['low']['df']} | "
                  f"{entry['all']['count']} | {entry['high']['count']} | {entry['low']['count']} | "
                  f"{_r3(entry['all']['per_10k'])} | {_r3(entry['high']['per_10k'])} | "
                  f"{_r3(entry['low']['per_10k'])} | {entry['direction']} | "
                  f"{_cell('、'.join(entry['shared_with'])) or '—'} |")
            a("")
            a("例句（去空白后的原句；括号内为节功能）：")
            a("")
            for entry in rule["markers"]:
                if entry["examples"]:
                    for ex in entry["examples"]:
                        func = ex["function"] or "节前文字/未定位"
                        if ex.get("section_inferred"):
                            func += "，推定"
                        a(f"- 「{_cell(ex['text'])}」—— {_cell(ex['citekey'])}"
                          f"【{BAND_ZH.get(ex['band'], ex['band'])}】（{func}）")
                elif entry["all"]["count"] == 0:
                    a(f"- 「{_cell(entry['marker'])}」：全库无命中，无例句。")
                else:
                    a(f"- 「{_cell(entry['marker'])}」：有命中但无合格例句。")
            a("")
        else:
            a("无标记词。")
            a("")
        mv = rule["moves"]
        if mv:
            a("| 动作 | 次数 全库/高/低 | 命中篇 全库/高/低 |")
            a("|---|---|---|")
            for name, st in mv["by_move"].items():
                a(f"| {_cell(name)} | {_slash(st, 'count')} | {_slash(st, 'df')} |")
            a(f"| **合计** | {_slash(mv, 'count')} | {_slash(mv, 'df')} |")
            a("")
        else:
            a("无关联动作。")
            a("")
    a("## 四、跨规则共用的标记词")
    a("")
    shared = result["shared_markers"]
    if shared:
        a("同一个标记词挂在多条规则上时，它在各规则下的数字完全相同，不能用来区分这几条规则。")
        a("")
        for marker, ids in shared.items():
            a(f"- 「{_cell(marker)}」：" + "、".join(f"`{i}`" for i in ids))
    else:
        a("无。")
    a("")
    a("## 五、覆盖情况")
    a("")
    zero = result["zero_hit_markers"]
    a(f"- 全库命中为 0 的标记词：{len(zero)} 个"
      + ("。" if not zero else "——" + "、".join(f"「{_cell(m)}」" for m in zero)))
    missing = result["markers_without_examples"]
    a(f"- 有命中但没有合格例句的标记词：{len(missing)} 个"
      + ("。" if not missing else "——" + "、".join(f"「{_cell(m)}」" for m in missing)))
    a(f"- 例句共 {meta['n_examples_verified']} 条（按去重后的标记词计），"
      f"每条都已复核为全文去空白后的逐字子串。")
    a("")
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    ap = argparse.ArgumentParser(description="规则库语料锚定（纯 stdlib，只读；产物写入 reports/）。")
    ap.add_argument("--root", default=str(DEFAULT_ROOT), help="仓库根目录（默认：legal-formal 的上级目录）")
    ap.add_argument("--out-dir", default=None, help="产物目录（默认：<root>/legal-formal/reports）")
    ns = ap.parse_args(argv)
    root = Path(ns.root).resolve()
    out_dir = Path(ns.out_dir).resolve() if ns.out_dir else root / "legal-formal" / "reports"
    rules_path = root / "legal-formal" / "rules.json"
    if not rules_path.is_file():
        print(f"找不到规则库：{rules_path}", file=sys.stderr)
        return 2
    result = build_anchors(root, rules_path)
    cmd = result["_meta"]["generator"]
    if root != DEFAULT_ROOT:
        cmd += f" --root {ns.root}"
    if ns.out_dir:
        cmd += f" --out-dir {ns.out_dir}"
    result["_meta"]["generator"] = cmd
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / ANCHORS_NAME).write_text(
        json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    (out_dir / REPORT_NAME).write_text(render_report(result), encoding="utf-8", newline="\n")
    corpus = result["corpus"]
    print(f"deep {corpus['n_deep']} 篇 / 中文 {corpus['n_zh']} 篇 / 高分 {corpus['n_high']} / 低分 {corpus['n_low']}")
    print(f"规则 {result['_meta']['n_rules']} 条；标记词去重后 {result['_meta']['n_markers_unique']} 个；"
          f"全库命中为 0 的标记词 {len(result['zero_hit_markers'])} 个；"
          f"例句 {result['_meta']['n_examples_verified']} 条已复核")
    print(f"写入：{out_dir / ANCHORS_NAME}")
    print(f"写入：{out_dir / REPORT_NAME}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
