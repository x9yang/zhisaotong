from __future__ import annotations

import argparse
import json
import os
import sys
import time
from dataclasses import dataclass

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

import utils.ssl_patch  # noqa: F401

from langchain_core.messages import HumanMessage

from cache.embedding_cache import _emb_stats
from cache.semantic_cache import ChromaSemanticCacheStore, SemanticCacheHit, SemanticCacheService, _semantic_stats
from model.factory import chat_model, embed_model
from utils.config_handler import rag_conf
from utils.path_tool import get_abs_path


REPEAT_QUESTION = "扫地机器人边刷多久换一次？"
SYNONYM_QUESTIONS = [
    "边刷一般多长时间需要更换？",
    "扫地机边刷多久要换新的？",
    "机器人侧刷什么时候更换比较合适？",
    "边刷使用几个月需要替换？",
    "扫地机器人边刷的更换周期是多久？",
    "家用扫地机边刷多久换一次合适？",
    "侧刷大概多久需要换？",
    "边刷磨损到什么程度该换？",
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


@dataclass
class RunResult:
    total_requests: int
    total_time_seconds: float
    avg_time_seconds: float
    llm_calls: int
    embedding_api_misses: int
    embedding_cache_hits: int
    semantic_stats: dict


class CompatibleChromaSemanticCacheStore(ChromaSemanticCacheStore):
    @staticmethod
    def _distance_to_similarity(score: float) -> float:
        if 0 <= score <= 1:
            return 1 - score
        return 1 / (1 + max(score, 0))

    def search(self, embedding: list[float], metadata_filter: dict, limit: int) -> list[SemanticCacheHit]:
        where = {"$and": [{key: value} for key, value in metadata_filter.items()]}
        try:
            docs = self.vector_store.similarity_search_by_vector_with_relevance_scores(
                embedding,
                k=limit,
                filter=where,
            )
            return [
                SemanticCacheHit(
                    answer=doc.metadata["answer"],
                    similarity=self._distance_to_similarity(float(score)),
                    cache_key=doc.metadata["cache_key"],
                )
                for doc, score in docs
                if doc.metadata.get("expires_at", 0) > int(time.time())
            ]
        except Exception:
            docs = self.vector_store.similarity_search_by_vector(
                embedding,
                k=limit,
                filter=where,
            )
            return [
                SemanticCacheHit(
                    answer=doc.metadata["answer"],
                    similarity=1.0,
                    cache_key=doc.metadata["cache_key"],
                )
                for doc in docs
                if doc.metadata.get("expires_at", 0) > int(time.time())
            ]


def build_queries(repeat_count: int, synonym_count: int) -> list[str]:
    return [REPEAT_QUESTION for _ in range(repeat_count)] + SYNONYM_QUESTIONS[:synonym_count]


def reset_stats() -> None:
    for key in _semantic_stats:
        _semantic_stats[key] = 0
    for key in _emb_stats:
        _emb_stats[key] = 0


def real_llm_answer(query: str) -> str:
    prompt = (
        "你是扫地机器人客服助手。请用一句话回答用户问题，控制在 40 字以内。\n"
        f"用户问题：{query}"
    )
    base_chat = getattr(chat_model, "model", chat_model)
    response = base_chat.invoke([HumanMessage(content=prompt)])
    return getattr(response, "content", str(response)).strip()


def run_without_cache(queries: list[str]) -> RunResult:
    reset_stats()
    llm_calls = 0
    started = time.perf_counter()
    for query in queries:
        real_llm_answer(query)
        llm_calls += 1
    total_time = time.perf_counter() - started
    return RunResult(
        total_requests=len(queries),
        total_time_seconds=total_time,
        avg_time_seconds=total_time / len(queries),
        llm_calls=llm_calls,
        embedding_api_misses=_emb_stats["misses"],
        embedding_cache_hits=_emb_stats["hits"],
        semantic_stats=dict(_semantic_stats),
    )


def run_with_cache(queries: list[str], run_id: str) -> RunResult:
    reset_stats()
    service = SemanticCacheService(
        embeddings=embed_model,
        store=CompatibleChromaSemanticCacheStore(
            embeddings=embed_model,
            persist_directory=get_abs_path("data/chroma_cache_benchmark"),
            collection_name=f"semantic_cache_benchmark_{run_id}",
        ),
        similarity_threshold=0.90,
        prompt_version=f"benchmark-real-{run_id}",
        model_name=rag_conf.get("chat_model_name", "default"),
    )
    llm_calls = 0
    started = time.perf_counter()
    for query in queries:
        hit = service.lookup(query, intent="qa", context={})
        if hit:
            continue
        answer = real_llm_answer(query)
        llm_calls += 1
        service.store_answer(query, answer, intent="qa", context={})
    total_time = time.perf_counter() - started
    return RunResult(
        total_requests=len(queries),
        total_time_seconds=total_time,
        avg_time_seconds=total_time / len(queries),
        llm_calls=llm_calls,
        embedding_api_misses=_emb_stats["misses"],
        embedding_cache_hits=_emb_stats["hits"],
        semantic_stats=dict(_semantic_stats),
    )


def pct_reduction(before: int | float, after: int | float) -> float:
    if before == 0:
        return 0.0
    return (before - after) / before * 100


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeats", type=int, default=100)
    parser.add_argument("--synonyms", type=int, default=50)
    parser.add_argument("--run-id", default=str(int(time.time())))
    args = parser.parse_args()
    if args.repeats < 1:
        raise ValueError("--repeats must be >= 1")
    if not 0 <= args.synonyms <= len(SYNONYM_QUESTIONS):
        raise ValueError(f"--synonyms must be between 0 and {len(SYNONYM_QUESTIONS)}")

    queries = build_queries(args.repeats, args.synonyms)
    no_cache = run_without_cache(queries)
    with_cache = run_with_cache(queries, args.run_id)

    output = {
        "test_set": {
            "repeat_questions": args.repeats,
            "synonym_rewrites": args.synonyms,
            "total_requests": len(queries),
            "run_id": args.run_id,
            "mode": "real_online_llm_embedding_redis_chroma",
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
            if with_cache.avg_time_seconds
            else None,
        },
    }
    print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
