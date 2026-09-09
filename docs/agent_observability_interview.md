# Agent 可观测性面试准备

## 简历表述

```text
Agent 可观测性： 接入 OpenTelemetry + Prometheus，基于 request_id 追踪请求、路由、工具、RAG、模型与缓存链路，统计成功率、首 Token 延迟、成本估算和异常分布。
```

## 一、这句话是什么意思

这句话表达的是：项目不仅实现了多 Agent 问答能力，还进一步补充了工程化可观测能力，让系统可以定位问题、分析性能、评估模型成本。

### 1. OpenTelemetry + Prometheus

OpenTelemetry 主要用于链路追踪。它关注一次请求经过了哪些阶段，每个阶段发生了什么。

Prometheus 主要用于指标统计。它关注系统整体运行状态，比如请求数、错误数、模型调用次数、Token 数、成本估算、工具调用次数等。

可以这样解释：

```text
OpenTelemetry 用来追踪单次请求链路，Prometheus 用来统计系统整体指标。
```

### 2. request_id 追踪

每次用户请求进入后端时，系统会生成一个唯一的 `request_id`。

这次请求经过的所有模块都会带上同一个编号，例如：

```text
[chat][rid=abc123] start
[chat_cache][rid=abc123] lookup miss
[supervisor][rid=abc123] intent=qa
[tool][rid=abc123] start name=rag_summarize
[rag][rid=abc123] retrieved docs=5
[chat][rid=abc123] response source=model
```

这样只要在日志中搜索 `rid=abc123`，就能还原一次请求从入口到结束的完整过程。

### 3. 追踪哪些链路

当前覆盖的链路包括：

- FastAPI 请求入口
- 缓存查询
- Supervisor 路由
- QA / Report / Image Agent 执行
- 工具调用
- RAG query 改写
- RAG 向量检索
- RAG 总结生成
- 模型调用
- 流式输出
- 异常记录

### 4. 统计哪些指标

主要统计：

- 请求量
- 请求成功 / 失败状态
- 首 Token 延迟
- 模型调用次数
- 输入 / 输出 Token 估算
- 成本估算
- 工具调用次数
- RAG 召回文档数
- 缓存命中与节省成本
- 异常分布

## 二、具体实现流程

### 1. 新增 observability 模块

项目新增了 `observability/` 包：

```text
observability/
├── cost.py       # Token 和成本估算
├── metrics.py    # 指标记录与 Prometheus 文本导出
├── tracing.py    # OpenTelemetry span helper
├── events.py     # 结构化事件日志
└── context.py    # 提取 request_id、user_id、thread_id 等上下文
```

### 2. 请求入口生成 request_id

请求进入 `api/chat.py` 后，系统生成 request_id，并放入上下文：

```python
context = {
    "user_id": user_id,
    "thread_id": thread_id,
    "request_id": request_id,
    "intent": cache_intent,
}
```

后续 Agent、工具、RAG、缓存都可以从 context 中拿到这个 request_id。

### 3. 记录聊天请求指标

在流式输出结束后，记录请求结果：

```python
record_chat_request(
    intent=cache_intent,
    source="model",
    status="ok",
    latency_seconds=latency,
    first_token_seconds=first_token_seconds,
    chunks=len(answer_chunks),
)
```

如果走缓存，则 source 是 `cache`。如果出错，则 status 是 `error`。

### 4. 记录模型调用

Supervisor 分类、RAG query 改写、RAG 总结等模型调用都会记录：

```python
record_model_usage(
    model="mimo-v2.5-pro",
    operation="rag_summarize",
    status="ok",
    input_tokens=...,
    output_tokens=...,
    cost=...,
)
```

因此用户问一次问题，内部可能出现多次模型调用。

### 5. 记录工具调用

工具调用统一在 `agent/tools/middleware.py` 中记录。

这样所有工具都会经过同一套统计逻辑：

```python
record_tool_call(tool=tool_name, status="ok", latency_seconds=...)
```

如果工具失败，则记录：

```python
record_tool_call(tool=tool_name, status="error", latency_seconds=...)
record_error(component="tool", error_type=type(e).__name__)
```

### 6. 记录 RAG 检索

RAG 被拆成三个阶段：

- `rag.rewrite`：改写检索 query
- `rag.retrieve`：向量库检索文档
- `rag.summarize`：基于文档生成回答

其中检索阶段会记录召回文档数：

```python
record_rag_retrieval(docs_count=len(docs), latency_seconds=...)
```

### 7. 记录缓存事件

缓存命中、未命中、跳过、存储都会记录：

```python
record_cache_event(layer="semantic", event="hit", source="semantic")
record_cache_event(layer="embedding", event="miss", source="redis")
record_cache_event(layer="llm", event="hit", source="redis")
```

缓存命中时，还会估算节省的模型调用成本。

### 8. 暴露观测接口

新增了：

```text
GET /metrics
GET /api/admin/observability/summary
GET /api/admin/observability/health
```

`/metrics` 用于 Prometheus 抓取。

`/api/admin/observability/summary` 用于查看 JSON 汇总。

`/api/admin/observability/health` 用于查看观测模块状态。

## 三、这是观测单个用户，还是所有用户

当前 `/metrics` 统计的是所有用户的总体数据。

例如：

```text
agent_chat_requests_total
agent_model_calls_total
agent_tool_calls_total
agent_rag_docs_total
```

这些都是服务启动后累计的全局指标。

没有把 `user_id` 放进 Prometheus label。

原因是 `user_id` 和 `request_id` 都属于高基数字段。如果放进 Prometheus label，会导致时间序列数量爆炸，影响性能和存储。

当前设计是：

- `/metrics` 看系统整体状态。
- 日志通过 `request_id` 定位单次请求。
- 日志中保留 `user_id`，可以定位某个用户的请求。
- 如果未来要做用户级成本统计，应该把请求明细写入数据库或日志系统，再按 user_id 聚合。

## 四、面试模拟问题与答案

### 问题 1：你简历里写了 Agent 可观测性，具体做了什么？

**回答：**

我主要做了三层能力。

第一层是链路追踪。我在请求进入后生成 `request_id`，并把它传递到缓存、Supervisor、子 Agent、工具调用、RAG、模型调用和流式输出等关键环节。这样可以通过 request_id 还原单次请求链路。

第二层是指标统计。我封装了 `observability` 模块，提供 `record_chat_request`、`record_model_usage`、`record_tool_call`、`record_rag_retrieval`、`record_cache_event` 等方法，并通过 `/metrics` 暴露 Prometheus 格式指标。

第三层是成本和性能分析。我统计首 Token 延迟、模型调用次数、输入输出 Token 估算、缓存节省成本和异常分布，用来定位慢请求、分析成本和发现异常组件。

### 追问：为什么普通日志不够？

**回答：**

Agent 系统链路比较长，一次请求可能经过 API、缓存、Supervisor、Agent、工具、RAG、模型和 Memory。普通日志容易分散，很难快速判断请求走了哪条链路、慢在哪一步、错误发生在哪个组件。

所以我用 request_id 串联日志，用 Prometheus 统计整体指标，用 OpenTelemetry 预留链路追踪能力。这样系统从“能跑”升级为“能定位问题、能分析性能、能量化成本”。

### 问题 2：request_id 是怎么传递的？

**回答：**

请求进入 `api/chat.py` 时生成 request_id，然后放入 context：

```python
context = {
    "user_id": user_id,
    "thread_id": thread_id,
    "request_id": request_id,
}
```

后续调用 Agent 时，会把 context 传入：

```python
agent.execute_stream(agent_prompt, context=context, thread_id=thread_id)
```

Supervisor、工具中间件、RAG 服务都可以从 context 里读取 request_id，并写入日志和 span 属性。

### 追问：为什么不把 request_id 放进 Prometheus？

**回答：**

因为 request_id 每次请求都不同，是高基数字段。如果作为 Prometheus label，会导致每个请求生成新的时间序列，数据量和内存占用都会快速膨胀。

所以 Prometheus 只保留低基数 label，比如 intent、source、status、tool、model、component。request_id 更适合放在日志和 trace 中。

### 问题 3：你统计的是单个用户，还是所有用户？

**回答：**

当前 `/metrics` 统计的是所有用户的全局累计数据。比如请求总数、模型调用总数、工具调用总数、RAG 召回总数。

但每次请求的 context 和日志里会带 user_id、thread_id、request_id，所以可以通过日志定位某个用户的单次请求。

我没有把 user_id 放入 Prometheus label，主要是为了避免高基数问题。

### 追问：如果要统计某个用户的成本，你会怎么做？

**回答：**

我不会直接把 user_id 放进 Prometheus label。

更合理的方式是新增请求明细表，记录：

```text
request_id
user_id
thread_id
intent
model_calls
input_tokens
output_tokens
estimated_cost
status
created_at
```

然后按 user_id 聚合成本。Prometheus 继续负责系统级监控，数据库或日志系统负责用户级分析。

### 问题 4：OpenTelemetry 和 Prometheus 分别解决什么问题？

**回答：**

OpenTelemetry 主要解决链路追踪问题，用来看一次请求经过了哪些阶段、每个阶段耗时多少、错误发生在哪个 span。

Prometheus 主要解决指标监控问题，用来看系统整体趋势，比如请求量、错误率、模型调用次数、Token 数、工具调用数等。

简单说：

```text
OpenTelemetry 看单次链路，Prometheus 看整体趋势。
```

### 问题 5：首 Token 延迟是什么？为什么重要？

**回答：**

首 Token 延迟是从用户发起请求，到后端返回第一个流式响应 chunk 的时间。

它比总耗时更影响用户体验。因为流式聊天系统中，只要第一个 Token 快出来，用户就会感觉系统有响应。

我在请求开始时记录时间，在第一个 chunk 返回时计算：

```python
first_token_seconds = time.perf_counter() - request_start
```

如果首 Token 延迟高，可以继续排查缓存、Supervisor、RAG、工具或模型哪一步比较慢。

### 问题 6：模型成本是怎么估算的？

**回答：**

成本估算分两步。

第一步估算 Token 数。因为有些模型接口不一定返回准确 usage，所以我先用字符长度做兜底估算：

```text
token ≈ 文本长度 / 4
```

第二步读取配置中的模型价格：

```yaml
model_pricing:
  mimo-v2.5-pro:
    input_per_1k: 0.01
    output_per_1k: 0.02
```

然后按公式计算：

```text
input_tokens / 1000 * input_price + output_tokens / 1000 * output_price
```

这个成本不是账单级精确值，但可以用于趋势分析和缓存收益评估。

### 追问：为什么你的成本显示为 0？

**回答：**

因为当前配置里的模型价格默认是 0。只要在 `config/observability.yml` 里配置真实价格，后续就会计算成本。

### 问题 7：为什么一次用户请求会有 3 次模型调用？

**回答：**

因为用户层面是一次请求，但 Agent 内部可能包含多个模型步骤。

比如普通 QA 请求可能包括：

1. Supervisor 调用模型做意图分类。
2. RAG 调用模型改写检索 query。
3. RAG 调用模型基于召回文档生成回答。

所以一次用户请求产生 3 次模型调用是合理的。

### 问题 8：工具调用在哪里记录？

**回答：**

工具调用统一在 `agent/tools/middleware.py` 中记录。

因为所有 LangChain 工具都会经过中间件，所以我只需要在这里记录开始时间、成功状态、失败状态和耗时，就能覆盖所有工具。

这样比在每个工具函数里单独写日志更统一，也不容易遗漏。

### 问题 9：RAG 可观测性记录了什么？

**回答：**

我把 RAG 拆成三个阶段：

1. query rewrite：改写用户问题，生成更适合检索的关键词。
2. retrieve：从 Chroma 向量库召回文档。
3. summarize：结合召回文档生成回答。

其中 retrieve 阶段记录召回文档数和耗时，summarize 阶段记录模型调用、Token 和成本估算。

这样如果 RAG 变慢或召回效果不好，可以判断问题出在检索阶段还是生成阶段。

### 问题 10：缓存可观测性怎么做？

**回答：**

我对语义缓存、LLM 缓存、Embedding 缓存都记录了 hit、miss、store、bypass 等事件。

缓存命中时，会估算本次避免的模型调用成本，并累加到缓存节省成本指标。

这样不仅能看到缓存有没有命中，还能量化缓存对性能和成本的收益。

### 问题 11：如果线上变慢，你怎么用这套系统排查？

**回答：**

我会先看 `/metrics` 中请求量、错误数、首 Token 延迟和模型调用次数。

如果首 Token 延迟升高，就继续看缓存是否命中、Supervisor 是否慢、RAG 检索是否慢、工具调用是否失败、模型调用是否变慢。

然后选一条慢请求，通过 request_id 去日志里还原完整链路，定位具体卡在哪个阶段。

### 问题 12：如果模型成本突然上升，你怎么定位？

**回答：**

我会先看模型调用次数、输入 Token、输出 Token 和缓存节省成本。

如果模型调用次数上升，可能是请求量变大，或者单次请求内部调用变多。

如果输入 Token 上升，可能是 RAG context 太长、Memory 注入过多、Prompt 过长。

如果缓存节省下降，可能是缓存命中率下降，更多请求回源模型。

然后再通过 request_id 查具体请求，确认是哪类问题导致成本上升。

### 问题 13：这套实现有什么不足？

**回答：**

目前它是基础可观测版本，还有几个可以优化的地方。

第一，Token 目前主要是估算，后续可以优先读取模型供应商返回的真实 usage。

第二，指标是进程内累计，服务重启后会清零，后续可以接入真正的 Prometheus 服务做持久化采集。

第三，OpenTelemetry 当前是兼容接入，还没有部署 Jaeger 或 Collector，后续可以接 OTLP exporter。

第四，目前还没有前端观测面板，后续可以在 Vue 管理后台展示请求量、错误率、成本趋势、缓存收益和工具排行。

## 五、1 分钟回答模板

如果面试官让你简短介绍，可以这样回答：

```text
我在多 Agent 客服系统里做了可观测性建设。核心思路是把一次聊天请求从 FastAPI 入口到缓存、Supervisor 路由、子 Agent、工具调用、RAG 检索、模型生成和流式返回全部串起来。实现上我新增了 observability 模块，封装 metrics、cost、tracing 和 structured event。Prometheus 暴露请求数、模型调用、Token、成本、工具调用、RAG 召回和异常分布等指标；OpenTelemetry helper 负责后续链路追踪扩展；日志里通过 request_id 关联单次请求。这样系统不仅能回答问题，还能定位慢请求、分析模型成本、评估缓存收益和排查异常来源。
```

如果问“是否按用户统计”，可以这样回答：

```text
/metrics 当前是全局统计，不按用户拆分。因为 user_id 和 request_id 属于高基数字段，不适合放进 Prometheus label。单次请求定位通过日志和 request_id；如果后续要做用户级成本统计，我会把请求明细写入数据库或日志系统，再按 user_id 聚合。
```
