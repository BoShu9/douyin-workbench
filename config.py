#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
抖音运营工作台 · 配置层

所有可自定义的设置集中在这里，方便开源用户按需修改。
不含任何个人数据，可安全提交到版本库。
"""
import os
import json

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE_DIR, "config.json")

DEFAULTS = {
    # ========== 服务 ==========
    "host": "127.0.0.1",
    "port": 8848,

    # ========== CLI 路径 ==========
    # 留空则自动探测 ~/.local/bin/douyin-open-cli
    "cli_path": "",

    # ========== 采集 ==========
    "collect": {
        "throttle_seconds": 0.8,      # 每次 CLI 调用间隔
        "max_pages_per_aweme": 20,    # 单个作品最多翻多少页评论
        "comment_page_size": 50,      # 每页评论数（接口上限 50）
        "aweme_page_size": 30,        # 每页作品数（接口上限 30）
        "retry_times": 2,             # 单次请求失败重试次数
        "timeout_seconds": 120,       # 单次 CLI 调用超时
    },

    # ========== 线索分类 ==========
    # 用户可在界面或 config.json 里调整，不改代码
    "classify": {
        "rules": {
            "price": {
                "score": 95,
                "keywords": [
                    "什么价格", "多少钱", "怎么卖", "报价", "价格", "几块",
                    "一斤", "批发价", "出货价", "拿货价", "什么价", "给个价",
                    "怎么收费", "多少钱一箱", "一箱多少", "什么价位",
                ],
            },
            "coop": {
                "score": 90,
                "keywords": [
                    "怎么合作", "合作", "代理", "加盟", "拿货", "批发",
                    "供货", "货源", "供应链", "一件代发", "代发", "资方",
                    "投资", "对接", "洽谈", "商务合作", "批量", "团购",
                    "集采", "采购", "长期要", "走量", "拼柜", "拿一手",
                ],
            },
            "ship": {
                "score": 80,
                "keywords": [
                    "发货", "多久到", "几天到", "快递", "物流", "冷链",
                    "包邮", "运费", "到货", "多久能", "发到", "能发",
                    "怎么发", "顺丰", "空运",
                ],
            },
            "ask": {
                "score": 60,
                "keywords": [
                    "怎么", "如何", "什么", "哪里", "哪里的", "是不是",
                    "有没有", "可以吗", "能不能", "支持吗", "产地",
                    "口感", "甜不甜", "规格", "果径", "有货吗", "现货",
                    "什么时候", "哪种",
                ],
            },
            "like": {
                "score": 30,
                "keywords": [
                    "赞", "好吃", "喜欢", "支持", "棒", "牛", "厉害",
                    "漂亮", "不错", "哈哈", "感谢", "谢谢", "辛苦了",
                ],
            },
        },
        # 命中这些词，优先级额外加权
        "high_value_signals": [
            "日保", "万单", "大量", "长期", "资方", "投资", "集采",
            "企业", "团单", "商超", "超市", "连锁", "档口", "外贸",
            "出口", "华东", "华南", "全国",
        ],
        "high_value_bonus": 10,
        "min_meaningful_length": 2,
    },

    # ========== 同行识别 ==========
    "peer_detect": {
        "name_signals": [
            "供应链", "果业", "鲜采", "优选", "批发", "代发", "生鲜",
            "货源", "果园", "基地", "农贸", "商行", "商贸", "贸易",
            "产销", "农副", "果品", "种植", "农场", "冷库", "代办",
            "鲜果", "果链", "产地", "工厂", "农业", "大果",
        ],
        "title_signals": [
            "供应链", "一件代发", "代发", "批发", "源头直发", "产地直发",
            "产地发货", "基地直发", "工厂直发", "支持代发", "接单",
            "起批", "箱起", "量大从优", "全国发货", "冷链", "长期供应",
            "源头工厂", "档口", "商超供货", "包邮发货",
        ],
        "exclude_signals": [
            "日报", "新闻", "观察", "研究", "科普", "测评", "博主",
            "日常", "vlog", "生活", "吃播", "官方", "媒体", "财经",
        ],
    },

    # ========== 话术模板 ==========
    "reply_templates": {
        "price": [
            {
                "name": "引导私信（通用）",
                "text": "老板你好，具体价格按量走哈。方便私信发下你在哪个城市、预计要多少件吗？我给你报个实在价～",
            },
            {
                "name": "引导私信（强调源头）",
                "text": "我们是产地直发的源头货，价格比二级批发低不少。私信发我城市和需求量，马上给你报价。",
            },
        ],
        "coop": [
            {
                "name": "合作邀请",
                "text": "感谢关注！我们做源头直供，一件代发也接。私信留个联系方式，发你资料和报价表。",
            },
            {
                "name": "代理招募",
                "text": "我们在招区域代理，有量就行。私信聊下你在哪个城市、大概能做多大体量？",
            },
        ],
        "ship": [
            {
                "name": "物流说明",
                "text": "全国发货，冷链走顺丰，一般 48-72 小时到。私信发下收货城市，我给你算具体运费。",
            },
        ],
        "ask": [
            {
                "name": "通用回复",
                "text": "感谢关注～具体细节私信聊更方便，你有什么想了解的都可以问。",
            },
        ],
    },

    # ========== 界面 ==========
    "ui": {
        "page_title": "抖音运营工作台",
        "brand_name": "运营工作台",
        "accent_color": "#fe2c55",
        "default_theme": "light",     # light / dark
        "leads_page_size": 50,
    },
}


def _deep_merge(base, override):
    """递归合并配置"""
    result = dict(base)
    for k, v in (override or {}).items():
        if k in result and isinstance(result[k], dict) and isinstance(v, dict):
            result[k] = _deep_merge(result[k], v)
        else:
            result[k] = v
    return result


def load_config():
    """读取配置，不存在则生成默认配置"""
    cfg = dict(DEFAULTS)
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, encoding="utf-8") as f:
                user_cfg = json.load(f)
            cfg = _deep_merge(cfg, user_cfg)
        except (json.JSONDecodeError, OSError) as e:
            print(f"[警告] 配置文件读取失败，使用默认值: {e}")
    else:
        save_config(cfg)
    return cfg


def save_config(cfg):
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
        return True
    except OSError as e:
        print(f"[警告] 配置保存失败: {e}")
        return False


def resolve_cli_path(cfg=None):
    """解析 CLI 可执行文件路径"""
    cfg = cfg or load_config()
    p = cfg.get("cli_path") or ""
    if p and os.path.exists(p):
        return p
    # 常见位置
    candidates = [
        os.path.expanduser("~/.local/bin/douyin-open-cli"),
        "/usr/local/bin/douyin-open-cli",
        "/opt/homebrew/bin/douyin-open-cli",
    ]
    for c in candidates:
        if os.path.exists(c):
            return c
    return "douyin-open-cli"  # 依赖 PATH


if __name__ == "__main__":
    c = load_config()
    print(f"配置文件: {CONFIG_PATH}")
    print(f"CLI 路径: {resolve_cli_path(c)}")
    print(f"监听: http://{c['host']}:{c['port']}")
    print(f"分类规则: {list(c['classify']['rules'].keys())}")
