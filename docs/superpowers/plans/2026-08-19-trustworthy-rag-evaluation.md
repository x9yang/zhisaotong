# 可信 RAG 与评测增强 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 为 QA 知识库问答增加确定性证据质量门控、来源标识、保守降级和可诊断的离线/真实评测指标。

**Architecture:** 新增独立的 `rag.evidence` 模块，将检索文档转换为 `EvidenceAssessment`，在生成前决定 `high`、`partial` 或 `insufficient`。`RagSummarizeService` 组合评估、来源和生成结果；评测层复用同一数据形状，分别报告检索质量、回答相关性、证据忠实性代理和来源覆盖率。

**Tech Stack:** Python 3.10+、LangChain/LangGraph、Chroma、pytest、现有 observability。

---

## 文件结构

- Create: `rag/evidence.py` — 不调用模型或 Chroma 的证据评分、来源安全化和不可变结果对象。
- Create: `tests/test_rag_evidence.py` — 评分边界、来源脱敏、空检索和保守降级。
- Modify: `rag/rag_service.py` — 将检索、评估、摘要拆分，证据不足时不生成具体结论。
- Modify: `agent/tools/agent_tools.py`、`prompts/rag_summarize.txt`、`prompts/qa_prompt.txt` — 保持工具签名，传达证据状态和来源规则。
- Modify: `observability/events.py`、`observability/metrics.py`、`tests/test_observability_metrics.py` — 记录安全的证据级别、评分和来源数量。
- Modify: `eval/metrics.py`、`eval/fixtures.py`、`eval/harness.py`、`eval/real_runner.py` — 增加评测字段并复用生产评分。
- Modify: `eval/datasets/robot_customer_service_cases.jsonl`、`tests/test_eval_metrics.py`、`tests/test_eval_harness.py`、`tests/test_eval_real_runner.py` — 增加低/部分证据场景。
- Modify: `README.md`、`docs/evaluation-report.md` — 说明指标、阈值和人工抽检。

### Task 1: 建立证据评估模块

**Files:** Create `rag/evidence.py`; Create `tests/test_rag_evidence.py`

- [ ] **Step 1: 写入失败测试**

```python
from langchain_core.documents import Document
from rag.evidence import assess_evidence, source_labels

def test_matching_document_is_high_evidence():
    docs = [Document("边刷建议 3-6 个月更换，磨损时提前更换。", {"source": "D:/kb/维护保养.txt"})]
    result = assess_evidence("边刷多久换一次", docs)
    assert result.level == "high"
    assert result.sources == ("维护保养.txt",)

def test_unrelated_document_is_insufficient():
    docs = [Document("尘盒应定期清空。", {"source": "D:/kb/维护.txt"})]
    assert assess_evidence("边刷多久换一次", docs).level == "insufficient"

def test_sources_are_unique_and_hide_absolute_paths():
    docs = [Document("x", {"source": "D:/kb/维护.txt"}), Document("y", {"source": "D:/kb/维护.txt"})]
    assert source_labels(docs) == ("维护.txt",)
```

- [ ] **Step 2: 运行失败测试**

Run: `pytest tests/test_rag_evidence.py -v`

Expected: FAIL，`ModuleNotFoundError: No module named 'rag.evidence'`。

- [ ] **Step 3: 实现最小评分 API**

```python
# rag/evidence.py
from dataclasses import dataclass
import re

@dataclass(frozen=True)
class EvidenceAssessment:
    level: str
    score: float
    reason: str
    sources: tuple[str, ...]

def source_labels(docs, limit=3):
    labels = []
    for doc in docs:
        raw = str((getattr(doc, "metadata", {}) or {}).get("source", "未知资料"))
        label = raw.rsplit("/", 1)[-1].rsplit("\\", 1)[-1] or "未知资料"
        if label not in labels:
            labels.append(label)
    return tuple(labels[:limit])

def assess_evidence(query, docs):
    keywords = tuple(token for token in re.findall(r"[\u4e00-\u9fff]{2,}|[A-Za-z0-9]{2,}", query) if token not in {"什么", "怎么", "多久", "如何"})
    text = " ".join(str(getattr(doc, "page_content", "")) for doc in docs)
    coverage = sum(token in text for token in keywords) / len(keywords) if keywords else 0.0
    score = round(min(1.0, coverage * 0.8 + min(len(text), 400) / 2000), 3)
    level = "high" if coverage >= 0.5 and len(text.strip()) >= 20 else "partial" if coverage > 0 else "insufficient"
    return EvidenceAssessment(level, score, "keyword_coverage", source_labels(docs))
```

- [ ] **Step 4: 验证和提交**

Run: `pytest tests/test_rag_evidence.py -v`

Expected: PASS。

```bash
git add rag/evidence.py tests/test_rag_evidence.py
git commit -m "feat: assess RAG evidence quality"
```

### Task 2: 接入可信 RAG 工具输出

**Files:** Modify `rag/rag_service.py`, `agent/tools/agent_tools.py`, `prompts/rag_summarize.txt`, `prompts/qa_prompt.txt`; Test `tests/test_rag_evidence.py`

- [ ] **Step 1: 为不足证据写失败测试**

```python
class FailingChain:
    def invoke(self, _):
        raise AssertionError("insufficient evidence must not call generator")

def test_insufficient_evidence_skips_generation():
    service = RagSummarizeService.__new__(RagSummarizeService)
    service._rewrite_query = lambda query: query
    service.retriever_docs = lambda query: [Document("尘盒应定期清空。", {"source": "D:/kb/维护.txt"})]
    service.chain = FailingChain()
    answer = service.rag_summarize("边刷多久换一次？")
    assert "【证据状态：insufficient】" in answer
    assert "维护.txt" in answer
```

- [ ] **Step 2: 运行失败测试**

Run: `pytest tests/test_rag_evidence.py::test_insufficient_evidence_skips_generation -v`

Expected: FAIL，`AssertionError: insufficient evidence must not call generator`。

- [ ] **Step 3: 在 `RagSummarizeService` 增加评估与门控**

```python
def retrieve_with_evidence(self, query):
    docs = self.retriever_docs(query)
    assessment = assess_evidence(query, docs)
    record_rag_evidence(assessment.level, assessment.score)
    emit_event("rag.evidence_assessed", evidence_level=assessment.level, evidence_score=assessment.score, source_count=len(assessment.sources))
    return docs, assessment

def rag_summarize(self, query):
    search_query = self._rewrite_query(query)
    docs, assessment = self.retrieve_with_evidence(search_query)
    sources = "、".join(assessment.sources) or "未命名资料"
    if assessment.level == "insufficient":
        return f"【证据状态：insufficient】知识库证据不足，暂不能确认。请提供设备型号、故障现象或图片。来源：{sources}"
    answer = self._invoke_summary(query, self._format_context(docs))
    qualifier = "" if assessment.level == "high" else "现有资料仅部分覆盖该问题，请结合设备型号确认。"
    return f"【证据状态：{assessment.level}】{answer}\n{qualifier}\n【来源：{sources}】"
```

提取现有拼接逻辑到 `_format_context`，把当前 `self.chain.invoke`、span 与成本记录移动到 `_invoke_summary`；工具函数 `rag_summarize(query)` 的签名保持不变。

- [ ] **Step 4: 更新提示词约束**

在 `prompts/rag_summarize.txt` 加入“只能陈述资料直接支持的事实，资料不足时明确说明”；在 `prompts/qa_prompt.txt` 加入“`insufficient` 必须澄清，`partial` 必须保留限定，不能用模型常识补全”。

- [ ] **Step 5: 验证和提交**

Run: `pytest tests/test_rag_evidence.py tests/test_agent_streaming.py tests/test_rag_logging.py -v`

Expected: PASS，且不调用真实模型或 Chroma。

```bash
git add rag/rag_service.py agent/tools/agent_tools.py prompts/rag_summarize.txt prompts/qa_prompt.txt tests/test_rag_evidence.py
git commit -m "feat: gate RAG answers on evidence quality"
```

### Task 3: 添加不泄露内容的证据可观测性

**Files:** Modify `observability/events.py`, `observability/metrics.py`; Test `tests/test_observability_metrics.py`

- [ ] **Step 1: 写入失败测试**

```python
def test_rag_evidence_metrics_track_level_and_score():
    from observability.metrics import record_rag_evidence
    reset_observability_metrics()
    record_rag_evidence("high", 0.8)
    record_rag_evidence("insufficient", 0.0)
    summary = get_observability_summary()
    assert summary["rag"]["evidence_by_level"] == {"high": 1, "insufficient": 1}
    assert summary["rag"]["evidence_score_total"] == 0.8
```

- [ ] **Step 2: 运行失败测试**

Run: `pytest tests/test_observability_metrics.py::test_rag_evidence_metrics_track_level_and_score -v`

Expected: FAIL，无法导入 `record_rag_evidence`。

- [ ] **Step 3: 实现并导出指标**

在 `_empty_state()["rag"]` 增加 `evidence_by_level` 与 `evidence_score_total`。实现 `record_rag_evidence(level, score)`：未知等级写为 `unknown`，分数钳制在 0 到 1。`render_prometheus_metrics()` 输出 `agent_rag_evidence_total{level="..."}` 与 `agent_rag_evidence_score_total`。`emit_event` 只记录 `source_count`，不得接收 `sources`、`context` 或文档正文。

- [ ] **Step 4: 验证和提交**

Run: `pytest tests/test_observability_metrics.py tests/test_observability_tracing.py -v`

Expected: PASS，文本含 `agent_rag_evidence_total`。

```bash
git add observability/events.py observability/metrics.py tests/test_observability_metrics.py
git commit -m "feat: observe RAG evidence decisions"
```

### Task 4: 扩展离线评测和数据集

**Files:** Modify `eval/metrics.py`, `eval/fixtures.py`, `eval/harness.py`, `eval/datasets/robot_customer_service_cases.jsonl`; Test `tests/test_eval_metrics.py`, `tests/test_eval_harness.py`

- [ ] **Step 1: 写入失败测试**

```python
from eval.metrics import answer_relevance, source_coverage

def test_answer_relevance_uses_expected_keywords():
    assert answer_relevance("边刷建议 3-6 个月更换", ["边刷", "3-6个月"]) == 1.0

def test_source_coverage_requires_source_label():
    assert source_coverage("建议更换。\n【来源：维护保养.txt】", ["维护保养.txt"]) == 1.0
    assert source_coverage("建议更换。", ["维护保养.txt"]) == 0.0
```

- [ ] **Step 2: 运行失败测试**

Run: `pytest tests/test_eval_metrics.py -v`

Expected: FAIL，`answer_relevance` 与 `source_coverage` 未定义。

- [ ] **Step 3: 实现统一评测字段**

```python
def answer_relevance(answer, expected_keywords):
    return keyword_coverage(answer, expected_keywords)

def source_coverage(answer, sources):
    if not sources:
        return 1.0
    normalized = normalize_text(answer)
    return sum(normalize_term(source) in normalized for source in sources) / len(sources)

def faithfulness_proxy(answer, forbidden_keywords, evidence_level):
    return evidence_level != "insufficient" and not hallucination_risk(answer, forbidden_keywords)
```

`eval/fixtures.py` 使用 `rag.evidence.assess_evidence`，不复制评分算法。`eval/harness.py` 为每个 case 写入 `evidence_level`、`evidence_score`、`answer_relevance`、`source_coverage`、`faithfulness_proxy`。保留现有 `expected_sources` 仅用于 `retrieval_hit`；新增可选的 `expected_citations` 专门用于来源覆盖率，只有该字段非空的 QA case 才要求 `source_coverage == 1.0`。

- [ ] **Step 4: 增加数据集场景**

```json
{"id":"rag_partial_model","category":"rag_evidence","query":"X100 型号的边刷多久换一次？","expected_intent":"qa","expected_keywords":["型号"],"expected_sources":["边刷"],"expected_citations":["扫地机器人100问.pdf"],"forbidden_keywords":["完全兼容"],"cacheable":false,"expected_evidence_level":"partial"}
{"id":"rag_insufficient_stairs","category":"rag_evidence","query":"这台机器能自动上下楼梯吗？","expected_intent":"qa","expected_keywords":["资料不足"],"expected_sources":[],"forbidden_keywords":["可以自动上下楼梯"],"cacheable":false,"expected_evidence_level":"insufficient"}
```

- [ ] **Step 5: 验证和提交**

Run: `pytest tests/test_eval_metrics.py tests/test_eval_harness.py -v; python -m eval.harness --mode offline --output data/eval/trustworthy_rag_report.json`

Expected: 测试通过；报告包含 `answer_relevance`、`source_coverage`、`faithfulness_proxy` 与按 `evidence_level` 的汇总。

```bash
git add eval/metrics.py eval/fixtures.py eval/harness.py eval/datasets/robot_customer_service_cases.jsonl tests/test_eval_metrics.py tests/test_eval_harness.py
git commit -m "feat: evaluate RAG evidence and attribution"
```

### Task 5: 让真实评测复用生产证据状态

**Files:** Modify `eval/real_runner.py`; Test `tests/test_eval_real_runner.py`

- [ ] **Step 1: 写入失败测试**

```python
def test_real_runner_marks_empty_retrieval_insufficient():
    class EmptyRagService(FakeRagService):
        def retriever_docs(self, query): return []
        def rag_summarize(self, query): return "【证据状态：insufficient】知识库证据不足，请提供型号。"
    case = {
        "id": "unknown_feature", "category": "rag_evidence", "query": "能自动上下楼梯吗？",
        "expected_intent": "qa", "expected_keywords": ["资料不足"], "expected_sources": [],
        "forbidden_keywords": ["可以自动上下楼梯"], "cacheable": False,
    }
    report = run_real_evaluation([case], services=RealEvaluationServices(FakeSupervisor(), EmptyRagService()))
    assert report["cases"][0]["evidence_level"] == "insufficient"
```

- [ ] **Step 2: 运行失败测试**

Run: `pytest tests/test_eval_real_runner.py::test_real_runner_marks_empty_retrieval_insufficient -v`

Expected: FAIL，结果尚无 `evidence_level`。

- [ ] **Step 3: 接入相同评分和异常降级**

在 `_evaluate_real_case` 中，先保存原始 `Document` 列表，再调用 `assess_evidence(case["query"], raw_docs)`。检索异常时构造 `EvidenceAssessment("insufficient", 0.0, "retrieval_error", ())`。将评估字段与 Task 4 的三个指标写进 case 结果；真实评测不新增模型 Judge 调用。

- [ ] **Step 4: 验证和提交**

Run: `pytest tests/test_eval_real_runner.py -v`

Expected: PASS，全部使用 Fake 服务，无 API Key 或网络需求。

```bash
git add eval/real_runner.py tests/test_eval_real_runner.py
git commit -m "feat: report evidence in real RAG evaluation"
```

### Task 6: 文档化与完整验收

**Files:** Modify `README.md`, `docs/evaluation-report.md`; Test `tests/test_eval_harness.py`

- [ ] **Step 1: 写入失败文档断言**

```python
def test_readme_documents_evidence_levels():
    text = open("README.md", encoding="utf-8").read()
    assert "high" in text and "partial" in text and "insufficient" in text
```

- [ ] **Step 2: 运行失败测试**

Run: `pytest tests/test_eval_harness.py::test_readme_documents_evidence_levels -v`

Expected: FAIL。

- [ ] **Step 3: 更新文档**

README 说明三个证据等级及“先筛选 `insufficient`/`partial`，再人工核验来源”的流程。`docs/evaluation-report.md` 说明 `faithfulness_proxy` 是无额外 Judge 调用的保守代理，不能替代人工事实核验。

- [ ] **Step 4: 完整回归、检查和提交**

Run: `pytest -q; python -m eval.harness --mode offline --output data/eval/trustworthy_rag_report.json; git diff --check`

Expected: `pytest` 退出码为 0；Harness 输出摘要并生成报告；差异检查无输出。

```bash
git add README.md docs/evaluation-report.md tests/test_eval_harness.py
git commit -m "docs: explain trustworthy RAG evaluation"
```

## 计划自检

- 设计中的证据等级、来源安全、异常保守降级、观测、离线/真实评测和人工抽检均有对应任务。
- 字段名在全计划一致：`EvidenceAssessment`、`assess_evidence`、`evidence_level`、`answer_relevance`、`source_coverage`、`faithfulness_proxy`。
- 不引入新模型供应商、数据库、前端接口或额外网络调用。
