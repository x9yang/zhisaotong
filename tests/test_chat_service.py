import asyncio
import importlib
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from api.services.image_upload_service import ImageUploadService


def _chat_module():
    try:
        return importlib.import_module("api.services.chat_service")
    except ModuleNotFoundError:
        pytest.fail("Chat service module is missing")


class FakeAgent:
    def __init__(self, chunks=None, error=None):
        self.chunks = chunks or []
        self.error = error
        self.calls = []

    def execute_stream(self, prompt, context, thread_id):
        self.calls.append((prompt, context, thread_id))
        if self.error:
            raise self.error
        yield from self.chunks


class FakeSemanticCache:
    def __init__(self, hit=None):
        self.hit = hit
        self.stored = []

    def lookup(self, query, intent, context):
        return self.hit

    def build_exact_key_for_query(self, query, intent, context):
        return "semantic:exact:test"

    def store_answer(self, query, answer, intent, context):
        self.stored.append((query, answer, intent, context))
        return "semantic:exact:stored"


class FakeCacheGuard:
    def __init__(self):
        self.acquired = []
        self.released = []

    def acquire_lock(self, key):
        self.acquired.append(key)
        return "lock-token"

    def wait_for_exact_answer(self, key):
        return None

    def release_lock(self, key, token):
        self.released.append((key, token))


async def _collect(events):
    return [event async for event in events]


def _policy():
    return SimpleNamespace(
        exact_cache=True,
        semantic_cache=True,
        scope="global",
        ttl_seconds=3600,
        reason="stable_qa",
    )


@contextmanager
def _noop_span(*args, **kwargs):
    yield SimpleNamespace()


def _silence_observability(monkeypatch, chat_module):
    for name in ("emit_event", "record_cache_event", "record_chat_request", "record_error"):
        monkeypatch.setattr(chat_module, name, lambda *args, **kwargs: None)
    monkeypatch.setattr(chat_module, "start_span", _noop_span)


def test_infer_cache_intent_preserves_existing_rules():
    chat_module = _chat_module()

    assert chat_module.infer_cache_intent("生成本月使用报告", has_image=False) == "report"
    assert chat_module.infer_cache_intent("查看使用记录", has_image=False) == "report"
    assert chat_module.infer_cache_intent("如何清理边刷", has_image=False) == "qa"
    assert chat_module.infer_cache_intent("分析故障", has_image=True) == "image"


def test_chat_request_context_builds_image_prompt_and_retains_request_dimensions():
    chat_module = _chat_module()

    request = chat_module.ChatRequestContext.create(
        "检查图片",
        b"image",
        "7",
        "thread-1",
        "request-1",
    )

    assert request.prompt.endswith("[用户上传了一张故障图片，请调用 analyze_robot_image 工具分析]")
    assert request.context["user_id"] == "7"
    assert request.intent == "image"


def test_cache_hit_streams_cached_answer_in_multiple_sse_events_without_calling_agent(monkeypatch, tmp_path):
    chat_module = _chat_module()
    _silence_observability(monkeypatch, chat_module)
    monkeypatch.setattr(chat_module, "decide_cache_policy", lambda *args, **kwargs: _policy())
    monkeypatch.setattr(chat_module, "estimate_cache_saving", lambda **kwargs: SimpleNamespace(cost=0))
    hit = SimpleNamespace(
        answer="这是一个命中缓存后仍要分段展示的回答。",
        source="semantic",
        similarity=0.98,
        cache_key="semantic:exact:test",
    )
    cache = FakeSemanticCache(hit=hit)
    agent = FakeAgent(["不应调用"])
    service = chat_module.ChatService(
        agent_factory=lambda: agent,
        semantic_cache_factory=lambda: cache,
        image_service=ImageUploadService(tmp_path / "upload.bin"),
        rate_limit_checker=lambda user_id: True,
    )

    events = asyncio.run(_collect(service.prepare_stream("边刷多久更换", None, "thread-1", "7")))

    content_events = [event for event in events if '"content"' in event]
    assert len(content_events) > 1
    assert all('"cache": "semantic"' in event for event in content_events)
    assert "".join(
        event.split('"content": "', 1)[1].split('"', 1)[0]
        for event in content_events
    ) == "这是一个命中缓存后仍要分段展示的回答。"
    assert events[-1] == "data: [DONE]\n\n"
    assert agent.calls == []


def test_cache_hit_disconnect_after_content_suppresses_done(monkeypatch, tmp_path):
    chat_module = _chat_module()
    _silence_observability(monkeypatch, chat_module)
    monkeypatch.setattr(chat_module, "decide_cache_policy", lambda *args, **kwargs: _policy())
    monkeypatch.setattr(chat_module, "estimate_cache_saving", lambda **kwargs: SimpleNamespace(cost=0))
    hit = SimpleNamespace(
        answer="缓存答案",
        source="semantic",
        similarity=0.98,
        cache_key="semantic:exact:test",
    )
    service = chat_module.ChatService(
        agent_factory=lambda: FakeAgent(["不应调用"]),
        semantic_cache_factory=lambda: FakeSemanticCache(hit=hit),
        image_service=ImageUploadService(tmp_path / "upload.bin"),
        rate_limit_checker=lambda user_id: True,
    )
    states = iter((False, False, True))

    async def disconnected():
        return next(states)

    events = asyncio.run(
        _collect(service.prepare_stream("边刷多久更换", None, "thread-hit", "7", disconnected))
    )

    assert events == ['data: {"content": "缓存答案", "cache": "semantic"}\n\n']


def test_cache_miss_streams_agent_and_stores_complete_answer(monkeypatch, tmp_path):
    chat_module = _chat_module()
    _silence_observability(monkeypatch, chat_module)
    monkeypatch.setattr(chat_module, "decide_cache_policy", lambda *args, **kwargs: _policy())
    cache = FakeSemanticCache()
    agent = FakeAgent(["第一段", "第二段"])
    service = chat_module.ChatService(
        agent_factory=lambda: agent,
        semantic_cache_factory=lambda: cache,
        image_service=ImageUploadService(tmp_path / "upload.bin"),
        rate_limit_checker=lambda user_id: True,
        cache_guard_factory=lambda: None,
    )

    events = asyncio.run(_collect(service.prepare_stream("边刷多久更换", None, "thread-2", "8")))

    assert events == [
        'data: {"content": "第一段"}\n\n',
        'data: {"content": "第二段"}\n\n',
        "data: [DONE]\n\n",
    ]
    assert cache.stored[0][0:3] == ("边刷多久更换", "第一段第二段", "qa")
    assert agent.calls[0][2] == "thread-2"


def test_agent_failure_returns_error_then_done(monkeypatch, tmp_path):
    chat_module = _chat_module()
    _silence_observability(monkeypatch, chat_module)
    monkeypatch.setattr(chat_module, "decide_cache_policy", lambda *args, **kwargs: _policy())
    cache = FakeSemanticCache()
    guard = FakeCacheGuard()
    service = chat_module.ChatService(
        agent_factory=lambda: FakeAgent(error=RuntimeError("模型不可用")),
        semantic_cache_factory=lambda: cache,
        cache_guard_factory=lambda: guard,
        image_service=ImageUploadService(tmp_path / "upload.bin"),
        rate_limit_checker=lambda user_id: True,
    )

    events = asyncio.run(_collect(service.prepare_stream("你好", None, "thread-3", "9")))

    assert events == [
        'data: {"error": "模型不可用"}\n\n',
        "data: [DONE]\n\n",
    ]
    assert cache.stored == []
    assert guard.released == [("semantic:exact:test", "lock-token")]


def test_disconnect_before_cache_lock_stops_stream_without_caching(monkeypatch, tmp_path):
    chat_module = _chat_module()
    _silence_observability(monkeypatch, chat_module)
    monkeypatch.setattr(chat_module, "decide_cache_policy", lambda *args, **kwargs: _policy())
    cache = FakeSemanticCache()
    guard = FakeCacheGuard()
    service = chat_module.ChatService(
        agent_factory=lambda: FakeAgent(["不应调用"]),
        semantic_cache_factory=lambda: cache,
        cache_guard_factory=lambda: guard,
        image_service=ImageUploadService(tmp_path / "upload.bin"),
        rate_limit_checker=lambda user_id: True,
    )

    async def disconnected():
        return True

    events = asyncio.run(
        _collect(service.prepare_stream("边刷多久更换", None, "thread-4", "10", disconnected))
    )

    assert events == []
    assert guard.acquired == []
    assert cache.stored == []


def test_disconnect_between_chunks_releases_lock_without_done_or_cache(monkeypatch, tmp_path):
    chat_module = _chat_module()
    _silence_observability(monkeypatch, chat_module)
    monkeypatch.setattr(chat_module, "decide_cache_policy", lambda *args, **kwargs: _policy())
    cache = FakeSemanticCache()
    guard = FakeCacheGuard()
    service = chat_module.ChatService(
        agent_factory=lambda: FakeAgent(["第一段", "第二段"]),
        semantic_cache_factory=lambda: cache,
        cache_guard_factory=lambda: guard,
        image_service=ImageUploadService(tmp_path / "upload.bin"),
        rate_limit_checker=lambda user_id: True,
    )
    states = iter((False, False, True))

    async def disconnected():
        return next(states)

    events = asyncio.run(
        _collect(service.prepare_stream("边刷多久更换", None, "thread-5", "11", disconnected))
    )

    assert events == ['data: {"content": "第一段"}\n\n']
    assert cache.stored == []
    assert guard.released == [("semantic:exact:test", "lock-token")]


def test_task_cancellation_releases_lock_without_caching(monkeypatch, tmp_path):
    chat_module = _chat_module()
    _silence_observability(monkeypatch, chat_module)
    monkeypatch.setattr(chat_module, "decide_cache_policy", lambda *args, **kwargs: _policy())
    cache = FakeSemanticCache()
    guard = FakeCacheGuard()
    service = chat_module.ChatService(
        agent_factory=lambda: FakeAgent(["第一段", "第二段"]),
        semantic_cache_factory=lambda: cache,
        cache_guard_factory=lambda: guard,
        image_service=ImageUploadService(tmp_path / "upload.bin"),
        rate_limit_checker=lambda user_id: True,
    )
    wait_for_cancel = asyncio.Event()
    calls = 0

    async def disconnected():
        nonlocal calls
        calls += 1
        if calls == 3:
            await wait_for_cancel.wait()
        return False

    async def cancel_after_first_chunk():
        events = service.prepare_stream("边刷多久更换", None, "thread-6", "12", disconnected)
        assert await anext(events) == 'data: {"content": "第一段"}\n\n'
        pending_chunk = asyncio.create_task(anext(events))
        await asyncio.sleep(0)
        pending_chunk.cancel()
        with pytest.raises(asyncio.CancelledError):
            await pending_chunk

    asyncio.run(cancel_after_first_chunk())

    assert cache.stored == []
    assert guard.released == [("semantic:exact:test", "lock-token")]
