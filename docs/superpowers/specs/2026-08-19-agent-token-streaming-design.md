# Agent Token 级流式输出设计

## 背景

当前聊天模型已经配置 `streaming=True`，但 QA、报告和图片 Agent 均使用 LangChain Agent 的 `stream_mode="values"`。该模式只在工作流状态更新时输出完整消息；前端最终收到的每次回答只有一个 SSE `content` 事件，因此只能整块显示。

## 目标

- 普通问答、使用报告和图片诊断的最终自然语言回答按模型消息增量输出。
- 保留现有 Supervisor 分流、工具调用、RAG、长期记忆、图片处理、限流、认证、错误语义和停止生成功能。
- 保持 Redis/语义缓存完整性：只有模型正常结束且收集到完整回答时才回填；中断、取消和异常绝不缓存部分内容。

## 设计

每个子 Agent 使用 LangChain 的多模式流：状态更新用于保持工具调用和 Agent 生命周期，`messages` 模式用于接收模型返回的 `AIMessageChunk`。新增统一的流内容提取器，只接受来自最终 AI 模型节点、没有工具调用的文本增量，并按原始顺序 yield 给 Supervisor。

子 Agent 的公开 `execute_stream()` 仍然只返回 `str`，因此 Supervisor、ReactAgent 和 ChatService 不需要知道 LangChain 消息对象。ChatService 继续将每一段字符串格式化为现有 `{ "content": "..." }` SSE 事件，并在内存中累积全文。缓存命中维持一次性完整返回；模型正常生成则逐 token 返回。 

工具调用不会显示为用户文本。模型在工具调用前没有可显示文本时不发送 SSE；工具执行完成后，最终回答的 token 立即开始转发。

## 兼容与取消

- 已有 `/api/chat/stream` 路径、请求字段、SSE JSON 格式、`[DONE]` 结束标记和 HTTP 429 不改变。
- 浏览器停止生成继续通过断连终止后端循环；已经生成的 token 保留在页面，且缓存锁仍在 `finally` 释放。
- 客户端断开、任务取消、Agent 异常和工具异常均不回填缓存；异常仍沿用现有 `error` + `[DONE]` 协议（取消除外）。

## 测试

- 为消息增量提取器增加 AI token、工具调用、非 AI 消息、空 token 和完整消息兼容测试。
- 用模拟多模式流验证 QA/报告/图片 Agent 依序输出多个 token，而不是一条完整正文。
- 回归 ChatService：多个 token 生成时逐个发 SSE、完整正文才缓存；取消/异常不缓存；缓存命中协议不变。
- 运行 Python 完整回归、前端流解析测试与生产构建。
