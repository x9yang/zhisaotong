"""面向客服 FAQ 的语义缓存。

它维护独立的历史问题缓存库，不与 RAG 知识库文档混用。
"""
from __future__ import annotations

import hashlib
import json
import math
import time
import uuid
from dataclasses import dataclass
from typing import Protocol

from cache.cache_guard import add_ttl_jitter, get_cache_guard
from cache.cache_policy import decide_cache_policy
from cache.query_normalizer import normalize_query
from observability.metrics import record_cache_event, record_error
from utils.logger_handler import logger


_semantic_stats = {
    "exact_hits": 0,
    "semantic_hits": 0,
    "misses": 0,
    "bypasses": 0,
    "stores": 0,
    "null_hits": 0,
    "null_stores": 0,
}


def get_semantic_cache_stats() -> dict:
    total_lookups = _semantic_stats["exact_hits"] + _semantic_stats["semantic_hits"] + _semantic_stats["misses"]
    hit_count = _semantic_stats["exact_hits"] + _semantic_stats["semantic_hits"]
    return {
        **_semantic_stats,
        "hit_rate": f"{hit_count / total_lookups * 100:.1f}%" if total_lookups else "N/A",
    }


@dataclass(frozen=True)
class CachedAnswer:
    answer: str
    source: str
    similarity: float
    cache_key: str


@dataclass
class SemanticCacheHit:
    answer: str
    similarity: float
    cache_key: str


class SemanticCacheStore(Protocol):
    def add(self, text: str, embedding: list[float], metadata: dict) -> str:
        ...

    def search(self, embedding: list[float], metadata_filter: dict, limit: int) -> list[SemanticCacheHit]:
        ...


class InMemorySemanticCacheStore:
    """测试和本地降级用的内存语义缓存库。"""

    def __init__(self):
        self.entries: list[dict] = []

    def add(self, text: str, embedding: list[float], metadata: dict) -> str:
        cache_id = metadata.get("cache_key") or str(uuid.uuid4())
        self.entries.append({
            "id": cache_id,
            "text": text,
            "embedding": embedding,
            "metadata": metadata,
        })
        return cache_id

    def search(self, embedding: list[float], metadata_filter: dict, limit: int) -> list[SemanticCacheHit]:
        hits: list[SemanticCacheHit] = []
        now = int(time.time())
        for entry in self.entries:
            metadata = entry["metadata"]
            if not _metadata_matches(metadata, metadata_filter):
                continue
            if metadata.get("expires_at", 0) <= now:
                continue
            similarity = _cosine_similarity(embedding, entry["embedding"])
            hits.append(SemanticCacheHit(
                answer=metadata["answer"],
                similarity=similarity,
                cache_key=metadata["cache_key"],
            ))

        hits.sort(key=lambda hit: hit.similarity, reverse=True)
        return hits[:limit]


class ChromaSemanticCacheStore:
    """基于 Chroma 的持久化语义缓存库。"""

    def __init__(self, embeddings, persist_directory: str, collection_name: str = "semantic_cache"):
        from langchain_chroma import Chroma

        self.vector_store = Chroma(
            collection_name=collection_name,
            embedding_function=embeddings,
            persist_directory=persist_directory,
        )

    def add(self, text: str, embedding: list[float], metadata: dict) -> str:
        from langchain_core.documents import Document

        cache_id = metadata.get("cache_key") or str(uuid.uuid4())
        self.vector_store.add_documents(
            [Document(page_content=text, metadata=metadata)],
            ids=[cache_id],
        )
        return cache_id

    def search(self, embedding: list[float], metadata_filter: dict, limit: int) -> list[SemanticCacheHit]:
        chroma_filter = build_chroma_where_filter(metadata_filter)
        try:
            docs = self.vector_store.similarity_search_by_vector_with_relevance_scores(
                embedding,
                k=limit,
                filter=chroma_filter,
            )
            return [
                SemanticCacheHit(
                    answer=doc.metadata["answer"],
                    similarity=float(score),
                    cache_key=doc.metadata["cache_key"],
                )
                for doc, score in docs
                if doc.metadata.get("expires_at", 0) > int(time.time())
            ]
        except Exception as e:
            logger.warning(f"[semantic_cache] Chroma 打分查询失败，跳过语义复用: {e}")
            return []


class SemanticCacheService:
    def __init__(
        self,
        embeddings,
        store: SemanticCacheStore,
        similarity_threshold: float = 0.92,
        prompt_version: str = "v1",
        model_name: str = "default",
        search_limit: int = 3,
        cache_guard=None,
    ):
        self.embeddings = embeddings
        self.store = store
        self.similarity_threshold = similarity_threshold
        self.prompt_version = prompt_version
        self.model_name = model_name
        self.search_limit = search_limit
        self.cache_guard = cache_guard

    def _get_guard(self):
        return self.cache_guard or get_cache_guard()

    def lookup(self, query: str, intent: str = "qa", context: dict | None = None) -> CachedAnswer | None:
        decision = decide_cache_policy(query, intent=intent, context=context)
        if not decision.semantic_cache:
            _semantic_stats["bypasses"] += 1
            record_cache_event(layer="semantic", event="bypass", source=decision.reason)
            return None

        normalized = normalize_query(query)
        exact_key = self._exact_key(normalized, decision.scope, context)
        exact_hit = self._lookup_exact(exact_key)
        if exact_hit:
            _semantic_stats["exact_hits"] += 1
            record_cache_event(layer="semantic", event="hit", source="exact")
            return CachedAnswer(answer=exact_hit, source="exact", similarity=1.0, cache_key=exact_key)

        guard = self._get_guard()
        if guard.has_null_marker(exact_key):
            _semantic_stats["null_hits"] += 1
            record_cache_event(layer="semantic", event="null_hit", source="redis")
            return None

        embedding = self.embeddings.embed_query(normalized)
        metadata_filter = self._metadata_filter(intent, decision.scope)
        hits = self.store.search(embedding, metadata_filter, self.search_limit)
        if not hits:
            _semantic_stats["misses"] += 1
            guard.store_null_marker(exact_key)
            _semantic_stats["null_stores"] += 1
            record_cache_event(layer="semantic", event="miss", source="vector")
            return None

        best = hits[0]
        if best.similarity < self.similarity_threshold:
            _semantic_stats["misses"] += 1
            guard.store_null_marker(exact_key)
            _semantic_stats["null_stores"] += 1
            record_cache_event(layer="semantic", event="miss", source="threshold")
            return None

        self._store_exact(exact_key, best.answer, decision.ttl_seconds)
        guard.clear_null_marker(exact_key)
        _semantic_stats["semantic_hits"] += 1
        record_cache_event(layer="semantic", event="hit", source="semantic")
        logger.info(f"[semantic_cache] 命中 similarity={best.similarity:.3f}")
        return CachedAnswer(
            answer=best.answer,
            source="semantic",
            similarity=round(best.similarity, 4),
            cache_key=best.cache_key,
        )

    def store_answer(self, query: str, answer: str, intent: str = "qa", context: dict | None = None) -> str | None:
        if not answer.strip():
            return None

        decision = decide_cache_policy(query, intent=intent, context=context)
        if not decision.semantic_cache:
            record_cache_event(layer="semantic", event="store_skipped", source=decision.reason)
            return None

        normalized = normalize_query(query)
        exact_key = self._exact_key(normalized, decision.scope, context)
        metadata = {
            "answer": answer,
            "cache_key": exact_key,
            "intent": intent,
            "scope": decision.scope,
            "model_name": self.model_name,
            "prompt_version": self.prompt_version,
            "created_at": int(time.time()),
            "expires_at": int(time.time()) + decision.ttl_seconds,
            "reason": decision.reason,
        }
        embedding = self.embeddings.embed_query(normalized)
        self._store_exact(exact_key, answer, decision.ttl_seconds)
        self._get_guard().clear_null_marker(exact_key)
        _semantic_stats["stores"] += 1
        record_cache_event(layer="semantic", event="store", source="vector")
        return self.store.add(normalized, embedding, metadata)

    def _metadata_filter(self, intent: str, scope: str) -> dict:
        return {
            "intent": intent,
            "scope": scope,
            "model_name": self.model_name,
            "prompt_version": self.prompt_version,
        }

    def _exact_key(self, normalized_query: str, scope: str, context: dict | None) -> str:
        context = context or {}
        scope_value = ""
        if scope == "user":
            scope_value = str(context.get("user_id", "anonymous"))
        elif scope == "session":
            scope_value = str(context.get("thread_id", "default"))
        raw = json.dumps({
            "query": normalized_query,
            "scope": scope,
            "scope_value": scope_value,
            "model": self.model_name,
            "prompt_version": self.prompt_version,
        }, ensure_ascii=False, sort_keys=True)
        digest = hashlib.md5(raw.encode("utf-8")).hexdigest()
        return f"semantic:exact:{digest}"

    @staticmethod
    def _lookup_exact(key: str) -> str | None:
        try:
            from cache.redis_client import get_redis
            r = get_redis()
        except Exception:
            return None
        if not r:
            return None
        try:
            return r.get(key)
        except Exception:
            return None

    @staticmethod
    def _store_exact(key: str, answer: str, ttl_seconds: int) -> None:
        try:
            from cache.redis_client import get_redis
            r = get_redis()
        except Exception:
            return
        if not r:
            return
        try:
            r.setex(key, add_ttl_jitter(ttl_seconds), answer)
        except Exception:
            pass

    def build_exact_key_for_query(self, query: str, intent: str = "qa", context: dict | None = None) -> str | None:
        decision = decide_cache_policy(query, intent=intent, context=context)
        if not decision.semantic_cache:
            return None
        normalized = normalize_query(query)
        return self._exact_key(normalized, decision.scope, context)


def _metadata_matches(metadata: dict, expected: dict) -> bool:
    return all(metadata.get(key) == value for key, value in expected.items())


def build_chroma_where_filter(metadata_filter: dict) -> dict:
    """Chroma where filters require one top-level operator when matching multiple fields."""
    if len(metadata_filter) <= 1:
        return metadata_filter
    return {"$and": [{key: value} for key, value in metadata_filter.items()]}


def _cosine_similarity(left: list[float], right: list[float]) -> float:
    dot = sum(a * b for a, b in zip(left, right))
    left_norm = math.sqrt(sum(a * a for a in left))
    right_norm = math.sqrt(sum(b * b for b in right))
    if not left_norm or not right_norm:
        return 0.0
    return dot / (left_norm * right_norm)


_semantic_cache_service: SemanticCacheService | None = None


def get_semantic_cache_service() -> SemanticCacheService:
    global _semantic_cache_service
    if _semantic_cache_service is None:
        from model.factory import embed_model
        from utils.config_handler import chroma_conf, rag_conf
        from utils.path_tool import get_abs_path

        store = ChromaSemanticCacheStore(
            embeddings=embed_model,
            persist_directory=get_abs_path(chroma_conf["persist_directory"]),
            collection_name="semantic_cache",
        )
        _semantic_cache_service = SemanticCacheService(
            embeddings=embed_model,
            store=store,
            model_name=rag_conf.get("chat_model_name", "default"),
            prompt_version=rag_conf.get("prompt_version", "v1"),
        )
    return _semantic_cache_service
