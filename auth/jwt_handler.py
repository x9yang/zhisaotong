"""JWT 签发/验证"""
import jwt
import time
from utils.config_handler import load_agent_config
from utils.path_tool import get_abs_path

_auth_conf = None


def _get_auth_conf():
    global _auth_conf
    if _auth_conf is None:
        _auth_conf = load_agent_config(config_path=get_abs_path("config/auth.yml"))
    return _auth_conf


def create_token(user_id: int, username: str, role: str) -> str:
    """签发 JWT"""
    conf = _get_auth_conf()
    payload = {
        "user_id": user_id,
        "username": username,
        "role": role,
        "iat": int(time.time()),
        "exp": int(time.time()) + conf.get("jwt_expire_hours", 24) * 3600,
    }
    return jwt.encode(payload, conf["jwt_secret"], algorithm="HS256")


def verify_token(token: str) -> dict | None:
    """验证 JWT，返回 payload 或 None"""
    conf = _get_auth_conf()
    try:
        payload = jwt.decode(token, conf["jwt_secret"], algorithms=["HS256"])
        return payload
    except jwt.ExpiredSignatureError:
        return None
    except jwt.InvalidTokenError:
        return None
