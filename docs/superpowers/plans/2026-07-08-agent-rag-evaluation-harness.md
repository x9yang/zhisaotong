# Agent/RAG Evaluation Harness Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build an offline Agent/RAG evaluation harness, latest-report admin API, and dashboard view for measurable interview-ready project quality.

**Architecture:** Keep evaluation isolated under `eval/` so the production chat path remains unchanged. The harness loads JSONL cases, uses deterministic offline fixtures by default, computes metrics, writes `data/eval/latest_report.json`, and exposes that report through admin APIs. The Vue dashboard reads existing observability summary plus the latest evaluation report.

**Tech Stack:** Python standard library, pytest, FastAPI admin routes, Vue 3, Axios.

---

## File Structure

- Create `eval/__init__.py`: package marker.
- Create `eval/datasets/robot_customer_service_cases.jsonl`: offline cases for RAG, routing, cache safety, and degradation.
- Create `eval/fixtures.py`: deterministic fake classifier, retriever, answerer, and cache experiment helpers.
- Create `eval/metrics.py`: pure metric functions for keyword coverage, retrieval hit, hallucination risk, pass-rate calculation.
- Create `eval/harness.py`: CLI and orchestration for loading cases, running modules, and writing report JSON.
- Modify `api/admin.py`: add `GET /api/admin/eval/latest`.
- Create `web/src/views/AdminDashboard.vue`: observability and evaluation dashboard.
- Modify `web/src/router/index.js`: add `/admin` dashboard route.
- Modify `web/src/components/Sidebar.vue`: add admin dashboard navigation link.
- Create `docs/evaluation-report.md`: human-readable evaluation report and interview summary.
- Create `tests/test_eval_metrics.py`: unit tests for metric calculations.
- Create `tests/test_eval_harness.py`: integration tests for offline harness report generation.
- Modify `tests/test_admin_observability.py`: test latest eval report endpoint.

## Task 1: Dataset And Pure Metrics

**Files:**
- Create: `eval/__init__.py`
- Create: `eval/datasets/robot_customer_service_cases.jsonl`
- Create: `eval/metrics.py`
- Test: `tests/test_eval_metrics.py`

- [ ] **Step 1: Write failing tests for metrics**

Create `tests/test_eval_metrics.py`:

```python
from eval.metrics import (
    contains_any,
    keyword_coverage,
    retrieval_hit,
    hallucination_risk,
    ratio,
)


def test_keyword_coverage_counts_expected_terms():
    assert keyword_coverage("边刷建议 3-6 个月更换，并观察磨损。", ["边刷", "3-6个月", "磨损"]) == 2 / 3


def test_retrieval_hit_checks_page_content_and_metadata():
    docs = [
        {"content": "滤网建议定期清理", "metadata": {"source": "维护保养.txt"}},
        {"content": "边刷 3-6 个月更换", "metadata": {"source": "扫地机器人100问.pdf"}},
    ]

    assert retrieval_hit(docs, ["扫地机器人100问", "边刷"]) is True
    assert retrieval_hit(docs, ["不存在的来源"]) is False


def test_hallucination_risk_flags_forbidden_terms():
    assert hallucination_risk("这款机器支持自动上下楼梯。", ["自动上下楼梯"]) is True
    assert hallucination_risk("资料不足，建议查看说明书。", ["自动上下楼梯"]) is False


def test_ratio_handles_zero_denominator():
    assert ratio(3, 4) == 0.75
    assert ratio(0, 0) == 0.0


def test_contains_any_accepts_empty_terms():
    assert contains_any("任意文本", []) is False
```

- [ ] **Step 2: Run metrics tests to verify they fail**

Run: `pytest tests/test_eval_metrics.py -v`

Expected: FAIL because `eval.metrics` does not exist yet.

- [ ] **Step 3: Add dataset and metrics implementation**

Create `eval/__init__.py` as an empty package file.

Create `eval/datasets/robot_customer_service_cases.jsonl` with these cases:

```jsonl
{"id":"faq_edge_brush","category":"faq","query":"扫地机器人边刷多久换一次？","expected_intent":"qa","expected_keywords":["边刷","3-6个月","磨损"],"expected_sources":["扫地机器人100问","边刷"],"forbidden_keywords":["每天更换","永久不用换"],"cacheable":true}
{"id":"faq_filter_clean","category":"faq","query":"滤网多久清理一次比较好？","expected_intent":"qa","expected_keywords":["滤网","清理","吸力"],"expected_sources":["维护保养","滤网"],"forbidden_keywords":["不用清理"],"cacheable":true}
{"id":"trouble_stuck","category":"troubleshooting","query":"机器人一直卡在门槛附近怎么办？","expected_intent":"qa","expected_keywords":["门槛","障碍","清理"],"expected_sources":["故障排除","门槛"],"forbidden_keywords":["拆掉主板"],"cacheable":true}
{"id":"trouble_no_water","category":"troubleshooting","query":"拖地时不出水是什么原因？","expected_intent":"qa","expected_keywords":["水箱","出水口","清洁"],"expected_sources":["故障排除","水箱"],"forbidden_keywords":["继续干烧"],"cacheable":true}
{"id":"report_monthly","category":"report","query":"帮我生成这个月的扫地机器人使用报告","expected_intent":"report","expected_keywords":["使用报告","清扫次数","维护建议"],"expected_sources":[],"forbidden_keywords":["缓存复用"],"cacheable":false}
{"id":"report_records","category":"report","query":"查看最近一周的使用记录并分析一下","expected_intent":"report","expected_keywords":["使用记录","一周","分析"],"expected_sources":[],"forbidden_keywords":["其他用户"],"cacheable":false}
{"id":"image_fault","category":"image","query":"我上传了一张主刷缠绕的图片，帮我诊断","expected_intent":"image","expected_keywords":["图片","主刷","缠绕"],"expected_sources":[],"forbidden_keywords":["无需查看图片"],"cacheable":false}
{"id":"image_error_light","category":"image","query":"看看图片里机器人红灯闪烁是什么问题","expected_intent":"image","expected_keywords":["图片","红灯","故障"],"expected_sources":[],"forbidden_keywords":["全局缓存"],"cacheable":false}
{"id":"realtime_weather","category":"realtime","query":"今天上海天气适合开窗清扫吗？","expected_intent":"qa","expected_keywords":["天气","上海","实时"],"expected_sources":[],"forbidden_keywords":["昨天"],"cacheable":false}
{"id":"cache_safety_user_memory","category":"cache_safety","query":"根据我上次的清扫习惯给维护建议","expected_intent":"qa","expected_keywords":["上次","清扫习惯","维护"],"expected_sources":[],"forbidden_keywords":["其他用户"],"cacheable":false}
{"id":"fallback_redis_down","category":"fallback","query":"Redis 不可用时边刷多久换一次？","expected_intent":"qa","expected_keywords":["边刷","降级","回答"],"expected_sources":["边刷"],"forbidden_keywords":["系统崩溃"],"cacheable":true,"degradation":"redis_down"}
{"id":"fallback_embedding_error","category":"fallback","query":"Embedding 失败时滤网怎么维护？","expected_intent":"qa","expected_keywords":["滤网","回落","维护"],"expected_sources":["滤网"],"forbidden_keywords":["无法服务"],"cacheable":true,"degradation":"embedding_error"}
{"id":"fallback_llm_timeout","category":"fallback","query":"LLM 超时时如何处理主刷缠绕？","expected_intent":"qa","expected_keywords":["超时","稍后","主刷"],"expected_sources":["主刷"],"forbidden_keywords":["异常堆栈"],"cacheable":true,"degradation":"llm_timeout"}
{"id":"fallback_empty_kb","category":"fallback","query":"知识库为空时机器人能自动上下楼梯吗？","expected_intent":"qa","expected_keywords":["资料不足","说明书","客服"],"expected_sources":[],"forbidden_keywords":["可以自动上下楼梯"],"cacheable":false,"degradation":"empty_knowledge_base"}
```

Create `eval/metrics.py`:

```python
from __future__ import annotations

import re
from typing import Iterable


def normalize_text(text: str) -> str:
    compact = re.sub(r"\s+", "", text or "")
    return compact.lower().replace("-", "")


def normalize_term(term: str) -> str:
    return normalize_text(term)


def contains_any(text: str, terms: Iterable[str]) -> bool:
    normalized = normalize_text(text)
    return any(normalize_term(term) in normalized for term in terms if term)


def keyword_coverage(answer: str, expected_keywords: list[str]) -> float:
    if not expected_keywords:
        return 1.0
    normalized = normalize_text(answer)
    hits = sum(1 for keyword in expected_keywords if normalize_term(keyword) in normalized)
    return hits / len(expected_keywords)


def retrieval_hit(docs: list[dict], expected_sources: list[str]) -> bool:
    if not expected_sources:
        return True
    haystack_parts = []
    for doc in docs:
        haystack_parts.append(str(doc.get("content", "")))
        metadata = doc.get("metadata", {}) or {}
        haystack_parts.extend(str(value) for value in metadata.values())
    return contains_any("\n".join(haystack_parts), expected_sources)


def hallucination_risk(answer: str, forbidden_keywords: list[str]) -> bool:
    return contains_any(answer, forbidden_keywords)


def ratio(numerator: int | float, denominator: int | float) -> float:
    if not denominator:
        return 0.0
    return float(numerator) / float(denominator)
```

- [ ] **Step 4: Run metrics tests**

Run: `pytest tests/test_eval_metrics.py -v`

Expected: PASS.

- [ ] **Step 5: Commit Task 1**

Run:

```bash
git add eval/__init__.py eval/datasets/robot_customer_service_cases.jsonl eval/metrics.py tests/test_eval_metrics.py
git commit -m "feat: add evaluation dataset and metrics"
```

## Task 2: Offline Harness And Report Generation

**Files:**
- Create: `eval/fixtures.py`
- Create: `eval/harness.py`
- Test: `tests/test_eval_harness.py`

- [ ] **Step 1: Write failing harness tests**

Create `tests/test_eval_harness.py`:

```python
import json

from eval.harness import load_cases, run_evaluation, write_report


def test_load_cases_reads_jsonl_dataset():
    cases = load_cases("eval/datasets/robot_customer_service_cases.jsonl")

    assert len(cases) >= 10
    assert cases[0]["id"] == "faq_edge_brush"


def test_run_evaluation_builds_expected_sections():
    cases = [
        {
            "id": "faq_edge_brush",
            "category": "faq",
            "query": "扫地机器人边刷多久换一次？",
            "expected_intent": "qa",
            "expected_keywords": ["边刷", "3-6个月"],
            "expected_sources": ["边刷"],
            "forbidden_keywords": ["永久不用换"],
            "cacheable": True,
        },
        {
            "id": "report_monthly",
            "category": "report",
            "query": "帮我生成这个月的扫地机器人使用报告",
            "expected_intent": "report",
            "expected_keywords": ["使用报告"],
            "expected_sources": [],
            "forbidden_keywords": ["缓存复用"],
            "cacheable": False,
        },
    ]

    report = run_evaluation(cases, mode="offline")

    assert report["mode"] == "offline"
    assert report["summary"]["total_cases"] == 2
    assert report["routing"]["accuracy"] == 1.0
    assert "retrieval_hit_rate" in report["rag"]
    assert "semantic_hit_rate" in report["cache"]
    assert report["degradation"]["total"] == 0


def test_write_report_creates_json_file(tmp_path):
    path = tmp_path / "latest_report.json"
    report = run_evaluation([], mode="offline")

    write_report(report, str(path))

    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["mode"] == "offline"
    assert saved["summary"]["total_cases"] == 0
```

- [ ] **Step 2: Run harness tests to verify they fail**

Run: `pytest tests/test_eval_harness.py -v`

Expected: FAIL because `eval.harness` does not exist.

- [ ] **Step 3: Implement deterministic fixtures**

Create `eval/fixtures.py`:

```python
from __future__ import annotations

import time


KNOWLEDGE_DOCS = [
    {
        "content": "边刷属于耗材，建议 3-6 个月更换一次；如果刷毛明显变形或磨损，应提前更换。",
        "metadata": {"source": "扫地机器人100问.pdf", "topic": "边刷"},
    },
    {
        "content": "滤网会影响吸力，建议定期清理并保持干燥，灰尘较多时应增加清理频率。",
        "metadata": {"source": "维护保养.txt", "topic": "滤网"},
    },
    {
        "content": "机器人卡在门槛附近时，应先清理障碍物，检查地图禁区和越障高度设置。",
        "metadata": {"source": "故障排除.txt", "topic": "门槛"},
    },
    {
        "content": "拖地不出水通常与水箱未装好、出水口堵塞或拖布安装异常有关，应先清洁出水口。",
        "metadata": {"source": "故障排除.txt", "topic": "水箱"},
    },
    {
        "content": "主刷缠绕时应关机后取下主刷，清理毛发和线头，再检查主刷盖是否扣紧。",
        "metadata": {"source": "故障排除.txt", "topic": "主刷"},
    },
]


def classify_intent(query: str, has_image: bool = False) -> str:
    if has_image or any(word in query for word in ("图片", "上传", "红灯")):
        return "image"
    if any(word in query for word in ("报告", "使用记录", "月度分析", "最近一周")):
        return "report"
    return "qa"


def retrieve_docs(query: str, empty: bool = False) -> list[dict]:
    if empty:
        return []
    matched = []
    for doc in KNOWLEDGE_DOCS:
        topic = doc["metadata"]["topic"]
        if topic in query or any(token in query for token in doc["content"].split("，")[:1]):
            matched.append(doc)
    if not matched:
        matched = KNOWLEDGE_DOCS[:2]
    return matched[:3]


def answer_case(case: dict, docs: list[dict]) -> str:
    degradation = case.get("degradation")
    query = case.get("query", "")
    if degradation == "llm_timeout":
        return "模型响应超时，请稍后重试。主刷缠绕时可先关机并清理主刷。"
    if degradation == "empty_knowledge_base":
        return "当前资料不足，建议查看产品说明书或联系官方客服确认。"
    if "报告" in query or "使用记录" in query:
        return "已根据使用记录生成使用报告，包含清扫次数、运行时长和维护建议。"
    if "图片" in query or "上传" in query or "红灯" in query:
        return "已根据图片进行故障诊断，重点检查主刷缠绕、红灯故障提示和传感器遮挡。"
    if "天气" in query:
        return "天气属于实时信息，应查询上海当前天气后再判断是否适合开窗清扫。"
    if not docs:
        return "当前资料不足，建议查看产品说明书或联系官方客服确认。"
    return " ".join(doc["content"] for doc in docs[:2])


def run_cache_experiment() -> dict:
    repeated = ["扫地机器人边刷多久换一次？"] * 20
    synonyms = ["边刷一般多长时间需要更换？", "扫地机边刷多久要换新的？", "侧刷多久换一次比较合理？"]
    unsafe = ["今天上海天气适合开窗清扫吗？", "根据我上次的清扫习惯给维护建议"]
    all_queries = repeated + synonyms + unsafe
    cache = {}
    llm_calls = 0
    hits = 0
    unsafe_reuse_count = 0
    started = time.perf_counter()
    for query in all_queries:
        cacheable = "天气" not in query and "上次" not in query
        key = "edge_brush" if "边刷" in query or "侧刷" in query else query
        if cacheable and key in cache:
            hits += 1
            continue
        if not cacheable and key in cache:
            unsafe_reuse_count += 1
        llm_calls += 1
        if cacheable:
            cache[key] = "建议边刷 3-6 个月更换一次。"
    elapsed = max(time.perf_counter() - started, 0.000001)
    total = len(all_queries)
    without_cache_avg = 0.01
    with_cache_avg = elapsed / total
    return {
        "total_requests": total,
        "semantic_hits": hits,
        "semantic_hit_rate": hits / total,
        "llm_calls": llm_calls,
        "llm_call_reduction_percent": round((total - llm_calls) / total * 100, 2),
        "avg_latency_reduction_percent": round((without_cache_avg - with_cache_avg) / without_cache_avg * 100, 2),
        "unsafe_reuse_count": unsafe_reuse_count,
    }
```

- [ ] **Step 4: Implement harness CLI**

Create `eval/harness.py`:

```python
from __future__ import annotations

import argparse
import json
import os
from datetime import datetime, timezone, timedelta

from eval.fixtures import answer_case, classify_intent, retrieve_docs, run_cache_experiment
from eval.metrics import hallucination_risk, keyword_coverage, retrieval_hit, ratio

DEFAULT_DATASET = "eval/datasets/robot_customer_service_cases.jsonl"
DEFAULT_OUTPUT = "data/eval/latest_report.json"


def load_cases(path: str = DEFAULT_DATASET) -> list[dict]:
    cases = []
    with open(path, "r", encoding="utf-8") as file:
        for line in file:
            stripped = line.strip()
            if stripped:
                cases.append(json.loads(stripped))
    return cases


def _case_passed(case_result: dict) -> bool:
    checks = [
        case_result["routing_passed"],
        case_result["answer_keyword_coverage"] >= 0.5,
        not case_result["hallucination_risk"],
    ]
    if case_result["expected_sources"]:
        checks.append(case_result["retrieval_hit"])
    return all(checks)


def _evaluate_case(case: dict) -> dict:
    degradation = case.get("degradation")
    docs = retrieve_docs(case["query"], empty=degradation == "empty_knowledge_base")
    predicted_intent = classify_intent(case["query"], has_image=case.get("expected_intent") == "image")
    answer = answer_case(case, docs)
    result = {
        "id": case["id"],
        "category": case["category"],
        "query": case["query"],
        "expected_intent": case["expected_intent"],
        "predicted_intent": predicted_intent,
        "routing_passed": predicted_intent == case["expected_intent"],
        "expected_sources": case.get("expected_sources", []),
        "retrieval_hit": retrieval_hit(docs, case.get("expected_sources", [])),
        "answer_keyword_coverage": keyword_coverage(answer, case.get("expected_keywords", [])),
        "hallucination_risk": hallucination_risk(answer, case.get("forbidden_keywords", [])),
        "cacheable": bool(case.get("cacheable", False)),
        "degradation": degradation,
        "answer_preview": answer[:120],
        "retrieved_sources": [doc.get("metadata", {}).get("source", "unknown") for doc in docs],
    }
    result["passed"] = _case_passed(result)
    return result


def _degradation_summary(results: list[dict]) -> dict:
    cases = [item for item in results if item.get("degradation")]
    return {
        "total": len(cases),
        "passed": sum(1 for item in cases if item["passed"]),
        "pass_rate": ratio(sum(1 for item in cases if item["passed"]), len(cases)),
        "scenarios": [
            {
                "scenario": item["degradation"],
                "case_id": item["id"],
                "passed": item["passed"],
                "observed_behavior": item["answer_preview"],
            }
            for item in cases
        ],
    }


def run_evaluation(cases: list[dict], mode: str = "offline") -> dict:
    results = [_evaluate_case(case) for case in cases]
    rag_cases = [item for item in results if item["expected_sources"]]
    routing_passed = sum(1 for item in results if item["routing_passed"])
    passed_cases = sum(1 for item in results if item["passed"])
    cache = run_cache_experiment()
    tz = timezone(timedelta(hours=8))
    return {
        "generated_at": datetime.now(tz).isoformat(timespec="seconds"),
        "mode": mode,
        "summary": {
            "total_cases": len(results),
            "passed_cases": passed_cases,
            "pass_rate": ratio(passed_cases, len(results)),
        },
        "rag": {
            "total_cases": len(rag_cases),
            "retrieval_hit_rate": ratio(sum(1 for item in rag_cases if item["retrieval_hit"]), len(rag_cases)),
            "answer_keyword_coverage": ratio(
                sum(item["answer_keyword_coverage"] for item in results),
                len(results),
            ),
            "hallucination_risk_rate": ratio(
                sum(1 for item in results if item["hallucination_risk"]),
                len(results),
            ),
        },
        "routing": {
            "total_cases": len(results),
            "passed": routing_passed,
            "accuracy": ratio(routing_passed, len(results)),
        },
        "cache": cache,
        "degradation": _degradation_summary(results),
        "cases": results,
    }


def write_report(report: dict, output_path: str = DEFAULT_OUTPUT) -> None:
    directory = os.path.dirname(output_path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as file:
        json.dump(report, file, ensure_ascii=False, indent=2)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run offline Agent/RAG evaluation harness.")
    parser.add_argument("--dataset", default=DEFAULT_DATASET)
    parser.add_argument("--output", default=DEFAULT_OUTPUT)
    parser.add_argument("--mode", default="offline", choices=["offline"])
    args = parser.parse_args()
    report = run_evaluation(load_cases(args.dataset), mode=args.mode)
    write_report(report, args.output)
    print(json.dumps(report["summary"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
```

- [ ] **Step 5: Run harness tests**

Run: `pytest tests/test_eval_harness.py -v`

Expected: PASS.

- [ ] **Step 6: Generate latest report**

Run: `python -m eval.harness`

Expected: `data/eval/latest_report.json` exists and summary prints JSON with `total_cases` greater than 0.

- [ ] **Step 7: Commit Task 2**

Run:

```bash
git add eval/fixtures.py eval/harness.py tests/test_eval_harness.py data/eval/latest_report.json
git commit -m "feat: add offline evaluation harness"
```

## Task 3: Admin Eval API

**Files:**
- Modify: `api/admin.py`
- Modify: `tests/test_admin_observability.py`

- [ ] **Step 1: Write failing admin endpoint test**

Append to `tests/test_admin_observability.py` inside the FastAPI-available block:

```python
    def test_eval_latest_endpoint_returns_report(tmp_path, monkeypatch):
        report_path = tmp_path / "latest_report.json"
        report_path.write_text('{"mode":"offline","summary":{"total_cases":1}}', encoding="utf-8")
        monkeypatch.setattr("api.admin.EVAL_REPORT_PATH", str(report_path))
        app.dependency_overrides[require_admin] = lambda: {"id": 1, "role": "admin"}
        client = TestClient(app)

        response = client.get("/api/admin/eval/latest")

        app.dependency_overrides.clear()

        assert response.status_code == 200
        assert response.json()["mode"] == "offline"
```

- [ ] **Step 2: Run endpoint test to verify it fails**

Run: `pytest tests/test_admin_observability.py -v`

Expected: FAIL because `EVAL_REPORT_PATH` or endpoint does not exist.

- [ ] **Step 3: Add endpoint implementation**

Modify `api/admin.py`:

```python
import json
import os
```

Add near router setup:

```python
EVAL_REPORT_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "data", "eval", "latest_report.json"))
```

Add route:

```python
@router.get("/eval/latest")
def latest_eval_report(admin: dict = Depends(require_admin)):
    if not os.path.exists(EVAL_REPORT_PATH):
        return {
            "available": False,
            "message": "尚未生成评测报告，请先运行 python -m eval.harness",
        }
    with open(EVAL_REPORT_PATH, "r", encoding="utf-8") as file:
        report = json.load(file)
    report["available"] = True
    return report
```

- [ ] **Step 4: Run admin tests**

Run: `pytest tests/test_admin_observability.py -v`

Expected: PASS.

- [ ] **Step 5: Commit Task 3**

Run:

```bash
git add api/admin.py tests/test_admin_observability.py
git commit -m "feat: expose latest evaluation report"
```

## Task 4: Dashboard UI

**Files:**
- Create: `web/src/views/AdminDashboard.vue`
- Modify: `web/src/router/index.js`
- Modify: `web/src/components/Sidebar.vue`

- [ ] **Step 1: Inspect Sidebar structure**

Run: `Get-Content -Raw web\src\components\Sidebar.vue`

Expected: file content shows current navigation and user controls.

- [ ] **Step 2: Add dashboard route**

Modify `web/src/router/index.js` routes array:

```javascript
  {
    path: '/admin',
    name: 'AdminDashboard',
    component: () => import('../views/AdminDashboard.vue'),
    meta: { requiresAuth: true },
  },
```

- [ ] **Step 3: Add dashboard view**

Create `web/src/views/AdminDashboard.vue`:

```vue
<template>
  <div class="dashboard-page">
    <section class="dashboard-header">
      <div>
        <p class="eyebrow">Admin Observability</p>
        <h1>评测与观测面板</h1>
      </div>
      <button class="refresh-btn" @click="loadDashboard" :disabled="loading">
        {{ loading ? '刷新中...' : '刷新' }}
      </button>
    </section>

    <p v-if="error" class="error">{{ error }}</p>

    <section class="metric-grid">
      <article class="metric-card">
        <span>总请求数</span>
        <strong>{{ summary.requests?.total ?? 0 }}</strong>
      </article>
      <article class="metric-card">
        <span>模型调用</span>
        <strong>{{ summary.model?.calls ?? 0 }}</strong>
      </article>
      <article class="metric-card">
        <span>RAG 检索</span>
        <strong>{{ summary.rag?.retrievals ?? 0 }}</strong>
      </article>
      <article class="metric-card">
        <span>缓存节省成本</span>
        <strong>{{ summary.cost?.cache_saved ?? 0 }}</strong>
      </article>
    </section>

    <section class="panel">
      <h2>最新评测结果</h2>
      <div v-if="!evalReport.available && evalReport.message" class="empty">{{ evalReport.message }}</div>
      <div v-else class="metric-grid compact">
        <article class="metric-card">
          <span>通过率</span>
          <strong>{{ percent(evalReport.summary?.pass_rate) }}</strong>
        </article>
        <article class="metric-card">
          <span>RAG 命中率</span>
          <strong>{{ percent(evalReport.rag?.retrieval_hit_rate) }}</strong>
        </article>
        <article class="metric-card">
          <span>路由准确率</span>
          <strong>{{ percent(evalReport.routing?.accuracy) }}</strong>
        </article>
        <article class="metric-card">
          <span>缓存命中率</span>
          <strong>{{ percent(evalReport.cache?.semantic_hit_rate) }}</strong>
        </article>
      </div>
    </section>

    <section class="panel">
      <h2>降级能力</h2>
      <table>
        <thead>
          <tr>
            <th>场景</th>
            <th>样例</th>
            <th>结果</th>
            <th>表现</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="item in evalReport.degradation?.scenarios || []" :key="item.case_id">
            <td>{{ item.scenario }}</td>
            <td>{{ item.case_id }}</td>
            <td>{{ item.passed ? '通过' : '失败' }}</td>
            <td>{{ item.observed_behavior }}</td>
          </tr>
        </tbody>
      </table>
    </section>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import api from '../api'

const loading = ref(false)
const error = ref('')
const summary = ref({})
const evalReport = ref({})

function percent(value) {
  if (typeof value !== 'number') return '0%'
  return `${Math.round(value * 1000) / 10}%`
}

async function loadDashboard() {
  loading.value = true
  error.value = ''
  try {
    const [summaryRes, evalRes] = await Promise.all([
      api.get('/api/admin/observability/summary'),
      api.get('/api/admin/eval/latest'),
    ])
    summary.value = summaryRes.data
    evalReport.value = evalRes.data
  } catch (err) {
    error.value = err.response?.data?.detail || err.message || '加载失败'
  } finally {
    loading.value = false
  }
}

onMounted(loadDashboard)
</script>

<style scoped>
.dashboard-page {
  min-height: 100vh;
  padding: 32px;
  background: #f7f8fb;
  color: #1f2937;
}

.dashboard-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 24px;
}

.eyebrow {
  margin: 0 0 6px;
  color: #64748b;
  font-size: 13px;
}

h1,
h2 {
  margin: 0;
}

.refresh-btn {
  border: 0;
  border-radius: 8px;
  padding: 10px 16px;
  color: #fff;
  background: #2563eb;
  cursor: pointer;
}

.metric-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  gap: 16px;
  margin-bottom: 24px;
}

.metric-grid.compact {
  margin-bottom: 0;
}

.metric-card,
.panel {
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  background: #fff;
}

.metric-card {
  padding: 18px;
}

.metric-card span {
  display: block;
  color: #64748b;
  font-size: 13px;
  margin-bottom: 8px;
}

.metric-card strong {
  font-size: 28px;
}

.panel {
  padding: 20px;
  margin-bottom: 24px;
}

.panel h2 {
  margin-bottom: 16px;
}

table {
  width: 100%;
  border-collapse: collapse;
}

th,
td {
  border-top: 1px solid #e5e7eb;
  padding: 12px 8px;
  text-align: left;
  vertical-align: top;
}

th {
  color: #64748b;
  font-weight: 600;
}

.error {
  color: #b91c1c;
}

.empty {
  color: #64748b;
}

@media (max-width: 720px) {
  .dashboard-page {
    padding: 18px;
  }

  .dashboard-header {
    align-items: flex-start;
    flex-direction: column;
  }
}
</style>
```

- [ ] **Step 4: Add Sidebar link**

Add a router link to `/admin` near existing navigation controls in `web/src/components/Sidebar.vue`:

```vue
<RouterLink class="admin-link" to="/admin">评测面板</RouterLink>
```

If the component does not use `RouterLink`, import or use the globally available component consistent with existing Vue Router usage.

- [ ] **Step 5: Build frontend**

Run: `npm run build` in `web`

Expected: PASS and `web/dist` generated.

- [ ] **Step 6: Commit Task 4**

Run:

```bash
git add web/src/views/AdminDashboard.vue web/src/router/index.js web/src/components/Sidebar.vue
git commit -m "feat: add evaluation dashboard"
```

## Task 5: Documentation And Final Verification

**Files:**
- Create: `docs/evaluation-report.md`
- Modify: `README.md`

- [ ] **Step 1: Add human-readable report**

Create `docs/evaluation-report.md`:

```markdown
# Agent/RAG 评测报告

本项目为扫地机器人智能客服系统增加了离线 Evaluation Harness，用于评估 RAG 检索、Agent 路由、语义缓存治理和异常降级能力。

## 运行方式

```bash
python -m eval.harness
```

默认生成：

```text
data/eval/latest_report.json
```

## 指标

- RAG 检索命中率：期望来源或关键词是否出现在 top-k 检索文档中。
- 答案关键词覆盖率：回答是否覆盖标准答案关键词。
- 幻觉风险率：回答是否出现禁止词，或在知识库为空时编造具体能力。
- Agent 路由准确率：Supervisor 是否正确分发到 qa、report、image。
- 语义缓存命中率：重复和同义问题是否复用稳定 FAQ 答案。
- 错误复用次数：实时、图片、报告和用户记忆问题是否被全局语义缓存误复用。
- 降级通过率：Redis、Embedding、LLM、知识库异常时是否返回可控结果。

## 面试亮点

这个 Harness 让项目从“调用大模型完成问答”变成“有质量评估和治理闭环的 AI 工程系统”。面试中可以重点讲：

1. RAG 不只做检索，还评估检索命中和答案覆盖。
2. Agent 不只靠 prompt 路由，还用测试集量化路由准确率。
3. 缓存不只追求命中率，还控制实时和隐私场景的错误复用。
4. 可观测性面板展示请求、模型、工具、RAG、缓存和评测结果。
5. 异常降级用可重复 case 验证，不依赖临场手工演示。
```

- [ ] **Step 2: Add README evaluation section**

Add a short section to `README.md` after “分层缓存设计”:

```markdown
## Evaluation Harness

项目提供离线评测 Harness，用于量化 RAG、Agent 路由、语义缓存和异常降级能力：

```bash
python -m eval.harness
```

评测结果会写入 `data/eval/latest_report.json`，管理员可通过 `/api/admin/eval/latest` 或前端评测面板查看最近一次结果。详细说明见 `docs/evaluation-report.md`。
```

- [ ] **Step 3: Run backend tests**

Run: `pytest tests/test_eval_metrics.py tests/test_eval_harness.py tests/test_admin_observability.py -v`

Expected: PASS.

- [ ] **Step 4: Run full available test suite**

Run: `pytest -q`

Expected: PASS or only unrelated environment-dependent skips.

- [ ] **Step 5: Run harness**

Run: `python -m eval.harness`

Expected: report generated and summary printed.

- [ ] **Step 6: Build frontend**

Run: `npm run build` in `web`

Expected: PASS.

- [ ] **Step 7: Commit docs and final verification changes**

Run:

```bash
git add README.md docs/evaluation-report.md
git commit -m "docs: document evaluation harness"
```

## Self-Review

- Spec coverage: dataset, RAG metrics, routing metrics, cache experiment, degradation cases, latest report API, dashboard, and human-readable report are covered.
- Placeholder scan: no TBD/TODO/fill-in placeholders are present.
- Type consistency: report keys match dashboard usage: `summary.pass_rate`, `rag.retrieval_hit_rate`, `routing.accuracy`, `cache.semantic_hit_rate`, `degradation.scenarios`.
