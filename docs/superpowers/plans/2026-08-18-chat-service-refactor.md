# Chat Service Refactor Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Split the chat endpoint into a thin FastAPI route, an orchestration service, an image upload service, and an SSE formatter without changing observable behavior.

**Architecture:** `api/chat.py` remains the HTTP adapter. `ChatService` owns request preparation, cache coordination, agent streaming, observability, and cleanup; it delegates Base64 persistence to `ImageUploadService` and wire formatting to `SSEFormatter`. Characterization tests isolate Redis, Chroma, and model calls with fakes so the refactor can be verified offline.

**Tech Stack:** Python 3.10+, FastAPI, Pydantic, pytest, LangChain, Redis/Chroma adapters already present in the repository.

---

## File map

- Create `api/services/__init__.py`: marks the chat service package.
- Create `api/services/sse_formatter.py`: serializes content, error, and completion SSE events.
- Create `api/services/image_upload_service.py`: decodes optional Base64 input and preserves the current upload-file behavior.
- Create `api/services/chat_service.py`: owns the complete chat orchestration currently inside `api/chat.py`.
- Modify `api/chat.py`: retain request schema, authentication dependency, HTTP exception translation, and `StreamingResponse` construction only.
- Create `tests/test_sse_formatter.py`: lock down the existing SSE wire format.
- Create `tests/test_image_upload_service.py`: lock down optional input, decoding, and persistence.
- Create `tests/test_chat_service.py`: cover intent selection, cache hit, model stream, cache store, and stream failure.
- Create `tests/test_chat_route.py`: verify route delegation and HTTP response settings.

### Task 1: Extract the SSE formatter

**Files:**
- Create: `api/services/__init__.py`
- Create: `api/services/sse_formatter.py`
- Create: `tests/test_sse_formatter.py`

- [ ] **Step 1: Write failing formatter tests**

```python
import json

from api.services.sse_formatter import SSEFormatter


def _payload(event: str) -> dict:
    return json.loads(event.removeprefix("data: ").removesuffix("\n\n"))


def test_content_event_preserves_unicode_and_optional_cache_source():
    plain = SSEFormatter.content("正在分析")
    cached = SSEFormatter.content("缓存答案", cache="semantic")

    assert plain == 'data: {"content": "正在分析"}\n\n'
    assert _payload(cached) == {"content": "缓存答案", "cache": "semantic"}


def test_error_and_done_events_match_existing_protocol():
    assert _payload(SSEFormatter.error("模型不可用")) == {"error": "模型不可用"}
    assert SSEFormatter.done() == "data: [DONE]\n\n"
```

- [ ] **Step 2: Run the tests and verify the module is missing**

Run: `pytest tests/test_sse_formatter.py -v`

Expected: collection fails with `ModuleNotFoundError: No module named 'api.services'`.

- [ ] **Step 3: Add the package and minimal formatter implementation**

Create an empty `api/services/__init__.py`, then add:

```python
# api/services/sse_formatter.py
import json


class SSEFormatter:
    @staticmethod
    def content(content: str, cache: str | None = None) -> str:
        payload = {"content": content}
        if cache is not None:
            payload["cache"] = cache
        return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"

    @staticmethod
    def error(message: str) -> str:
        return f"data: {json.dumps({'error': message}, ensure_ascii=False)}\n\n"

    @staticmethod
    def done() -> str:
        return "data: [DONE]\n\n"
```

- [ ] **Step 4: Run the formatter tests**

Run: `pytest tests/test_sse_formatter.py -v`

Expected: 2 tests pass.

- [ ] **Step 5: Commit the formatter extraction**

```bash
git add api/services/__init__.py api/services/sse_formatter.py tests/test_sse_formatter.py
git commit -m "refactor: extract SSE formatter"
```

### Task 2: Extract image upload handling

**Files:**
- Create: `api/services/image_upload_service.py`
- Create: `tests/test_image_upload_service.py`

- [ ] **Step 1: Write failing image-service tests**

```python
import base64

from api.services.image_upload_service import ImageUploadService


def test_decode_and_store_returns_none_without_image(tmp_path):
    target = tmp_path / "upload.bin"
    service = ImageUploadService(target)

    assert service.decode_and_store(None) is None
    assert not target.exists()


def test_decode_and_store_writes_decoded_bytes(tmp_path):
    target = tmp_path / "upload.bin"
    service = ImageUploadService(target)
    encoded = base64.b64encode(b"robot-image").decode("ascii")

    result = service.decode_and_store(encoded)

    assert result == b"robot-image"
    assert target.read_bytes() == b"robot-image"
```

- [ ] **Step 2: Run the tests and verify the module is missing**

Run: `pytest tests/test_image_upload_service.py -v`

Expected: collection fails because `api.services.image_upload_service` does not exist.

- [ ] **Step 3: Implement the image service with the existing target path**

```python
# api/services/image_upload_service.py
import base64
from pathlib import Path

from utils.path_tool import get_abs_path


class ImageUploadService:
    def __init__(self, target_path: str | Path | None = None):
        self.target_path = Path(target_path or get_abs_path("data/_upload_image.bin"))

    def decode_and_store(self, image_base64: str | None) -> bytes | None:
        if not image_base64:
            return None
        image_bytes = base64.b64decode(image_base64)
        self.target_path.write_bytes(image_bytes)
        return image_bytes
```

- [ ] **Step 4: Run image and formatter tests**

Run: `pytest tests/test_image_upload_service.py tests/test_sse_formatter.py -v`

Expected: 4 tests pass.

- [ ] **Step 5: Commit the image extraction**

```bash
git add api/services/image_upload_service.py tests/test_image_upload_service.py
git commit -m "refactor: extract image upload service"
```

### Task 3: Extract ChatService with characterization tests

**Files:**
- Create: `api/services/chat_service.py`
- Create: `tests/test_chat_service.py`
- Reference: `api/chat.py`

- [ ] **Step 1: Write intent-characterization tests**

```python
from api.services.chat_service import infer_cache_intent


def test_infer_cache_intent_preserves_existing_rules():
    assert infer_cache_intent("生成本月使用报告", has_image=False) == "report"
    assert infer_cache_intent("查看使用记录", has_image=False) == "report"
    assert infer_cache_intent("如何清理边刷", has_image=False) == "qa"
    assert infer_cache_intent("分析故障", has_image=True) == "image"
```

- [ ] **Step 2: Write cache-hit and model-stream tests using fakes**

```python
from contextlib import contextmanager
from types import SimpleNamespace

import api.services.chat_service as chat_service_module
from api.services.chat_service import ChatService
from api.services.image_upload_service import ImageUploadService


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


def _silence_observability(monkeypatch):
    for name in ("emit_event", "record_cache_event", "record_chat_request", "record_error"):
        monkeypatch.setattr(chat_service_module, name, lambda *args, **kwargs: None)
    monkeypatch.setattr(chat_service_module, "start_span", _noop_span)


def test_cache_hit_returns_answer_and_done_without_calling_agent(monkeypatch, tmp_path):
    _silence_observability(monkeypatch)
    monkeypatch.setattr(chat_service_module, "decide_cache_policy", lambda *args, **kwargs: _policy())
    monkeypatch.setattr(chat_service_module, "estimate_cache_saving", lambda **kwargs: SimpleNamespace(cost=0))
    hit = SimpleNamespace(answer="缓存答案", source="semantic", similarity=0.98,
                          cache_key="semantic:exact:test")
    cache = FakeSemanticCache(hit=hit)
    agent = FakeAgent(["不应调用"])
    service = ChatService(
        agent_factory=lambda: agent,
        semantic_cache_factory=lambda: cache,
        image_service=ImageUploadService(tmp_path / "upload.bin"),
        rate_limit_checker=lambda user_id: True,
    )

    events = list(service.prepare_stream("边刷多久更换", None, "thread-1", "7"))

    assert events == [
        'data: {"content": "缓存答案", "cache": "semantic"}\n\n',
        "data: [DONE]\n\n",
    ]
    assert agent.calls == []


def test_cache_miss_streams_agent_and_stores_complete_answer(monkeypatch, tmp_path):
    _silence_observability(monkeypatch)
    monkeypatch.setattr(chat_service_module, "decide_cache_policy", lambda *args, **kwargs: _policy())
    cache = FakeSemanticCache()
    agent = FakeAgent(["第一段", "第二段"])
    service = ChatService(
        agent_factory=lambda: agent,
        semantic_cache_factory=lambda: cache,
        image_service=ImageUploadService(tmp_path / "upload.bin"),
        rate_limit_checker=lambda user_id: True,
        cache_guard_factory=lambda: None,
    )

    events = list(service.prepare_stream("边刷多久更换", None, "thread-2", "8"))

    assert events == [
        'data: {"content": "第一段"}\n\n',
        'data: {"content": "第二段"}\n\n',
        "data: [DONE]\n\n",
    ]
    assert cache.stored[0][0:3] == ("边刷多久更换", "第一段第二段", "qa")
    assert agent.calls[0][2] == "thread-2"


def test_agent_failure_returns_error_then_done(monkeypatch, tmp_path):
    _silence_observability(monkeypatch)
    monkeypatch.setattr(chat_service_module, "decide_cache_policy", lambda *args, **kwargs:
                        SimpleNamespace(exact_cache=False, semantic_cache=False, scope="global",
                                        ttl_seconds=0, reason="disabled"))
    service = ChatService(
        agent_factory=lambda: FakeAgent(error=RuntimeError("模型不可用")),
        image_service=ImageUploadService(tmp_path / "upload.bin"),
        rate_limit_checker=lambda user_id: True,
    )

    events = list(service.prepare_stream("你好", None, "thread-3", "9"))

    assert events == [
        'data: {"error": "模型不可用"}\n\n',
        "data: [DONE]\n\n",
    ]
```

- [ ] **Step 3: Run the new tests and verify they fail**

Run: `pytest tests/test_chat_service.py -v`

Expected: collection fails because `api.services.chat_service` does not exist.

- [ ] **Step 4: Add the complete ChatService extraction**

Create `api/services/chat_service.py` with this implementation. It is a direct ownership transfer of the current cache and stream branches; the only behavioral change is delegating wire strings and image decoding to the components already covered by Tasks 1 and 2.

```python
import time
import uuid
from collections.abc import Callable, Iterator

from api.services.image_upload_service import ImageUploadService
from api.services.sse_formatter import SSEFormatter
from cache.cache_policy import decide_cache_policy
from cache.rate_limiter import check_rate_limit
from observability.cost import estimate_cache_saving
from observability.events import emit_event
from observability.metrics import record_cache_event, record_chat_request, record_error
from observability.tracing import start_span
from utils.config_handler import observability_conf, rag_conf
from utils.log_format import format_request_tag, new_request_id, preview_text
from utils.logger_handler import logger


def infer_cache_intent(message: str, has_image: bool) -> str:
    if has_image:
        return "image"
    if any(word in (message or "") for word in ("报告", "使用记录", "数据分析")):
        return "report"
    return "qa"


def _default_agent_factory():
    from agent.react_agent import ReactAgent
    return ReactAgent()


def _default_semantic_cache_factory():
    from cache.semantic_cache import get_semantic_cache_service
    return get_semantic_cache_service()


def _default_cache_guard_factory():
    from cache.cache_guard import get_cache_guard
    return get_cache_guard()


class ChatService:
    def __init__(
        self,
        agent_factory: Callable = _default_agent_factory,
        semantic_cache_factory: Callable = _default_semantic_cache_factory,
        cache_guard_factory: Callable = _default_cache_guard_factory,
        image_service: ImageUploadService | None = None,
        rate_limit_checker: Callable[[str], bool] = check_rate_limit,
    ):
        self._agent_factory = agent_factory
        self._semantic_cache_factory = semantic_cache_factory
        self._cache_guard_factory = cache_guard_factory
        self._image_service = image_service or ImageUploadService()
        self._rate_limit_checker = rate_limit_checker
        self._agent = None

    def _get_agent(self):
        if self._agent is None:
            self._agent = self._agent_factory()
        return self._agent

    def prepare_stream(
        self,
        message: str,
        image_base64: str | None,
        thread_id: str | None,
        user_id: str,
    ) -> Iterator[str]:
        request_start = time.perf_counter()
        self._rate_limit_checker(user_id)
        agent = self._get_agent()
        image_bytes = self._image_service.decode_and_store(image_base64)
        resolved_thread_id = thread_id or str(uuid.uuid4())
        request_id = new_request_id()
        context = {
            "report": False,
            "image_bytes": image_bytes,
            "user_id": user_id,
            "thread_id": resolved_thread_id,
            "request_id": request_id,
        }
        intent = infer_cache_intent(message, image_bytes is not None)
        context["intent"] = intent
        decision = decide_cache_policy(message, intent=intent, context=context)
        prompt = message
        if image_bytes:
            prompt = f"{message}\n[用户上传了一张故障图片，请调用 analyze_robot_image 工具分析]"
        tag = format_request_tag({"request_id": request_id})
        emit_event(
            "chat.start",
            request_id=request_id,
            user_id=user_id,
            thread_id=resolved_thread_id,
            intent=intent,
            query=message,
        )
        logger.info(
            '[chat]%s start user=%s thread=%s intent=%s image=%s msg="%s"',
            tag, user_id, resolved_thread_id, intent,
            image_bytes is not None, preview_text(message, 80),
        )
        logger.info(
            "[chat_cache]%s policy exact=%s semantic=%s scope=%s ttl=%s reason=%s",
            tag, decision.exact_cache, decision.semantic_cache,
            decision.scope, decision.ttl_seconds, decision.reason,
        )

        cached_answer = None
        semantic_cache = None
        cache_exact_key = None
        if decision.semantic_cache:
            try:
                semantic_cache = self._semantic_cache_factory()
                with start_span("chat.cache.lookup", {
                    "request.id": request_id,
                    "chat.intent": intent,
                    "cache.enabled": True,
                }):
                    cached_answer = semantic_cache.lookup(
                        message, intent=intent, context=context,
                    )
                cache_exact_key = semantic_cache.build_exact_key_for_query(
                    message, intent=intent, context=context,
                )
                if cached_answer:
                    saving = estimate_cache_saving(
                        model_name=rag_conf.get("chat_model_name", "unknown"),
                        input_text=message,
                        output_text=cached_answer.answer,
                        layer=cached_answer.source,
                        pricing=observability_conf.get("model_pricing", {}),
                        currency=observability_conf.get("currency", "CNY"),
                    )
                    record_cache_event(
                        layer="semantic", event="hit",
                        source=cached_answer.source, saved_cost=saving.cost,
                    )
                    logger.info(
                        "[chat_cache]%s lookup hit source=%s similarity=%.4f key=%s",
                        tag, cached_answer.source, cached_answer.similarity,
                        cached_answer.cache_key.rsplit(":", 1)[-1],
                    )
                else:
                    record_cache_event(layer="semantic", event="miss", source="lookup")
                    logger.info(
                        "[chat_cache]%s lookup miss key=%s",
                        tag,
                        cache_exact_key.rsplit(":", 1)[-1] if cache_exact_key else "none",
                    )
            except Exception as error:
                record_error(component="chat_cache", error_type=type(error).__name__)
                logger.warning(
                    "[chat_cache]%s lookup failed, fallback=model err=%s", tag, error,
                )
        else:
            record_cache_event(layer="semantic", event="skipped", source=decision.reason)
            logger.info("[chat_cache]%s lookup skipped reason=%s", tag, decision.reason)

        return self._event_generator(
            agent=agent,
            message=message,
            prompt=prompt,
            context=context,
            thread_id=resolved_thread_id,
            request_id=request_id,
            request_start=request_start,
            intent=intent,
            decision=decision,
            cached_answer=cached_answer,
            semantic_cache=semantic_cache,
            cache_exact_key=cache_exact_key,
            tag=tag,
        )

    def _event_generator(
        self,
        *,
        agent,
        message: str,
        prompt: str,
        context: dict,
        thread_id: str,
        request_id: str,
        request_start: float,
        intent: str,
        decision,
        cached_answer,
        semantic_cache,
        cache_exact_key: str | None,
        tag: str,
    ) -> Iterator[str]:
        if cached_answer:
            latency = time.perf_counter() - request_start
            record_chat_request(
                intent=intent, source="cache", status="ok",
                latency_seconds=latency, first_token_seconds=latency, chunks=1,
            )
            emit_event(
                "chat.done", request_id=request_id, intent=intent,
                source="cache", latency_seconds=round(latency, 4),
            )
            logger.info(
                "[chat]%s response source=cache cache=%s chars=%s",
                tag, cached_answer.source, len(cached_answer.answer),
            )
            yield SSEFormatter.content(cached_answer.answer, cached_answer.source)
            yield SSEFormatter.done()
            return

        answer_chunks = []
        lock_token = None
        guard = None
        first_token_seconds = None
        try:
            if cache_exact_key:
                guard = self._cache_guard_factory()
                if guard is not None:
                    with start_span("chat.cache.wait_for_fill", {"request.id": request_id}):
                        lock_token = guard.acquire_lock(cache_exact_key)
                    if not lock_token:
                        logger.info(
                            "[chat_cache]%s wait_for_fill key=%s",
                            tag, cache_exact_key.rsplit(":", 1)[-1],
                        )
                        waited_answer = guard.wait_for_exact_answer(cache_exact_key)
                        if waited_answer:
                            latency = time.perf_counter() - request_start
                            saving = estimate_cache_saving(
                                model_name=rag_conf.get("chat_model_name", "unknown"),
                                input_text=message,
                                output_text=waited_answer,
                                layer="waited_exact",
                                pricing=observability_conf.get("model_pricing", {}),
                                currency=observability_conf.get("currency", "CNY"),
                            )
                            record_cache_event(
                                layer="semantic", event="hit", source="waited_exact",
                                saved_cost=saving.cost,
                            )
                            record_chat_request(
                                intent=intent, source="cache", status="ok",
                                latency_seconds=latency,
                                first_token_seconds=latency, chunks=1,
                            )
                            logger.info(
                                "[chat]%s response source=cache cache=waited_exact chars=%s",
                                tag, len(waited_answer),
                            )
                            yield SSEFormatter.content(waited_answer, "waited_exact")
                            yield SSEFormatter.done()
                            return

            logger.info("[chat]%s response source=model_start", tag)
            with start_span("chat.stream", {
                "request.id": request_id,
                "chat.intent": intent,
            }):
                for chunk in agent.execute_stream(
                    prompt, context=context, thread_id=thread_id,
                ):
                    if first_token_seconds is None:
                        first_token_seconds = time.perf_counter() - request_start
                    answer_chunks.append(chunk)
                    yield SSEFormatter.content(chunk)

            full_answer = "".join(answer_chunks).strip()
            latency = time.perf_counter() - request_start
            record_chat_request(
                intent=intent, source="model", status="ok",
                latency_seconds=latency,
                first_token_seconds=first_token_seconds,
                chunks=len(answer_chunks),
            )
            emit_event(
                "chat.done", request_id=request_id, intent=intent,
                source="model", latency_seconds=round(latency, 4),
            )
            logger.info(
                "[chat]%s response source=model chunks=%s chars=%s",
                tag, len(answer_chunks), len(full_answer),
            )
            if full_answer:
                if decision.semantic_cache:
                    try:
                        cache_service = semantic_cache or self._semantic_cache_factory()
                        stored_id = cache_service.store_answer(
                            message, full_answer, intent=intent, context=context,
                        )
                        record_cache_event(
                            layer="semantic", event="store",
                            source="ok" if stored_id else "skipped",
                        )
                        logger.info(
                            "[chat_cache]%s store %s key=%s",
                            tag,
                            "ok" if stored_id else "skipped",
                            stored_id.rsplit(":", 1)[-1] if stored_id else "none",
                        )
                    except Exception as error:
                        record_error(
                            component="chat_cache_store",
                            error_type=type(error).__name__,
                        )
                        logger.warning(
                            "[chat_cache]%s store failed, ignored err=%s", tag, error,
                        )
                else:
                    logger.info(
                        "[chat_cache]%s store skipped reason=%s", tag, decision.reason,
                    )
            yield SSEFormatter.done()
        except Exception as error:
            record_error(component="chat_stream", error_type=type(error).__name__)
            record_chat_request(
                intent=intent, source="model", status="error",
                latency_seconds=time.perf_counter() - request_start,
                chunks=len(answer_chunks),
            )
            logger.error("[chat]%s stream error: %s", tag, error)
            yield SSEFormatter.error(str(error))
            yield SSEFormatter.done()
        finally:
            if guard and lock_token and cache_exact_key:
                guard.release_lock(cache_exact_key, lock_token)
```

- [ ] **Step 5: Run ChatService tests and fix only extraction defects**

Run: `pytest tests/test_chat_service.py -v`

Expected: 4 tests pass without contacting Redis, Chroma, or a model.

- [ ] **Step 6: Run adjacent cache and observability tests**

Run: `pytest tests/test_cache_policy.py tests/test_cache_guard.py tests/test_semantic_cache.py tests/test_observability_metrics.py tests/test_observability_tracing.py -v`

Expected: all selected tests pass.

- [ ] **Step 7: Commit ChatService extraction**

```bash
git add api/services/chat_service.py tests/test_chat_service.py
git commit -m "refactor: extract chat orchestration service"
```

### Task 4: Reduce the FastAPI route to an adapter

**Files:**
- Modify: `api/chat.py`
- Create: `tests/test_chat_route.py`

- [ ] **Step 1: Write route delegation tests**

```python
import asyncio

import api.chat as chat_module
from api.chat import ChatRequest


class FakeChatService:
    def __init__(self):
        self.calls = []

    def prepare_stream(self, message, image_base64, thread_id, user_id):
        self.calls.append((message, image_base64, thread_id, user_id))
        return iter(['data: {"content": "ok"}\n\n', "data: [DONE]\n\n"])


def test_chat_route_delegates_and_preserves_streaming_response(monkeypatch):
    fake = FakeChatService()
    monkeypatch.setattr(chat_module, "_chat_service", fake)

    response = asyncio.run(chat_module.chat_stream(
        ChatRequest(message="你好", image_base64=None, thread_id="thread-1"),
        user={"id": 42},
    ))

    assert fake.calls == [("你好", None, "thread-1", "42")]
    assert response.media_type == "text/event-stream"
    assert response.headers["cache-control"] == "no-cache"
    assert response.headers["x-accel-buffering"] == "no"
```

- [ ] **Step 2: Run the route test against the old route**

Run: `pytest tests/test_chat_route.py -v`

Expected: FAIL because the old route does not delegate through `_chat_service`.

- [ ] **Step 3: Replace api/chat.py with the thin adapter**

```python
"""聊天路由：SSE 流式对话。"""
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from api.deps import get_current_user
from api.services.chat_service import ChatService
from cache.rate_limiter import RateLimitExceeded

router = APIRouter(prefix="/api/chat", tags=["chat"])


class ChatRequest(BaseModel):
    message: str
    image_base64: str | None = None
    thread_id: str | None = None


_chat_service = ChatService()


@router.post("/stream")
async def chat_stream(req: ChatRequest, user: dict = Depends(get_current_user)):
    try:
        events = _chat_service.prepare_stream(
            message=req.message,
            image_base64=req.image_base64,
            thread_id=req.thread_id,
            user_id=str(user["id"]),
        )
    except RateLimitExceeded as error:
        raise HTTPException(status_code=429, detail=str(error)) from error

    return StreamingResponse(
        events,
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
```

- [ ] **Step 4: Run route and service regression tests**

Run: `pytest tests/test_chat_route.py tests/test_chat_service.py tests/test_sse_formatter.py tests/test_image_upload_service.py -v`

Expected: all new tests pass.

- [ ] **Step 5: Confirm the route no longer owns extracted concerns**

Run: `rg -n "semantic_cache|cache_guard|json.dumps|execute_stream|record_chat_request" api/chat.py`

Expected: no matches.

- [ ] **Step 6: Commit the thin route**

```bash
git add api/chat.py tests/test_chat_route.py
git commit -m "refactor: reduce chat route to adapter"
```

### Task 5: Full regression verification

**Files:**
- Verify: `api/chat.py`
- Verify: `api/services/chat_service.py`
- Verify: `api/services/image_upload_service.py`
- Verify: `api/services/sse_formatter.py`
- Verify: `tests/test_chat_route.py`
- Verify: `tests/test_chat_service.py`
- Verify: `tests/test_image_upload_service.py`
- Verify: `tests/test_sse_formatter.py`

- [ ] **Step 1: Run the complete backend test suite**

Run: `pytest -v`

Expected: all existing and new tests pass.

- [ ] **Step 2: Compile affected Python modules**

Run: `python -m compileall api tests`

Expected: command exits with code 0 and reports no syntax errors.

- [ ] **Step 3: Check formatting defects and final scope**

Run: `git diff --check`

Expected: no output and exit code 0.

Run: `git status --short`

Expected: only the intended plan or implementation files are listed; no runtime database, upload, cache, or log artifacts are tracked.

- [ ] **Step 4: Record verification in the final handoff**

Report the exact pytest pass count, compile result, changed files, preserved external behavior, and any pre-existing warnings. Do not claim completion unless every required verification command succeeds.
