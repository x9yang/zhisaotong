from cache.cache_guard import CacheGuard, add_ttl_jitter, build_lock_key, build_null_key


class FakeRedis:
    def __init__(self):
        self.values = {}
        self.deleted = []

    def set(self, key, value, nx=False, ex=None):
        if nx and key in self.values:
            return False
        self.values[key] = {"value": value, "ttl": ex}
        return True

    def setex(self, key, ttl, value):
        self.values[key] = {"value": value, "ttl": ttl}
        return True

    def get(self, key):
        item = self.values.get(key)
        if not item:
            return None
        return item["value"]

    def delete(self, key):
        self.deleted.append(key)
        self.values.pop(key, None)
        return 1


def test_ttl_jitter_keeps_ttl_in_expected_range():
    assert add_ttl_jitter(100, jitter_seconds=10, random_value=0.0) == 100
    assert add_ttl_jitter(100, jitter_seconds=10, random_value=1.0) == 110


def test_lock_and_null_keys_are_separate_from_answer_key():
    exact_key = "semantic:exact:abc"

    assert build_lock_key(exact_key) == "semantic:lock:abc"
    assert build_null_key(exact_key) == "semantic:null:abc"


def test_guard_allows_only_one_lock_holder_and_releases_lock():
    redis = FakeRedis()
    guard = CacheGuard(redis_client=redis, lock_ttl_seconds=15)

    token = guard.acquire_lock("semantic:exact:abc")
    second_token = guard.acquire_lock("semantic:exact:abc")
    lock_ttl = redis.values["semantic:lock:abc"]["ttl"]
    guard.release_lock("semantic:exact:abc", token)

    assert token
    assert second_token is None
    assert lock_ttl == 15
    assert "semantic:lock:abc" in redis.deleted


def test_guard_records_short_null_marker():
    redis = FakeRedis()
    guard = CacheGuard(redis_client=redis, null_ttl_seconds=45)

    guard.store_null_marker("semantic:exact:abc")

    assert guard.has_null_marker("semantic:exact:abc") is True
    assert redis.values["semantic:null:abc"]["ttl"] == 45


def test_guard_clears_null_marker_when_answer_is_ready():
    redis = FakeRedis()
    guard = CacheGuard(redis_client=redis, null_ttl_seconds=45)

    guard.store_null_marker("semantic:exact:abc")
    guard.clear_null_marker("semantic:exact:abc")

    assert guard.has_null_marker("semantic:exact:abc") is False
    assert "semantic:null:abc" in redis.deleted
