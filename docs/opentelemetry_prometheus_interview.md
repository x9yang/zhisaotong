# OpenTelemetry + Prometheus 面试准备

## 一、简历中的表述

如果简历里写：

```text
接入 OpenTelemetry + Prometheus，基于 request_id 追踪请求、路由、工具、RAG、模型与缓存链路，统计成功率、首 Token 延迟、成本估算和异常分布。
```

可以理解为：

- OpenTelemetry：负责链路追踪，帮助定位一次请求经过了哪些阶段。
- Prometheus：负责指标采集，帮助观察系统整体运行状态。
- request_id：负责把一次请求在不同模块中的日志串起来。
- 指标统计：用于分析成功率、延迟、模型调用成本和异常来源。

## 二、OpenTelemetry 是什么

OpenTelemetry 是一个可观测性标准，主要用于采集：

- Trace：链路追踪
- Metric：指标
- Log：日志

在项目中，OpenTelemetry 更偏向用于 trace，也就是把一次请求的执行链路拆成多个 span。

例如一次 Agent 请求可以拆成：

```text
chat.stream
├── chat.cache.lookup
├── supervisor.classify
├── agent.execute
├── tool.call
├── rag.rewrite
├── rag.retrieve
├── rag.summarize
└── chat.stream_emit
```

这样当请求变慢或失败时，可以看到具体卡在哪个阶段。

## 三、Prometheus 是什么

Prometheus 是一个指标监控系统，主要用于采集和查询时间序列数据。

它关注的是系统整体状态，例如：

```text
请求数
错误数
模型调用次数
Token 数
RAG 召回文档数
工具调用次数
缓存命中次数
成本估算
```

在项目中，FastAPI 暴露：

```text
GET /metrics
```

Prometheus 可以定时抓取这个接口。

当前项目里也可以直接在浏览器访问：

```text
http://127.0.0.1:8000/metrics
```

## 四、OpenTelemetry 和 Prometheus 的区别

可以用一句话概括：

```text
OpenTelemetry 看单次请求链路，Prometheus 看整体运行趋势。
```

更具体地说：

| 对比项 | OpenTelemetry | Prometheus |
| --- | --- | --- |
| 关注点 | 单次请求经过哪些阶段 | 系统整体指标变化 |
| 核心数据 | Trace / Span | Metric / Time Series |
| 常见问题 | 这次请求慢在哪里 | 最近请求量、错误率是多少 |
| 适合场景 | 链路追踪、性能定位 | 监控面板、告警、趋势分析 |
| 示例 | rag.retrieve 耗时 500ms | agent_rag_docs_total = 100 |

## 五、项目里具体怎么实现

项目新增了 `observability/` 模块：

```text
observability/
├── tracing.py    # OpenTelemetry span helper
├── metrics.py    # Prometheus 指标记录和导出
├── cost.py       # Token 与成本估算
├── events.py     # 结构化事件日志
└── context.py    # request_id/user_id/thread_id 上下文提取
```

### 1. 请求进入

用户发起聊天请求后，后端在 `api/chat.py` 中生成 request_id。

```python
request_id = new_request_id()
context = {
    "user_id": user_id,
    "thread_id": thread_id,
    "request_id": request_id,
}
```

这个 request_id 会被传入 Agent、工具、RAG 和缓存链路。

### 2. 记录请求指标

一次请求完成后记录：

```python
record_chat_request(
    intent="qa",
    source="model",
    status="ok",
    latency_seconds=latency,
    first_token_seconds=first_token_seconds,
    chunks=len(answer_chunks),
)
```

这会体现在 `/metrics` 中：

```text
agent_chat_requests_total{intent="qa",source="model",status="ok"} 1
```

### 3. 记录模型调用

模型调用会记录：

```python
record_model_usage(
    model="mimo-v2.5-pro",
    operation="rag_summarize",
    input_tokens=...,
    output_tokens=...,
    cost=...,
)
```

对应指标：

```text
agent_model_calls_total{model="mimo-v2.5-pro"} 3
agent_model_tokens_total{type="input"} 1219
agent_model_tokens_total{type="output"} 42
agent_model_cost_total 0.0
```

### 4. 记录工具调用

工具调用统一在 LangChain middleware 中记录：

```python
record_tool_call(tool=tool_name, status="ok", latency_seconds=...)
```

对应指标：

```text
agent_tool_calls_total{tool="rag_summarize"} 1
```

### 5. 记录 RAG 检索

RAG 检索后记录召回文档数量：

```python
record_rag_retrieval(docs_count=len(docs), latency_seconds=...)
```

对应指标：

```text
agent_rag_docs_total 5
```

### 6. 记录异常

如果某个组件报错，会记录：

```python
record_error(component="tool", error_type="TimeoutError")
```

对应指标：

```text
agent_errors_total{component="tool",error_type="TimeoutError"} 1
```

## 六、面试官可能问的问题

### 问题 1：OpenTelemetry 是什么？你在项目里怎么用的？

**回答：**

OpenTelemetry 是一个可观测性标准，用于采集 trace、metric 和 log。在我的项目里，我主要使用它做链路追踪。

因为 Agent 系统链路比较长，一次请求可能经过 FastAPI、缓存、Supervisor、Agent、工具调用、RAG 检索和模型生成。如果某次请求慢了，只看普通日志很难判断具体慢在哪里。

所以我封装了 tracing helper，在关键节点创建 span，例如：

```text
chat.stream
supervisor.classify
agent.execute
tool.call
rag.retrieve
rag.summarize
```

这样后续如果接入 Jaeger 或 OpenTelemetry Collector，就可以看到一次请求完整的执行链路。

### 追问：你现在真的部署 Jaeger 了吗？

**回答：**

当前没有强依赖 Jaeger。我做的是 OpenTelemetry 兼容接入和 fail-open 设计。

如果本地没有部署 Collector 或 Jaeger，系统会使用 NoopSpan 降级，不影响业务运行。

这样设计的原因是项目主要是本地演示和轻量部署，不能因为观测系统没启动导致聊天主流程失败。后续如果要上线，只需要配置 exporter，把 trace 发到 Jaeger 或 Collector 即可。

### 问题 2：Prometheus 是什么？你在项目里怎么用的？

**回答：**

Prometheus 是一个指标监控系统，主要用于采集时间序列指标。

我在 FastAPI 中暴露了 `/metrics` 接口，输出 Prometheus 文本格式指标，包括：

- 请求总数
- 模型调用次数
- 输入输出 Token
- 工具调用次数
- RAG 召回文档数
- 缓存节省成本
- 异常数量

例如：

```text
agent_chat_requests_total{intent="qa",source="model",status="ok"} 1
agent_model_calls_total{model="mimo-v2.5-pro"} 3
agent_tool_calls_total{tool="rag_summarize"} 1
```

这些指标可以被 Prometheus 定时抓取，也可以直接通过浏览器访问 `/metrics` 查看。

### 追问：Prometheus 的 pull 模式是什么意思？

**回答：**

Prometheus 默认是 pull 模式，也就是 Prometheus Server 定时访问应用暴露的 `/metrics` 接口，把指标拉取回来。

这和 push 模式不同。push 是应用主动把指标推送出去。

pull 模式的优点是：

- 服务发现更清晰
- Prometheus 可以控制抓取频率
- 应用只需要暴露 HTTP 指标接口
- 监控系统和业务系统耦合更低

在我的项目里，FastAPI 暴露 `/metrics`，Prometheus 可以定时抓取。

### 问题 3：OpenTelemetry 和 Prometheus 有什么区别？

**回答：**

OpenTelemetry 主要用于链路追踪，Prometheus 主要用于指标监控。

OpenTelemetry 回答的是：

```text
某一次请求经过了哪些步骤？
每一步耗时多少？
错误发生在哪个阶段？
```

Prometheus 回答的是：

```text
系统总共有多少请求？
错误率是多少？
模型调用了多少次？
Token 消耗趋势如何？
```

所以我在项目中的设计是：

```text
OpenTelemetry 负责单次请求链路，Prometheus 负责整体运行指标。
```

### 问题 4：为什么需要 request_id？OpenTelemetry 不是已经能追踪了吗？

**回答：**

request_id 和 OpenTelemetry trace 是互补的。

OpenTelemetry 更适合在专业 tracing 系统里看 span 链路，但在本地开发或日志排查时，最直接的方式还是搜索日志。

所以我给每次请求生成 request_id，并让日志、事件、上下文都带上它。

这样即使没有 Jaeger，也可以在日志中搜索：

```text
rid=abc123
```

还原一次请求完整链路。

### 追问：request_id 能不能放到 Prometheus label 里？

**回答：**

不建议。

request_id 每次请求都不同，是高基数字段。如果放进 Prometheus label，每个请求都会产生新的时间序列，导致存储和查询压力迅速上升。

Prometheus label 应该使用低基数字段，例如：

```text
intent
source
status
tool
model
component
```

request_id 更适合放在日志或 trace 中。

### 问题 5：你的指标是按用户统计的吗？

**回答：**

当前 `/metrics` 是全局统计，不按用户拆分。

原因是 user_id 也是高基数字段，不适合直接作为 Prometheus label。

但是每次请求的 context 和日志中都保留了 user_id、thread_id、request_id，所以可以通过日志定位某个用户的单次请求。

如果未来要做用户级成本统计，我会把请求明细写入数据库或日志系统，再按 user_id 聚合。

### 问题 6：首 Token 延迟是什么？怎么统计？

**回答：**

首 Token 延迟是从用户请求进入后端，到服务端返回第一个流式响应 chunk 的时间。

它很重要，因为流式聊天中，用户最关心的是系统多久开始响应，而不只是完整回答多久结束。

实现上，我在请求开始时记录：

```python
request_start = time.perf_counter()
```

在第一个 chunk 返回时记录：

```python
first_token_seconds = time.perf_counter() - request_start
```

如果首 Token 延迟变高，就可以继续排查是缓存、Supervisor、RAG、工具还是模型导致的。

### 问题 7：成本估算怎么实现？

**回答：**

成本估算主要分两步。

第一步估算 Token。因为不同模型接口不一定返回 usage，所以我做了兜底估算：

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

然后计算：

```text
input_tokens / 1000 * input_price + output_tokens / 1000 * output_price
```

这个不是账单级精确值，但可以用于趋势分析，比如比较缓存前后成本变化。

### 追问：为什么成本显示 0？

**回答：**

因为配置文件里的模型单价默认是 0。我没有写死模型价格，是为了避免和实际供应商价格不一致。

配置真实价格后，后续请求就会出现成本估算。

### 问题 8：如何用 Prometheus 指标计算成功率？

**回答：**

我记录的请求指标包含 status：

```text
agent_chat_requests_total{intent="qa",source="model",status="ok"}
agent_chat_requests_total{intent="qa",source="model",status="error"}
```

成功率可以按公式计算：

```text
成功率 = ok 请求数 / 所有请求数
```

如果使用 PromQL，可以写成类似：

```text
sum(rate(agent_chat_requests_total{status="ok"}[5m]))
/
sum(rate(agent_chat_requests_total[5m]))
```

### 问题 9：如何统计异常分布？

**回答：**

我记录了错误组件和错误类型：

```text
agent_errors_total{component="tool",error_type="TimeoutError"}
agent_errors_total{component="rag_rewrite",error_type="Exception"}
agent_errors_total{component="chat_stream",error_type="ValueError"}
```

这样可以知道错误集中在哪个模块。

如果工具错误明显升高，就重点检查外部工具或第三方 API。

如果 RAG 错误升高，就检查向量库、Embedding 或知识库。

### 问题 10：可观测性代码会不会影响业务稳定性？

**回答：**

我做了 fail-open 设计。

也就是说，观测能力失败时不会影响聊天主流程。

例如：

- OpenTelemetry 初始化失败，降级为 NoopSpan。
- metrics 记录失败，直接忽略。
- 成本估算失败，成本按 0 处理。
- 结构化事件日志失败，不向业务抛异常。

因为可观测性是旁路能力，不能因为监控失败导致用户无法使用系统。

### 问题 11：NoopSpan 是什么？

**回答：**

NoopSpan 是一个空实现的 span。

它提供和真实 span 类似的方法：

```python
set_attribute()
record_exception()
```

但方法内部什么都不做。

这样业务代码可以统一写：

```python
with start_span("rag.retrieve") as span:
    span.set_attribute("rag.docs.count", len(docs))
```

如果 OpenTelemetry 可用，就生成真实 span；如果不可用，就使用 NoopSpan，不影响业务。

### 问题 12：如果系统突然变慢，你怎么排查？

**回答：**

我会按指标和链路两步排查。

第一步看 Prometheus 指标：

- 请求量是否突然变大
- 错误数是否升高
- 首 Token 延迟是否变高
- 模型调用次数是否异常
- 工具调用是否失败
- RAG 召回文档数是否异常

第二步选一条慢请求，用 request_id 查日志，看看它具体卡在哪一步。

如果卡在 RAG retrieve，可能是向量库慢。

如果卡在 tool.call，可能是外部工具慢。

如果卡在模型调用，可能是模型服务慢或 prompt 太长。

### 问题 13：如果模型成本上升，你怎么定位？

**回答：**

我会看四类指标：

```text
agent_model_calls_total
agent_model_tokens_total
agent_model_cost_total
agent_cache_saved_cost_total
```

如果模型调用次数上升，可能是请求量增加或 Agent 内部调用变多。

如果输入 Token 上升，可能是 RAG context 太长、Memory 注入太多或 prompt 太长。

如果缓存节省成本下降，可能是缓存命中率下降，导致更多请求回源模型。

然后通过 request_id 找具体请求分析是哪种问题。

### 问题 14：Prometheus 指标为什么要控制 label 数量？

**回答：**

Prometheus 的每组 label 都会形成一条时间序列。

如果 label 取值太多，比如 request_id、user_id、原始问题文本，就会产生大量时间序列，导致存储压力和查询压力变大。

所以我只把低基数字段作为 label，比如：

```text
intent
source
status
tool
model
component
error_type
```

高基数字段放在日志或数据库中。

### 问题 15：这套方案后续怎么优化？

**回答：**

后续可以从四个方向优化：

第一，接入真实 OpenTelemetry Collector 和 Jaeger，把 trace 可视化。

第二，接入真正的 Prometheus Server 和 Grafana，看趋势图和告警。

第三，优先读取模型供应商返回的真实 usage，提高成本计算精度。

第四，把请求明细写入数据库，用于用户级成本分析和历史追踪。

## 七、1 分钟总结回答

可以这样回答：

```text
我在项目里接入了 OpenTelemetry + Prometheus 做 Agent 可观测性。OpenTelemetry 用于追踪单次请求链路，Prometheus 用于统计系统整体指标。实现上，我在请求入口生成 request_id，并传递到缓存、Supervisor、Agent、工具、RAG 和模型调用链路中；同时封装 observability 模块，记录请求量、成功率、首 Token 延迟、模型调用次数、Token 和成本估算、RAG 召回数、工具调用与异常分布。这样系统不仅能回答问题，还能定位慢请求、分析模型成本、评估缓存收益和排查异常来源。
```

## 八、30 秒精简回答

可以这样回答：

```text
OpenTelemetry 主要用于单次请求链路追踪，Prometheus 用于系统级指标统计。我在 Agent 请求入口生成 request_id，并把它贯穿缓存、Supervisor、工具、RAG、模型和流式输出链路；同时通过 /metrics 暴露请求量、成功率、首 Token 延迟、模型调用、Token/成本估算和异常分布等指标，用于定位问题、分析性能和量化成本。
```
