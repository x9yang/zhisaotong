# Codebase Organization Design

## Goal

Reduce the cognitive load of the agent service without changing HTTP endpoints, tool names, prompt behavior, SSE payloads, or persisted data formats.

## Scope

The current application is functionally covered by 100 Python tests and front-end unit tests.  The organization work will preserve the public entry points used by `api/chat.py`, LangChain agents, and existing tests while separating unrelated responsibilities.

## Design

### 1. Shared streaming-agent base class

`QAAgent`, `ReportAgent`, and `ImageAgent` each build a LangChain agent and repeat the same streaming, context-merging, tracing, and token-filtering code.  Introduce `agent/streaming_agent.py` with a small base class that owns that common flow.  Each concrete agent will only declare its name, prompt loader, tool list, and default context.  Their constructor and `execute_stream` interface remain unchanged.

### 2. Focused agent-tool modules

Split the mixed `agent/tools/agent_tools.py` into four modules:

- `weather_tools.py`: IP detection, Gaode requests, weather and location tools.
- `knowledge_tools.py`: RAG lookup tool.
- `usage_tools.py`: demonstration identity/date helpers and MCP usage-record lookup.
- `image_tools.py`: uploaded-image analysis tool.

`agent/tools/agent_tools.py` becomes a compatibility facade which re-exports exactly the existing public tool names.  Existing imports from that file continue to work.  The MCP lookup remains injectable through the facade so callers and tests can replace its client exactly as before.

### 3. Chat request value object and extraction helpers

Keep `ChatService.prepare_stream` and its SSE output untouched, but extract pure request setup into a frozen request data object and small helpers.  This makes the service's three phases visible: prepare request, look up/replay cache, and stream/store model output.  Cache policy and observability calls remain in the same execution order.

### 4. Evaluation report helpers

The real evaluation runner contains independent conversion, assessment, result construction, process-isolation, and report aggregation responsibilities.  Extract result construction and report aggregation into a focused helper module without changing the command-line worker contract or report JSON keys.

### 5. Verification

Add regression tests before each extraction to prove compatibility of public APIs, agent defaults, tool wrappers, and evaluation report shape.  Run the focused tests after every change, then run the full Python suite and front-end test suite at the end.

## Explicit Non-goals

- No changes to product answers, RAG scoring thresholds, cache policy rules, authentication, database schema, API routes, or UI design.
- No deletion of user data, documents, evaluation datasets, or backups.
- No dependency upgrades in this refactor; existing warnings will be reported separately rather than hidden by unrelated changes.

## Acceptance Criteria

1. Existing import paths and tool names remain usable.
2. `/api/chat/stream` retains the existing request and SSE protocol.
3. The three business agents keep their existing tool sets and context defaults.
4. Real/offline evaluation reports retain their current keys and behavior.
5. Python and front-end test suites pass after the refactor.
