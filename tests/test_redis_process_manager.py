import asyncio
import importlib
import logging
import sys
from types import SimpleNamespace


class FakeProcess:
    def __init__(self):
        self.returncode = None
        self.terminated = False

    def poll(self):
        return self.returncode

    def terminate(self):
        self.terminated = True
        self.returncode = 0

    def wait(self, timeout=None):
        return self.returncode


def _manager(tmp_path, **kwargs):
    from utils.redis_process_manager import RedisProcessManager

    server_path = tmp_path / "redis-server.exe"
    config_path = tmp_path / "redis.windows.conf"
    server_path.touch()
    config_path.touch()
    return RedisProcessManager(
        server_path=server_path,
        config_path=config_path,
        **kwargs,
    )


def test_reuses_reachable_redis_without_starting_or_stopping_process(tmp_path):
    def fail_if_called(*args, **kwargs):
        raise AssertionError("已有 Redis 时不应创建进程")

    manager = _manager(tmp_path, process_factory=fail_if_called)
    manager._is_reachable = lambda: True

    assert manager.ensure_running() is False
    manager.stop_owned_process()


def test_starts_unreachable_redis_and_stops_owned_process(tmp_path):
    process = FakeProcess()
    manager = _manager(
        tmp_path,
        process_factory=lambda *args, **kwargs: process,
        readiness_waiter=lambda: True,
    )
    manager._is_reachable = lambda: False

    assert manager.ensure_running() is True
    manager.stop_owned_process()

    assert process.terminated is True


def test_failed_redis_start_degrades_without_raising(tmp_path):
    process = FakeProcess()
    manager = _manager(
        tmp_path,
        process_factory=lambda *args, **kwargs: process,
        readiness_waiter=lambda: False,
    )
    manager._is_reachable = lambda: False

    assert manager.ensure_running() is False
    assert process.terminated is True


def test_lifespan_starts_manager_then_stops_it(monkeypatch):
    sys.modules.pop("api.main", None)
    monkeypatch.setattr(logging, "FileHandler", lambda *args, **kwargs: logging.NullHandler())
    main = importlib.import_module("api.main")

    manager = SimpleNamespace(ensure_calls=0, stop_calls=0)
    manager.ensure_running = lambda: setattr(manager, "ensure_calls", manager.ensure_calls + 1)
    manager.stop_owned_process = lambda: setattr(manager, "stop_calls", manager.stop_calls + 1)
    monkeypatch.setattr(main, "redis_process_manager", manager)

    async def exercise_lifespan():
        async with main.lifespan(main.app):
            assert manager.ensure_calls == 1
        assert manager.stop_calls == 1

    asyncio.run(exercise_lifespan())
