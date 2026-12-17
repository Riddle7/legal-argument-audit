#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""给 10 份编码补 boundary 三态：formal / boundary / mixed。

判据（写进报告，可被质疑）：
  formal   法条文本/条号、数字、定义性陈述、纯逻辑后承、可逐条核对的制度事实
  boundary 价值判断、目的/功能/本质、理论立场、开放纹理概念的解释
  mixed    既有可核部分又有裁量/解释部分

默认按 premise.kind 映射，另设人工覆盖；step 的边界由其所用前提继承。
"""
import json
from pathlib import Path

KIND_DEFAULT = {
    "定义": ("boundary", "概念界定取决于理论立场", "学说"),
    "立场": ("boundary", "理论/价值立场，逻辑与数据不能单独裁定", "学说"),
    "学理": ("boundary", "学理主张，依赖理论选择", "学说"),
    "规范": ("mixed", "规范命题：条文可核，解释有裁量", "立法者/法院"),
    "事实": ("mixed", "事实/经验主张可部分核对", "实证研究/法院"),
    "经验": ("mixed", "经验主张可部分核对", "实证研究"),
}

# (citekey 子串, premise id) -> (boundary, reason, authority)
OVERRIDES = {
    ("马寅翔", "P1"): ("formal", "术语定义，可直接核对", ""),
    ("马寅翔", "P5"): ("formal", "罪刑法定原则的法条表述，可逐条核对", "立法者"),
    ("车浩", "P3"): ("formal", "刑法/司法解释的数额门槛，可核对", "立法者/司法解释"),
    ("黄明儒", "P5"): ("formal", "我国刑法文本事实，可逐条核对", "立法者"),
    ("黄明儒", "P6"): ("mixed", "比较法事实+制度前提判断", "比较法/学说"),
    ("程睿", "P3"): ("formal", "定义 A1 的逻辑后承（可分割者非集体法益）", ""),
    ("WoErFuGang", "P2"): ("mixed", "刑罚的严重权利侵害：事实描述+程度评价", "立法者/学说"),
    ("张峰铭", "P2"): ("mixed", "辩护二分法的穷尽性本身需论证", "学说"),
}

STEP_REASON = {
    "formal": ("由形式前提经演绎规则推出", ""),
    "boundary": ("规则本身是理论/价值判断", "学说"),
    "mixed": ("规则混合了可核前提与裁量判断", "学说/法院"),
}


def tag_premise(ck: str, p: dict):
    for (prefix, pid), v in OVERRIDES.items():
        if prefix in ck and pid == p["id"]:
            return v
    return KIND_DEFAULT.get(p.get("kind", ""), ("boundary", "未标注", "待定"))


def main():
    rows = []
    for path in sorted(Path("legal-formal/papers").glob("*.json")):
        d = json.loads(path.read_text(encoding="utf-8"))
        ck = d["citekey"]

        ptags = {}
        for p in d["premises"]:
            b, reason, auth = tag_premise(ck, p)
            p["boundary"] = b
            p["boundary_reason"] = reason
            p["boundary_authority"] = auth
            ptags[p["id"]] = b

        stags = {}
        for s in d["steps"]:
            tags = []
            for ref in s.get("from", []):
                if ref in ptags:
                    tags.append(ptags[ref])
                elif ref in stags:
                    tags.append(stags[ref])
                else:
                    tags.append("mixed")
            if tags and all(t == "formal" for t in tags):
                b = "formal"
            elif tags and all(t == "boundary" for t in tags):
                b = "boundary"
            else:
                b = "mixed"
            s["boundary"] = b
            s["boundary_reason"], s["boundary_authority"] = STEP_REASON[b]
            stags[s["id"]] = b

        path.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n",
                        encoding="utf-8", newline="\n")
        rows.append((ck, [p["boundary"] for p in d["premises"]], [s["boundary"] for s in d["steps"]]))

    for ck, ps, ss in rows:
        print(f"{ck[:34]:34s} 前提 {ps}  步 {ss}")


if __name__ == "__main__":
    main()
