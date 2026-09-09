# Agent 可观测性 B 计划设计

## 目标

把当前 Agent 系统从“能跑”升级为“能定位问题、能分析性能、能量化成本”。

第一版实现应在不改变现有聊天体验的前提下，引入标准工程化可观测能力。一次聊天请求需要能够串联追踪 FastAPI 接口、缓存查询、Supervisor 分流、LangChain Agent 执行、工具调用、RAG 检索、模型调用、流式输出和异常处理。

## 范围

第一版包含：

- 使用 OpenTelemetry 做分布式追踪。
- 在 FastAPI 中暴露 Prometheus 指标。
- 增加结构化运行事件，并继续保留现有 `request_id` 关联。
- 统计聊天模型、Embedding 模型、语义缓存和缓存节省的成本。
- 增加管理员可读取的观测性汇总接口。
- 为指标记录、追踪包装、成本估算补充测试。

第一版不包含：

- 在生产环境部署 Grafana、Prometheus、Jaeger 或 OpenTelemetry Collector。
- 重写现有 Agent 架构。
- 把所有 trace 明细持久化到业务数据库。
- 开发完整前端观测看板。后端接口先做好，为后续页面预留能力。

## 当前项目适配点

项目已经有不错的观测基础：

- `api/chat.py` 负责生成 `request_id`，并掌握一次聊天请求的完整生命周期。
- `utils/log_format.py` 已经提供请求标记和安全预览工具。
- `agent/tools/middleware.py` 能观察 LangChain 工具调用和模型调用前后的事件。
- `rag/rag_service.py` 负责 query 改写、向量检索和 RAG 总结。
- `cache/llm_cache.py`、`cache/embedding_cache.py`、`cache/semantic_cache.py` 已经有缓存统计。
- `api/admin.py` 已经提供缓存统计接口。

因此新设计应沿着这些已有边界扩展，避免把零散计时代码散落到业务逻辑中。

## 架构设计

新增 `observability/` 包：

- `observability/tracing.py`
  初始化 OpenTelemetry tracing，提供安全的 span 创建、属性设置和异常记录工具。

- `observability/metrics.py`
  管理 Prometheus counter、histogram、gauge，并在 FastAPI 中暴露 `/metrics`。

- `observability/cost.py`
  根据模型配置和响应元数据估算 token 与成本。优先读取供应商返回的 usage 信息；没有 usage 时使用安全兜底估算。

- `observability/events.py`
  输出结构化 JSON 运行事件，同时保留现有人类可读日志。

- `observability/context.py`
  从请求上下文中提取通用维度：`request_id`、`user_id`、`thread_id`、`intent`、`agent`、`cache_scope`。

新增配置文件 `config/observability.yml`，支持通过环境变量控制是否启用、导出端点、采样率和模型价格。

## Trace 设计

每次聊天请求创建一个根 span：

- `chat.stream`

子 span 包括：

- `chat.rate_limit`
- `chat.cache.lookup`
- `chat.cache.wait_for_fill`
- `supervisor.classify`
- `agent.execute`
- `tool.call`
- `rag.rewrite`
- `rag.retrieve`
- `rag.summarize`
- `model.call`
- `memory.recall`
- `memory.save`
- `chat.stream_emit`
- `chat.cache.store`

span 关键属性：

- `request.id`
- `user.id`
- `thread.id`
- `chat.intent`
- `agent.name`
- `tool.name`
- `cache.enabled`
- `cache.source`
- `cache.hit`
- `rag.docs.count`
- `rag.sources`
- `model.name`
- `model.provider`
- `tokens.input`
- `tokens.output`
- `cost.estimated`
- `error.type`

敏感信息不能写入 span。用户完整消息、图片 base64、API Key、JWT、完整工具参数都必须脱敏或只保留短预览。

## Metric 设计

Prometheus 指标：

- `agent_chat_requests_total{intent,source,status}`
- `agent_chat_latency_seconds{intent,source}`
- `agent_chat_first_token_seconds{intent}`
- `agent_stream_chunks_total{intent}`
- `agent_tool_calls_total{tool,status}`
- `agent_tool_latency_seconds{tool}`
- `agent_model_calls_total{model,status,operation}`
- `agent_model_latency_seconds{model,operation}`
- `agent_model_tokens_total{model,type}`
- `agent_model_cost_total{model,operation}`
- `agent_rag_retrieval_latency_seconds`
- `agent_rag_docs_total`
- `agent_cache_events_total{layer,event,source}`
- `agent_cache_saved_cost_total{layer}`
- `agent_errors_total{component,error_type}`

指标标签必须保持低基数。`request_id`、`user_id`、原始 query 文本不能作为 Prometheus label。

## 成本设计

成本默认按人民币 CNY 估算，后续可通过配置切换币种。

成本来源：

- 优先使用 LangChain 或模型供应商返回的 token usage。
- 如果没有 usage 元数据，使用 `tiktoken` 或轻量字符估算兜底。
- 按操作类型统计模型成本：
  - `supervisor_classify`
  - `rag_rewrite`
  - `rag_summarize`
  - `agent_reasoning`
  - `image_analysis`
  - `embedding_query`
  - `embedding_documents`

缓存节省：

- 语义缓存命中时，根据问题和答案长度估算本次避免的一次模型调用成本，记录到 `agent_cache_saved_cost_total{layer="semantic"}`。
- LLM 缓存或 Embedding 缓存命中时，估算避免的供应商调用成本，并记录到对应缓存节省指标。

模型价格按模型名配置。未知模型价格按 0 处理，但仍然记录 token 估算量。

## API 设计

新增管理员接口：

- `GET /api/admin/observability/summary`
  返回当前进程内的请求量、错误量、模型调用、token 估算、成本估算和缓存节省。

- `GET /api/admin/observability/health`
  返回 tracing、metrics、cost estimation 是否启用。

新增 Prometheus 指标接口：

- `GET /metrics`
  开发环境默认不鉴权，生产环境可通过配置切换为需要管理员权限。

现有 `GET /api/admin/cache-stats` 保持不变。

## 异常处理

可观测性必须 fail-open：

- OpenTelemetry exporter 初始化失败时，应用继续运行，只保留日志和进程内指标。
- 指标记录失败时，不影响业务请求。
- 成本估算失败时，记录 warning，成本按 `0` 处理。
- 除非原始业务逻辑失败，否则观测代码不能把异常抛到用户聊天流里。

## 测试设计

新增聚焦测试：

- 成本估算器能读取配置价格，未知模型返回 0 成本。
- metrics helper 在可选依赖缺失时不影响业务。
- tracing helper 在关闭观测性时不会报错。
- chat stream 能记录缓存命中路径和模型调用路径指标。
- tool middleware 能记录工具成功和失败计数。
- RAG service 能记录检索文档数和检索耗时。

现有日志格式、缓存策略、语义缓存、RAG 日志、流式输出测试需要继续通过。

## 实施顺序

1. 新增观测性配置和 `observability/` 包骨架。
2. 实现成本估算器并补测试。
3. 实现 Prometheus 指标注册和 `/metrics` 接口。
4. 实现 tracing helper，并在 `api/main.py` 初始化。
5. 在 `api/chat.py` 接入请求、缓存、流式输出、异常指标。
6. 在 `agent/supervisor.py` 和 `agent/tools/middleware.py` 接入 Agent、模型、工具观测。
7. 在 `rag/rag_service.py` 和缓存包装器中接入 RAG 与缓存指标。
8. 新增管理员观测性汇总和健康检查接口。
9. 运行后端测试并修复回归。

## 验收标准

- 一次聊天请求能用同一个 `request_id` 关联日志、trace、metric 和成本估算。
- `/metrics` 能暴露请求、模型、工具、RAG、缓存、错误、延迟、token、成本指标。
- 管理员汇总接口能返回总请求量、错误数、模型调用、token 估算、成本估算和缓存节省。
- 通过配置关闭可观测性时，聊天功能不受影响。
- 不导出用户完整消息、图片 base64、API Key 或 JWT。
- 现有聊天、缓存、RAG、认证、管理员接口行为保持兼容。
