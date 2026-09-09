# Redis / 语义缓存面试准备

## 简历表述

```text
缓存治理设计：在多 Agent RAG 客服系统中实现 Redis 精确缓存 + Chroma 语义缓存的两级缓存架构，结合问题类型、意图、用户上下文和 TTL 策略控制缓存范围，避免实时、图片、报告、个人记忆和多轮上下文问题被错误全局复用，并接入缓存命中、跳过、存储、成本节省等可观测指标。
```

## 1 分钟介绍

我在项目里做的是一套面向客服 FAQ 的缓存治理，而不是简单把所有问答都塞进 Redis。

请求进入 `api/chat.py` 后，系统会先根据当前用户问题、意图和上下文调用 `decide_cache_policy`，判断这个问题是否允许走语义缓存，以及缓存范围是 global、user、session 还是 realtime。只有稳定产品知识类问题，比如“边刷多久换一次”“滤网怎么清理”，才允许进入语义缓存。

缓存实现上分两层。第一层是 Redis 精确缓存，key 由归一化后的问题、scope、scope_value、模型名和 prompt 版本计算 MD5 得到。第二层是 Chroma 语义缓存，用当前问题的 embedding 做相似问题检索，相似度超过阈值才复用历史答案。

为了避免错误复用，我把天气、图片、报告、个人使用记录、多轮上下文问题都排除出语义缓存。比如“这个呢”“刚才那个继续说”会被识别为 contextual，只走 Agent 的 thread 上下文，不进入全局语义缓存。

这套设计的核心不是追求最高命中率，而是在保证回答安全边界的前提下降低稳定 FAQ 的模型调用成本和响应延迟。

## 当前项目里的真实链路

### 1. 前端请求

前端聊天页只把当前输入、图片和 thread_id 发给后端：

```js
body: JSON.stringify({
  message,
  image_base64: imageBase64 || null,
  thread_id: chat.threadId,
})
```

也就是说，前端不会把完整历史消息一起发给后端。多轮对话上下文主要靠后端 Agent 的 `thread_id + checkpointer` 维护。

### 2. 后端入口

请求进入 `api/chat.py` 后，会生成：

```python
context = {
    "report": False,
    "image_bytes": image_bytes,
    "user_id": user_id,
    "thread_id": thread_id,
    "request_id": request_id,
}
```

然后基于本次原始问题判断缓存策略：

```python
cache_decision = decide_cache_policy(req.message, intent=cache_intent, context=context)
```

注意：这里传入的是 `req.message`，也就是用户当前这一轮输入，不是经过上下文改写后的完整问题。

### 3. 缓存策略判断

缓存策略在 `cache/cache_policy.py` 中实现。核心规则是：

- 图片问题：`semantic_cache=False`，scope 为 session。
- 报告、使用记录、个人记忆类问题：`semantic_cache=False`，scope 为 user。
- 多轮上下文指代问题：`semantic_cache=False`，scope 为 session。
- 天气、新闻、今天、当前、实时类问题：`semantic_cache=False`，scope 为 realtime。
- 稳定 QA 问题：`semantic_cache=True`，scope 为 global。

例如：

```python
if any(word in normalized for word in _CONTEXTUAL_KEYWORDS):
    return CacheDecision(True, False, "session", 1800, "contextual")

if intent == "qa" and any(marker in normalized for marker in _SPECIFIC_QA_MARKERS):
    return CacheDecision(True, True, "global", 86400, "stable_qa")
```

所以“边刷多久换一次”这类稳定 FAQ 可以走语义缓存；“刚才那个呢”“继续说”这类问题不会走语义缓存。

### 4. Redis 精确缓存

如果允许语义缓存，会先查 Redis 精确缓存。

项目会先对问题做归一化：

```python
normalized = normalize_query(query)
```

归一化会处理大小写、空格、标点等差异，例如：

```text
边刷多久换一次？
边刷 多久 换 一次
```

都会尽量归一成更稳定的字符串。

然后生成精确缓存 key：

```python
raw = json.dumps({
    "query": normalized_query,
    "scope": scope,
    "scope_value": scope_value,
    "model": self.model_name,
    "prompt_version": self.prompt_version,
}, ensure_ascii=False, sort_keys=True)

digest = hashlib.md5(raw.encode("utf-8")).hexdigest()
return f"semantic:exact:{digest}"
```

这里把 `model_name` 和 `prompt_version` 放进 key，是为了避免模型或提示词升级后复用旧答案。

### 5. Chroma 语义缓存

如果 Redis 精确缓存未命中，会生成当前问题的 embedding：

```python
embedding = self.embeddings.embed_query(normalized)
```

然后到独立的 Chroma collection `semantic_cache` 里检索历史相似问题：

```python
hits = self.store.search(embedding, metadata_filter, self.search_limit)
```

metadata_filter 会限制：

```python
{
    "intent": intent,
    "scope": scope,
    "model_name": self.model_name,
    "prompt_version": self.prompt_version,
}
```

只有 intent、scope、模型和 prompt 版本都一致，才有资格复用。

如果最佳命中的相似度低于阈值，默认是 `0.92`，就不会复用：

```python
if best.similarity < self.similarity_threshold:
    return None
```

### 6. 缓存未命中后进入 Agent

如果缓存未命中，才进入 Agent：

```python
agent.execute_stream(agent_prompt, context=context, thread_id=thread_id)
```

QAAgent 里使用：

```python
config = {"configurable": {"thread_id": thread_id}}
```

所以 Agent 执行阶段能通过同一个 thread_id 续上历史对话。也就是说，多轮上下文是在 Agent 阶段生效的，不是在缓存 key 阶段生效的。

### 7. 写入缓存

模型生成完整回答后，如果当前问题允许语义缓存，会写入：

```python
cache_service.store_answer(
    req.message,
    full_answer,
    intent=cache_intent,
    context=context,
)
```

这里仍然用的是当前原始问题 `req.message` 作为缓存 query。answer 是模型最终生成的 `full_answer`。

所以一个重要点是：

```text
缓存 key / embedding：基于当前这一轮原始问题。
缓存 answer：是 Agent 最终生成的答案，可能受 thread 历史上下文影响。
```

这也是面试里很容易被追问的地方。

## 完整例子

假设用户在同一个 thread_id 下连续提问。

第一轮：

```text
我家有宠物，毛发比较多，扫地机器人耗材维护要注意什么？
```

这句话包含“我家”，会被识别为个人上下文相关问题：

```text
semantic_cache = False
scope = user
reason = user_private
```

所以不会走语义缓存，直接进入 Agent。Agent 回答后，还会通过 memory middleware 保存摘要或实体记忆。

第二轮：

```text
边刷多久换一次？
```

这句话是稳定 FAQ，命中“多久”这类具体问答 marker：

```text
semantic_cache = True
scope = global
reason = stable_qa
```

系统会先用“边刷多久换一次”查 Redis 精确缓存，再用它的 embedding 查 Chroma 语义缓存。

如果缓存未命中，进入 Agent。因为 thread_id 没变，Agent 可能结合上一轮“我家有宠物、毛发多”的上下文，生成：

```text
边刷通常建议 3-6 个月更换一次。如果家里有宠物、毛发较多，建议更频繁检查，出现变形或缠毛严重时可以提前更换。
```

如果这一轮允许写缓存，项目会把下面的映射写入缓存：

```text
query / embedding：边刷多久换一次
answer：边刷通常建议 3-6 个月更换一次。如果家里有宠物、毛发较多...
scope：global
```

这里就有一个风险：answer 可能带有当前 thread 的上下文，但 key 是 global 的稳定 FAQ。后续其他用户问相似问题，理论上可能复用到带有“家里有宠物”的答案。

不过如果第二轮用户问的是：

```text
那这个多久换一次？
```

因为包含“这个”，会被判定为 contextual：

```text
semantic_cache = False
scope = session
reason = contextual
```

这类问题不会进入语义缓存，也不会写入 Chroma 语义缓存。

## 面试官问题与回答

### 问题 1：你这个项目里的缓存整体架构是什么？

**回答：**

项目里主要是两级缓存：Redis 精确缓存和 Chroma 语义缓存。

Redis 精确缓存用于处理完全相同或归一化后相同的问题，速度最快。Chroma 语义缓存用于处理表达不同但语义相近的稳定 FAQ，比如“边刷多久换一次”和“边刷一般多长时间更换”。

缓存入口在 `api/chat.py`，缓存能力封装在 `cache/semantic_cache.py`，缓存策略在 `cache/cache_policy.py`。请求进来后先判断问题是否允许缓存，只有稳定 QA 才走语义缓存；实时、图片、报告、个人记忆、多轮上下文问题都会跳过语义缓存。

### 追问：为什么不是所有问题都缓存？

**回答：**

因为 Agent 系统里的问题不都是可复用的。

比如天气、新闻、今天这种实时问题，答案会随时间变化；图片诊断依赖用户上传的图片；报告和使用记录依赖用户个人数据；“刚才那个”“继续说”依赖当前会话上下文。这些如果做全局语义缓存，就容易把错误答案复用给其他用户或其他场景。

所以我的设计不是追求所有请求命中缓存，而是只缓存稳定产品知识类 FAQ。

### 问题 2：Redis 缓存 key 是怎么设计的？

**回答：**

Redis 精确缓存 key 不是直接用用户原文，而是先对 query 做归一化，然后把 query、scope、scope_value、model_name、prompt_version 序列化后做 MD5。

大概结构是：

```text
semantic:exact:{md5(query + scope + scope_value + model + prompt_version)}
```

这样做有几个好处：

- query 归一化可以减少空格、标点、大小写导致的重复 key。
- scope 可以区分 global、user、session。
- scope_value 可以在 user/session 缓存时隔离不同用户或会话。
- model_name 和 prompt_version 可以避免模型或提示词升级后复用旧答案。

### 追问：为什么不用原始问题作为 Redis key？

**回答：**

原始问题可能包含空格、标点、大小写差异，直接用会导致命中率低。另一方面，原始文本可能很长，也可能包含用户隐私信息，不适合直接暴露在 Redis key 中。

所以我采用归一化后的文本参与 hash，Redis 中保存的是 `semantic:exact:{digest}` 这种稳定 key。

### 问题 3：语义缓存是怎么判断命中的？

**回答：**

语义缓存会先把当前归一化后的问题转成 embedding，然后在 Chroma 的 `semantic_cache` collection 中做向量相似度检索。

检索时还会带 metadata filter，限制 intent、scope、model_name、prompt_version 必须一致。取 top-k 后看最佳命中的 similarity，如果低于阈值，比如默认 `0.92`，就认为没有命中。

这样可以避免只靠向量相似度导致跨意图、跨模型、跨缓存范围的错误复用。

### 追问：为什么语义缓存和 RAG 知识库要分开？

**回答：**

因为两者的数据语义不同。

RAG 知识库存的是产品文档、说明书、FAQ 原始资料，用来给模型生成答案提供依据。语义缓存存的是历史问题和最终答案，用来复用已经生成过的回答。

如果混在一个向量库 collection 里，检索时会把“文档 chunk”和“历史问答”混在一起，不利于控制命中逻辑和安全边界。所以项目里语义缓存单独使用 `semantic_cache` collection。

### 问题 4：你的缓存策略如何避免错误复用？

**回答：**

主要靠三层控制。

第一层是缓存策略控制。`cache_policy.py` 会把实时问题、图片问题、报告问题、个人记忆问题、多轮上下文问题排除出语义缓存。

第二层是 scope 控制。稳定 FAQ 使用 global；图片和上下文类问题使用 session；报告和个人数据使用 user；实时问题使用 realtime 并且不允许语义复用。

第三层是 metadata filter 和相似度阈值。即使进入 Chroma 检索，也必须 intent、scope、model、prompt_version 都一致，并且相似度超过阈值才复用。

### 追问：举个错误复用的例子。

**回答：**

比如 A 用户问：

```text
根据我上次的清扫习惯给维护建议
```

这个问题依赖 A 用户的个人记忆。如果把它做全局语义缓存，B 用户以后问类似问题，可能拿到 A 用户的维护建议，这就是严重的缓存错误复用。

所以项目里 `_PRIVATE_KEYWORDS` 包含“我的”“我上次”“使用记录”“个人”“记忆”等词，命中后会跳过语义缓存。

### 问题 5：多轮对话下，缓存的问题是带上下文的吗？

**回答：**

当前项目里，缓存 key 和 embedding 用的是本轮原始问题，不是带上下文改写后的问题。

前端只发当前 `message` 和 `thread_id`。后端在缓存查找和写入时，也传的是 `req.message`。多轮上下文是在后续 Agent 阶段通过 `thread_id + checkpointer` 生效的。

所以准确来说：

```text
缓存 query：当前这一轮原始问题。
缓存 answer：模型最终答案，可能受到多轮上下文影响。
```

### 追问：那这样会不会有风险？

**回答：**

有风险，尤其是一个表面看起来像稳定 FAQ 的问题，实际回答却结合了当前会话上下文。

比如用户前面说“我家有宠物”，后面问“边刷多久换一次”。这个问题可能被判定为 stable_qa，允许 global 语义缓存。但 Agent 回答时可能结合“有宠物”的上下文，生成“宠物家庭建议更频繁检查”。如果这个答案写入 global 缓存，其他用户可能复用到带上下文的答案。

项目里已经通过 `_CONTEXTUAL_KEYWORDS` 避免“这个、那个、刚才、继续”等明显上下文问题进入语义缓存，但对这种隐含上下文影响的稳定 FAQ，还可以继续优化。

### 追问：如果让你优化这个问题，你会怎么做？

**回答：**

我会考虑两种方案。

第一种是保守方案：如果当前 thread 不是第一轮，或者 memory recall 命中了个人上下文，就禁止 global 语义缓存写入，只允许查通用缓存，或者写 session 缓存。

第二种是上下文化改写方案：在缓存前增加 standalone question rewrite，把“当前问题 + 最近历史”改写成独立问题。如果改写结果包含用户个人条件，比如“宠物家庭”，则降级为 session 或 user scope；如果仍然是纯产品 FAQ，才允许 global。

这样可以避免把带用户上下文的答案污染全局缓存。

### 问题 6：为什么要区分 global、user、session、realtime scope？

**回答：**

因为不同问题的复用边界不同。

global 适合稳定产品知识，比如“边刷多久换一次”。这种答案对所有用户都一样。

user 适合只属于某个用户的数据，比如使用报告、使用记录、个人习惯。

session 适合只在当前会话内成立的问题，比如图片诊断、多轮上下文指代。

realtime 适合时间敏感问题，比如天气、今天、当前状态，这类问题一般不做语义复用，即使缓存也要 TTL 很短。

### 追问：你项目里 scope_value 是怎么来的？

**回答：**

在 `_exact_key` 里，如果 scope 是 user，就使用 `context["user_id"]`；如果 scope 是 session，就使用 `context["thread_id"]`；global 和 realtime 默认不加具体 scope_value。

这样 user 缓存可以隔离不同用户，session 缓存可以隔离不同会话。

### 问题 7：缓存 TTL 是怎么设计的？

**回答：**

TTL 由缓存策略决定。

项目里大致是：

- generic greeting：600 秒。
- broad topic：1800 秒。
- image：1800 秒。
- user_private：3600 秒。
- contextual：1800 秒。
- realtime：300 秒。
- stable_qa：86400 秒。

稳定 FAQ 的 TTL 较长，因为产品知识变化慢。实时问题 TTL 短，并且不允许语义缓存。上下文和图片类问题即使有精确缓存，也限制在 session 范围和较短时间内。

### 追问：为什么还要加 TTL jitter？

**回答：**

项目里 Redis 写入时用了 `add_ttl_jitter`。它的作用是给 TTL 加随机抖动，避免大量 key 在同一时间过期，引发缓存雪崩。

比如同一批稳定 FAQ 如果都设置 86400 秒，第二天同一时刻同时过期，可能导致大量请求一起回源模型。TTL jitter 可以把过期时间打散。

### 问题 8：缓存击穿怎么处理？

**回答：**

项目里用了 `cache_guard` 做两类保护。

第一类是 null marker。如果某个问题刚刚查过缓存并且没有命中，会写一个空命中标记。短时间内相同请求再来，可以直接跳过向量检索，减少重复 embedding 和 Chroma 查询。

第二类是 wait for fill。对于同一个 exact_key，如果多个请求同时 miss，只有拿到锁的请求去调用模型生成答案；其他请求等待这个 key 被填充。如果等待期间答案写入 Redis，就直接复用 waited exact answer。

这可以减少热点问题首次未命中时的并发回源。

### 问题 9：Redis 不可用怎么办？

**回答：**

Redis 不可用时，项目会降级为无精确缓存模式，不影响主流程回答。

`_lookup_exact` 和 `_store_exact` 都做了异常捕获。如果 Redis 连接失败，会返回 None 或直接跳过写入。语义缓存的 Chroma 检索仍然可以尝试执行；如果缓存链路整体异常，`api/chat.py` 会记录错误并 fallback 到模型回答。

所以缓存是性能优化层，不是核心回答链路的强依赖。

### 问题 10：Embedding 或 Chroma 出问题怎么办？

**回答：**

语义缓存查找失败时不会中断用户请求，而是回退到模型生成。

在 Chroma 查询里，如果 `similarity_search_by_vector_with_relevance_scores` 失败，会记录 warning 并返回空列表。`api/chat.py` 外层也捕获缓存 lookup 异常，记录 `chat_cache` 错误后继续走 Agent。

这符合缓存系统的原则：缓存失败不能影响主业务可用性。

### 问题 11：为什么要有 prompt_version 和 model_name？

**回答：**

因为同一个问题在不同模型或不同 prompt 下，答案可能不一样。

比如修改了回答格式、引用规范、故障处理策略后，旧缓存答案可能不再符合新要求。如果 key 不区分 prompt_version，就会出现发布新 prompt 后还复用旧答案的问题。

所以项目在 exact key 和 Chroma metadata 中都加入了 `model_name` 和 `prompt_version`，用于缓存版本隔离。

### 问题 12：缓存命中后怎么返回？

**回答：**

如果缓存命中，`api/chat.py` 不再进入 Agent，而是直接通过 SSE 返回一条缓存内容：

```python
yield f"data: {json.dumps({'content': cached_answer.answer, 'cache': cached_answer.source}, ensure_ascii=False)}\n\n"
yield "data: [DONE]\n\n"
```

同时记录请求来源为 cache，记录延迟、缓存事件和节省成本。

### 问题 13：缓存可观测性做了什么？

**回答：**

项目会记录缓存事件，比如：

- exact hit
- semantic hit
- miss
- bypass
- store
- null hit
- null store

缓存命中时还会调用 `estimate_cache_saving`，估算这次避免模型调用节省的成本。管理端也可以展示缓存命中、未命中、节省成本等指标。

这让缓存不只是一个黑盒，而是可以评估命中率、收益和错误复用风险。

### 问题 14：语义缓存和 RAG 检索有什么区别？

**回答：**

RAG 检索的目标是找资料，语义缓存的目标是找历史答案。

RAG 检索输入用户问题，输出文档 chunk，然后模型基于文档生成答案。语义缓存输入用户问题，输出之前已经生成过的 answer，如果命中就直接返回。

所以 RAG 是增强生成质量，语义缓存是减少重复生成成本。两者都用向量检索，但数据源、返回结果和安全边界不一样。

### 问题 15：为什么稳定 FAQ 可以做 global 缓存？

**回答：**

因为稳定 FAQ 的答案和用户个人上下文关系弱，且变化频率低。

比如“边刷多久换一次”“滤网多久清理一次”“主刷缠绕怎么办”，这些属于产品知识类问题，大多数用户拿到的基础答案是一致的。对这类问题做 global 语义缓存，可以显著减少重复模型调用。

但只要涉及个人数据、实时数据、图片和多轮指代，就不能简单 global 复用。

### 问题 16：你怎么评估缓存策略是否安全？

**回答：**

项目里有测试和评测集覆盖缓存安全场景。

比如 `tests/test_semantic_cache.py` 会验证稳定问题可以语义复用，天气问题不会被复用。

评测数据里也有 `cache_safety` 类 case，比如：

```text
根据我上次的清扫习惯给维护建议
```

这种问题期望是不可缓存的，用来检查个人记忆类问题不会被错误全局复用。

### 问题 17：这个缓存设计的不足是什么？

**回答：**

主要不足有三个。

第一，缓存 query 当前只使用本轮原始问题，没有做 standalone question rewrite。多轮对话中，如果一个问题表面是稳定 FAQ，但答案受历史上下文影响，可能污染 global 缓存。

第二，缓存策略主要基于关键词规则，简单可控，但对隐含上下文的识别不够强。比如用户前文说了家庭情况，后文问一个普通 FAQ，这种影响不一定能被规则识别。

第三，语义缓存复用的是最终答案，答案里如果包含个性化表达，需要更严格地判断是否适合 global 写入。

### 追问：你会如何改进？

**回答：**

我会优先做三点。

第一，在写 global 缓存前做答案安全检查。如果答案包含“你家”“根据你上次”“你的使用记录”等个性化表达，就不写 global，改为 session 或 user。

第二，引入上下文改写。缓存前把当前问题和最近几轮历史改写成 standalone question，再根据改写结果判断缓存 scope。

第三，区分读取和写入策略。可以允许稳定 FAQ 查询 global 缓存，但如果当前会话有个人上下文参与生成，就禁止写回 global，避免污染缓存池。

## 高频追问速答

### 1. 缓存的是问题还是答案？

缓存 key 和向量对应的是问题，缓存 value 或 metadata 里保存的是答案。

### 2. 你的项目缓存的是带上下文的问题吗？

不是。当前缓存 query 用的是本轮 `req.message`。上下文在 Agent 阶段通过 `thread_id + checkpointer` 生效。

### 3. 那答案会不会带上下文？

会。因为缓存 miss 后进入 Agent，Agent 可能结合 thread 历史生成答案。这个最终答案如果被写入缓存，就可能带上下文。

### 4. 哪些问题一定不能做全局语义缓存？

实时问题、图片问题、报告问题、个人数据问题、用户记忆问题、多轮上下文指代问题。

### 5. 为什么不用 Redis 存向量？

项目里 Redis 主要承担精确缓存和并发保护，向量相似检索交给 Chroma。这样职责清晰，也复用了 Chroma 的向量检索能力。

### 6. 如果相似度误命中怎么办？

用 metadata filter 限定 intent、scope、model、prompt_version，再用 similarity_threshold 控制阈值。高风险问题在 policy 阶段直接禁用语义缓存。

### 7. 缓存和 Memory 的边界是什么？

Memory 存的是用户长期信息和对话摘要，用于个性化回答；缓存存的是可复用的问答结果，用于降低重复生成成本。Memory 是个性化能力，缓存是性能和成本优化能力，两者不能混用。

### 8. 为什么 stable_qa 是 global？

因为稳定产品知识对所有用户基本一致，可以跨用户复用。但这要求问题和答案都不包含个人上下文。

### 9. 如果 Redis 和 Chroma 都挂了，系统还能回答吗？

能。缓存失败会降级到 Agent 和模型回答，缓存不是主链路强依赖。

### 10. 如果缓存命中，RAG 还会执行吗？

不会。缓存命中后直接 SSE 返回缓存答案，不再进入 Agent，也不会触发 RAG 工具。

## 面试中的完整回答模板

```text
我这个项目的缓存不是简单的 Redis key-value，而是做了缓存治理。

请求进来后，先根据当前 message、意图和 context 走 cache_policy，判断是否允许语义缓存以及缓存 scope。稳定 FAQ 才允许 global 语义缓存；天气、图片、报告、个人记忆、多轮上下文问题都会跳过语义缓存。

真正命中时先走 Redis 精确缓存。Redis key 是归一化 query、scope、scope_value、model_name、prompt_version 做 hash 得到的。精确缓存没命中后，再把归一化 query 生成 embedding，到独立的 Chroma semantic_cache collection 中查相似历史问题。命中还要满足 metadata filter 和相似度阈值。

如果缓存未命中，才进入 Agent。Agent 通过 thread_id 和 LangGraph checkpointer 维护多轮上下文，所以最终答案可能带上下文。当前项目的一个关键点是：缓存 query 用的是本轮 req.message，不是上下文改写后的 standalone question；但写入的 answer 是模型最终答案，因此理论上存在答案被上下文影响后写入 global 缓存的风险。项目目前通过 contextual/private/realtime/image/report 等策略规避大部分风险，后续可以通过 standalone rewrite、写入安全检查和读写策略分离进一步优化。

这套设计的重点是安全地缓存稳定 FAQ，降低重复模型调用成本，而不是盲目提高命中率。
```

## 可以主动暴露的亮点

- 缓存策略不是单纯技术缓存，而是按业务风险做治理。
- Redis 精确缓存和 Chroma 语义缓存职责分离。
- `model_name + prompt_version` 进入 key 和 metadata，支持缓存版本隔离。
- `scope + scope_value` 支持 global / user / session 隔离。
- 高风险问题在 policy 阶段直接禁用语义缓存。
- Redis 异常、Chroma 异常、Embedding 异常都不影响主链路。
- 使用 null marker 和 wait-for-fill 降低缓存击穿风险。
- 缓存事件接入 observability，可统计命中率和节省成本。

## 面试中不要说错的点

- 不要说“多轮问题会先改写成完整问题再缓存”。当前项目还没有做这个。
- 不要说“所有缓存都是 Redis”。语义缓存的问题向量和 metadata 存在 Chroma，Redis 主要是精确缓存和保护逻辑。
- 不要说“带上下文的问题一定会缓存”。明显上下文指代问题会被 `contextual` 策略跳过语义缓存。
- 不要说“缓存一定安全”。更准确的说法是：项目通过策略降低错误复用风险，但隐含上下文影响 stable_qa 的场景仍有优化空间。
- 不要说“缓存命中后还会走 RAG”。缓存命中后直接返回，不进入 Agent。

