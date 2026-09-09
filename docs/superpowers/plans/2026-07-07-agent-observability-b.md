# Agent 可观测性 B 计划 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 为现有 FastAPI + LangChain Agent 系统增加标准工程版可观测性，覆盖 trace、metric、成本估算和管理员汇总接口。

**Architecture:** 新增独立 `observability/` 包，业务模块只调用小型 helper，避免把 Prometheus/OpenTelemetry 细节散落到 Agent 逻辑里。OpenTelemetry 和 Prometheus 作为可选依赖处理，缺失时自动降级，保证项目当前环境仍可运行。

**Tech Stack:** Python、FastAPI、LangChain middleware、YAML config、pytest、可选 OpenTelemetry、可选 prometheus-client。

---

## 文件结构

- Create: `config/observability.yml`，观测性开关、采样、模型价格配置。
- Modify: `utils/config_handler.py`，加载 `observability.yml` 并支持环境变量覆盖。
- Create: `observability/__init__.py`，包导出。
- Create: `observability/context.py`，提取低基数上下文维度。
- Create: `observability/cost.py`，token 和成本估算。
- Create: `observability/metrics.py`，指标记录、Prometheus 文本导出、进程内 summary。
- Create: `observability/tracing.py`，OpenTelemetry 可选初始化和 span helper。
- Create: `observability/events.py`，结构化 JSON 事件日志。
- Modify: `api/main.py`，初始化 tracing 并注册 `/metrics`。
- Modify: `api/admin.py`，新增观测性 summary/health 接口。
- Modify: `api/chat.py`，记录请求、缓存、流式输出、错误、首 token 延迟和成本节省。
- Modify: `agent/supervisor.py`，记录分类 span、耗时、模型调用估算。
- Modify: `agent/tools/middleware.py`，记录工具调用、模型前后、记忆召回/保存事件。
- Modify: `rag/rag_service.py`，记录 query rewrite、retrieval、summary 指标。
- Modify: `cache/llm_cache.py`，记录 LLM 缓存命中/未命中和节省成本。
- Modify: `cache/embedding_cache.py`，记录 Embedding 缓存命中/未命中和节省成本。
- Test: `tests/test_observability_cost.py`
- Test: `tests/test_observability_metrics.py`
- Test: `tests/test_observability_tracing.py`
- Test: `tests/test_admin_observability.py`

## Task 1: 成本估算器

**Files:**
- Create: `tests/test_observability_cost.py`
- Create: `observability/cost.py`
- Create: `observability/context.py`
- Create: `config/observability.yml`
- Modify: `utils/config_handler.py`

- [ ] **Step 1: Write failing tests**

```python
from observability.cost import estimate_text_tokens, estimate_chat_cost, estimate_cache_saving


def test_estimate_text_tokens_uses_character_fallback():
    assert estimate_text_tokens("扫地机器人边刷多久换一次？") >= 1


def test_estimate_chat_cost_uses_configured_model_price():
    result = estimate_chat_cost(
        model_name="mimo-v2.5-pro",
        input_text="问题",
        output_text="回答",
        operation="agent_reasoning",
        pricing={
            "mimo-v2.5-pro": {
                "input_per_1k": 0.01,
                "output_per_1k": 0.02,
            }
        },
    )

    assert result.model == "mimo-v2.5-pro"
    assert result.operation == "agent_reasoning"
    assert result.input_tokens >= 1
    assert result.output_tokens >= 1
    assert result.cost > 0


def test_unknown_model_records_tokens_with_zero_cost():
    result = estimate_chat_cost(
        model_name="unknown",
        input_text="问题",
        output_text="回答",
        operation="agent_reasoning",
        pricing={},
    )

    assert result.input_tokens >= 1
    assert result.output_tokens >= 1
    assert result.cost == 0


def test_estimate_cache_saving_marks_operation():
    result = estimate_cache_saving(
        model_name="mimo-v2.5-pro",
        input_text="问题",
        output_text="缓存回答",
        layer="semantic",
        pricing={
            "mimo-v2.5-pro": {
                "input_per_1k": 0.01,
                "output_per_1k": 0.02,
            }
        },
    )

    assert result.operation == "cache_saving:semantic"
    assert result.cost > 0
```

- [ ] **Step 2: Run failing tests**

Run: `python -m pytest tests/test_observability_cost.py -q`
Expected: FAIL because `observability.cost` does not exist.

- [ ] **Step 3: Implement minimal code**

Create dataclass `CostEstimate`, character fallback token estimator, pricing reader, and public functions shown in the test.

- [ ] **Step 4: Run passing tests**

Run: `python -m pytest tests/test_observability_cost.py -q`
Expected: PASS.

## Task 2: 指标系统和导出

**Files:**
- Create: `tests/test_observability_metrics.py`
- Create: `observability/metrics.py`

- [ ] **Step 1: Write failing tests**

```python
from observability.metrics import (
    reset_observability_metrics,
    record_chat_request,
    record_model_usage,
    record_cache_event,
    get_observability_summary,
    render_prometheus_metrics,
)


def test_metrics_summary_records_chat_and_model_usage():
    reset_observability_metrics()

    record_chat_request(intent="qa", source="model", status="ok", latency_seconds=1.25, first_token_seconds=0.2, chunks=3)
    record_model_usage(model="mimo-v2.5-pro", operation="agent_reasoning", status="ok", latency_seconds=0.5, input_tokens=10, output_tokens=20, cost=0.03)

    summary = get_observability_summary()

    assert summary["requests"]["total"] == 1
    assert summary["requests"]["by_status"]["ok"] == 1
    assert summary["model"]["calls"] == 1
    assert summary["model"]["input_tokens"] == 10
    assert summary["model"]["output_tokens"] == 20
    assert summary["cost"]["model_total"] == 0.03


def test_cache_event_records_saving():
    reset_observability_metrics()

    record_cache_event(layer="semantic", event="hit", source="semantic", saved_cost=0.05)

    summary = get_observability_summary()

    assert summary["cache"]["events"]["semantic:hit"] == 1
    assert summary["cost"]["cache_saved"] == 0.05


def test_prometheus_render_contains_agent_metrics():
    reset_observability_metrics()
    record_chat_request(intent="qa", source="cache", status="ok", latency_seconds=0.1)

    text = render_prometheus_metrics()

    assert "agent_chat_requests_total" in text
    assert 'intent="qa"' in text
```

- [ ] **Step 2: Run failing tests**

Run: `python -m pytest tests/test_observability_metrics.py -q`
Expected: FAIL because `observability.metrics` does not exist.

- [ ] **Step 3: Implement minimal code**

Implement in-process counters protected by `threading.Lock`, optional `prometheus_client` usage, and fallback text rendering.

- [ ] **Step 4: Run passing tests**

Run: `python -m pytest tests/test_observability_metrics.py -q`
Expected: PASS.

## Task 3: Trace 降级 helper

**Files:**
- Create: `tests/test_observability_tracing.py`
- Create: `observability/tracing.py`

- [ ] **Step 1: Write failing tests**

```python
from observability.tracing import get_tracing_health, init_tracing, start_span


def test_start_span_works_when_disabled():
    init_tracing({"enabled": False})

    with start_span("unit.test") as span:
        span.set_attribute("request.id", "abc")
        span.record_exception(ValueError("boom"))

    assert get_tracing_health()["enabled"] is False


def test_start_span_fail_open_when_optional_dependency_missing():
    init_tracing({"enabled": True, "otlp_endpoint": ""})

    with start_span("unit.test") as span:
        span.set_attribute("component", "test")

    health = get_tracing_health()
    assert "available" in health
```

- [ ] **Step 2: Run failing tests**

Run: `python -m pytest tests/test_observability_tracing.py -q`
Expected: FAIL because tracing helper does not exist.

- [ ] **Step 3: Implement minimal code**

Implement `NoopSpan`, `start_span`, `init_tracing`, and `get_tracing_health`.

- [ ] **Step 4: Run passing tests**

Run: `python -m pytest tests/test_observability_tracing.py -q`
Expected: PASS.

## Task 4: FastAPI 和 Admin 接口

**Files:**
- Create: `tests/test_admin_observability.py`
- Modify: `api/main.py`
- Modify: `api/admin.py`
- Create: `observability/events.py`

- [ ] **Step 1: Write failing tests**

```python
from fastapi.testclient import TestClient

from api.main import app


def test_metrics_endpoint_returns_prometheus_text():
    client = TestClient(app)

    response = client.get("/metrics")

    assert response.status_code == 200
    assert "agent_chat_requests_total" in response.text


def test_observability_health_requires_admin(monkeypatch):
    monkeypatch.setattr("api.admin.require_admin", lambda: {"id": 1, "role": "admin"})
```

Use dependency override in implementation test if direct monkeypatch does not affect router-bound dependency.

- [ ] **Step 2: Run failing tests**

Run: `python -m pytest tests/test_admin_observability.py -q`
Expected: FAIL because `/metrics` and admin observability routes are missing.

- [ ] **Step 3: Implement minimal code**

Register `/metrics` in `api/main.py`; add `/api/admin/observability/summary` and `/api/admin/observability/health` in `api/admin.py`.

- [ ] **Step 4: Run passing tests**

Run: `python -m pytest tests/test_admin_observability.py -q`
Expected: PASS.

## Task 5: 业务链路埋点

**Files:**
- Modify: `api/chat.py`
- Modify: `agent/supervisor.py`
- Modify: `agent/tools/middleware.py`
- Modify: `rag/rag_service.py`
- Modify: `cache/llm_cache.py`
- Modify: `cache/embedding_cache.py`

- [ ] **Step 1: Add focused tests where practical**

Extend existing tests to assert metrics summary changes for cache hit, tool event helper, and RAG retrieval.

- [ ] **Step 2: Run tests and watch failures**

Run: `python -m pytest tests/test_observability_metrics.py tests/test_rag_logging.py tests/test_agent_streaming.py -q`
Expected: FAIL for new expectations before instrumentation.

- [ ] **Step 3: Implement instrumentation**

Add span and metric calls around request lifecycle, supervisor classify, tool call, RAG rewrite/retrieve/summarize, and cache wrappers. All calls must be wrapped by fail-open helpers.

- [ ] **Step 4: Run focused tests**

Run: `python -m pytest tests/test_observability_metrics.py tests/test_rag_logging.py tests/test_agent_streaming.py -q`
Expected: PASS.

## Task 6: Full verification and commit

**Files:**
- Modify as needed from previous tasks.

- [ ] **Step 1: Run full backend tests**

Run: `python -m pytest -q`
Expected: PASS.

- [ ] **Step 2: Inspect git diff**

Run: `git status --short --branch`
Expected: only intended observability files and docs changed.

- [ ] **Step 3: Commit**

Run:

```bash
git add config/observability.yml utils/config_handler.py observability tests api agent rag cache docs/superpowers/plans/2026-07-07-agent-observability-b.md
git commit -m "feat: add agent observability"
```

Expected: commit succeeds.

## 自查

- 设计里的 trace、metric、cost、admin API、fail-open、安全脱敏和测试都有对应任务。
- 第一版不部署 Grafana/Collector，符合范围。
- 计划中的函数名与文件路径在各任务间保持一致。
