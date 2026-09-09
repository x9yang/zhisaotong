"""管理员路由：用户管理 + 缓存统计"""
import json
import os

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from api.deps import require_admin
from auth.database import list_users, update_user_role, delete_user
from cache.llm_cache import get_cache_stats
from cache.embedding_cache import get_emb_cache_stats
from cache.semantic_cache import get_semantic_cache_stats
from observability.metrics import get_observability_summary
from observability.tracing import get_tracing_health
from utils.config_handler import observability_conf

router = APIRouter(prefix="/api/admin", tags=["admin"])
EVAL_REPORT_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "data", "eval", "latest_report.json"))


class RoleRequest(BaseModel):
    role: str


@router.get("/users")
def get_users(admin: dict = Depends(require_admin)):
    return list_users()


@router.put("/users/{user_id}/role")
def set_user_role(user_id: int, req: RoleRequest, admin: dict = Depends(require_admin)):
    if req.role not in ("user", "admin"):
        raise HTTPException(status_code=400, detail="角色只能是 user 或 admin")
    update_user_role(user_id, req.role)
    return {"ok": True}


@router.delete("/users/{user_id}")
def remove_user(user_id: int, admin: dict = Depends(require_admin)):
    if user_id == admin["id"]:
        raise HTTPException(status_code=400, detail="不能删除自己")
    delete_user(user_id)
    return {"ok": True}


@router.get("/cache-stats")
def cache_stats(admin: dict = Depends(require_admin)):
    llm = get_cache_stats()
    emb = get_emb_cache_stats()
    semantic = get_semantic_cache_stats()
    return {"llm": llm, "embedding": emb, "semantic": semantic}


@router.get("/observability/summary")
def observability_summary(admin: dict = Depends(require_admin)):
    return get_observability_summary()


@router.get("/observability/health")
def observability_health(admin: dict = Depends(require_admin)):
    return {
        "enabled": bool(observability_conf.get("enabled", True)),
        "metrics": {
            "enabled": bool(observability_conf.get("metrics_enabled", True)),
        },
        "tracing": get_tracing_health(),
        "cost": {
            "enabled": True,
            "currency": observability_conf.get("currency", "CNY"),
        },
    }


@router.get("/eval/latest")
def latest_eval_report(admin: dict = Depends(require_admin)):
    if not os.path.exists(EVAL_REPORT_PATH):
        return {
            "available": False,
            "message": "尚未生成评测报告，请先运行 python -m eval.harness",
        }
    with open(EVAL_REPORT_PATH, "r", encoding="utf-8") as file:
        report = json.load(file)
    report["available"] = True
    return report
