# JWT、用户隔离与长期记忆设计检查

## 检查结论

当前项目中，JWT 与 Memory 已经通过 `user_id` 建立绑定关系。用户登录后获得 JWT，聊天接口解析 JWT 得到当前登录用户，再把 `user_id` 注入 Agent runtime context。Memory 中间件在保存和召回长期记忆时读取同一个 `user_id`，并将不同用户的记忆写入不同 JSON 文件。

当前用户隔离基本成立：认证、限流、缓存 scope、长期记忆文件路径都以登录用户 ID 或会话 ID 作为隔离维度。需要注意的是，报告工具里的 `get_user_id()` 仍然返回随机演示用户 ID，它服务于外部 CSV 示例数据，不等同于登录用户 ID；如果报告能力要进入真实交付，应改为使用 JWT 中的登录用户 ID 或业务账号映射。

长期记忆已有精确去重和基础生命周期策略。实体记忆按 `fact` 完全文本去重，摘要记忆按 `summary` 完全文本去重；保存时会写入 `created_at`、`updated_at`、`last_used_at`、`expires_at`，召回命中后更新 `last_used_at`，并按过期时间和最大条数进行清理。

当前记忆召回不是向量语义检索，而是关键词召回：系统使用 `jieba` 分词提取用户问题关键词，再对记忆条目的 `text` 和 `category` 做包含式匹配并按命中数排序。默认每次最多召回 5 条实体记忆和 3 条摘要记忆。

## 身份链路

```mermaid
flowchart TD
    A["用户登录 / 注册"] --> B["签发 JWT"]
    B --> C["JWT payload: user_id, username, role, exp"]
    C --> D["前端保存 token"]
    D --> E["请求 /api/chat/stream 时携带 Bearer token"]
    E --> F["get_current_user 验证 token 并反查 users 表"]
    F --> G["api/chat.py 提取 user['id']"]
    G --> H["context.user_id 注入 Agent"]
    H --> I["Memory 中间件保存/召回用户记忆"]
    I --> J["data/memory/entities_{user_id}.json"]
    I --> K["data/memory/summaries_{user_id}.json"]
```

## 用户隔离

| 模块 | 隔离方式 | 当前状态 |
| --- | --- | --- |
| JWT 鉴权 | token 中包含 `user_id`，接口通过 `get_current_user` 获取登录用户 | 已绑定 |
| 聊天上下文 | `api/chat.py` 将 `user_id`、`thread_id` 放入 context | 已绑定 |
| 短期记忆 | LangGraph checkpointer 使用 `thread_id` | 会话级隔离 |
| 长期记忆 | 文件名使用 `entities_{user_id}.json`、`summaries_{user_id}.json` | 用户级隔离 |
| 记忆召回 | `memory_recall` 从 runtime context 读取 `user_id` | 用户级隔离 |
| 记忆保存 | `save_memory_after_model` 从 runtime context 读取 `user_id` | 用户级隔离 |
| 限流 | Redis key 为 `ratelimit:{user_id}` | 用户级隔离 |
| 语义缓存 | 稳定 FAQ 使用 global scope；用户/会话类问题不做全局语义复用 | 策略隔离 |

## 长期记忆去重

实体记忆保存逻辑：

- LLM 从最近对话中抽取用户个人事实。
- 只保存用户明确提到的设备、家庭环境、故障历史、使用习惯和偏好。
- 以 `fact` 文本作为去重键。
- 已存在相同 `fact` 时不重复追加。

摘要记忆保存逻辑：

- LLM 将最近一轮对话压缩成一句摘要。
- 以摘要文本作为去重键。
- 已存在相同摘要时不重复追加。

当前去重属于精确文本去重，不能合并同义事实。例如“我家是小户型”和“我住在小户型房子”可能被保存为两条不同记忆。这个取舍目前是可接受的，因为实现简单、误删风险低；如果后续要进一步成熟，可以增加归一化或语义去重。

## 召回方式与冲突处理

当前召回方式：

- 不是 Embedding 语义召回。
- 使用 `jieba` 分词和关键词包含匹配。
- 实体记忆默认召回 Top-5。
- 摘要记忆默认召回 Top-3。
- 召回时只返回 `active = true` 的记忆。

同类事实覆盖策略：

- `设备型号`、`家庭环境`、`用户偏好` 属于状态型事实。
- 同一用户同一状态型类别出现新事实时，旧事实会被标记为 `active = false`。
- 旧事实会在实体记忆 cleanup 时移除，不会继续留在文件中，也不会参与召回。
- `故障历史`、`使用习惯` 等类别可以保留多条，不做强制覆盖。

示例：

```text
旧事实：用户使用石头 P10
新事实：用户现在使用追觅 X40
类别：设备型号

处理结果：
旧事实 active = false，并在 cleanup 后移除
新事实 active = true
召回时只注入“用户现在使用追觅 X40”
```

## 生命周期与过期策略

当前长期记忆条目包含以下生命周期字段：

- `created_at`：首次保存时间。
- `updated_at`：重复写入或更新时的时间。
- `last_used_at`：最近一次被召回命中的时间。
- `expires_at`：记忆过期时间。

当前策略：

- 实体记忆默认保留 365 天，最多 20 条。
- 摘要记忆默认保留 90 天，最多 200 条。
- 保存新记忆时一定执行过期清理和容量裁剪。
- 实体记忆保存前会先做轻量关键词判断，明显不是用户个人事实的普通问答会跳过实体抽取。
- 召回路径不每次执行完整清理，而是按用户和记忆类型做 10 分钟限频。
- 召回前始终做轻量过滤，过滤 `active = false` 和已经过期的记忆，避免注入错误上下文。
- 超过最大条数时，优先保留最近被召回、最近更新或最近创建的条目。
- 召回命中后会更新 `last_used_at`，让高价值记忆更不容易被裁剪。

召回路径的清理节流：

```text
读取用户记忆
 ↓
判断 memory:cleanup:{kind}:{user_id} 是否存在
 ↓
10 分钟内清理过：跳过完整 cleanup
超过 10 分钟：执行完整 cleanup 并写回文件
 ↓
轻量过滤 inactive / expired
 ↓
关键词匹配召回
```

当 Redis 不可用时，系统退化为进程内清理标记，不影响主聊天链路。

后续仍可增强：

- 按实体类别设置不同 TTL，例如设备型号和家庭环境保留更久，一次性故障记录保留更短。
- 增加用户侧“查看/删除我的记忆”能力。
- 增加语义去重或向量召回，合并“我家是小户型”和“我住在小户型房子”这类同义事实。

## 当前风险与建议

1. `config/auth.yml` 里仍存在默认 JWT secret 和 GitHub OAuth secret，公开仓库前必须改为环境变量并轮换已暴露密钥。
2. `data/memory/` 是用户个人记忆数据，应保持在 `.gitignore` 中，不应提交到 GitHub。
3. `get_user_id()` 当前是报告演示工具的随机用户 ID，不应作为登录用户身份使用。
4. 长期记忆已有基础过期和容量裁剪策略；如果要进一步交付，应补充用户主动删除记忆和按类别设置 TTL 的能力。

## 简历表述

可写为：

> 设计用户级记忆隔离与生命周期管理机制：基于 JWT 鉴权获取登录用户 ID，并在 Agent runtime context 中贯穿 user_id，使长期记忆按用户独立持久化和召回；实体记忆与对话摘要采用精确去重，并引入 created_at、updated_at、last_used_at、expires_at、容量裁剪和过期清理策略，提升长期记忆的可控性与可交付性。

可针对性能补充：

> 对长期记忆清理采用写入必清理 + 召回限频清理策略：保存新记忆时执行过期清理和容量裁剪，实体记忆主动移除 inactive 项，并在抽取前跳过明显无个人事实的普通问答；召回路径通过 Redis TTL 控制每用户每类型 10 分钟最多一次完整清理，同时在匹配前轻量过滤 inactive 和 expired 记忆，降低对话链路延迟。

也可补充：

> 针对设备型号、家庭环境、用户偏好等状态型记忆设计同类事实覆盖策略，将过时事实标记为 inactive 并在召回阶段过滤，避免新旧用户事实同时注入导致上下文冲突。
