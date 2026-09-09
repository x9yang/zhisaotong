from cache.cache_policy import CacheDecision, decide_cache_policy
from cache.query_normalizer import normalize_query


def test_normalize_query_removes_common_format_noise():
    assert normalize_query(" 深圳，天气怎么样？ ") == normalize_query("深圳天气怎么样")
    assert normalize_query("ROBOROCK 维护 保养！") == normalize_query("roborock维护保养")


def test_policy_allows_semantic_cache_for_stable_robot_faq():
    decision = decide_cache_policy("扫地机器人边刷多久换一次", intent="qa", context={})

    assert decision == CacheDecision(
        exact_cache=True,
        semantic_cache=True,
        scope="global",
        ttl_seconds=86400,
        reason="stable_qa",
    )


def test_policy_disables_semantic_cache_for_realtime_question():
    decision = decide_cache_policy("今天深圳天气怎么样", intent="qa", context={})

    assert decision.exact_cache is True
    assert decision.semantic_cache is False
    assert decision.scope == "realtime"
    assert decision.ttl_seconds == 300
    assert decision.reason == "realtime"


def test_policy_disables_semantic_cache_for_generic_greeting():
    decision = decide_cache_policy("你好", intent="qa", context={})

    assert decision.exact_cache is True
    assert decision.semantic_cache is False
    assert decision.scope == "global"
    assert decision.reason == "generic_greeting"


def test_policy_disables_semantic_cache_for_broad_topic_title():
    decision = decide_cache_policy("日常使用与清洁技巧", intent="qa", context={})

    assert decision.exact_cache is True
    assert decision.semantic_cache is False
    assert decision.scope == "global"
    assert decision.reason == "broad_topic"


def test_policy_isolates_private_or_contextual_questions_by_user_or_session():
    private_decision = decide_cache_policy("帮我生成我的使用报告", intent="report", context={"user_id": "7"})
    context_decision = decide_cache_policy("刚才那个问题继续说", intent="qa", context={"thread_id": "abc"})

    assert private_decision.semantic_cache is False
    assert private_decision.scope == "user"
    assert private_decision.ttl_seconds == 3600
    assert private_decision.reason == "user_private"

    assert context_decision.semantic_cache is False
    assert context_decision.scope == "session"
    assert context_decision.ttl_seconds == 1800
    assert context_decision.reason == "contextual"
