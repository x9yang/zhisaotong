from eval.metrics import (
    answer_relevance,
    contains_any,
    faithfulness_proxy,
    hallucination_risk,
    keyword_coverage,
    ratio,
    retrieval_hit,
    source_coverage,
)


def test_keyword_coverage_counts_expected_terms():
    assert keyword_coverage("边刷建议 3-6 个月更换，并观察磨损。", ["边刷", "3-6个月", "磨损"]) == 1.0


def test_retrieval_hit_checks_page_content_and_metadata():
    docs = [
        {"content": "滤网建议定期清理", "metadata": {"source": "维护保养.txt"}},
        {"content": "边刷 3-6 个月更换", "metadata": {"source": "扫地机器人100问.pdf"}},
    ]

    assert retrieval_hit(docs, ["扫地机器人100问", "边刷"]) is True
    assert retrieval_hit(docs, ["不存在的来源"]) is False


def test_hallucination_risk_flags_forbidden_terms():
    assert hallucination_risk("这款机器支持自动上下楼梯。", ["自动上下楼梯"]) is True
    assert hallucination_risk("资料不足，建议查看说明书。", ["自动上下楼梯"]) is False


def test_ratio_handles_zero_denominator():
    assert ratio(3, 4) == 0.75
    assert ratio(0, 0) == 0.0


def test_contains_any_accepts_empty_terms():
    assert contains_any("任意文本", []) is False


def test_evidence_aware_answer_metrics():
    assert answer_relevance("边刷建议 3-6 个月更换", ["边刷", "3-6个月"]) == 1.0
    assert source_coverage("建议更换。\n【来源：维护保养.txt】", ["维护保养.txt"]) == 1.0
    assert source_coverage("建议更换。", ["维护保养.txt"]) == 0.0
    assert faithfulness_proxy("资料不足，请提供型号。", [], "insufficient") is True
    assert faithfulness_proxy("可以自动上下楼梯。", ["自动上下楼梯"], "high") is False
