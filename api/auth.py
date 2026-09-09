"""认证路由：本地登录/注册 + GitHub OAuth"""
from fastapi import APIRouter, HTTPException, status, Depends
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from auth.database import create_user, verify_password, get_user_by_username, get_user_by_github_id, update_last_login
from auth.jwt_handler import create_token
from auth.oauth_github import get_github_auth_url, handle_callback
from api.deps import get_current_user

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginRequest(BaseModel):
    username: str
    password: str


class RegisterRequest(BaseModel):
    username: str
    password: str
    email: str | None = None


@router.post("/login")
def login(req: LoginRequest):
    user = verify_password(req.username, req.password)
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="用户名或密码错误")
    token = create_token(user["id"], user["username"], user["role"])
    update_last_login(user["id"])
    return {"token": token, "user": {"id": user["id"], "username": user["username"], "role": user["role"]}}


@router.post("/register")
def register(req: RegisterRequest):
    if not req.username or not req.password:
        raise HTTPException(status_code=400, detail="用户名和密码不能为空")
    if len(req.password) < 6:
        raise HTTPException(status_code=400, detail="密码至少 6 位")
    user = create_user(username=req.username, email=req.email, password=req.password)
    if not user:
        raise HTTPException(status_code=400, detail="用户名或邮箱已存在")
    token = create_token(user["id"], user["username"], user["role"])
    return {"token": token, "user": {"id": user["id"], "username": user["username"], "role": user["role"]}}


@router.get("/github/url")
def github_url():
    url = get_github_auth_url()
    if not url or "client_id=&" in url:
        raise HTTPException(status_code=400, detail="GitHub OAuth 未配置")
    return {"url": url}


@router.get("/github/callback")
def github_callback(code: str):
    """GitHub OAuth 回调：验证后重定向到前端，token 通过 query param 传递"""
    gh_user = handle_callback(code)
    if not gh_user:
        return RedirectResponse(url="http://localhost:5173/login?error=github_failed")
    user = get_user_by_github_id(gh_user["github_id"])
    if not user:
        username = gh_user["username"]
        if get_user_by_username(username):
            username = f"{username}_gh"
        user = create_user(
            username=username,
            email=gh_user.get("email"),
            role="user",
            github_id=gh_user["github_id"],
            avatar_url=gh_user.get("avatar_url"),
        )
    if not user:
        return RedirectResponse(url="http://localhost:5173/login?error=create_failed")
    token = create_token(user["id"], user["username"], user["role"])
    update_last_login(user["id"])
    return RedirectResponse(url=f"http://localhost:5173/login?token={token}&username={user['username']}&role={user['role']}")


@router.get("/me")
def me(user: dict = Depends(get_current_user)):
    return {"id": user["id"], "username": user["username"], "role": user["role"], "avatar_url": user.get("avatar_url")}
