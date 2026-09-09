"""缓存保护：分布式锁、负缓存和 TTL 抖动。"""
from __future__ import annotations

import random
import time
import uuid


def _suffix_from_exact_key(exact_key: str) -> str:
    return exact_key.rsplit(":", 1)[-1]


def build_lock_key(exact_key: str) -> str:
    return f"semantic:lock:{_suffix_from_exact_key(exact_key)}"


def build_null_key(exact_key: str) -> str:
    return f"semantic:null:{_suffix_from_exact_key(exact_key)}"


def add_ttl_jitter(ttl_seconds: int, jitter_seconds: int = 300, random_value: float | None = None) -> int:
    """给 TTL 增加正向随机抖动，避免大量 key 同时过期。"""
    if ttl_seconds <= 0 or jitter_seconds <= 0:
        return ttl_seconds
    value = random.random() if random_value is None else random_value
    return ttl_seconds + int(jitter_seconds * value)


class CacheGuard:
    def __init__(
        self,
        redis_client=None,
        lock_ttl_seconds: int = 30,
        null_ttl_seconds: int = 60,
        wait_timeout_seconds: float = 2.0,
        wait_interval_seconds: float = 0.1,
    ):
        self.redis = redis_client
        self.lock_ttl_seconds = lock_ttl_seconds
        self.null_ttl_seconds = null_ttl_seconds
        self.wait_timeout_seconds = wait_timeout_seconds
        self.wait_interval_seconds = wait_interval_seconds

    def acquire_lock(self, exact_key: str) -> str | None:
        if not self.redis:
            return None
        token = str(uuid.uuid4())
        try:
            acquired = self.redis.set(
                build_lock_key(exact_key),
                token,
                nx=True,
                ex=self.lock_ttl_seconds,
            )
            return token if acquired else None
        except Exception:
            return None

    def release_lock(self, exact_key: str, token: str | None) -> None:
        if not self.redis or not token:
            return
        lock_key = build_lock_key(exact_key)
        try:
            current = self.redis.get(lock_key)
            if current == token:
                self.redis.delete(lock_key)
        except Exception:
            pass

    def wait_for_exact_answer(self, exact_key: str) -> str | None:
        if not self.redis:
            return None
        deadline = time.time() + self.wait_timeout_seconds
        while time.time() < deadline:
            try:
                cached = self.redis.get(exact_key)
                if cached:
                    return cached
            except Exception:
                return None
            time.sleep(self.wait_interval_seconds)
        return None

    def has_null_marker(self, exact_key: str) -> bool:
        if not self.redis:
            return False
        try:
            return bool(self.redis.get(build_null_key(exact_key)))
        except Exception:
            return False

    def store_null_marker(self, exact_key: str) -> None:
        if not self.redis:
            return
        try:
            self.redis.setex(build_null_key(exact_key), self.null_ttl_seconds, "1")
        except Exception:
            pass

    def clear_null_marker(self, exact_key: str) -> None:
        if not self.redis:
            return
        try:
            self.redis.delete(build_null_key(exact_key))
        except Exception:
            pass


def get_cache_guard() -> CacheGuard:
    try:
        from cache.redis_client import get_redis
        redis_client = get_redis()
    except Exception:
        redis_client = None
    return CacheGuard(redis_client=redis_client)
