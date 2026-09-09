"""按问题类型决定缓存范围、TTL 和是否允许语义复用。"""
from __future__ import annotations

from dataclasses import dataclass

from cache.query_normalizer import normalize_query


@dataclass(frozen=True)
class CacheDecision:
    exact_cache: bool
    semantic_cache: bool
    scope: str
    ttl_seconds: int
    reason: str


_REALTIME_KEYWORDS = (
    "天气", "气温", "温度", "下雨", "空气质量", "股票", "股价", "新闻", "今天", "现在",
    "实时", "最新", "当前", "定位", "位置",
)
_PRIVATE_KEYWORDS = (
    "我的", "我家", "我上次", "我的报告", "使用报告", "使用记录", "个人", "记忆",
)
_CONTEXTUAL_KEYWORDS = (
    "刚才", "上面", "前面", "继续", "这个", "那个", "它", "再说", "详细说",
)
_GENERIC_GREETINGS = (
    "你好", "您好", "hello", "hi", "嗨", "在吗", "在不在",
)
_SPECIFIC_QA_MARKERS = (
    "怎么", "如何", "为什么", "为何", "多久", "多长时间", "多少", "是否", "能否", "能不能",
    "可以吗", "怎么办", "什么原因", "区别", "更换", "清洗", "维护", "保养", "故障",
)
_BROAD_TOPIC_MARKERS = (
    "技巧", "指南", "介绍", "说明", "日常使用", "功能使用", "清洁技巧",
)


def decide_cache_policy(query: str, intent: str = "qa", context: dict | None = None) -> CacheDecision:
    """返回当前问题的缓存策略。

    语义缓存只给稳定的产品知识类问答使用；实时、隐私、多轮上下文和图片类问题只做更保守的缓存。
    """
    context = context or {}
    normalized = normalize_query(query)

    if normalized in _GENERIC_GREETINGS:
        return CacheDecision(True, False, "global", 600, "generic_greeting")

    if any(marker in normalized for marker in _BROAD_TOPIC_MARKERS) and not any(marker in normalized for marker in _SPECIFIC_QA_MARKERS):
        return CacheDecision(True, False, "global", 1800, "broad_topic")

    if context.get("image_bytes") is not None or intent == "image":
        return CacheDecision(True, False, "session", 1800, "image")

    if intent == "report" or any(word in normalized for word in _PRIVATE_KEYWORDS):
        return CacheDecision(True, False, "user", 3600, "user_private")

    if any(word in normalized for word in _CONTEXTUAL_KEYWORDS):
        return CacheDecision(True, False, "session", 1800, "contextual")

    if any(word in normalized for word in _REALTIME_KEYWORDS):
        return CacheDecision(True, False, "realtime", 300, "realtime")

    if intent == "qa" and any(marker in normalized for marker in _SPECIFIC_QA_MARKERS):
        return CacheDecision(True, True, "global", 86400, "stable_qa")

    return CacheDecision(True, False, "session", 1800, "fallback")
