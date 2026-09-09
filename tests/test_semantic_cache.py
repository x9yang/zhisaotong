from cache.semantic_cache import (
    CachedAnswer,
    ChromaSemanticCacheStore,
    InMemorySemanticCacheStore,
    SemanticCacheService,
    build_chroma_where_filter,
)


class FakeEmbeddings:
    def embed_query(self, text):
        if "边刷" in text:
            return [1.0, 0.0, 0.0]
        return [0.0, 1.0, 0.0]


class FakeGuard:
    def __init__(self):
        self.cleared = []

    def has_null_marker(self, exact_key):
        return False

    def store_null_marker(self, exact_key):
        pass

    def clear_null_marker(self, exact_key):
        self.cleared.append(exact_key)


class FakeDoc:
    def __init__(self, metadata):
        self.metadata = metadata


class ScorelessFallbackVectorStore:
    def similarity_search_by_vector_with_relevance_scores(self, embedding, k, filter):
        raise RuntimeError("relevance scores unavailable")

    def similarity_search_by_vector(self, embedding, k, filter):
        return [
            FakeDoc({
                "answer": "污染答案",
                "cache_key": "semantic:exact:polluted",
                "expires_at": 9999999999,
            })
        ]


def test_semantic_cache_reuses_similar_stable_question():
    store = InMemorySemanticCacheStore()
    service = SemanticCacheService(
        embeddings=FakeEmbeddings(),
        store=store,
        similarity_threshold=0.90,
        prompt_version="test-v1",
        model_name="test-model",
    )

    service.store_answer("扫地机器人边刷多久换一次？", "建议 3-6 个月更换一次。", intent="qa", context={})
    hit = service.lookup("边刷一般多长时间需要更换", intent="qa", context={})

    assert hit == CachedAnswer(
        answer="建议 3-6 个月更换一次。",
        source="semantic",
        similarity=1.0,
        cache_key=hit.cache_key,
    )


def test_semantic_cache_does_not_reuse_realtime_question():
    store = InMemorySemanticCacheStore()
    service = SemanticCacheService(
        embeddings=FakeEmbeddings(),
        store=store,
        similarity_threshold=0.90,
        prompt_version="test-v1",
        model_name="test-model",
    )

    service.store_answer("今天深圳天气怎么样", "晴，28 摄氏度。", intent="qa", context={})
    hit = service.lookup("深圳今天的天气如何", intent="qa", context={})

    assert hit is None
    assert store.entries == []


def test_semantic_cache_clears_null_marker_after_storing_answer():
    store = InMemorySemanticCacheStore()
    guard = FakeGuard()
    service = SemanticCacheService(
        embeddings=FakeEmbeddings(),
        store=store,
        similarity_threshold=0.90,
        prompt_version="test-v1",
        model_name="test-model",
        cache_guard=guard,
    )

    service.store_answer("扫地机器人边刷多久换一次？", "建议 3-6 个月更换一次。", intent="qa", context={})

    assert guard.cleared
    assert guard.cleared[0].startswith("semantic:exact:")


def test_chroma_metadata_filter_uses_single_operator_for_multiple_fields():
    metadata_filter = build_chroma_where_filter({
        "intent": "qa",
        "scope": "global",
        "model_name": "mimo-v2.5-pro",
        "prompt_version": "v1",
    })

    assert metadata_filter == {
        "$and": [
            {"intent": "qa"},
            {"scope": "global"},
            {"model_name": "mimo-v2.5-pro"},
            {"prompt_version": "v1"},
        ]
    }


def test_chroma_metadata_filter_keeps_single_field_plain():
    assert build_chroma_where_filter({"intent": "qa"}) == {"intent": "qa"}


def test_chroma_store_does_not_treat_scoreless_fallback_as_perfect_match():
    store = ChromaSemanticCacheStore.__new__(ChromaSemanticCacheStore)
    store.vector_store = ScorelessFallbackVectorStore()

    hits = store.search([0.0, 1.0, 0.0], {"intent": "qa"}, limit=1)

    assert hits == []
