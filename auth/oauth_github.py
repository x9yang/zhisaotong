"""GitHub OAuth 流程"""
import requests
from utils.config_handler import load_agent_config
from utils.path_tool import get_abs_path

_auth_conf = None


def _get_auth_conf():
    global _auth_conf
    if _auth_conf is None:
        _auth_conf = load_agent_config(config_path=get_abs_path("config/auth.yml"))
    return _auth_conf


def get_github_auth_url() -> str:
    """生成 GitHub 授权 URL"""
    conf = _get_auth_conf()
    client_id = conf.get("github_client_id", "")
    redirect_uri = conf.get("github_redirect_uri", "http://localhost:8501")
    return f"https://github.com/login/oauth/authorize?client_id={client_id}&redirect_uri={redirect_uri}&scope=user:email"


def handle_callback(code: str) -> dict | None:
    """处理 OAuth 回调，返回 GitHub 用户信息或 None"""
    conf = _get_auth_conf()
    client_id = conf.get("github_client_id", "")
    client_secret = conf.get("github_client_secret", "")

    if not client_id or not client_secret:
        return None

    # 用 code 换 access_token
    token_resp = requests.post(
        "https://github.com/login/oauth/access_token",
        json={"client_id": client_id, "client_secret": client_secret, "code": code},
        headers={"Accept": "application/json"},
        timeout=10,
    )

    if token_resp.status_code != 200:
        return None

    access_token = token_resp.json().get("access_token")
    if not access_token:
        return None

    # 用 access_token 获取用户信息
    user_resp = requests.get(
        "https://api.github.com/user",
        headers={"Authorization": f"Bearer {access_token}", "Accept": "application/json"},
        timeout=10,
    )

    if user_resp.status_code != 200:
        return None

    gh_user = user_resp.json()
    return {
        "github_id": str(gh_user["id"]),
        "username": gh_user.get("login", ""),
        "email": gh_user.get("email"),
        "avatar_url": gh_user.get("avatar_url", ""),
    }
