# Agent Token Streaming Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 让 QA、报告和图片 ReAct Agent 的最终回答按 token 输出，同时只缓存正常结束后的完整回答。

**Architecture:** `agent/streaming.py` 提供 LangChain 消息事件到文本 token 的独立适配器；三个 Agent 保持既有输入、工具和中间件，只替换状态流为消息流。ChatService 保持每个字符串直接转 SSE 并在正常结束后拼接全文。

**Tech Stack:** Python、LangChain、FastAPI SSE、pytest。

---

### Task 1: 消息 token 适配器

**Files:**
- Modify: `agent/streaming.py`
- Modify: `tests/test_agent_streaming.py`

- [ ] 写失败测试：`extract_ai_token_content((FakeMessage("AIMessageChunk", "您好"), {"langgraph_node": "model"})) == "您好"`；工具调用、空文本和非 `model` 节点返回 `None`。
- [ ] 运行 `python -m pytest tests/test_agent_streaming.py -v`，确认缺少函数而失败。
- [ ] 实现 `extract_ai_token_content(event)`：解包 `(message, metadata)`，仅接受 `metadata["langgraph_node"] == "model"` 的非工具调用 AI 消息，返回未 `strip()` 的 content 文本。
- [ ] 重跑同一测试，确认通过。

### Task 2: 三类 Agent 采用消息流

**Files:**
- Modify: `agent/qa_agent.py`
- Modify: `agent/report_agent.py`
- Modify: `agent/image_agent.py`
- Modify: `tests/test_agent_streaming.py`

- [ ] 为 QA、Report、Image Agent 写 fake LangChain Agent 测试：其 `stream` 返回两条 `(AIMessageChunk, {"langgraph_node": "model"})` 事件；断言 `execute_stream()` 依次 yield 两个 token，且调用 `stream_mode="messages"`。
- [ ] 运行测试，确认现有 `stream_mode="values"` 不满足。
- [ ] 将三个 `execute_stream()` 的循环替换为消费 `stream_mode="messages"` 并调用 `extract_ai_token_content(event)`；保留工具、上下文、checkpointer、span 和方法签名。
- [ ] 运行 `python -m pytest tests/test_agent_streaming.py -v`，确认通过。

### Task 3: SSE、取消和缓存回归

**Files:**
- Modify: `tests/test_chat_service.py`
- Modify: `api/services/chat_service.py`（仅在测试证明需要时）

- [ ] 增加多 token 测试：fake Agent 依次输出 `"第"`、`"一段"`，断言生成两个 SSE content 事件、一个 `[DONE]`，以及缓存答案为 `"第一段"`。
- [ ] 运行 `python -m pytest tests/test_chat_service.py tests/test_chat_route.py -v`；若失败，仅调整 ChatService 以继续逐段 `SSEFormatter.content`、正常结束再 `join` 缓存、取消/异常不缓存。
- [ ] 确认缓存命中、断连、任务取消、异常和锁释放测试均通过。

### Task 4: 验证与提交

**Files:**
- Modify: `README.md`（仅当需要说明 token 流时）

- [ ] 运行 `python -m pytest -q`。
- [ ] 运行 `npm --prefix web run test:unit && npm --prefix web run build`。
- [ ] 运行 `git diff --check`，提交 Agent 实现及测试，提交说明为 `feat: stream agent response tokens`。
