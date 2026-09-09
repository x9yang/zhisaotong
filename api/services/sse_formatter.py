"""Server-sent event wire formatting."""
import json


class SSEFormatter:
    """Serialize chat stream events using the public SSE protocol."""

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
