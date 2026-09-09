import json

import pytest


def _formatter_class():
    try:
        from api.services.sse_formatter import SSEFormatter
    except ModuleNotFoundError:
        pytest.fail("SSE formatter module is missing")
    return SSEFormatter


def _payload(event: str) -> dict:
    return json.loads(event.removeprefix("data: ").removesuffix("\n\n"))


def test_content_event_preserves_unicode_and_optional_cache_source():
    formatter = _formatter_class()

    plain = formatter.content("正在分析")
    cached = formatter.content("缓存答案", cache="semantic")

    assert plain == 'data: {"content": "正在分析"}\n\n'
    assert _payload(cached) == {"content": "缓存答案", "cache": "semantic"}


def test_error_and_done_events_match_existing_protocol():
    formatter = _formatter_class()

    assert _payload(formatter.error("模型不可用")) == {"error": "模型不可用"}
    assert formatter.done() == "data: [DONE]\n\n"
