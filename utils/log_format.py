"""Small helpers for concise, safe runtime logs."""

from __future__ import annotations

import re
import uuid
from collections.abc import Mapping


def new_request_id() -> str:
    return uuid.uuid4().hex[:8]


def preview_text(value, max_chars: int = 80) -> str:
    text = "" if value is None else str(value)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= max_chars:
        return text
    if max_chars <= 3:
        return "." * max_chars
    return text[:max_chars - 3] + "..."


def format_request_tag(context: Mapping | None) -> str:
    request_id = (context or {}).get("request_id") or "unknown"
    return f"[rid={request_id}]"


def preview_mapping(values: Mapping | None, max_value_chars: int = 80) -> str:
    if not values:
        return "{}"

    parts = []
    for key, value in values.items():
        if key in {"image_base64", "image_bytes"} and value:
            parts.append(f"{key}=<redacted>")
        else:
            parts.append(f"{key}={preview_text(value, max_value_chars)}")
    return "{" + ", ".join(parts) + "}"


def summarize_doc_sources(docs, max_items: int = 5) -> str:
    seen = []
    for doc in docs or []:
        metadata = getattr(doc, "metadata", {}) or {}
        source = metadata.get("source") or metadata.get("filepath") or "unknown"
        source_name = str(source).replace("\\", "/").rsplit("/", 1)[-1]
        category = metadata.get("category")
        label = f"{source_name}:{category}" if category else source_name
        if label not in seen:
            seen.append(label)
        if len(seen) >= max_items:
            break
    return ", ".join(seen) if seen else "none"
