"""In-process metrics with Prometheus text rendering."""

from __future__ import annotations

import time
from copy import deepcopy
from threading import Lock

_lock = Lock()


def _empty_state() -> dict:
    return {
        "requests": {
            "total": 0,
            "by_status": {},
            "by_intent": {},
            "by_source": {},
            "by_labels": {},
            "latency_seconds_total": 0.0,
            "first_token_seconds_total": 0.0,
            "first_token_count": 0,
            "stream_chunks": 0,
        },
        "model": {
            "calls": 0,
            "by_model": {},
            "by_operation": {},
            "input_tokens": 0,
            "output_tokens": 0,
            "latency_seconds_total": 0.0,
        },
        "tools": {
            "calls": 0,
            "by_tool": {},
            "by_status": {},
            "latency_seconds_total": 0.0,
        },
        "rag": {
            "retrievals": 0,
            "docs": 0,
            "retrieval_latency_seconds_total": 0.0,
            "evidence_by_level": {},
            "evidence_score_total": 0.0,
        },
        "cache": {
            "events": {},
            "by_source": {},
        },
        "errors": {},
        "cost": {
            "model_total": 0.0,
            "cache_saved": 0.0,
        },
        "started_at": time.time(),
    }


_state = _empty_state()


def _inc(mapping: dict, key: str, amount: int | float = 1) -> None:
    mapping[key] = mapping.get(key, 0) + amount


def _round_money(value: float) -> float:
    return round(float(value or 0), 8)


def reset_observability_metrics() -> None:
    global _state
    with _lock:
        _state = _empty_state()


def record_chat_request(
    intent: str = "unknown",
    source: str = "unknown",
    status: str = "ok",
    latency_seconds: float = 0.0,
    first_token_seconds: float | None = None,
    chunks: int = 0,
) -> None:
    try:
        with _lock:
            req = _state["requests"]
            req["total"] += 1
            _inc(req["by_status"], status)
            _inc(req["by_intent"], intent)
            _inc(req["by_source"], source)
            _inc(req["by_labels"], f"{intent}|{source}|{status}")
            req["latency_seconds_total"] += max(0.0, float(latency_seconds or 0))
            req["stream_chunks"] += max(0, int(chunks or 0))
            if first_token_seconds is not None:
                req["first_token_seconds_total"] += max(0.0, float(first_token_seconds))
                req["first_token_count"] += 1
    except Exception:
        return


def record_model_usage(
    model: str = "unknown",
    operation: str = "unknown",
    status: str = "ok",
    latency_seconds: float = 0.0,
    input_tokens: int = 0,
    output_tokens: int = 0,
    cost: float = 0.0,
) -> None:
    try:
        with _lock:
            model_state = _state["model"]
            model_state["calls"] += 1
            _inc(model_state["by_model"], model)
            _inc(model_state["by_operation"], operation)
            _inc(model_state.setdefault("by_status", {}), status)
            model_state["input_tokens"] += max(0, int(input_tokens or 0))
            model_state["output_tokens"] += max(0, int(output_tokens or 0))
            model_state["latency_seconds_total"] += max(0.0, float(latency_seconds or 0))
            _state["cost"]["model_total"] = _round_money(_state["cost"]["model_total"] + float(cost or 0))
    except Exception:
        return


def record_tool_call(tool: str = "unknown", status: str = "ok", latency_seconds: float = 0.0) -> None:
    try:
        with _lock:
            tools = _state["tools"]
            tools["calls"] += 1
            _inc(tools["by_tool"], tool)
            _inc(tools["by_status"], status)
            tools["latency_seconds_total"] += max(0.0, float(latency_seconds or 0))
    except Exception:
        return


def record_rag_retrieval(docs_count: int = 0, latency_seconds: float = 0.0) -> None:
    try:
        with _lock:
            rag = _state["rag"]
            rag["retrievals"] += 1
            rag["docs"] += max(0, int(docs_count or 0))
            rag["retrieval_latency_seconds_total"] += max(0.0, float(latency_seconds or 0))
    except Exception:
        return


def record_rag_evidence(level: str = "unknown", score: float = 0.0) -> None:
    try:
        safe_level = level if level in {"high", "partial", "insufficient"} else "unknown"
        with _lock:
            rag = _state["rag"]
            _inc(rag["evidence_by_level"], safe_level)
            rag["evidence_score_total"] += max(0.0, min(1.0, float(score or 0.0)))
    except Exception:
        return


def record_cache_event(
    layer: str = "unknown",
    event: str = "unknown",
    source: str = "unknown",
    saved_cost: float = 0.0,
) -> None:
    try:
        with _lock:
            cache = _state["cache"]
            _inc(cache["events"], f"{layer}:{event}")
            _inc(cache["by_source"], source)
            _state["cost"]["cache_saved"] = _round_money(_state["cost"]["cache_saved"] + float(saved_cost or 0))
    except Exception:
        return


def record_error(component: str = "unknown", error_type: str = "unknown") -> None:
    try:
        with _lock:
            _inc(_state["errors"], f"{component}:{error_type}")
    except Exception:
        return


def get_observability_summary() -> dict:
    with _lock:
        snapshot = deepcopy(_state)
    snapshot["uptime_seconds"] = round(time.time() - snapshot["started_at"], 3)
    return snapshot


def _labels(**labels) -> str:
    safe = []
    for key, value in labels.items():
        safe_value = str(value).replace("\\", "\\\\").replace('"', '\\"')
        safe.append(f'{key}="{safe_value}"')
    return "{" + ",".join(safe) + "}" if safe else ""


def render_prometheus_metrics() -> str:
    summary = get_observability_summary()
    lines = [
        "# HELP agent_chat_requests_total Total chat requests.",
        "# TYPE agent_chat_requests_total counter",
    ]
    for key, count in summary["requests"].get("by_labels", {}).items():
        intent, source, status = key.split("|", 2)
        lines.append(f"agent_chat_requests_total{_labels(intent=intent, source=source, status=status)} {count}")

    lines.extend([
        "# HELP agent_model_calls_total Total model calls.",
        "# TYPE agent_model_calls_total counter",
    ])
    for model, count in summary["model"]["by_model"].items():
        lines.append(f"agent_model_calls_total{_labels(model=model)} {count}")

    lines.extend([
        "# HELP agent_model_tokens_total Estimated model tokens.",
        "# TYPE agent_model_tokens_total counter",
        f'agent_model_tokens_total{_labels(type="input")} {summary["model"]["input_tokens"]}',
        f'agent_model_tokens_total{_labels(type="output")} {summary["model"]["output_tokens"]}',
        "# HELP agent_model_cost_total Estimated model cost.",
        "# TYPE agent_model_cost_total counter",
        f'agent_model_cost_total {summary["cost"]["model_total"]}',
        "# HELP agent_cache_saved_cost_total Estimated cache saved cost.",
        "# TYPE agent_cache_saved_cost_total counter",
        f'agent_cache_saved_cost_total {summary["cost"]["cache_saved"]}',
        "# HELP agent_tool_calls_total Total tool calls.",
        "# TYPE agent_tool_calls_total counter",
    ])
    for tool, count in summary["tools"]["by_tool"].items():
        lines.append(f"agent_tool_calls_total{_labels(tool=tool)} {count}")

    lines.extend([
        "# HELP agent_rag_docs_total Total retrieved RAG documents.",
        "# TYPE agent_rag_docs_total counter",
        f'agent_rag_docs_total {summary["rag"]["docs"]}',
        "# HELP agent_rag_evidence_total Total RAG evidence assessments.",
        "# TYPE agent_rag_evidence_total counter",
        "# HELP agent_rag_evidence_score_total Total RAG evidence score.",
        "# TYPE agent_rag_evidence_score_total counter",
        f'agent_rag_evidence_score_total {summary["rag"]["evidence_score_total"]}',
        "# HELP agent_errors_total Total observed errors.",
        "# TYPE agent_errors_total counter",
    ])
    for level, count in summary["rag"]["evidence_by_level"].items():
        lines.append(f"agent_rag_evidence_total{_labels(level=level)} {count}")
    for key, count in summary["errors"].items():
        component, _, error_type = key.partition(":")
        lines.append(f"agent_errors_total{_labels(component=component, error_type=error_type)} {count}")
    return "\n".join(lines) + "\n"
