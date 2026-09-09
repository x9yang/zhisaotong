from langchain_core.documents import Document

from rag.evidence import assess_evidence, source_labels
from rag.rag_service import RagSummarizeService


def test_assess_evidence_marks_matching_document_high():
    docs = [
        Document(
            page_content="边刷建议每 3-6 个月更换一次，磨损严重时应提前更换。",
            metadata={"source": "D:/knowledge/维护保养.txt"},
        )
    ]

    assessment = assess_evidence("边刷多久换一次？", docs)

    assert assessment.level == "high"
    assert assessment.score >= 0.15
    assert assessment.sources == ("维护保养.txt",)


def test_assess_evidence_marks_model_specific_question_partial_when_model_is_missing():
    docs = [
        Document(
            page_content="边刷建议每 3-6 个月更换一次。",
            metadata={"source": "D:/knowledge/扫地机器人100问.pdf"},
        )
    ]

    assessment = assess_evidence("X100 型号的边刷多久换一次？", docs)

    assert assessment.level == "partial"
    assert 0 < assessment.score < 0.15


def test_assess_evidence_marks_unrelated_document_insufficient():
    docs = [
        Document(
            page_content="尘盒装满后应及时清空并保持干燥。",
            metadata={"source": "D:/knowledge/维护保养.txt"},
        )
    ]

    assessment = assess_evidence("边刷多久换一次？", docs)

    assert assessment.level == "insufficient"
    assert assessment.score == 0.0


def test_assess_evidence_marks_empty_retrieval_insufficient():
    assessment = assess_evidence("机器人能自动上下楼梯吗？", [])

    assert assessment.level == "insufficient"
    assert assessment.reason == "no_documents"
    assert assessment.sources == ()


def test_source_labels_are_unique_and_hide_absolute_paths():
    docs = [
        Document(page_content="a", metadata={"source": "D:/knowledge/维护保养.txt"}),
        Document(page_content="b", metadata={"source": "D:\\knowledge\\维护保养.txt"}),
        Document(page_content="c", metadata={"filepath": "/srv/kb/故障排除.txt"}),
    ]

    assert source_labels(docs) == ("维护保养.txt", "故障排除.txt")


class FailingChain:
    def invoke(self, _):
        raise AssertionError("insufficient evidence must not call the generator")


def test_rag_summarize_skips_generation_when_evidence_is_insufficient():
    service = RagSummarizeService.__new__(RagSummarizeService)
    service._rewrite_query = lambda query: query
    service.retriever_docs = lambda query: [
        Document(
            page_content="尘盒装满后应及时清空并保持干燥。",
            metadata={"source": "D:/knowledge/维护保养.txt"},
        )
    ]
    service.chain = FailingChain()

    answer = service.rag_summarize("边刷多久换一次？")

    assert "【证据状态：insufficient】" in answer
    assert "维护保养.txt" in answer


def test_rag_summarize_assesses_the_original_model_specific_query():
    service = RagSummarizeService.__new__(RagSummarizeService)
    service._rewrite_query = lambda query: "边刷更换周期"
    service.retriever_docs = lambda query: [Document(page_content="边刷建议每 3-6 个月更换一次。", metadata={"source": "通用资料.txt"})]
    service._invoke_summary = lambda query, context: "通用建议"
    service._format_context = lambda docs: "资料"

    answer = service.rag_summarize("X100 型号的边刷多久换一次？")

    assert "【证据状态：partial】" in answer


def test_rag_prompts_describe_evidence_states():
    with open("prompts/rag_summarize.txt", encoding="utf-8") as file:
        rag_prompt = file.read()
    with open("prompts/qa_prompt.txt", encoding="utf-8") as file:
        qa_prompt = file.read()

    assert "资料不足" in rag_prompt
    assert "insufficient" in qa_prompt
    assert "partial" in qa_prompt
