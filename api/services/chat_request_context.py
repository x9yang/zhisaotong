"""Pure request preparation for the chat streaming service."""
from dataclasses import dataclass


_REPORT_KEYWORDS = ("报告", "使用记录", "数据分析")
_IMAGE_PROMPT_SUFFIX = "[用户上传了一张故障图片，请调用 analyze_robot_image 工具分析]"


def infer_cache_intent(message: str, has_image: bool) -> str:
    if has_image:
        return "image"
    if any(word in (message or "") for word in _REPORT_KEYWORDS):
        return "report"
    return "qa"


@dataclass(frozen=True)
class ChatRequestContext:
    """The immutable values prepared once before a chat stream begins."""

    message: str
    prompt: str
    thread_id: str
    request_id: str
    intent: str
    context: dict

    @classmethod
    def create(
        cls,
        message: str,
        image_bytes: bytes | None,
        user_id: str,
        thread_id: str,
        request_id: str,
    ) -> "ChatRequestContext":
        intent = infer_cache_intent(message, image_bytes is not None)
        prompt = message
        if image_bytes:
            prompt = f"{message}\n{_IMAGE_PROMPT_SUFFIX}"
        return cls(
            message=message,
            prompt=prompt,
            thread_id=thread_id,
            request_id=request_id,
            intent=intent,
            context={
                "report": False,
                "image_bytes": image_bytes,
                "user_id": user_id,
                "thread_id": thread_id,
                "request_id": request_id,
                "intent": intent,
            },
        )
