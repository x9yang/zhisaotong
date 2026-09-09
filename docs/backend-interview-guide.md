# 后端项目讲解与模拟面试指南

## 一、项目定位

本项目是一个面向扫地机器人和扫拖一体机器人场景的智能客服系统。后端主线是：

```text
FastAPI API 层
  -> JWT 鉴权
  -> SSE 流式聊天
  -> 缓存 / 限流
  -> Supervisor 意图路由
  -> 多 Agent 执行
  -> 工具调用 / RAG / 图片诊断 / 报告生成
  -> 可观测性与评测
```

项目不是简单调用大模型接口，而是围绕真实智能客服系统做了后端工程化设计，包括认证、权限、RAG、缓存、限流、长期记忆、流式响应、观测指标和自动化评测。

核心后端入口：

- `api/main.py`：FastAPI 应用入口，注册路由、配置 CORS、暴露健康检查和 Prometheus 指标。
- `api/chat.py`：聊天主接口，负责 JWT 鉴权、限流、缓存查询、Agent 调用和 SSE 流式返回。
- `agent/supervisor.py`：意图分类和多 Agent 分发。
- `rag/rag_service.py`：RAG 检索和总结。
- `cache/cache_policy.py`：缓存策略判断。
- `agent/memory.py`：用户长期记忆和实体记忆。

## 二、后端模块划分

### 1. API 层

API 层基于 FastAPI 实现，主要路由包括：

| 接口 | 作用 |
| --- | --- |
| `GET /api/health` | 健康检查 |
| `POST /api/auth/register` | 用户注册 |
| `POST /api/auth/login` | 用户登录 |
| `GET /api/auth/me` | 获取当前登录用户 |
| `GET /api/auth/github/url` | 获取 GitHub OAuth 登录地址 |
| `GET /api/auth/github/callback` | GitHub OAuth 回调 |
| `POST /api/chat/stream` | SSE 流式聊天 |
| `GET /api/admin/users` | 管理员查看用户 |
| `GET /api/admin/cache-stats` | 管理员查看缓存统计 |
| `GET /api/admin/observability/summary` | 管理员查看观测汇总 |
| `GET /metrics` | Prometheus 指标 |

API 层的职责不是直接写业务逻辑，而是做请求接入、鉴权、上下文构造、异常处理和响应返回。

### 2. 认证与权限

认证模块由 `auth/` 和 `api/auth.py` 组成。

项目支持：

- 本地用户名密码注册和登录。
- JWT 登录态。
- GitHub OAuth 第三方登录。
- 管理员角色。
- 管理员用户管理接口。

登录成功后，后端签发 JWT，payload 中包含：

```text
user_id
username
role
iat
exp
```

后续接口通过 `Authorization: Bearer <token>` 传递 token。后端使用 `get_current_user` 验证 token，并反查数据库中的用户。

管理员接口使用 `require_admin` 依赖，只有 `role = admin` 的用户才能访问。

需要注意：当前密码哈希使用 SHA256，适合课程项目或 Demo。生产环境应改为 bcrypt 或 Argon2，并加入 salt、密码强度校验和登录失败保护。

### 3. 聊天主链路

用户发送消息后，请求进入 `POST /api/chat/stream`。

主要流程：

1. 通过 JWT 获取当前用户。
2. 使用 Redis 做用户级限流。
3. 生成 `request_id` 和 `thread_id`。
4. 如果用户上传图片，解析 base64 图片。
5. 根据消息内容推断初步 intent。
6. 根据缓存策略判断是否允许语义缓存。
7. 如果缓存命中，直接通过 SSE 返回缓存答案。
8. 如果缓存未命中，进入 Agent 执行链路。
9. Agent 逐步生成回答，后端通过 SSE 返回 chunk。
10. 回答完成后，按策略写入语义缓存。
11. 记录请求指标和日志。

这个链路体现了后端系统的几个关键能力：

- 用户隔离。
- 流式响应。
- 缓存短路。
- Agent 编排。
- 可观测性。
- 异常降级。

### 4. 多 Agent 编排

Agent 层采用 `Supervisor + 专项 Agent` 的结构。

Supervisor 先判断用户意图：

- `qa`：产品咨询、使用问题、故障排查、天气查询、选购建议。
- `report`：生成使用报告、查看使用记录、数据分析。
- `image`：图片识别、故障图片诊断。

然后分发给对应 Agent：

| Agent | 文件 | 主要工具 |
| --- | --- | --- |
| QAAgent | `agent/qa_agent.py` | RAG、天气、定位 |
| ReportAgent | `agent/report_agent.py` | RAG、用户 ID、月份、外部使用记录 |
| ImageAgent | `agent/image_agent.py` | 图片分析、RAG |

这样设计的好处是：

- 每类任务有独立提示词。
- 每类任务只暴露必要工具。
- 降低工具误调用概率。
- 后续扩展新 Agent 更清晰。

## 三、RAG 知识库设计

RAG 主要由两部分组成：知识库入库和问答检索。

### 1. 知识库入库

知识库文件位于 `data/`，支持 `.txt` 和 `.pdf`。

核心流程：

1. 读取本地知识库文件。
2. 解析 txt 或 pdf 内容。
3. 按自然边界切分 chunk，比如段落、标题、编号、章节。
4. 使用 DashScope Embedding 转向量。
5. 存入 Chroma 向量库。
6. 记录文件 MD5。
7. 文件未变化时跳过入库。
8. 文件变化时做 chunk 级增量更新。

这个设计避免了每次都全量重建向量库。

### 2. 问答检索

用户提问时：

1. 先使用 LLM 对问题做 query rewrite。
2. 用改写后的关键词检索 Chroma。
3. 取回 top-k 文档。
4. 把文档内容和元数据拼成上下文。
5. 调用聊天模型生成答案。

这样可以提高口语化问题的召回质量。例如：

```text
用户问题：它老是找不到路怎么办？
改写后：扫地机器人迷路 定位异常
```

## 四、缓存与限流设计

缓存是项目后端的一个重点亮点。

### 1. 缓存策略

项目没有简单缓存所有回答，而是先判断问题类型。

缓存策略包括：

| 问题类型 | 缓存策略 |
| --- | --- |
| 稳定 FAQ / 维护 / 故障排查 | 允许全局语义缓存 |
| 天气 / 今天 / 最新 / 定位 | 禁用语义缓存或短 TTL |
| 使用报告 / 使用记录 / 我的信息 | 用户级隔离 |
| 多轮上下文问题 | 会话级隔离 |
| 图片诊断 | 会话级隔离或禁用语义复用 |
| 泛泛问候 | 可短期精确缓存 |

核心原则：

```text
稳定知识提高复用率，实时和隐私问题保持保守。
```

### 2. 语义缓存

语义缓存独立维护一个 Chroma collection，不和 RAG 知识库混用。

查询时先做：

1. 问题归一化。
2. Redis 精确缓存查询。
3. Redis 负缓存查询。
4. Embedding 向量检索相似历史问题。
5. 相似度超过阈值后复用答案。

写入时保存：

```text
answer
cache_key
intent
scope
model_name
prompt_version
created_at
expires_at
reason
```

这样可以避免不同模型、不同 prompt 版本之间错误复用。

### 3. 缓存保护

项目还实现了缓存保护机制：

- 分布式锁：热点问题只允许一个请求回源模型。
- 等待回填：其他请求等待精确缓存写入。
- 负缓存：短时间记录“无相似答案”，减少重复向量检索。
- TTL 抖动：避免大量 key 同时过期。
- Redis 降级：Redis 不可用时主链路继续运行。

### 4. 限流

限流使用 Redis ZSet 实现滑动窗口。

每个用户一个 key：

```text
ratelimit:{user_id}
```

每次请求写入当前时间戳，删除 60 秒前的数据，再统计最近 60 秒内请求数。超过阈值则返回 429。

滑动窗口比固定窗口更平滑，可以避免窗口边界突刺。

## 五、长期记忆设计

项目实现了用户级长期记忆。

### 1. 记忆类型

记忆分为：

- 短期记忆：基于 LangGraph checkpointer，按 `thread_id` 保存会话上下文。
- 长期摘要记忆：把最近对话总结成一句话保存。
- 实体记忆：抽取用户设备型号、家庭环境、故障历史、使用习惯、用户偏好。

### 2. 用户隔离

用户登录后，后端从 JWT 获取 `user_id`，并把它放入 Agent runtime context。

记忆保存路径：

```text
data/memory/entities_{user_id}.json
data/memory/summaries_{user_id}.json
```

因此不同用户的记忆天然隔离。

### 3. 生命周期管理

实体记忆默认：

```text
TTL：365 天
最大数量：20 条
```

摘要记忆默认：

```text
TTL：90 天
最大数量：200 条
```

保存和召回时会清理过期数据。召回命中的记忆会更新 `last_used_at`，常用记忆更不容易被裁剪。

设备型号、家庭环境、用户偏好属于状态型事实。如果出现新事实，旧事实会被标记为 inactive，避免新旧事实冲突。

## 六、图片诊断设计

当用户上传图片时，聊天接口会解析 base64 图片，并把图片 bytes 放入 context。

Supervisor 检测到图片后，直接路由到 ImageAgent。

ImageAgent 的工具 `analyze_robot_image` 会调用 DashScope 多模态模型，分析图片中扫地机器人的状态，识别可能的故障类型并给出维修建议。

当前实现有一个可优化点：图片会写入固定临时文件 `data/_upload_image.bin`，并发请求可能互相覆盖。生产环境应改成 request 级临时文件，或直接在工具上下文中传递 bytes。

## 七、可观测性设计

项目提供了基础可观测能力。

### 1. request_id 串联链路

每次聊天请求都会生成 `request_id`，并贯穿：

- API 入口。
- 缓存查询。
- Supervisor 分类。
- Agent 执行。
- 工具调用。
- RAG 检索。
- 模型调用。
- 流式输出。

这样可以通过一个 request_id 还原完整请求链路。

### 2. Prometheus 指标

`GET /metrics` 暴露 Prometheus 文本格式指标，包括：

- 聊天请求总数。
- 请求状态。
- 请求意图。
- 请求来源：cache 或 model。
- 首 Token 延迟。
- 模型调用次数。
- 输入输出 token 估算。
- 成本估算。
- 工具调用次数。
- RAG 召回文档数。
- 缓存命中和跳过事件。
- 异常组件和异常类型。

### 3. 为什么不把 user_id 放进 Prometheus label

`user_id` 和 `request_id` 属于高基数字段。如果放进 Prometheus label，会导致时间序列数量暴涨。

因此当前设计是：

- Prometheus 看整体系统趋势。
- 日志通过 request_id 定位单次请求。
- 用户级统计未来可以写入数据库明细表，再做聚合分析。

## 八、Agent Harness 评测

项目提供了 Agent / RAG 评测 Harness。

评测指标包括：

- Supervisor 路由准确率。
- RAG 召回命中率。
- 答案关键词覆盖率。
- 幻觉风险。
- 缓存策略是否安全。
- 异常降级是否可用。

支持：

- `offline`：mock 组件，适合稳定回归。
- `real`：接真实 Supervisor、RAG、Chroma、模型和 Embedding，更接近真实效果。

这个 Harness 的价值是把 Agent 从黑盒回答变成可观测、可评测、可回归优化的工程系统。

## 九、面试模拟问答

### Q1：请介绍一下你的项目后端。

答：

这是一个面向扫地机器人场景的智能客服后端，基于 FastAPI 实现 API 服务，核心能力包括用户认证、SSE 流式聊天、多 Agent 意图路由、RAG 知识库问答、图片故障诊断、使用报告生成、Redis 缓存限流、长期记忆、可观测性和离线评测。

整体链路是用户请求进入 `/api/chat/stream`，先做 JWT 鉴权和限流，然后根据问题类型判断是否可以使用语义缓存。缓存没命中后进入 Agent 层，由 Supervisor 判断是普通问答、报告生成还是图片诊断，再交给对应子 Agent。子 Agent 可以调用 RAG、天气、定位、外部记录、图片分析等工具，最后通过 SSE 流式返回给前端。

追问：为什么要用 Supervisor，而不是一个 Agent 处理所有问题？

答：

因为不同任务需要不同工具和提示词。普通问答需要 RAG、天气和定位；报告生成需要用户 ID、月份和外部使用记录；图片诊断需要多模态图片分析。如果都放进一个 Agent，工具选择空间太大，容易误调用，提示词也会变复杂。Supervisor 先做意图分类，再分发给专项 Agent，可以降低工具误用概率，也方便后续扩展新能力。

### Q2：你的 RAG 是怎么做的？

答：

RAG 分为入库和查询两部分。入库时读取 `data/` 下的 txt 和 pdf 文档，按自然边界切分成 chunk，通过 DashScope Embedding 转成向量，存入 Chroma。系统会记录文件 MD5，如果文件没变化就跳过，如果变化就做 chunk 级增量更新。

查询时，用户问题会先经过 LLM 改写，变成更适合检索的关键词。然后从 Chroma 召回 top-k 文档，把文档内容和元数据拼进 prompt，再让聊天模型基于参考资料生成回答。

追问：为什么要做 query rewrite？

答：

用户问题往往比较口语化，比如“它老是找不到路怎么办”，直接检索可能召回不准。query rewrite 会把它改写成“扫地机器人迷路 定位异常”这类更稳定的检索关键词，提高召回质量。

追问：RAG 有什么风险？

答：

主要有三个风险。第一是召回不到正确文档，导致回答缺依据。第二是召回文档太多或太长，增加模型成本和噪声。第三是模型即使拿到资料也可能生成超出资料的内容。我的项目通过评测 Harness 检查 RAG 召回命中率、答案关键词覆盖率和幻觉风险。

### Q3：语义缓存为什么需要策略判断？

答：

因为不是所有问题都适合缓存。稳定 FAQ 可以缓存，比如“边刷多久换一次”。但天气、今天、最新、定位这类实时问题不能长期复用。使用报告、用户记忆和个人问题不能全局复用，否则可能把 A 用户的内容返回给 B 用户。图片问题也不能全局复用，因为图片内容不同。

所以我做了缓存策略层，根据 intent、关键词和上下文决定缓存 scope：global、user、session 或 realtime，并决定是否启用语义缓存。

追问：如何避免缓存击穿？

答：

我在语义缓存层加了 Redis 分布式锁。同一个热点问题缓存未命中时，只有拿到锁的请求会调用模型生成答案，其他请求短暂等待精确缓存回填。如果等到了就直接返回缓存，否则再继续走模型。这样可以减少热点问题同时打到模型。

追问：Redis 挂了怎么办？

答：

Redis 不可用时系统会 graceful fallback。缓存、限流、锁会失效，但主聊天链路继续走模型和 RAG，不会因为 Redis 故障导致服务整体不可用。

### Q4：你的限流怎么实现？

答：

限流基于 Redis ZSet 做滑动窗口。key 是 `ratelimit:{user_id}`，每次请求把当前时间戳写入 ZSet，删除 60 秒前的数据，再统计窗口内请求数。超过默认每分钟 30 次就抛出 429。

追问：为什么用滑动窗口？

答：

固定窗口可能在窗口边界被突刺，比如上一分钟最后一秒和下一分钟第一秒各发一批请求。滑动窗口按最近 60 秒统计，更平滑，也更适合聊天接口限流。

### Q5：长期记忆怎么保证用户隔离？

答：

用户登录后 JWT 中包含 `user_id`。聊天接口验证 JWT 后，把 `user_id` 放进 Agent context。记忆保存和召回中间件都从 runtime context 读取这个 `user_id`，然后写入 `data/memory/entities_{user_id}.json` 和 `summaries_{user_id}.json`。因此每个用户有独立的记忆文件。

追问：记忆会不会越存越多？

答：

不会无限增长。实体记忆默认最多 20 条，TTL 365 天；摘要记忆最多 200 条，TTL 90 天。保存时会清理过期数据，召回时也会过滤 inactive 和 expired 的内容。另外设备型号、家庭环境、用户偏好这类状态型事实，如果出现新事实，会把旧事实标记为 inactive，避免冲突。

### Q6：图片诊断怎么做？

答：

用户上传图片后，`api/chat.py` 会把 base64 解码成 bytes，并在 context 里设置 `image_bytes`。Supervisor 检测到有图片后直接路由到 ImageAgent。ImageAgent 有 `analyze_robot_image` 工具，会调用 DashScope 多模态模型 `qwen-vl-max` 分析图片，识别扫地机器人异常状态，并给维修或保养建议。

追问：当前图片处理有什么不足？

答：

当前实现会把上传图片写到固定临时文件 `data/_upload_image.bin`，并发情况下可能被覆盖。生产环境应该改成按 request_id 或 session_id 生成独立临时文件，或者直接把图片 bytes 通过工具上下文传递，避免共享文件带来的并发问题。

### Q7：认证系统怎么设计？

答：

本地账号存在 SQLite 的 users 表里，登录成功后签发 JWT。JWT payload 包含 user_id、username、role、iat 和 exp。接口通过 `HTTPBearer` 解析 Authorization header，再验证 token 并反查数据库用户。管理员接口额外通过 `require_admin` 检查 role 是否为 admin。

追问：有什么安全改进？

答：

第一，密码哈希应从 SHA256 改为 bcrypt 或 Argon2。第二，JWT secret 和 OAuth secret 必须从环境变量读取，不能提交真实密钥。第三，GitHub OAuth callback 当前把 token 放在 query param，生产环境更适合使用 HttpOnly Cookie 或一次性 code 换 token，降低泄露风险。

### Q8：SSE 流式响应怎么实现？

答：

`/api/chat/stream` 返回 `StreamingResponse`，内部 generator 逐步 yield SSE 格式数据：`data: {...}\n\n`。Agent 层通过 LangChain stream 输出 chunk，后端把 AI 消息内容抽取出来，逐块返回给前端。结束时发送 `data: [DONE]`。

追问：为什么用 SSE 而不是普通 HTTP？

答：

普通 HTTP 要等模型完整生成后才返回，用户等待时间长。SSE 可以边生成边返回，降低首屏等待，提高聊天体验。相比 WebSocket，SSE 对单向流式文本更简单，浏览器支持也好。

### Q9：可观测性做了什么？

答：

我做了三部分。第一是 request_id，把一次请求从入口、缓存、Supervisor、Agent、工具、RAG、模型、流式输出串起来。第二是 Prometheus 指标，包括请求量、状态、意图、首 Token 延迟、模型调用、Token、成本、工具调用、RAG 文档数、缓存事件和错误。第三是管理员接口，可以查看观测 summary 和 health。

追问：为什么不把 user_id 放进 Prometheus label？

答：

user_id 是高基数字段，放进 Prometheus label 会导致时间序列数量膨胀，影响性能和存储。所以 Prometheus 只放低基数字段，比如 intent、source、status、tool、model。单个用户排查通过日志里的 user_id 和 request_id；如果要做用户级成本统计，应该写请求明细表再按 user_id 聚合。

### Q10：Agent Harness 有什么价值？

答：

Agent 系统不能只测最终接口返回，因为回答错了不知道是路由错、RAG 没召回、缓存错用、工具失败还是模型生成问题。Harness 把这些环节拆成指标，评估路由准确率、RAG 召回率、答案关键词覆盖率、幻觉风险和缓存安全性。

offline 模式用 mock 保证稳定回归，real 模式接真实模型和向量库评估真实效果。这样可以把 Agent 从黑盒变成可观测、可评测、可回归优化的工程系统。

### Q11：如果线上用户说回答很慢，你怎么排查？

答：

我会先看 `/metrics` 里的首 Token 延迟和总请求延迟。如果首 Token 变高，再看缓存命中率是否下降、Supervisor 分类是否耗时、RAG 检索是否慢、工具调用是否失败、模型调用是否变慢。然后通过 request_id 搜日志，还原单次请求链路，定位卡在哪一步。

### Q12：这个项目最大的后端亮点是什么？

答：

我觉得有三个亮点。第一是多 Agent 分流，让不同任务使用不同工具和提示词。第二是缓存策略比较细，不是简单缓存所有回答，而是按问题类型决定全局、用户、会话或实时范围。第三是工程化能力比较完整，包括 JWT 用户隔离、长期记忆、可观测指标和评测 Harness。

### Q13：项目有哪些不足？你会怎么优化？

答：

我会从四个方向优化：

1. 安全：密码改 bcrypt 或 Argon2，OAuth token 传递改 HttpOnly Cookie，敏感配置全部环境变量化。
2. 并发：图片临时文件改成 request 级隔离，避免并发覆盖。
3. 数据：报告工具当前演示用随机用户 ID，真实业务应和 JWT 登录用户或业务账号映射。
4. 评测：扩充真实评测集，引入 LLM Judge 或人工标注样例，持续优化路由和 RAG 召回。

## 十、1 分钟项目介绍模板

这个项目是一个面向扫地机器人场景的智能客服系统。后端基于 FastAPI，实现了 JWT 鉴权、SSE 流式聊天、多 Agent 意图路由、RAG 知识库问答、图片故障诊断、使用报告生成、Redis 缓存限流、用户长期记忆和可观测性。

用户请求进入 `/api/chat/stream` 后，系统先做鉴权和限流，再根据问题类型判断是否可以使用语义缓存。缓存没命中时进入 Supervisor，由它判断用户是普通问答、报告生成还是图片诊断，并分发给对应 Agent。QA Agent 会调用 RAG、天气和定位工具；Report Agent 会查询外部使用记录；Image Agent 会调用多模态模型分析故障图片。最终回答通过 SSE 流式返回给前端。

这个项目的后端亮点是工程化比较完整，不只是调用大模型，而是做了多 Agent 编排、RAG 检索、缓存安全策略、用户记忆隔离、Prometheus 指标和 Agent Harness 评测，能够支持问题定位、性能分析和效果回归。

