import base64
import time
from typing import Callable
from langchain.agents import AgentState
from langchain.agents.middleware import wrap_tool_call, before_model, after_model, dynamic_prompt, ModelRequest
from langchain.tools.tool_node import ToolCallRequest
from langchain_core.messages import ToolMessage, AIMessage
from langgraph.runtime import Runtime
from langgraph.types import Command
from observability.metrics import record_error, record_tool_call
from observability.tracing import start_span
from utils.log_format import format_request_tag, preview_mapping, preview_text
from utils.logger_handler import logger


@wrap_tool_call
def monitor_tool(
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], ToolMessage | Command],
) -> ToolMessage | Command:
    tool_name = request.tool_call['name']
    tool_args = request.tool_call['args']
    tag = format_request_tag(getattr(request.runtime, "context", None))

    logger.info("[tool]%s start name=%s args=%s", tag, tool_name, preview_mapping(tool_args))
    started = time.perf_counter()

    # 图片分析：从 context 注入 base64
    if tool_name == "analyze_robot_image":
        image_bytes = request.runtime.context.get("image_bytes")
        if image_bytes:
            tool_args['image_base64'] = base64.b64encode(image_bytes).decode()

    try:
        with start_span("tool.call", {"tool.name": tool_name}):
            result = handler(request)
        record_tool_call(tool=tool_name, status="ok", latency_seconds=time.perf_counter() - started)
        logger.info("[tool]%s done name=%s", tag, tool_name)
        return result
    except Exception as e:
        record_tool_call(tool=tool_name, status="error", latency_seconds=time.perf_counter() - started)
        record_error(component="tool", error_type=type(e).__name__)
        logger.error("[tool]%s failed name=%s err=%s", tag, tool_name, e)
        raise e


@before_model
def log_before_model(
        state: AgentState,
        _runtime: Runtime,
):
    tag = format_request_tag(getattr(_runtime, "context", None))
    latest = state["messages"][-1] if state.get("messages") else None
    latest_type = type(latest).__name__ if latest is not None else "None"
    latest_content = getattr(latest, "content", "")
    logger.info(
        "[model]%s before messages=%s latest=%s preview=\"%s\"",
        tag,
        len(state["messages"]),
        latest_type,
        preview_text(latest_content, 80),
    )
    logger.debug(f"[log_before_model]{type(state['messages'][-1]).__name__} | {state['messages'][-1].content.strip()}")
    return None


@after_model
def save_memory_after_model(
        state: AgentState,
        runtime: Runtime,
):
    """模型回答后存入记忆"""
    try:
        messages = state['messages']
        if len(messages) < 2:
            return None

        last_msg = messages[-1]

        if isinstance(last_msg, ToolMessage):
            return None
        if isinstance(last_msg, AIMessage) and hasattr(last_msg, 'tool_calls') and last_msg.tool_calls:
            return None

        recent = messages[-2:]
        text = "\n".join(f"{m.type}: {m.content}" for m in recent if hasattr(m, 'content') and m.content)

        if not text.strip():
            return None

        user_id = runtime.context.get("user_id", "default")

        from agent.memory import save_conversation_summary, save_entities
        save_conversation_summary(user_id, text)
        save_entities(user_id, text)

    except Exception as e:
        logger.warning(f"[save_memory]记忆存储失败: {e}")

    return None


@dynamic_prompt
def memory_recall(request: ModelRequest):
    """每次模型调用前召回记忆注入 system prompt"""
    sys_msg = request.system_message
    base_prompt = sys_msg.content if hasattr(sys_msg, 'content') else str(sys_msg)

    try:
        from agent.memory import recall_entities, recall_summaries

        messages = request.state.get("messages", [])
        user_query = ""
        for msg in reversed(messages):
            if hasattr(msg, 'type') and msg.type == "human":
                user_query = msg.content
                break
            elif isinstance(msg, dict) and msg.get("role") == "user":
                user_query = msg.get("content", "")
                break

        if user_query:
            user_id = request.runtime.context.get("user_id", "default")
            entities = recall_entities(user_id, user_query)
            summaries = recall_summaries(user_id, user_query)

            memory_parts = []
            if entities:
                memory_parts.append(f"用户相关事实：{entities}")
            if summaries:
                memory_parts.append(f"历史对话摘要：{summaries}")

            if memory_parts:
                memory_block = "\n\n### 记忆上下文\n" + "\n".join(memory_parts)
                tag = format_request_tag(getattr(request.runtime, "context", None))
                logger.info(
                    "[memory]%s recall entities=%s summaries=%s",
                    tag,
                    bool(entities),
                    bool(summaries),
                )
                return base_prompt + memory_block
    except Exception as e:
        logger.warning(f"[memory_recall]记忆召回失败: {e}")

    return base_prompt
