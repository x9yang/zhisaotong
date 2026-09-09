# Chat Service 职责拆分设计

## 背景

`api/chat.py` 当前同时处理请求校验、限流、图片解码与暂存、Agent 生命周期、缓存查询与回填、并发锁、SSE 格式化、日志、指标和异常降级。此次重构仅调整代码职责并补充回归测试，不改变对外行为。

## 目标

- 让聊天路由只负责接收已校验的请求、获取当前用户、调用服务并返回 `StreamingResponse`。
- 将聊天流程集中到可独立测试的 `ChatService`。
- 将图片处理和 SSE 序列化提取为职责单一的组件。
- 使用回归测试固定现有接口、缓存与流式响应行为。

## 非目标

- 不修改 API 路径、请求字段、认证方式或 HTTP 状态码。
- 不修改缓存策略、缓存键、TTL、并发锁或 Agent 路由逻辑。
- 不修改日志事件、指标名称或链路追踪语义。
- 不修复图片临时文件并发覆盖问题；仍写入当前的 `data/_upload_image.bin`。
- 不改变 SSE JSON 字段、事件顺序或 `[DONE]` 结束标记。

## 设计

### `api/chat.py`

保留 `ChatRequest`、路由声明和 `get_current_user` 依赖。路由把请求与用户 ID 交给 `ChatService.prepare_stream()`，再用返回的迭代器构造现有参数不变的 `StreamingResponse`。

限流仍在返回响应前执行，因此超限请求继续得到 HTTP 429，而不是流内错误事件。

### `api/services/chat_service.py`

`ChatService` 负责：

- 获取并复用 Agent 单例。
- 执行限流。
- 调用图片服务并构造 Agent prompt、thread ID 和上下文。
- 推断缓存意图并执行缓存策略、查询、锁等待与回填。
- 驱动 Agent 流式输出。
- 记录现有日志、指标、成本估算和追踪事件。
- 保持当前异常降级行为，并在结束时释放缓存锁。

`prepare_stream()` 执行必须发生在返回响应前的准备工作，并返回同步事件迭代器。内部可使用私有数据结构保存一次请求的状态，但不向路由泄露缓存或 Agent 细节。

### `api/services/image_upload_service.py`

`ImageUploadService` 接收可空的 Base64 字符串。无图片时返回 `None`；有图片时按当前方式解码、写入 `data/_upload_image.bin` 并返回字节。异常继续在响应创建前传播，保持现有行为。

### `api/services/sse_formatter.py`

`SSEFormatter` 提供三个无状态格式化入口：

- 内容事件：序列化 `content`，并按需保留 `cache` 字段。
- 错误事件：序列化 `error` 字段。
- 完成事件：返回 `data: [DONE]\n\n`。

JSON 继续使用 `ensure_ascii=False`，所有事件继续使用双换行结尾。

## 数据流

1. FastAPI 校验 `ChatRequest` 并完成用户鉴权。
2. 路由调用 `ChatService.prepare_stream(request, user_id)`。
3. 服务执行限流、图片处理、上下文与缓存策略准备。
4. 路由用服务返回的迭代器创建 `StreamingResponse`。
5. 迭代器优先返回缓存答案；未命中时执行 Agent，并在成功后回填缓存。
6. 所有内容和错误都经 `SSEFormatter` 输出，最后发送 `[DONE]`。

## 错误处理

- 限流异常继续转换为 HTTP 429。
- 图片 Base64 解码或写入错误继续在响应建立前暴露。
- 缓存查询或回填失败继续记录告警并降级到 Agent 主流程。
- Agent 流执行异常继续输出一个 `error` SSE 事件和一个 `[DONE]` 事件。
- 已获得的缓存锁继续在 `finally` 中释放。

## 测试策略

新增隔离外部模型、Redis 和 Chroma 的回归测试：

- `SSEFormatter` 的中文内容、缓存字段、错误和完成事件格式。
- `ImageUploadService` 的空输入、Base64 解码和指定路径写入。
- ChatService 的 QA、报告和图片意图判断。
- 缓存命中时不调用 Agent，并返回原有 SSE 顺序。
- 缓存未命中时逐块返回 Agent 内容、回填答案并发送完成事件。
- Agent 异常时返回错误和完成事件。
- 路由把请求和用户 ID 正确委托给 ChatService，并保留响应媒体类型与头部。

完成后运行聊天相关测试和完整 `pytest` 回归测试。

## 验收标准

- `api/chat.py` 不再包含图片落盘、缓存编排、锁管理或 SSE JSON 拼装实现。
- 新组件边界与本设计一致，且没有引入新的对外接口行为。
- 新增回归测试通过。
- 现有测试全部通过。
