"""Embedding 缓存：包装 DashScopeEmbeddings，结果缓存到 Redis"""
import hashlib
import json
from langchain_core.embeddings import Embeddings
from cache.redis_client import get_redis
from observability.cost import estimate_cache_saving
from observability.metrics import record_cache_event
from utils.logger_handler import logger
from utils.config_handler import observability_conf, rag_conf

# 缓存命中统计
_emb_stats = {"hits": 0, "misses": 0}


def get_emb_cache_stats():
    return dict(_emb_stats)


class CachedEmbeddings(Embeddings):
    """带 Redis 缓存的 Embedding 包装器"""

    def __init__(self, underlying: Embeddings, ttl: int = 86400):
        self._underlying = underlying
        self._ttl = ttl  # 默认 24 小时

    def _cache_key(self, text: str) -> str:
        h = hashlib.md5(text.encode()).hexdigest()
        return f"emb:{h}"

    def embed_query(self, text: str) -> list[float]:
        r = get_redis()
        if r:
            try:
                cached = r.get(self._cache_key(text))
                if cached:
                    _emb_stats["hits"] += 1
                    saving = estimate_cache_saving(
                        model_name=rag_conf.get("embedding_model_name", "unknown"),
                        input_text=text,
                        output_text="",
                        layer="embedding",
                        pricing=observability_conf.get("model_pricing", {}),
                        currency=observability_conf.get("currency", "CNY"),
                    )
                    record_cache_event(layer="embedding", event="hit", source="redis", saved_cost=saving.cost)
                    logger.info(f"[emb_cache] 命中: {text[:30]} (hits={_emb_stats['hits']})")
                    return json.loads(cached)
            except Exception:
                pass

        _emb_stats["misses"] += 1
        record_cache_event(layer="embedding", event="miss", source="redis")
        result = self._underlying.embed_query(text)

        if r:
            try:
                r.setex(self._cache_key(text), self._ttl, json.dumps(result))
            except Exception:
                pass

        return result

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        results = []
        uncached_indices = []
        uncached_texts = []

        r = get_redis()

        # 先批量查缓存
        if r:
            try:
                pipe = r.pipeline()
                for text in texts:
                    pipe.get(self._cache_key(text))
                cached_results = pipe.execute()

                for i, cached in enumerate(cached_results):
                    if cached:
                        results.append(json.loads(cached))
                    else:
                        results.append(None)
                        uncached_indices.append(i)
                        uncached_texts.append(texts[i])
            except Exception:
                results = [None] * len(texts)
                uncached_indices = list(range(len(texts)))
                uncached_texts = texts
        else:
            results = [None] * len(texts)
            uncached_indices = list(range(len(texts)))
            uncached_texts = texts

        # 批量调 API 处理未命中的
        if uncached_texts:
            api_results = self._underlying.embed_documents(uncached_texts)
            for idx, embedding in zip(uncached_indices, api_results):
                results[idx] = embedding

            # 批量写入缓存
            if r:
                try:
                    pipe = r.pipeline()
                    for idx, embedding in zip(uncached_indices, api_results):
                        pipe.setex(self._cache_key(texts[idx]), self._ttl, json.dumps(embedding))
                    pipe.execute()
                except Exception:
                    pass

        hit_count = len(texts) - len(uncached_texts)
        if hit_count > 0:
            record_cache_event(layer="embedding", event="hit", source="redis")
            logger.info(f"[emb_cache] 命中 {hit_count}/{len(texts)}")
        if uncached_texts:
            record_cache_event(layer="embedding", event="miss", source="redis")

        return results
