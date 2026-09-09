# 可信 RAG 与评测增强设计

## 目标与范围

本设计为 MultiMindAgent 的方案一：在不更换模型、前端协议或现有 Chroma 知识库格式的前提下，提高产品问答的可追溯性和保守性，并让离线 Harness 能诊断检索与生成的失败原因。

范围仅覆盖 QA Agent 的知识库问答链路。天气、使用报告、图片诊断、语义缓存和长期记忆的既有行为保持不变；它们不进入本次的证据评分或答案复核。

成功标准：

- 稳定知识问答的每次回答都携带内部证据状态与来源标识。
- 当知识库没有足够证据时，系统明确追问或说明未覆盖，不将猜测表述为已证实事实。
- 离线评测能同时输出路由、检索相关性、回答忠实性、回答相关性与证据覆盖率，并保持现有离线运行模式可用。

## 架构

QA Agent 中的 `rag_summarize` 由单一步骤检索/摘要演变为一个内部的可信 RAG 管线：

```text
用户问题 → 是否适合知识库检索 → 召回文档块 → 证据质量评分
  → high: 带来源生成
  → partial: 有保留地生成并说明缺口
  → insufficient: 澄清或说明知识库未覆盖
  → 回答忠实性复核 → Agent 流式输出
```

评分器输出统一的数据对象：`EvidenceAssessment(level, score, reason, sources)`。其中 `level` 仅为 `high`、`partial` 或 `insufficient`；`sources` 是不含正文、可安全展示的知识库来源和页/块标识。评分优先使用已有检索分数和文档覆盖度；无法获得可靠分数时使用轻量 LLM 判定，并记录判定来源，避免隐藏额外模型成本。

生成器只接收通过评估的证据。`partial` 情况需要使用限定表达，并在回答末尾提示缺少的关键条件；`insufficient` 情况不得输出具体维修结论、部件周期或型号兼容性结论。

## 模块边界

- `rag/evidence.py`：定义证据评估数据结构、阈值、确定性评分和可选 LLM 复核接口；不负责 Chroma 查询或生成文本。
- `rag/rag_service.py`：调用现有检索器，并将命中文档转换为带来源标识的证据包；不直接决定 Agent 路由。
- `agent/tools/agent_tools.py`：将证据包转换为 Agent 可调用工具结果；保证工具返回数据不暴露知识库全文或用户数据。
- `prompts/qa_prompt.txt`：约束模型按证据状态生成，且不把工具失败解释为事实。
- `observability/events.py` 和相关日志：记录证据等级、来源数量、评分方式和复核结果，不记录原始用户内容或完整文档正文。
- `eval/metrics.py`、`eval/harness.py`、评测数据集：新增证据导向指标和正/反例；离线 Fixture 按同一结果结构模拟。

## 错误处理与隐私

检索器、评分器或复核器异常时，QA 链路必须退化为 `insufficient`，并提示用户改述问题、提供型号或上传相关图片；不得因异常而跳过证据约束。实时数据、报告、图片和多轮个人化问题沿用当前缓存隔离策略。

来源展示仅使用资料文件名、章节或页码；不显示内部绝对路径、原文全文、用户标识、模型密钥或工具参数。可观测事件中的问题预览继续遵循现有截断规则。

## 测试与验收

单元测试覆盖：高/中/低证据分级、阈值边界、空检索、评分异常、来源去重和安全降级。工具测试覆盖：不同证据等级对应的结构化结果。Harness 测试覆盖：每个新增指标、缺失证据的拒答/澄清、已有 QA 案例不回归。

验收时运行完整 Python 测试套件和离线 Harness；报告中应能按 `evidence_level` 汇总失败案例，便于人工抽检与阈值调优。

## 研究依据

- A. Asai et al., “Self-RAG: Learning to Retrieve, Generate, and Critique through Self-Reflection,” ICLR 2024. https://openreview.net/pdf?id=hSyW5go0v8
- S. Es et al., “RAGAs: Automated Evaluation of Retrieval Augmented Generation,” EACL 2024. https://aclanthology.org/2024.eacl-demo.16/
- X. Liu et al., “AgentBench: Evaluating LLMs as Agents,” ICLR 2024. https://openreview.net/pdf/6eee0bd1fd98c135372baedb2a5644233a013bb2.pdf
