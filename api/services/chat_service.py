"""Chat request orchestration independent of FastAPI response construction."""
import asyncio
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable

from api.services.image_upload_service import ImageUploadService
from api.services.chat_request_context import ChatRequestContext, infer_cache_intent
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
    """Prepare and stream a chat request while coordinating its collaborators."""

    _CACHE_STREAM_CHUNK_SIZE = 12
    _CACHE_STREAM_DELAY_SECONDS = 0.015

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
        disconnected: Callable[[], Awaitable[bool]] | None = None,
    ) -> AsyncIterator[str]:
        request_start = time.perf_counter()
        self._rate_limit_checker(user_id)
        agent = self._get_agent()
        image_bytes = self._image_service.decode_and_store(image_base64)
        request = ChatRequestContext.create(
            message,
            image_bytes,
            user_id,
            thread_id or str(uuid.uuid4()),
            new_request_id(),
        )
        context = request.context
        resolved_thread_id = request.thread_id
        request_id = request.request_id
        intent = request.intent
        decision = decide_cache_policy(message, intent=intent, context=context)
        prompt = request.prompt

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
            tag,
            user_id,
            resolved_thread_id,
            intent,
            image_bytes is not None,
            preview_text(message, 80),
        )
        logger.info(
            "[chat_cache]%s policy exact=%s semantic=%s scope=%s ttl=%s reason=%s",
            tag,
            decision.exact_cache,
            decision.semantic_cache,
            decision.scope,
            decision.ttl_seconds,
            decision.reason,
        )

        cached_answer = None
        semantic_cache = None
        cache_exact_key = None
        if decision.semantic_cache:
            try:
                semantic_cache = self._semantic_cache_factory()
                with start_span(
                    "chat.cache.lookup",
                    {
                        "request.id": request_id,
                        "chat.intent": intent,
                        "cache.enabled": True,
                    },
                ):
                    cached_answer = semantic_cache.lookup(
                        message,
                        intent=intent,
                        context=context,
                    )
                cache_exact_key = semantic_cache.build_exact_key_for_query(
                    message,
                    intent=intent,
                    context=context,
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
                        layer="semantic",
                        event="hit",
                        source=cached_answer.source,
                        saved_cost=saving.cost,
                    )
                    logger.info(
                        "[chat_cache]%s lookup hit source=%s similarity=%.4f key=%s",
                        tag,
                        cached_answer.source,
                        cached_answer.similarity,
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
                    "[chat_cache]%s lookup failed, fallback=model err=%s",
                    tag,
                    error,
                )
        else:
            record_cache_event(
                layer="semantic",
                event="skipped",
                source=decision.reason,
            )
            logger.info(
                "[chat_cache]%s lookup skipped reason=%s",
                tag,
                decision.reason,
            )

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
            disconnected=disconnected,
        )

    @staticmethod
    async def _is_disconnected(
        disconnected: Callable[[], Awaitable[bool]] | None,
    ) -> bool:
        return bool(await disconnected()) if disconnected else False

    async def _stream_cached_answer(
        self,
        answer: str,
        source: str,
        disconnected: Callable[[], Awaitable[bool]] | None,
    ) -> AsyncIterator[str]:
        """Replay a complete cached answer as short SSE chunks for the UI."""
        for start in range(0, len(answer), self._CACHE_STREAM_CHUNK_SIZE):
            if await self._is_disconnected(disconnected):
                return
            yield SSEFormatter.content(
                answer[start : start + self._CACHE_STREAM_CHUNK_SIZE],
                source,
            )
            if start + self._CACHE_STREAM_CHUNK_SIZE < len(answer):
                await asyncio.sleep(self._CACHE_STREAM_DELAY_SECONDS)

    async def _event_generator(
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
        disconnected: Callable[[], Awaitable[bool]] | None,
    ) -> AsyncIterator[str]:
        if cached_answer:
            if await self._is_disconnected(disconnected):
                return
            latency = time.perf_counter() - request_start
            record_chat_request(
                intent=intent,
                source="cache",
                status="ok",
                latency_seconds=latency,
                first_token_seconds=latency,
                chunks=1,
            )
            emit_event(
                "chat.done",
                request_id=request_id,
                intent=intent,
                source="cache",
                latency_seconds=round(latency, 4),
            )
            logger.info(
                "[chat]%s response source=cache cache=%s chars=%s",
                tag,
                cached_answer.source,
                len(cached_answer.answer),
            )
            async for event in self._stream_cached_answer(
                cached_answer.answer,
                cached_answer.source,
                disconnected,
            ):
                yield event
            if await self._is_disconnected(disconnected):
                return
            yield SSEFormatter.done()
            return

        answer_chunks = []
        lock_token = None
        guard = None
        first_token_seconds = None
        try:
            if cache_exact_key:
                if await self._is_disconnected(disconnected):
                    return
                guard = self._cache_guard_factory()
                if guard is not None:
                    with start_span(
                        "chat.cache.wait_for_fill",
                        {"request.id": request_id},
                    ):
                        lock_token = guard.acquire_lock(cache_exact_key)
                    if not lock_token:
                        logger.info(
                            "[chat_cache]%s wait_for_fill key=%s",
                            tag,
                            cache_exact_key.rsplit(":", 1)[-1],
                        )
                        waited_answer = guard.wait_for_exact_answer(cache_exact_key)
                        if waited_answer:
                            if await self._is_disconnected(disconnected):
                                return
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
                                layer="semantic",
                                event="hit",
                                source="waited_exact",
                                saved_cost=saving.cost,
                            )
                            record_chat_request(
                                intent=intent,
                                source="cache",
                                status="ok",
                                latency_seconds=latency,
                                first_token_seconds=latency,
                                chunks=1,
                            )
                            logger.info(
                                "[chat]%s response source=cache cache=waited_exact chars=%s",
                                tag,
                                len(waited_answer),
                            )
                            async for event in self._stream_cached_answer(
                                waited_answer,
                                "waited_exact",
                                disconnected,
                            ):
                                yield event
                            if await self._is_disconnected(disconnected):
                                return
                            yield SSEFormatter.done()
                            return

            logger.info("[chat]%s response source=model_start", tag)
            with start_span(
                "chat.stream",
                {"request.id": request_id, "chat.intent": intent},
            ):
                for chunk in agent.execute_stream(
                    prompt,
                    context=context,
                    thread_id=thread_id,
                ):
                    if await self._is_disconnected(disconnected):
                        return
                    if first_token_seconds is None:
                        first_token_seconds = time.perf_counter() - request_start
                    answer_chunks.append(chunk)
                    yield SSEFormatter.content(chunk)

            full_answer = "".join(answer_chunks).strip()
            latency = time.perf_counter() - request_start
            record_chat_request(
                intent=intent,
                source="model",
                status="ok",
                latency_seconds=latency,
                first_token_seconds=first_token_seconds,
                chunks=len(answer_chunks),
            )
            emit_event(
                "chat.done",
                request_id=request_id,
                intent=intent,
                source="model",
                latency_seconds=round(latency, 4),
            )
            logger.info(
                "[chat]%s response source=model chunks=%s chars=%s",
                tag,
                len(answer_chunks),
                len(full_answer),
            )
            if full_answer:
                if await self._is_disconnected(disconnected):
                    return
                if decision.semantic_cache:
                    try:
                        cache_service = semantic_cache or self._semantic_cache_factory()
                        stored_id = cache_service.store_answer(
                            message,
                            full_answer,
                            intent=intent,
                            context=context,
                        )
                        record_cache_event(
                            layer="semantic",
                            event="store",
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
                            "[chat_cache]%s store failed, ignored err=%s",
                            tag,
                            error,
                        )
                else:
                    logger.info(
                        "[chat_cache]%s store skipped reason=%s",
                        tag,
                        decision.reason,
                    )
            yield SSEFormatter.done()
        except Exception as error:
            record_error(component="chat_stream", error_type=type(error).__name__)
            record_chat_request(
                intent=intent,
                source="model",
                status="error",
                latency_seconds=time.perf_counter() - request_start,
                chunks=len(answer_chunks),
            )
            logger.error("[chat]%s stream error: %s", tag, error)
            yield SSEFormatter.error(str(error))
            yield SSEFormatter.done()
        finally:
            if guard and lock_token and cache_exact_key:
                guard.release_lock(cache_exact_key, lock_token)
