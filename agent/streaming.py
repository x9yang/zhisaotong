"""Helpers for turning agent stream chunks into user-visible text."""


def extract_ai_token_content(event: tuple) -> str | None:
    """Return one user-visible token from a LangGraph ``messages`` event."""
    if not isinstance(event, tuple) or len(event) != 2:
        return None

    message, metadata = event
    if not isinstance(metadata, dict) or metadata.get("langgraph_node") != "model":
        return None

    message_type = getattr(message, "type", None)
    if message_type is None and isinstance(message, dict):
        message_type = message.get("type") or message.get("role")
    if message_type not in ("ai", "assistant", "AIMessageChunk"):
        return None

    tool_calls = getattr(message, "tool_calls", None)
    if tool_calls is None and isinstance(message, dict):
        tool_calls = message.get("tool_calls")
    if tool_calls:
        return None

    content = getattr(message, "content", None)
    if content is None and isinstance(message, dict):
        content = message.get("content")
    if isinstance(content, list):
        content = "".join(
            block.get("text", "") if isinstance(block, dict) else str(block)
            for block in content
        )
    return str(content) if content else None


def extract_ai_stream_content(chunk: dict) -> str | None:
    messages = chunk.get("messages") or []
    if not messages:
        return None

    latest_message = messages[-1]
    message_type = getattr(latest_message, "type", None)
    if message_type is None and isinstance(latest_message, dict):
        message_type = latest_message.get("role")

    if message_type not in ("ai", "assistant"):
        return None

    if getattr(latest_message, "tool_calls", None):
        return None

    content = getattr(latest_message, "content", None)
    if content is None and isinstance(latest_message, dict):
        content = latest_message.get("content")

    if not content or not str(content).strip():
        return None

    return str(content).strip() + "\n"
