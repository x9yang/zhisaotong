"""LLM 缓存：包装 ChatModel，相同输入直接返回缓存结果"""
import hashlib
import json
from typing import Any
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import BaseMessage, AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field
from cache.redis_client import get_redis
from observability.cost import estimate_cache_saving
from observability.metrics import record_cache_event
from utils.log_format import preview_text
from utils.logger_handler import logger
from utils.config_handler import observability_conf, rag_conf

# 缓存命中统计
_cache_stats = {"llm_hits": 0, "llm_misses": 0}


def get_cache_stats():
    return dict(_cache_stats)


class CachedChatModel(BaseChatModel):
    """带 Redis 缓存的 ChatModel 包装器"""

    model: BaseChatModel = Field(alias="_underlying")
    cache_ttl: int = 3600

    class Config:
        arbitrary_types_allowed = True
        populate_by_name = True

    def _cache_key(self, messages: list[BaseMessage]) -> str:
        content = json.dumps([{"role": m.type, "content": m.content} for m in messages], ensure_ascii=False)
        h = hashlib.md5(content.encode()).hexdigest()
        return f"llm:{h}"

    def _generate(self, messages: list[BaseMessage], stop: list[str] = None,
                  run_manager=None, **kwargs) -> Any:
        # 流式模式或有 tool_calls 时不缓存，直接调底层
        if kwargs.get("stream") or kwargs.get("tools"):
            return self.model._generate(messages, stop=stop, run_manager=run_manager, **kwargs)

        r = get_redis()
        if r:
            try:
                cache_key = self._cache_key(messages)
                cached = r.get(cache_key)
                if cached:
                    _cache_stats["llm_hits"] += 1
                    latest = messages[-1].content if messages else ""
                    saving = estimate_cache_saving(
                        model_name=rag_conf.get("chat_model_name", "unknown"),
                        input_text="\n".join(str(m.content) for m in messages),
                        output_text=cached,
                        layer="llm",
                        pricing=observability_conf.get("model_pricing", {}),
                        currency=observability_conf.get("currency", "CNY"),
                    )
                    record_cache_event(layer="llm", event="hit", source="redis", saved_cost=saving.cost)
                    logger.info(
                        "[llm_cache] hit messages=%s key=%s hits=%s latest=\"%s\"",
                        len(messages),
                        cache_key.rsplit(":", 1)[-1][:8],
                        _cache_stats["llm_hits"],
                        preview_text(latest, 60),
                    )
                    return ChatResult(generations=[ChatGeneration(message=AIMessage(content=cached))])
            except Exception:
                pass

        # 临时关闭 streaming 再调用，确保返回 ChatResult 而非 Stream
        result = self.model._generate(messages, stop=stop, run_manager=run_manager, stream=False, **kwargs)
        _cache_stats["llm_misses"] += 1
        record_cache_event(layer="llm", event="miss", source="redis")

        # 只缓存纯文本回复，不缓存 tool_calls
        if r and hasattr(result, 'generations') and result.generations:
            try:
                gen = result.generations[0]
                if hasattr(gen, 'message') and gen.message.content and not getattr(gen.message, 'tool_calls', None):
                    r.setex(self._cache_key(messages), self.cache_ttl, gen.message.content)
            except Exception:
                pass

        return result

    @property
    def _llm_type(self) -> str:
        return "cached-chat-model"

    @property
    def _identifying_params(self) -> dict:
        return {"model": self.model._llm_type}

    def bind_tools(self, tools, **kwargs):
        return self.model.bind_tools(tools, **kwargs)

    def with_structured_output(self, schema, **kwargs):
        return self.model.with_structured_output(schema, **kwargs)
