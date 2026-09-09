from observability.metrics import (
    get_observability_summary,
    record_cache_event,
    record_chat_request,
    record_model_usage,
    render_prometheus_metrics,
    reset_observability_metrics,
)


def test_metrics_summary_records_chat_and_model_usage():
    reset_observability_metrics()

    record_chat_request(
        intent="qa",
        source="model",
        status="ok",
        latency_seconds=1.25,
        first_token_seconds=0.2,
        chunks=3,
    )
    record_model_usage(
        model="mimo-v2.5-pro",
        operation="agent_reasoning",
        status="ok",
        latency_seconds=0.5,
        input_tokens=10,
        output_tokens=20,
        cost=0.03,
    )

    summary = get_observability_summary()

    assert summary["requests"]["total"] == 1
    assert summary["requests"]["by_status"]["ok"] == 1
    assert summary["requests"]["stream_chunks"] == 3
    assert summary["model"]["calls"] == 1
    assert summary["model"]["input_tokens"] == 10
    assert summary["model"]["output_tokens"] == 20
    assert summary["cost"]["model_total"] == 0.03


def test_cache_event_records_saving():
    reset_observability_metrics()

    record_cache_event(layer="semantic", event="hit", source="semantic", saved_cost=0.05)

    summary = get_observability_summary()

    assert summary["cache"]["events"]["semantic:hit"] == 1
    assert summary["cost"]["cache_saved"] == 0.05


def test_tool_and_rag_metrics_are_recorded():
    from observability.metrics import record_rag_retrieval, record_tool_call

    reset_observability_metrics()

    record_tool_call(tool="rag_summarize", status="ok", latency_seconds=0.25)
    record_rag_retrieval(docs_count=3, latency_seconds=0.1)

    summary = get_observability_summary()

    assert summary["tools"]["calls"] == 1
    assert summary["tools"]["by_tool"]["rag_summarize"] == 1
    assert summary["rag"]["retrievals"] == 1
    assert summary["rag"]["docs"] == 3


def test_prometheus_render_contains_agent_metrics():
    reset_observability_metrics()
    record_chat_request(intent="qa", source="cache", status="ok", latency_seconds=0.1)

    text = render_prometheus_metrics()

    assert "agent_chat_requests_total" in text
    assert 'intent="qa"' in text
    assert 'source="cache"' in text
    assert 'status="ok"' in text


def test_rag_evidence_metrics_track_level_and_score():
    from observability.metrics import record_rag_evidence

    reset_observability_metrics()
    record_rag_evidence("high", 0.8)
    record_rag_evidence("insufficient", 0.0)

    summary = get_observability_summary()

    assert summary["rag"]["evidence_by_level"] == {"high": 1, "insufficient": 1}
    assert summary["rag"]["evidence_score_total"] == 0.8
    assert 'agent_rag_evidence_total{level="high"} 1' in render_prometheus_metrics()
