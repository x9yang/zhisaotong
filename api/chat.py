"""聊天路由：SSE 流式对话。"""
from fastapi import APIRouter, Depends, HTTPException, Request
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
async def chat_stream(
    req: ChatRequest,
    request: Request,
    user: dict = Depends(get_current_user),
):
    try:
        events = _chat_service.prepare_stream(
            message=req.message,
            image_base64=req.image_base64,
            thread_id=req.thread_id,
            user_id=str(user["id"]),
            disconnected=request.is_disconnected,
        )
    except RateLimitExceeded as error:
        raise HTTPException(status_code=429, detail=str(error)) from error

    return StreamingResponse(
        events,
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
