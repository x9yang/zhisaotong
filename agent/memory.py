"""四层记忆系统：感知记忆、短期记忆、长期记忆、实体记忆"""
import os
import json
import re
import logging
import warnings
from datetime import datetime, timedelta
from utils.path_tool import get_abs_path
from utils.logger_handler import logger

# ========== 1. 短期记忆：基于 checkpointer 的会话持久化 ==========
try:
    from langgraph.checkpoint.memory import InMemorySaver
    checkpointer = InMemorySaver()
except Exception:
    checkpointer = None

# ========== 2. 长期记忆 + 实体记忆：JSON 文件持久化 + grep 检索 ==========
MEMORY_DIR = get_abs_path("data/memory")
os.makedirs(MEMORY_DIR, exist_ok=True)

MEMORY_POLICY = {
    "entities": {"ttl_days": 365, "max_items": 20},
    "summaries": {"ttl_days": 90, "max_items": 200},
}

STATEFUL_ENTITY_CATEGORIES = {"设备型号", "家庭环境", "用户偏好"}
RECALL_CLEANUP_INTERVAL_SECONDS = 600
_cleanup_marker_store: dict[str, int] = {}


def _get_store_path(user_id: str, kind: str) -> str:
    """获取存储文件路径: data/memory/{kind}_{user_id}.json"""
    safe_id = re.sub(r'[^\w\-]', '_', user_id)
    return os.path.join(MEMORY_DIR, f"{kind}_{safe_id}.json")


def _load_store(user_id: str, kind: str) -> list[dict]:
    path = _get_store_path(user_id, kind)
    if not os.path.exists(path):
        return []
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _save_store(user_id: str, kind: str, items: list[dict]):
    path = _get_store_path(user_id, kind)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False, indent=2)


def _parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def _now_iso() -> str:
    return datetime.now().replace(microsecond=0).isoformat()


def _expires_at(kind: str, now: str) -> str | None:
    ttl_days = MEMORY_POLICY.get(kind, {}).get("ttl_days")
    if not ttl_days:
        return None
    return (_parse_time(now) + timedelta(days=ttl_days)).isoformat()


def _ensure_lifecycle(item: dict, kind: str, now: str) -> dict:
    item.setdefault("created_at", now)
    item.setdefault("updated_at", item.get("created_at", now))
    item.setdefault("last_used_at", None)
    item.setdefault("expires_at", _expires_at(kind, item["created_at"]))
    item.setdefault("active", True)
    return item


def _is_expired(item: dict, now: str) -> bool:
    expires = _parse_time(item.get("expires_at"))
    current = _parse_time(now)
    return bool(expires and current and expires <= current)


def _memory_sort_key(item: dict) -> datetime:
    return (
        _parse_time(item.get("last_used_at"))
        or _parse_time(item.get("updated_at"))
        or _parse_time(item.get("created_at"))
        or datetime.min
    )


def _cleanup_memory_items(items: list[dict], kind: str, now: str | None = None, max_items: int | None = None) -> list[dict]:
    now = now or _now_iso()
    limit = max_items if max_items is not None else MEMORY_POLICY.get(kind, {}).get("max_items", 100)
    normalized = [_ensure_lifecycle(item, kind, now) for item in items]
    if kind == "entities":
        active = [
            item for item in normalized
            if item.get("active", True) and not _is_expired(item, now)
        ]
    else:
        active = [item for item in normalized if not _is_expired(item, now)]
    active.sort(key=_memory_sort_key, reverse=True)
    return active[:limit]


def _filter_recallable_items(items: list[dict], kind: str, now: str | None = None) -> list[dict]:
    now = now or _now_iso()
    normalized = [_ensure_lifecycle(item, kind, now) for item in items]
    return [
        item for item in normalized
        if item.get("active", True) and not _is_expired(item, now)
    ]


def _cleanup_marker_key(user_id: str, kind: str) -> str:
    return f"{user_id}:{kind}"


def _should_run_cleanup(
    user_id: str,
    kind: str,
    now_ts: int | None = None,
    interval_seconds: int = RECALL_CLEANUP_INTERVAL_SECONDS,
    marker_store: dict[str, int] | None = None,
) -> bool:
    now_ts = now_ts if now_ts is not None else int(datetime.now().timestamp())
    store = marker_store if marker_store is not None else _cleanup_marker_store
    key = _cleanup_marker_key(user_id, kind)
    last_ts = store.get(key)
    if last_ts is not None and now_ts - last_ts < interval_seconds:
        return False
    store[key] = now_ts
    return True


def _should_run_recall_cleanup(user_id: str, kind: str) -> bool:
    key = f"memory:cleanup:{kind}:{user_id}"
    try:
        from cache.redis_client import get_redis
        r = get_redis()
        if r:
            return bool(r.set(key, "1", nx=True, ex=RECALL_CLEANUP_INTERVAL_SECONDS))
    except Exception:
        pass
    return _should_run_cleanup(user_id, kind)


def _upsert_memory_item(
    items: list[dict],
    text: str,
    kind: str,
    category: str | None = None,
    now: str | None = None,
) -> bool:
    now = now or _now_iso()
    for item in items:
        if item.get("text") == text:
            _ensure_lifecycle(item, kind, now)
            item["updated_at"] = now
            item["active"] = True
            if category:
                item["category"] = category
            return False

    if kind == "entities" and category in STATEFUL_ENTITY_CATEGORIES:
        for item in items:
            if item.get("category") == category and item.get("active", True):
                item["active"] = False
                item["inactive_reason"] = "superseded_by_same_category"
                item["updated_at"] = now

    new_item = {
        "text": text,
        "created_at": now,
        "updated_at": now,
        "last_used_at": None,
        "expires_at": _expires_at(kind, now),
        "active": True,
    }
    if category:
        new_item["category"] = category
    items.append(new_item)
    return True


def _touch_recalled_items(items: list[dict], recalled: list[dict], now: str | None = None) -> bool:
    now = now or _now_iso()
    recalled_ids = {id(item) for item in recalled}
    changed = False
    for item in items:
        if id(item) in recalled_ids:
            item["last_used_at"] = now
            changed = True
    return changed


def _configure_jieba_logging(jieba_module) -> None:
    """Keep Jieba's one-time dictionary-loading progress out of the terminal."""
    jieba_module.setLogLevel(logging.WARNING)


def _tokenize(query: str) -> list[str]:
    try:
        with warnings.catch_warnings():
            warnings.filterwarnings(
                "ignore",
                message=r"pkg_resources is deprecated as an API.*",
            )
            import jieba
        _configure_jieba_logging(jieba)
        return jieba.lcut(query)
    except Exception:
        return re.findall(r"[\w]+", query)


def _grep_search(items: list[dict], query: str, text_field: str = "text", limit: int = 5) -> list[dict]:
    """grep 风格检索：jieba 分词提取关键词，匹配 text_field 和 category 中包含关键词的条目"""
    words = _tokenize(query)
    # 过滤：去单字、去停用词
    stop_words = {"的", "了", "吗", "呢", "吧", "啊", "是", "在", "有", "和", "我", "你", "他",
                  "她", "它", "这", "那", "就", "也", "都", "要", "会", "能", "可以", "怎么",
                  "什么", "怎么", "怎样", "如何", "为什么", "又", "再", "还", "很", "太",
                  "是否", "记得", "知道", "了解", "告诉"}
    keywords = [w for w in words if len(w) >= 2 and w not in stop_words]
    # 英文数字也保留
    keywords += re.findall(r'[a-zA-Z0-9]+', query)
    if not keywords:
        return [item for item in items if item.get("active", True)][:limit]

    scored = []
    for item in items:
        if not item.get("active", True):
            continue
        text = item.get(text_field, "")
        category = item.get("category", "")
        combined = f"{text} {category}"
        hits = sum(1 for kw in keywords if kw in combined)
        if hits == 0 and category and any(kw in category or category in kw for kw in keywords):
            hits = 1
        if hits > 0:
            scored.append((hits, item))

    scored.sort(key=lambda x: -x[0])
    return [item for _, item in scored[:limit]]


# ========== 3. 实体记忆：LLM 结构化提取 ==========
ENTITY_EXTRACT_PROMPT_TEXT = (
    "从以下对话中提取用户个人的关键事实，输出JSON数组。每个元素格式："
    '{{"category": "类别", "fact": "事实"}}。'
    "类别包括：设备型号、使用习惯、家庭环境、故障历史、用户偏好。"
    "严格遵守：只提取用户自己提到的个人信息（如用户拥有的设备、用户家里的情况、用户遇到的故障）。"
    "不要提取AI给出的建议或推荐（如'推荐xxx'、'建议xxx'）。"
    "只提取明确提到的信息，不要推测。如果没有可提取的个人信息，输出空数组 []。"
    "只输出JSON，不要任何解释。\n\n对话内容：{messages}"
)

extract_chain = None


def _looks_like_entity_memory_candidate(messages_text: str) -> bool:
    personal_markers = ("我", "我的", "我家", "家里", "我们家", "本人", "自己")
    entity_markers = (
        "设备", "型号", "机器人", "扫地机", "洗地机", "追觅", "石头", "科沃斯",
        "户型", "面积", "房间", "地板", "地毯", "宠物", "小孩", "老人",
        "偏好", "喜欢", "习惯", "常用", "故障", "报错", "坏了", "不工作",
    )
    return any(marker in messages_text for marker in personal_markers) and any(
        marker in messages_text for marker in entity_markers
    )


def _get_extract_chain():
    global extract_chain
    if extract_chain is None:
        from langchain_core.prompts import PromptTemplate
        from langchain_core.output_parsers import StrOutputParser
        from model.factory import chat_model
        prompt = PromptTemplate.from_template(ENTITY_EXTRACT_PROMPT_TEXT)
        extract_chain = prompt | chat_model | StrOutputParser()
    return extract_chain


def save_entities(user_id: str, messages_text: str):
    """从对话中提取实体并持久化存储"""
    try:
        if not _looks_like_entity_memory_candidate(messages_text):
            return

        result = _get_extract_chain().invoke({"messages": messages_text}).strip()
        if "[" in result and "]" in result:
            json_str = result[result.index("["):result.rindex("]") + 1]
            entities = json.loads(json_str)
        else:
            return

        if not entities:
            return

        existing = _cleanup_memory_items(_load_store(user_id, "entities"), "entities")

        new_count = 0
        for entity in entities:
            if _upsert_memory_item(existing, entity["fact"], "entities", category=entity["category"]):
                new_count += 1
                logger.info(f"[entity_memory]保存实体: {entity['category']} - {entity['fact']}")

        _save_store(user_id, "entities", _cleanup_memory_items(existing, "entities"))

    except Exception as e:
        logger.warning(f"[entity_memory]实体提取失败: {e}")


def save_conversation_summary(user_id: str, messages_text: str):
    """将对话摘要持久化存储"""
    try:
        from langchain_core.prompts import PromptTemplate
        from langchain_core.output_parsers import StrOutputParser
        from model.factory import chat_model
        summary_prompt = PromptTemplate.from_template(
            "用一句话概括以下对话的核心内容（不超过50字）：{messages}"
        )
        summary_chain = summary_prompt | chat_model | StrOutputParser()
        summary = summary_chain.invoke({"messages": messages_text}).strip()

        if summary:
            existing = _cleanup_memory_items(_load_store(user_id, "summaries"), "summaries")

            if _upsert_memory_item(existing, summary, "summaries"):
                logger.info(f"[long_term_memory]保存对话摘要: {summary}")
            _save_store(user_id, "summaries", _cleanup_memory_items(existing, "summaries"))

    except Exception as e:
        logger.warning(f"[long_term_memory]摘要保存失败: {e}")


def recall_entities(user_id: str, query: str, limit: int = 5) -> str:
    """grep 检索召回相关实体"""
    try:
        raw_items = _load_store(user_id, "entities")
        if _should_run_recall_cleanup(user_id, "entities"):
            stored_items = _cleanup_memory_items(raw_items, "entities")
            changed = stored_items != raw_items
        else:
            stored_items = raw_items
            changed = False

        recallable_items = _filter_recallable_items(stored_items, "entities")
        results = _grep_search(recallable_items, query, text_field="text", limit=limit)
        if _touch_recalled_items(stored_items, results):
            changed = True
        if changed:
            _save_store(user_id, "entities", _cleanup_memory_items(stored_items, "entities"))
        facts = [item.get("text", "") for item in results if item.get("text")]
        return "；".join(facts) if facts else ""
    except Exception as e:
        logger.warning(f"[entity_memory]召回失败: {e}")
        return ""


def recall_summaries(user_id: str, query: str, limit: int = 3) -> str:
    """grep 检索召回相关对话摘要"""
    try:
        raw_items = _load_store(user_id, "summaries")
        if _should_run_recall_cleanup(user_id, "summaries"):
            stored_items = _cleanup_memory_items(raw_items, "summaries")
            changed = stored_items != raw_items
        else:
            stored_items = raw_items
            changed = False

        recallable_items = _filter_recallable_items(stored_items, "summaries")
        results = _grep_search(recallable_items, query, text_field="text", limit=limit)
        if _touch_recalled_items(stored_items, results):
            changed = True
        if changed:
            _save_store(user_id, "summaries", _cleanup_memory_items(stored_items, "summaries"))
        texts = [item.get("text", "") for item in results if item.get("text")]
        return "；".join(texts) if texts else ""
    except Exception as e:
        logger.warning(f"[long_term_memory]召回失败: {e}")
        return ""
