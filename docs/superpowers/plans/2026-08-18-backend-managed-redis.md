# Backend-Managed Redis Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Start the local Redis executable with the FastAPI backend when Redis is unavailable, without registering a Windows service.

**Architecture:** A focused `RedisProcessManager` owns only process lifecycle: it reuses a reachable Redis, otherwise launches `F:\\redis\\redis-server.exe` with its existing configuration and waits for readiness. FastAPI lifespan calls it at startup and shutdown, while the existing cache client retains all Redis protocol and fallback behavior.

**Tech Stack:** Python 3.10+, FastAPI lifespan, `subprocess`, `socket`, pytest monkeypatching.

---

### Task 1: Add Redis process lifecycle manager

**Files:**
- Create: `utils/redis_process_manager.py`
- Test: `tests/test_redis_process_manager.py`

- [ ] **Step 1: Write failing tests for reuse and owned-process shutdown**

```python
def test_reuses_reachable_redis_without_starting_or_stopping_process():
    manager = RedisProcessManager(
        host="127.0.0.1", port=6379, process_factory=fail_if_called,
        wait_for_ready=lambda: True,
    )
    manager._is_reachable = lambda: True
    assert manager.ensure_running() is False
    manager.stop_owned_process()


def test_starts_unreachable_redis_and_stops_owned_process():
    process = FakeProcess()
    manager = RedisProcessManager(
        host="127.0.0.1", port=6379, process_factory=lambda *args, **kwargs: process,
        wait_for_ready=lambda: True,
    )
    manager._is_reachable = lambda: False
    assert manager.ensure_running() is True
    manager.stop_owned_process()
    assert process.terminated is True
```

- [ ] **Step 2: Run the tests to verify they fail because the module is missing**

Run: `python -m pytest tests/test_redis_process_manager.py -q`

Expected: import failure for `utils.redis_process_manager`.

- [ ] **Step 3: Implement the minimal manager**

```python
class RedisProcessManager:
    def ensure_running(self) -> bool:
        if self._is_reachable():
            return False
        self._owned_process = self._process_factory(
            [str(self.server_path), str(self.config_path)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        if not self._wait_for_ready():
            self.stop_owned_process()
        return self._owned_process is not None

    def stop_owned_process(self) -> None:
        if self._owned_process and self._owned_process.poll() is None:
            self._owned_process.terminate()
        self._owned_process = None
```

The constructor resolves `F:\\redis\\redis-server.exe` and `F:\\redis\\redis.windows.conf`, reads host/port from `config/redis.yml`, handles missing files and process errors by logging a warning, and returns `False` without raising.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m pytest tests/test_redis_process_manager.py -q`

Expected: all manager tests pass without starting a real Redis instance.

- [ ] **Step 5: Commit the manager and its tests**

```bash
git add utils/redis_process_manager.py tests/test_redis_process_manager.py
git commit -m "feat: manage local redis with backend lifecycle"
```

### Task 2: Connect the manager to FastAPI lifespan

**Files:**
- Modify: `api/main.py`
- Modify: `tests/test_redis_process_manager.py`

- [ ] **Step 1: Write a failing lifespan test**

```python
def test_lifespan_starts_manager_then_stops_it(monkeypatch):
    manager = FakeManager()
    monkeypatch.setattr(main, "redis_process_manager", manager)
    with TestClient(main.app):
        assert manager.ensure_calls == 1
    assert manager.stop_calls == 1
```

- [ ] **Step 2: Run the test to verify it fails because the app has no lifespan hook**

Run: `python -m pytest tests/test_redis_process_manager.py::test_lifespan_starts_manager_then_stops_it -q`

Expected: assertion failure because `ensure_running()` is not called.

- [ ] **Step 3: Implement the lifespan hook**

```python
@asynccontextmanager
async def lifespan(app: FastAPI):
    redis_process_manager.ensure_running()
    yield
    redis_process_manager.stop_owned_process()


app = FastAPI(title="MultiMindAgent API", version="1.0.0", lifespan=lifespan)
```

The module-level manager is constructed once so reload child processes each own only their own Redis child; a reachable Redis is always reused.

- [ ] **Step 4: Run manager tests and the existing API route regression test**

Run: `python -m pytest tests/test_redis_process_manager.py tests/test_chat_route.py -q`

Expected: all selected tests pass.

- [ ] **Step 5: Commit integration**

```bash
git add api/main.py tests/test_redis_process_manager.py
git commit -m "feat: start redis with FastAPI lifespan"
```

### Task 3: Verify full regression suite

**Files:**
- Verify only: `api/main.py`, `utils/redis_process_manager.py`, `tests/test_redis_process_manager.py`

- [ ] **Step 1: Run syntax validation**

Run: `python -m compileall -q api utils tests`

Expected: exit code 0.

- [ ] **Step 2: Run the full test suite in an isolated pytest temporary directory**

Run: `python -m pytest -q --basetemp .pytest_tmp/backend-managed-redis`

Expected: all tests pass; pre-existing deprecation warnings may remain.

- [ ] **Step 3: Inspect whitespace and repository state**

Run: `git diff --check; git status --short`

Expected: no whitespace errors and only expected files changed.
