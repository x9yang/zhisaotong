# Agent/RAG 评测报告

本项目为扫地机器人智能客服系统增加了离线 Evaluation Harness，用于评估 RAG 检索、Agent 路由、语义缓存治理和异常降级能力。

## 运行方式

```bash
python -m eval.harness
```

默认生成：

```text
data/eval/latest_report.json
```

管理员可以通过 `/api/admin/eval/latest` 或前端 `/admin` 评测面板查看最近一次结果。

真实项目链路评测使用：

```bash
python -m eval.harness --mode real --output data/eval/latest_real_report.json
```

真实模式会接入项目内的 `Supervisor`、`RagSummarizeService` 和 `cache.cache_policy`，因此需要先配置：

```bash
CHAT_API_KEY=你的聊天模型 API Key
EMBEDDING_API_KEY=你的 DashScope Embedding API Key
```

如果缺少依赖、API Key、网络或向量库配置，真实模式会把错误写入 `execution_errors`，不会用离线 fake 数据冒充真实结果。

## 指标

- RAG 检索命中率：期望来源或关键词是否出现在 top-k 检索文档中。
- 答案关键词覆盖率：回答是否覆盖标准答案关键词。
- 幻觉风险率：回答是否出现禁止词，或在知识库为空时编造具体能力。
- Agent 路由准确率：Supervisor 是否正确分发到 qa、report、image。
- 语义缓存命中率：重复和同义问题是否复用稳定 FAQ 答案。
- 错误复用次数：实时、图片、报告和用户记忆问题是否被全局语义缓存误复用。
- 降级通过率：Redis、Embedding、LLM、知识库异常时是否返回可控结果。

## 当前离线报告

当前离线评测集覆盖 FAQ、故障排查、报告生成、图片诊断、实时问题、缓存安全和异常降级场景。默认 fake 组件不依赖真实模型、Redis、Chroma 或外部网络，适合本地演示和 CI 验证。

最近一次生成的报告位于 `data/eval/latest_report.json`。报告包含机器可读的 summary、rag、routing、cache、degradation 和 cases 字段。

## 真实模式报告

真实模式报告建议保存到 `data/eval/latest_real_report.json`。它和离线报告的区别是：

- 路由使用真实 `Supervisor._classify_intent`。
- RAG 检索使用真实 `RagSummarizeService.retriever_docs`。
- QA 答案生成会尝试调用真实 `RagSummarizeService.rag_summarize`。
- 缓存安全使用真实 `decide_cache_policy` 判定哪些问题允许语义缓存。

真实模式依赖外部模型和 Embedding 服务，因此它的指标可以用于面试展示“真实项目效果”，但需要在配置完整时运行。

## 面试亮点

这个 Harness 让项目从“调用大模型完成问答”变成“有质量评估和治理闭环的 AI 工程系统”。面试中可以重点讲：

1. RAG 不只做检索，还评估检索命中和答案覆盖。
2. Agent 不只靠 prompt 路由，还用测试集量化路由准确率。
3. 缓存不只追求命中率，还控制实时和隐私场景的错误复用。
4. 可观测性面板展示请求、模型、工具、RAG、缓存和评测结果。
5. 异常降级用可重复 case 验证，不依赖临场手工演示。
