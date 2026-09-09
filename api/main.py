"""FastAPI 入口"""
import utils.ssl_patch  # noqa: F401 - 必须在最前面修复 SSL

import os
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, Request
from fastapi.responses import Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from api.auth import router as auth_router
from api.chat import router as chat_router
from api.admin import router as admin_router
from observability.metrics import render_prometheus_metrics
from observability.tracing import init_tracing
from utils.config_handler import observability_conf
from utils.redis_process_manager import RedisProcessManager

redis_process_manager = RedisProcessManager()


@asynccontextmanager
async def lifespan(app: FastAPI):
    redis_process_manager.ensure_running()
    yield
    redis_process_manager.stop_owned_process()


app = FastAPI(title="MultiMindAgent API", version="1.0.0", lifespan=lifespan)
init_tracing(observability_conf)

# CORS：允许 Vue dev server 跨域
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:8000", "http://127.0.0.1:8000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 注册路由
app.include_router(auth_router)
app.include_router(chat_router)
app.include_router(admin_router)


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/metrics")
def metrics():
    return Response(render_prometheus_metrics(), media_type="text/plain; version=0.0.4")


# 生产模式：serve Vue 静态文件
WEB_DIST = Path(__file__).parent.parent / "web" / "dist"
if WEB_DIST.exists():
    app.mount("/assets", StaticFiles(directory=WEB_DIST / "assets"), name="assets")

    @app.get("/{full_path:path}")
    async def serve_spa(request: Request, full_path: str):
        """SPA fallback：非 API 路径全部返回 index.html"""
        file_path = WEB_DIST / full_path
        if file_path.is_file():
            return FileResponse(file_path)
        return FileResponse(WEB_DIST / "index.html")
