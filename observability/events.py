"""Structured observability event logging."""

from __future__ import annotations

import json
from typing import Any

from utils.logger_handler import logger
from utils.log_format import preview_text


def emit_event(event: str, **fields: Any) -> None:
    """Emit a compact JSON event without raising into business code."""
    try:
        safe_fields = {}
        for key, value in fields.items():
            if key in {"message", "query", "answer", "content"}:
                safe_fields[key] = preview_text(value, 120)
            elif key in {"image_base64", "image_bytes", "api_key", "jwt", "token"}:
                safe_fields[key] = "<redacted>" if value else ""
            else:
                safe_fields[key] = value
        payload = {"event": event, **safe_fields}
        logger.info("[event] %s", json.dumps(payload, ensure_ascii=False, sort_keys=True))
    except Exception:
        return
