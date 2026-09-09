import asyncio
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from starlette.requests import Request

import api.chat as chat_module
from api.chat import ChatRequest
from cache.rate_limiter import RateLimitExceeded


class FakeChatService:
    def __init__(self, error=None):
        self.error = error
        self.calls = []

    def prepare_stream(self, message, image_base64, thread_id, user_id, disconnected=None):
        self.calls.append((message, image_base64, thread_id, user_id, disconnected))
        if self.error:
            raise self.error

        async def events():
            yield 'data: {"content": "ok"}\n\n'
            yield "data: [DONE]\n\n"

        return events()


class LegacyFakeAgent:
    def execute_stream(self, prompt, context, thread_id):
        yield "legacy"


def _isolate_legacy_route(monkeypatch):
    monkeypatch.setattr(chat_module, "check_rate_limit", lambda user_id: True, raising=False)
    monkeypatch.setattr(chat_module, "_get_agent", lambda: LegacyFakeAgent(), raising=False)
    monkeypatch.setattr(
        chat_module,
        "decide_cache_policy",
        lambda *args, **kwargs: SimpleNamespace(
            exact_cache=False,
            semantic_cache=False,
            scope="global",
            ttl_seconds=0,
            reason="disabled",
        ),
        raising=False,
    )
    monkeypatch.setattr(chat_module, "emit_event", lambda *args, **kwargs: None, raising=False)
    monkeypatch.setattr(chat_module, "record_cache_event", lambda *args, **kwargs: None, raising=False)


def _request():
    return Request({"type": "http", "method": "POST", "path": "/api/chat/stream", "headers": []})


def test_chat_route_delegates_and_preserves_streaming_response(monkeypatch):
    fake = FakeChatService()
    monkeypatch.setattr(chat_module, "_chat_service", fake, raising=False)
    _isolate_legacy_route(monkeypatch)

    response = asyncio.run(
        chat_module.chat_stream(
            ChatRequest(message="你好", image_base64=None, thread_id="thread-1"),
            request=_request(),
            user={"id": 42},
        )
    )

    assert fake.calls[0][:4] == ("你好", None, "thread-1", "42")
    assert fake.calls[0][4].__self__.__class__ is Request
    assert fake.calls[0][4].__name__ == "is_disconnected"
    assert response.media_type == "text/event-stream"
    assert response.headers["cache-control"] == "no-cache"
    assert response.headers["x-accel-buffering"] == "no"


def test_chat_route_translates_rate_limit_error_to_http_429(monkeypatch):
    fake = FakeChatService(error=RateLimitExceeded("请求过于频繁"))
    monkeypatch.setattr(chat_module, "_chat_service", fake, raising=False)
    _isolate_legacy_route(monkeypatch)

    with pytest.raises(HTTPException) as captured:
        asyncio.run(
            chat_module.chat_stream(
                ChatRequest(message="你好"),
                request=_request(),
                user={"id": 42},
            )
        )

    assert captured.value.status_code == 429
    assert captured.value.detail == "请求过于频繁"
