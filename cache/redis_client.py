"""Redis 连接管理，连接失败时 graceful fallback"""
import redis
from utils.config_handler import load_agent_config
from utils.path_tool import get_abs_path
from utils.logger_handler import logger

_redis_client = None
_redis_available = False


def get_redis() -> redis.Redis | None:
    """获取 Redis 连接，不可用时返回 None"""
    global _redis_client, _redis_available

    if _redis_client is not None:
        return _redis_client if _redis_available else None

    try:
        conf = load_agent_config(config_path=get_abs_path("config/redis.yml"))
        pool = redis.ConnectionPool(
            host=conf.get("host", "localhost"),
            port=conf.get("port", 6379),
            db=conf.get("db", 0),
            password=conf.get("password", "") or None,
            decode_responses=True,
            socket_timeout=2,
            retry_on_timeout=False,
            protocol=2,  # 兼容旧版 Redis（不发 HELLO 命令）
        )
        _redis_client = redis.Redis(connection_pool=pool)
        _redis_client.ping()
        _redis_available = True
        logger.info("[redis] 连接成功")
        return _redis_client
    except Exception as e:
        _redis_available = False
        logger.warning(f"[redis] 连接失败，降级为无缓存模式: {e}")
        return None


def is_redis_available() -> bool:
    """检查 Redis 是否可用"""
    get_redis()
    return _redis_available
