# Agent/RAG Evaluation Harness Design

## 背景

当前项目已经具备 FastAPI + Vue + LangChain Agent + RAG + 语义缓存 + 可观测性基础。为了让项目在秋招中从“能调用大模型的智能客服”升级为“可评测、可解释、可治理的 AI 工程系统”，需要补齐一套统一的评测 Harness。

这套 Harness 的目标不是替代线上接口，而是提供可重复运行的离线评测和报告输出，用于量化 RAG、Agent 路由、缓存治理、观测链路和降级能力。

## 目标

1. 构造扫地机器人 FAQ、故障排查、报告、图片诊断和缓存边界测试集。
2. 评估 RAG 检索命中、答案正确性、引用来源和简易幻觉风险。
3. 评估 Supervisor 对 qa、report、image 三类意图的路由准确率。
4. 评估语义缓存的命中率、平均耗时下降、LLM 调用减少和错误复用规避。
5. 评估 Redis 不可用、Embedding 失败、LLM 超时、知识库空结果等降级场景。
6. 将最近一次评测结果保存为 JSON，并通过管理员接口和前端面板展示。
7. 生成面试可展示的评测报告文档，说明指标、方法、结果和优化价值。

## 非目标

1. 不把真实大模型评测作为默认路径，避免 API Key、网络和费用影响本地演示。
2. 不引入复杂第三方评测框架，先保留项目可读性和可控性。
3. 不在本阶段建设完整的在线压测平台，压测先通过脚本和报告表达。
4. 不改变现有主聊天链路的行为，Harness 默认离线运行。

## 推荐方案

采用“离线 Harness + 最新报告 API + 管理员面板读取结果”的方案。

默认评测使用 fake model、fake embeddings、fake retriever、fake cache 组件，确保没有外部服务也能稳定跑通。后续保留扩展点支持真实模型和真实向量库评测。

## 目录结构

```text
eval/
  __init__.py
  datasets/
    robot_customer_service_cases.jsonl
  fixtures.py
  harness.py
  metrics.py

data/
  eval/
    latest_report.json

docs/
  evaluation-report.md

web/src/views/
  AdminDashboard.vue
```

## 测试集设计

`robot_customer_service_cases.jsonl` 每行是一条评测样例。核心字段：

- `id`：样例编号。
- `category`：faq、troubleshooting、report、image、realtime、cache_safety、fallback。
- `query`：用户问题。
- `expected_intent`：qa、report、image。
- `expected_keywords`：答案应覆盖的关键词。
- `expected_sources`：RAG 应命中的资料来源或来源关键词。
- `forbidden_keywords`：出现后视为可能幻觉或错误复用。
- `cacheable`：是否允许语义缓存。
- `degradation`：可选，标记 redis_down、embedding_error、llm_timeout、empty_knowledge_base。

初始数据集控制在 20 到 30 条，覆盖典型面试展示场景，后续可以扩展。

## 评测模块

### RAG 评测

RAG 评测关注四个指标：

1. retrieval_hit_rate：top-k 文档是否包含期望来源或关键词。
2. answer_keyword_coverage：答案覆盖 expected_keywords 的比例。
3. source_hit_rate：答案或检索结果是否包含 expected_sources。
4. hallucination_risk_rate：答案是否包含 forbidden_keywords，或空知识库场景下仍编造具体事实。

默认使用 fake retriever 返回可控文档，确保测试结果稳定。真实模式可以接入 `RagSummarizeService.retriever_docs`。

### Agent 路由评测

路由评测关注 `expected_intent` 与预测 intent 是否一致。

为了避免默认评测依赖真实 LLM，Harness 会提供一个规则型 fake classifier，覆盖：

- 图片或图片诊断问题 -> image
- 报告、使用记录、月度分析 -> report
- 其余产品问答、故障排查、天气等 -> qa

真实模式可以调用 `Supervisor._classify_intent`。

### 缓存治理实验

缓存实验复用现有 `scripts/benchmark_cache_metrics.py` 的思路，但沉淀到统一报告中：

- repeat questions：重复同一 FAQ。
- synonym questions：同义问法。
- cache safety questions：实时、报告、图片、多轮上下文等不应全局语义复用的问题。

输出指标：

- semantic_hit_rate
- llm_call_reduction_percent
- avg_latency_reduction_percent
- unsafe_reuse_count

unsafe_reuse_count 必须为 0 才算通过。

### 可观测性面板

后端已有 `/api/admin/observability/summary` 和 `/api/admin/observability/health`。本阶段新增：

- `GET /api/admin/eval/latest`：读取 `data/eval/latest_report.json`。

前端新增管理员 Dashboard 页面，聚合展示：

- 请求统计、平均延迟、首 token 平均耗时。
- 模型调用、工具调用、RAG 检索数量。
- 缓存事件和节省成本。
- 最新评测的 RAG、路由、缓存、降级指标。
- 错误统计。

### 压测与降级能力

Harness 使用 fake 组件注入异常：

- Redis 不可用：缓存跳过或降级，不影响主回答。
- Embedding 失败：语义缓存查找失败，回落到模型回答。
- LLM 超时：返回受控错误或 fallback 文案。
- 知识库为空：提示资料不足，不编造具体结论。

每个降级 case 记录：

- scenario
- expected_behavior
- passed
- observed_behavior

## 报告格式

`data/eval/latest_report.json` 保存机器可读报告：

```json
{
  "generated_at": "2026-07-08T00:00:00+08:00",
  "mode": "offline",
  "summary": {
    "total_cases": 24,
    "passed_cases": 22,
    "pass_rate": 0.9167
  },
  "rag": {},
  "routing": {},
  "cache": {},
  "degradation": {},
  "cases": []
}
```

`docs/evaluation-report.md` 保存人类可读报告，适合放到简历项目描述和面试展示中。

## 验收标准

1. 可以通过命令运行离线评测并生成 `data/eval/latest_report.json`。
2. 评测报告包含 RAG、路由、缓存、降级四类指标。
3. 管理员接口能读取最新评测报告。
4. 前端 Dashboard 能展示观测摘要和最新评测指标。
5. 测试覆盖 metrics、harness 核心计算、admin eval 接口。
6. 离线测试不依赖真实模型、Redis、Chroma 或外部网络。

## 风险与处理

1. fake 评测可能被质疑不够真实：报告中明确区分 offline 和 real 模式，并预留真实模式入口。
2. 前端面板复杂度膨胀：只做指标卡片和简洁表格，不做复杂图表。
3. 幻觉率评估无法完全准确：本阶段采用 forbidden keywords 和空知识库场景作为简易可解释指标。
4. 在线评测耗时较长：默认不在 Web 页面触发真实评测，先展示最近报告。

## 面试叙事

项目亮点可以表述为：

> 我不仅实现了一个面向扫地机器人场景的多 Agent RAG 智能客服，还设计了评测 Harness，对 RAG 检索命中、答案关键词覆盖、Agent 路由准确率、语义缓存收益和异常降级能力进行量化评估。系统通过管理员面板展示运行观测指标和最新评测报告，形成了从回答生成、缓存治理、可观测性到质量评估的工程闭环。
