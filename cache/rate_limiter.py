"""请求限流：滑动窗口，基于 Redis"""
import time
from cache.redis_client import get_redis
from utils.logger_handler import logger


class RateLimitExceeded(Exception):
    pass


def check_rate_limit(user_id: str, max_per_minute: int = 30) -> bool:
    """检查用户请求频率，超限抛异常"""
    r = get_redis()
    if not r:
        return True  # 无 Redis 时限流降级

    key = f"ratelimit:{user_id}"
    now = time.time()
    window_start = now - 60

    try:
        pipe = r.pipeline()
        pipe.zremrangebyscore(key, 0, window_start)
        pipe.zadd(key, {str(now): now})
        pipe.zcard(key)
        pipe.expire(key, 60)
        results = pipe.execute()

        count = results[2]
        if count > max_per_minute:
            logger.warning(f"[rate_limit] 用户 {user_id} 超限: {count}/{max_per_minute}")
            raise RateLimitExceeded(f"请求过于频繁，每分钟最多 {max_per_minute} 次")

        return True
    except RateLimitExceeded:
        raise
    except Exception as e:
        logger.warning(f"[rate_limit] 限流检查失败: {e}")
        return True  # Redis 异常时限流降级
