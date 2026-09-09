# Codebase Organization Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Split overloaded modules into focused units without changing product behavior or public interfaces.

**Architecture:** Existing import paths remain stable. Shared agent streaming moves to one base class, tool domains move behind an `agent_tools` compatibility facade, and pure chat/evaluation construction moves into small helper modules.

**Tech Stack:** Python 3.12, FastAPI, LangChain/LangGraph, pytest, Vue 3, Vitest.

---

### Task 1: Share the business-agent streaming implementation

**Files:** Create `agent/streaming_agent.py`; modify `agent/qa_agent.py`, `agent/report_agent.py`, `agent/image_agent.py`, `tests/test_agent_streaming.py`.

- [x] **Step 1: Write a failing test asserting `QAAgent.default_context`, `ReportAgent.default_context`, and `ImageAgent.default_context` retain their current values.**
- [x] **Step 2: Run `python -m pytest tests/test_agent_streaming.py -q`; verify failure because the contract does not exist.**
- [x] **Step 3: Add `StreamingAgent.execute_stream(query, context=None, thread_id="default")`, preserving `create_agent(...).stream(..., stream_mode="messages", context=...)`, tracing, and token filtering. Make each existing concrete class declare only name, default context, prompt, and tools.**
- [x] **Step 4: Run `python -m pytest tests/test_agent_streaming.py -q`; verify pass.**
- [x] **Step 5: Commit with `refactor: share business agent streaming flow`.**

### Task 2: Split the mixed tool collection behind a compatibility facade

**Files:** Create `agent/tools/weather_tools.py`, `knowledge_tools.py`, `usage_tools.py`, `image_tools.py`, `tests/test_agent_tool_exports.py`; modify `agent/tools/agent_tools.py`, `tests/test_usage_records_mcp_client.py`.

- [x] **Step 1: Write a failing test that imports the new `agent.tools.weather_tools` module and also verifies the old `agent.tools.agent_tools` facade still exposes `rag_summarize`, `get_weather`, and `analyze_robot_image`.**
- [x] **Step 2: Run `python -m pytest tests/test_agent_tool_exports.py -q`; verify it fails because the new focused module is absent.**
- [x] **Step 3: Move weather/location, RAG, demo user/date plus MCP helper, and image analysis into their four files. Re-export the current public tools from `agent_tools.py`. Keep `query_usage_records` in the facade as a thin `UsageRecordsMcpClient` wrapper so existing monkeypatches remain valid.**
- [x] **Step 4: Run `python -m pytest tests/test_agent_tool_exports.py tests/test_usage_records_mcp_client.py -q`; verify pass.**
- [x] **Step 5: Commit with `refactor: split agent tool responsibilities`.**

### Task 3: Isolate chat request preparation

**Files:** Create `api/services/chat_request_context.py`; modify `api/services/chat_service.py`, `tests/test_chat_service.py`.

- [x] **Step 1: Write a failing test for `ChatRequestContext.create("检查图片", b"image", "7", "thread-1", "request-1")` which asserts the image prompt suffix and `context["user_id"] == "7"`.**
- [x] **Step 2: Run `python -m pytest tests/test_chat_service.py -q`; verify failure because the type does not exist.**
- [x] **Step 3: Add frozen `ChatRequestContext` with `message`, `prompt`, `thread_id`, `request_id`, `intent`, and `context`. Delegate UUID/context/prompt construction from `ChatService.prepare_stream` to it, leaving cache, SSE, and observability execution order unchanged.**
- [x] **Step 4: Run `python -m pytest tests/test_chat_service.py tests/test_chat_route.py -q`; verify pass.**
- [x] **Step 5: Commit with `refactor: isolate chat request preparation`.**

### Task 4: Extract real-evaluation result and report construction

**Files:** Create `eval/real_report.py`; modify `eval/real_runner.py`, `tests/test_eval_real_runner.py`.

- [x] **Step 1: Write a failing test for `build_real_report([], [], [])` that asserts the public sections `summary`, `rag`, `routing`, `cache`, `degradation`, `execution_errors`, and `cases`.**
- [x] **Step 2: Run `python -m pytest tests/test_eval_real_runner.py -q`; verify failure because `build_real_report` is absent.**
- [x] **Step 3: Extract document conversion, per-case result construction, empty report, cache/degradation summaries, and final report aggregation to `eval/real_report.py`. Retain service creation, isolation subprocesses, and exception boundaries in the runner.**
- [x] **Step 4: Run `python -m pytest tests/test_eval_real_runner.py tests/test_eval_harness.py -q`; verify pass.**
- [x] **Step 5: Commit with `refactor: isolate real evaluation reporting`.**

### Task 5: Full verification

**Files:** Modify `docs/superpowers/plans/2026-08-19-codebase-organization.md` to mark steps complete after evidence is collected.

- [x] **Step 1: Run `python -m pytest -q --basetemp .pytest_tmp/codebase-final`; verify the full Python suite passes.**
- [x] **Step 2: Run `npm run test:unit` and `npm run build` in `web`; verify the front-end test suite and production build pass.**
- [x] **Step 3: Run `git diff --check` and inspect `git status --short`; verify no whitespace errors or generated files are staged.**
- [x] **Step 4: Commit the plan state with `docs: record codebase organization verification`.**
