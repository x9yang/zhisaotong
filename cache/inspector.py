"""Redis 缓存内容检查与可视化数据"""
import json
import hashlib
from cache.redis_client import get_redis
from cache.llm_cache import get_cache_stats
from cache.embedding_cache import get_emb_cache_stats
from cache.semantic_cache import get_semantic_cache_stats


def get_redis_info() -> dict:
    """获取 Redis 服务基本信息"""
    r = get_redis()
    if not r:
        return {"available": False}

    info = r.info("server")
    memory = r.info("memory")
    stats = r.info("stats")
    return {
        "available": True,
        "version": info.get("redis_version", "?"),
        "uptime_days": info.get("uptime_in_days", 0),
        "used_memory_mb": round(memory.get("used_memory_human", "0").replace("K", ""), 2)
        if "K" in str(memory.get("used_memory_human", "0"))
        else memory.get("used_memory_human", "?"),
        "connected_clients": stats.get("connected_clients", 0),
        "total_commands": stats.get("total_commands_processed", 0),
    }


def get_key_stats() -> dict:
    """按前缀统计 key 数量和类型"""
    r = get_redis()
    if not r:
        return {"available": False}

    prefixes = {
        "llm": "LLM 缓存",
        "emb": "Embedding 缓存",
        "semantic": "语义缓存",
        "ratelimit": "限流记录",
    }

    result = {"available": True, "groups": {}, "total_keys": 0}
    for prefix, label in prefixes.items():
        keys = list(r.scan_iter(f"{prefix}:*"))
        group = {"label": label, "count": len(keys), "types": {}}
        for k in keys[:100]:  # 只取前 100 个判断类型
            t = r.type(k) or "string"
            group["types"][t] = group["types"].get(t, 0) + 1
        result["groups"][prefix] = group
        result["total_keys"] += len(keys)

    return result


def list_keys(prefix: str = "", limit: int = 50) -> list[dict]:
    """列出 key 详情"""
    r = get_redis()
    if not r:
        return []

    pattern = f"{prefix}*" if prefix else "*"
    keys = []
    for k in r.scan_iter(pattern):
        ttl = r.ttl(k)
        val_type = r.type(k) or "string"
        val_preview = _preview_value(r, k, val_type)
        keys.append({
            "key": k,
            "type": val_type,
            "ttl": ttl,
            "preview": val_preview,
        })
        if len(keys) >= limit:
            break

    keys.sort(key=lambda x: x["key"])
    return keys


def get_key_detail(key: str) -> dict | None:
    """获取单个 key 的详细信息"""
    r = get_redis()
    if not r or not r.exists(key):
        return None

    val_type = r.type(key) or "string"
    ttl = r.ttl(key)
    size = r.memory_usage(key, 0) or 0

    detail = {
        "key": key,
        "type": val_type,
        "ttl": ttl,
        "size_bytes": size,
    }

    if val_type == "string":
        raw = r.get(key)
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, list) and len(parsed) > 0:
                detail["value_type"] = f"JSON 数组 [{len(parsed)} 项]"
                detail["value_preview"] = f"首项: {str(parsed[0])[:80]}..." if len(str(parsed[0])) > 80 else f"首项: {parsed[0]}"
            elif isinstance(parsed, dict):
                detail["value_type"] = f"JSON 对象 ({len(parsed)} 字段)"
                detail["value_preview"] = str(parsed)[:200]
            else:
                detail["value_type"] = "JSON"
                detail["value_preview"] = str(parsed)[:200]
        except (json.JSONDecodeError, TypeError):
            detail["value_type"] = "文本"
            detail["value_preview"] = (raw or "")[:200]

    elif val_type == "zset":
        count = r.zcard(key)
        detail["value_type"] = f"有序集合 [{count} 成员]"

    return detail


def _preview_value(r, key: str, val_type: str) -> str:
    """生成值的简短预览"""
    if val_type == "string":
        raw = r.get(key)
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, list):
                return f"[数组 {len(parsed)} 项]"
            return str(parsed)[:60]
        except (json.JSONDecodeError, TypeError):
            return (raw or "")[:60]
    elif val_type == "zset":
        return f"[有序集合 {r.zcard(key)} 项]"
    return f"[{val_type}]"


def delete_key(key: str) -> bool:
    """删除单个 key"""
    r = get_redis()
    if not r:
        return False
    return bool(r.delete(key))


def flush_prefix(prefix: str) -> int:
    """清空指定前缀的所有 key"""
    r = get_redis()
    if not r:
        return 0
    keys = list(r.scan_iter(f"{prefix}:*"))
    if keys:
        return r.delete(*keys)
    return 0


def get_cache_summary() -> dict:
    """缓存总览"""
    llm = get_cache_stats()
    emb = get_emb_cache_stats()
    semantic = get_semantic_cache_stats()
    key_info = get_key_stats()

    llm_total = llm["llm_hits"] + llm["llm_misses"]
    emb_total = emb["hits"] + emb["misses"]

    return {
        "llm": {
            "hits": llm["llm_hits"],
            "misses": llm["llm_misses"],
            "hit_rate": f"{llm['llm_hits'] / llm_total * 100:.1f}%" if llm_total > 0 else "N/A",
            "key_count": key_info.get("groups", {}).get("llm", {}).get("count", 0) if key_info.get("available") else "?",
        },
        "emb": {
            "hits": emb["hits"],
            "misses": emb["misses"],
            "hit_rate": f"{emb['hits'] / emb_total * 100:.1f}%" if emb_total > 0 else "N/A",
            "key_count": key_info.get("groups", {}).get("emb", {}).get("count", 0) if key_info.get("available") else "?",
        },
        "semantic": {
            **semantic,
            "key_count": key_info.get("groups", {}).get("semantic", {}).get("count", 0) if key_info.get("available") else "?",
        },
        "rate_limit": {
            "key_count": key_info.get("groups", {}).get("ratelimit", {}).get("count", 0) if key_info.get("available") else "?",
        },
        "redis_available": key_info.get("available", False),
    }


def search_keys(keyword: str, limit: int = 30) -> list[dict]:
    """按关键词搜索 key"""
    r = get_redis()
    if not r:
        return []

    results = []
    for k in r.scan_iter("*"):
        if keyword.lower() in k.lower():
            ttl = r.ttl(k)
            val_type = r.type(k) or "string"
            results.append({
                "key": k,
                "type": val_type,
                "ttl": ttl,
                "preview": _preview_value(r, k, val_type),
            })
            if len(results) >= limit:
                break
    return results
