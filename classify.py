#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
线索分类器

规则从 config.json 读取，用户可自行调整关键词，无需改代码。
分类结果存本地，随时可重跑，不影响抖音侧任何数据。
"""
import re

from config import load_config

_cfg = load_config()
_C = _cfg["classify"]

# 分类顺序：先匹配先返回
CATEGORY_ORDER = ["price", "coop", "ship", "ask", "like"]

CATEGORY_NAMES = {
    "price": "询价",
    "coop": "合作",
    "ship": "发货",
    "ask": "咨询",
    "like": "互动",
    "noise": "噪声",
}

CATEGORY_ICONS = {
    "price": "¥",
    "coop": "⇄",
    "ship": "⊞",
    "ask": "?",
    "like": "♡",
    "noise": "—",
}

# 哪些分类算"有效商机"
ACTIONABLE = {"price", "coop", "ship", "ask"}

NOISE_PATTERNS = [
    r"^\[.*?\]$",
    r"^[\s\[\]\(\)【】、。，！？!?.,~～⭐️★☆\U0001F300-\U0001FAFF]*$",
    r"^\d{1,2}$",
]


def classify(text):
    """返回 (category, score, priority)"""
    if not text:
        return "noise", 0, 0

    t = text.strip()

    # 噪声判定
    for pat in NOISE_PATTERNS:
        try:
            if re.match(pat, t):
                return "noise", 100, 0
        except re.error:
            continue

    cleaned = re.sub(r"\[[^\]]*\]", "", t)
    cleaned = re.sub(r"[^\w\u4e00-\u9fff]", "", cleaned)
    if len(cleaned) < _C.get("min_meaningful_length", 2):
        return "noise", 100, 0

    # 关键词匹配
    bonus = _C.get("high_value_bonus", 10)
    signals = _C.get("high_value_signals", [])

    for cat in CATEGORY_ORDER:
        rule = _C["rules"].get(cat)
        if not rule:
            continue
        for kw in rule.get("keywords", []):
            if kw in t:
                base = rule.get("score", 50)
                priority = base
                for sig in signals:
                    if sig in t:
                        priority = min(100, priority + bonus)
                        break
                return cat, base, priority

    # 没命中：中性咨询
    return "ask", 40, 30


def summarize(texts):
    """批量分类并汇总"""
    counts = {}
    for t in texts:
        cat, _, _ = classify(t)
        counts[cat] = counts.get(cat, 0) + 1
    return counts


if __name__ == "__main__":
    tests = [
        "什么价格",
        "什么价格70-79的？",
        "多少钱一斤",
        "怎么合作",
        "一件代发吗",
        "有没有生鲜供应链，日保3000+，来个有力的资方",
        "商务合作回关私信",
        "这个是玉溪那里的",
        "鸡怎么卖[呲牙][呲牙][呲牙]",
        "[赞][赞][赞]",
        "好吃",
        "发到广州多久，走冷链吗",
        "生鲜，三农有经验[]",
        "一箱多少",
        "走量怎么算",
        "拼柜能发吗",
    ]
    print(f"{'分类':6} {'分数':>4} {'优先级':>5}  原文")
    print("-" * 72)
    for t in tests:
        cat, score, pri = classify(t)
        print(f"{CATEGORY_NAMES.get(cat, cat):6} {score:>4} {pri:>5}  {t}")
