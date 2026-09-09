from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys
import time
import types
from dataclasses import dataclass

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

fake_redis_module = types.ModuleType("cache.redis_client")
fake_redis_module._redis_client = None
fake_redis_module._redis_available = False
fake_redis_module.get_redis = lambda: fake_redis_module._redis_client if fake_redis_module._redis_available else None
sys.modules["cache.redis_client"] = fake_redis_module

from cache.cache_guard import CacheGuard
from cache.semantic_cache import InMemorySemanticCacheStore, SemanticCacheService, _semantic_stats
from utils.logger_handler import logger

logger.disabled = True


REPEAT_QUESTION = "扫地机器人边刷多久换一次？"
SYNONYM_QUESTIONS = [
    "边刷一般多长时间需要更换？",
    "扫地机边刷多久要换新的？",
    "机器人侧刷什么时候更换比较合适？",
    "边刷使用几个月需要替换？",
    "扫地机器人边刷的更换周期是多久？",
    "家用扫地机边刷多久换一次合适？",
    "侧刷大概多久需要换？",
    "边刷磨损到什么时间该换？",
    "扫地机器人侧边刷多久更换？",
    "扫地机小边刷几个月换一次？",
    "边刷消耗件多久换比较好？",
    "机器人边刷使用寿命一般多久？",
    "边刷多久不换会影响清扫？",
    "扫地机器人边刷多久算该换？",
    "侧刷换新的周期是多少？",
    "边刷需要定期更换吗，大概多久？",
    "扫地机边刷多久维护一次？",
    "边刷用久了多久应该替换？",
    "机器人侧刷正常多久换？",
    "边刷什么时候需要买新的？",
    "扫地机器人边刷更换频率是多少？",
    "边刷通常几个月更换一次？",
    "扫地机侧刷多久需要更新？",
    "边刷多久更换能保持清洁效果？",
    "机器人边刷该多久换一次？",
    "边刷的建议更换时间是多久？",
    "扫地机器人刷边的刷子多久换？",
    "侧边刷多久换一次比较合理？",
    "边刷耗材一般多久要换？",
    "扫地机边刷用多久要替换？",
    "机器人边刷多久会老化需要更换？",
    "边刷多久换不会影响清扫效率？",
    "扫地机器人边刷保养周期多久？",
    "边刷多久检查并更换？",
    "侧刷多久换才能保持吸尘效果？",
    "扫地机边角刷多久换一次？",
    "边角刷一般多久要更换？",
    "扫地机器人边角刷更换周期？",
    "边刷刷毛变形后多久该换？",
    "扫地机边刷建议多久买新配件？",
    "机器人边刷是三个月换一次吗？",
    "边刷半年换一次可以吗？",
    "扫地机器人边刷多久属于正常更换？",
    "边刷多久换比较省心？",
    "侧刷消耗快吗，一般多久换？",
    "扫地机边刷配件多久更换一次？",
    "机器人边刷维护周期是多少？",
    "边刷多久替换能减少漏扫？",
    "扫地机器人侧刷多久需要保养更换？",
    "边刷老化后多久要换新？",
]


class FakeRedis:
    def __init__(self):
        self.values = {}

    def get(self, key):
        item = self.values.get(key)
        if not item:
            return None
        expires_at = item.get("expires_at")
        if expires_at and expires_at <= time.time():
            self.values.pop(key, None)
            return None
        return item["value"]

    def set(self, key, value, nx=False, ex=None):
        if nx and self.get(key) is not None:
            return False
        self.values[key] = {
            "value": value,
            "expires_at": time.time() + ex if ex else None,
        }
        return True

    def setex(self, key, ttl, value):
        self.values[key] = {
            "value": value,
            "expires_at": time.time() + ttl if ttl else None,
        }
        return True

    def delete(self, key):
        self.values.pop(key, None)
        return 1


class FakeUnderlyingEmbeddings:
    def __init__(self, delay_seconds: float):
        self.delay_seconds = delay_seconds
        self.api_calls = 0

    def embed_query(self, text: str) -> list[float]:
        self.api_calls += 1
        if self.delay_seconds:
            time.sleep(self.delay_seconds)
        if any(word in text for word in ("边刷", "侧刷", "边角刷", "刷边")):
            return [1.0, 0.0, 0.0]
        return [0.0, 1.0, 0.0]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self.embed_query(text) for text in texts]


class RedisCachedEmbeddings:
    def __init__(self, underlying: FakeUnderlyingEmbeddings, redis_client: FakeRedis, ttl: int = 86400):
        self.underlying = underlying
        self.redis = redis_client
        self.ttl = ttl
        self.hits = 0
        self.misses = 0

    def _cache_key(self, text: str) -> str:
        return f"emb:{hashlib.md5(text.encode()).hexdigest()}"

    def embed_query(self, text: str) -> list[float]:
        cached = self.redis.get(self._cache_key(text))
        if cached:
            self.hits += 1
            return json.loads(cached)

        self.misses += 1
        result = self.underlying.embed_query(text)
        self.redis.setex(self._cache_key(text), self.ttl, json.dumps(result))
        return result


class FakeLLM:
    def __init__(self, delay_seconds: float):
        self.delay_seconds = delay_seconds
        self.calls = 0

    def answer(self, query: str) -> str:
        self.calls += 1
        if self.delay_seconds:
            time.sleep(self.delay_seconds)
        return "建议边刷每 3-6 个月更换一次，具体可根据磨损程度调整。"


@dataclass
class RunResult:
    total_requests: int
    total_time_seconds: float
    avg_time_seconds: float
    llm_calls: int
    embedding_api_calls: int
    semantic_stats: dict


def build_queries(synonym_count: int) -> list[str]:
    return [REPEAT_QUESTION for _ in range(100)] + SYNONYM_QUESTIONS[:synonym_count]


def reset_semantic_stats() -> None:
    for key in _semantic_stats:
        _semantic_stats[key] = 0


def run_without_cache(queries: list[str], llm_delay: float) -> RunResult:
    llm = FakeLLM(llm_delay)
    started = time.perf_counter()
    for query in queries:
        llm.answer(query)
    total_time = time.perf_counter() - started
    return RunResult(
        total_requests=len(queries),
        total_time_seconds=total_time,
        avg_time_seconds=total_time / len(queries),
        llm_calls=llm.calls,
        embedding_api_calls=0,
        semantic_stats={},
    )


def run_with_cache(queries: list[str], llm_delay: float, embedding_delay: float) -> RunResult:
    fake_redis = FakeRedis()
    fake_redis_module._redis_client = fake_redis
    fake_redis_module._redis_available = True
    reset_semantic_stats()

    underlying_embeddings = FakeUnderlyingEmbeddings(embedding_delay)
    embeddings = RedisCachedEmbeddings(underlying_embeddings, fake_redis)
    service = SemanticCacheService(
        embeddings=embeddings,
        store=InMemorySemanticCacheStore(),
        similarity_threshold=0.90,
        prompt_version="benchmark-v1",
        model_name="benchmark-model",
        cache_guard=CacheGuard(redis_client=fake_redis),
    )
    llm = FakeLLM(llm_delay)

    started = time.perf_counter()
    for query in queries:
        hit = service.lookup(query, intent="qa", context={})
        if hit:
            continue
        answer = llm.answer(query)
        service.store_answer(query, answer, intent="qa", context={})

    total_time = time.perf_counter() - started
    return RunResult(
        total_requests=len(queries),
        total_time_seconds=total_time,
        avg_time_seconds=total_time / len(queries),
        llm_calls=llm.calls,
        embedding_api_calls=underlying_embeddings.api_calls,
        semantic_stats=dict(_semantic_stats),
    )


def pct_reduction(before: int | float, after: int | float) -> float:
    if before == 0:
        return 0.0
    return (before - after) / before * 100


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--synonyms", type=int, default=50, choices=range(30, 51))
    parser.add_argument("--llm-delay", type=float, default=0.05)
    parser.add_argument("--embedding-delay", type=float, default=0.005)
    args = parser.parse_args()

    queries = build_queries(args.synonyms)
    no_cache = run_without_cache(queries, args.llm_delay)
    with_cache = run_with_cache(queries, args.llm_delay, args.embedding_delay)

    output = {
        "test_set": {
            "repeat_questions": 100,
            "synonym_rewrites": args.synonyms,
            "total_requests": len(queries),
            "llm_delay_seconds": args.llm_delay,
            "embedding_delay_seconds": args.embedding_delay,
        },
        "without_cache": no_cache.__dict__,
        "with_cache": with_cache.__dict__,
        "improvement": {
            "llm_call_reduction_percent": round(pct_reduction(no_cache.llm_calls, with_cache.llm_calls), 2),
            "avg_latency_reduction_percent": round(
                pct_reduction(no_cache.avg_time_seconds, with_cache.avg_time_seconds),
                2,
            ),
            "speedup": round(no_cache.avg_time_seconds / with_cache.avg_time_seconds, 2)
            if not math.isclose(with_cache.avg_time_seconds, 0.0)
            else None,
        },
    }
    print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
