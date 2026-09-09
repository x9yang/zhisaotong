"""Helpers for extracting safe, low-cardinality observability context."""

from __future__ import annotations

from collections.abc import Mapping


def get_context_value(context: Mapping | None, key: str, default: str = "unknown") -> str:
    value = (context or {}).get(key, default)
    if value in (None, ""):
        return default
    return str(value)


def request_dimensions(context: Mapping | None, **overrides) -> dict:
    """Return common dimensions for logs/spans without raw user content."""
    dims = {
        "request_id": get_context_value(context, "request_id"),
        "user_id": get_context_value(context, "user_id"),
        "thread_id": get_context_value(context, "thread_id"),
        "intent": get_context_value(context, "intent", "unknown"),
        "agent": get_context_value(context, "agent", "unknown"),
        "cache_scope": get_context_value(context, "cache_scope", "unknown"),
    }
    for key, value in overrides.items():
        dims[key] = "unknown" if value in (None, "") else str(value)
    return dims
