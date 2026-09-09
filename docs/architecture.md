# 架构与运行边界

智扫通以 FastAPI + Vue 为应用主线。使用记录来自本地 CSV 模拟数据，未接入真实设备云平台。返回 [README](../README.md)。

## 一次消息如何流转

1. Vue 发送 message、可选 image_base64 与 thread_id，携带 JWT 请求 POST /api/chat/stream。
2. [路由](../api/chat.py) 从鉴权依赖取得用户 ID，将请求交给 [ChatService](../api/services/chat_service.py)，处理限流、上下文、图片与缓存查询。
3. 未被缓存短路的请求进入 [ReactAgent](../agent/react_agent.py) 包装层和 [Supervisor](../agent/supervisor.py)。有图片时走 Image Agent，其余由模型分类为 QA、Report 或 Image。
4. 子 Agent 调用工具：QA 检索知识或查询天气，Report 调用 MCP 使用记录工具，Image 调用 DashScope 图片分析。
5. 工具结果进入模型上下文，中间件参与工具日志和记忆处理。ChatService 将内容、错误与结束信号封装为 SSE，Vue 解析流并更新页面。

SSE 是 FastAPI 到前端的响应通道；请求是携带 JSON 的 POST。流开始后的异常以 SSE 错误事件表达，不能只凭 HTTP 200 判断成功。

## RAG 与模型

[向量服务](../rag/vector_store.py) 读取 config/chroma.yml 中配置的 TXT/PDF 资料，切分后通过 DashScope Embedding 写入本地 Chroma。文件哈希用于跳过未变更资料，并支持变更后的增量入库。查询时检索相关片段，再由总结服务与聊天模型形成答案。

知识库 collection 保存资料片段，独立语义缓存保存符合策略的历史答案。语义命中不意味着重新核验知识，更新知识资料时也应考虑旧答案缓存的有效性。

[模型工厂](../model/factory.py) 使用 OpenAI 兼容接口调用聊天模型，使用 DashScope 生成向量；图片工具调用 DashScope 多模态接口。切换聊天供应商需要同步配置模型名、地址和密钥，向量与图片服务不会随之自动切换。

## 记忆与缓存隔离

[记忆模块](../agent/memory.py) 提供对话检查点、长期摘要和实体事实；长期数据按用户保存。请求上下文带有用户和线程信息，缓存策略据此决定范围。进程内检查点与本地文件不等同于分布式持久会话，不能假设多进程自动共享全部状态。

[缓存策略](../cache/cache_policy.py) 通过关键词与路由条件区分稳定知识和可识别的实时、个性化问题。稳定 FAQ 可使用精确和语义复用；天气、使用报告、图片、个人记忆及多轮上下文是希望排除的场景，但当前判断无法完整检查对话历史和记忆。例如依赖前文设备信息、表面却像通用维护问题的个性化追问，仍可能被全局语义缓存复用。因此该策略只降低误复用风险，不保证完整的会话或用户隔离。Redis 还承担 Embedding 缓存、限流、锁和精确负缓存，Chroma 负责语义向量检索。

特别是 [图片工具](../agent/tools/image_tools.py) 读取共享 data/_upload_image.bin，并发上传存在互相覆盖的边界；扩展前需改成按请求存储与清理。

## 认证与记录服务

[认证模块](../auth) 使用 SQLite 保存账号、密码哈希和角色，JWT 用于 API 身份验证，管理员依赖限制管理接口；GitHub OAuth 是可选登录路径。密钥由进程环境传入。鉴权取得的用户身份与用户输入中描述的身份不是同一个信任来源。

[MCP 客户端](../agent/tools/usage_records_mcp.py) 通过当前 Python 解释器启动 mcp_server.usage_records_server 子进程，经 stdio 调用 query_usage_records。参数为 user_id、start_date、end_date，月份格式为 YYYY-MM，包含起止月份。服务读取 data/external/records.csv 模拟记录；它不是独立 HTTP 服务或生产设备数据库。Report Agent 经工具获取记录，不直接解析 CSV。

## 故障与降级边界

| 情况 | 实现行为与影响 |
| --- | --- |
| Redis 不可用 | 缓存与限流路径降级；不代表限流仍有效，也不保证外部模型可用 |
| Supervisor 分类失败或返回未知类别 | 回退 QA；图片请求优先进入 Image 路径 |
| 模型密钥缺失、网络或额度异常 | 可能在初始化或调用时失败；无法保证可用答案，流内异常返回错误事件 |
| Embedding 或知识库异常 | 影响入库、检索和语义缓存；未检索到依据的回答不能视为已验证知识 |
| 图片分析失败 | 工具返回失败提示；共享临时文件的并发限制仍然存在 |
| MCP 子进程或数据源异常 | 记录查询失败，报告缺少事实依据，不能以生成内容替代真实记录 |
| 客户端断开 | 聊天服务检查断连并清理流相关资源；外部服务已发生的调用不因此撤销 |
| 本地状态或构建缺失 | SQLite、记忆、向量数据需要可写目录；托管页面需要 web/dist |

[可观测性模块](../observability) 提供日志、Prometheus 指标和 tracing 支持，帮助定位耗时与错误；健康接口只说明应用可响应。fake/real 评测边界见 [评测说明](evaluation-report.md)，启动方式见 [本地指南](running-locally.md)。
