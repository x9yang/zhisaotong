"""Pure result and report construction for real RAG evaluations."""
from datetime import datetime, timedelta, timezone
from typing import Any

from cache.cache_policy import decide_cache_policy
from eval.metrics import (
    answer_relevance,
    faithfulness_proxy,
    hallucination_risk,
    keyword_coverage,
    ratio,
    retrieval_hit,
    source_coverage,
)


def document_to_dict(doc: Any) -> dict:
    return {
        "content": getattr(doc, "page_content", str(doc)),
        "metadata": getattr(doc, "metadata", {}) or {},
    }


def case_passed(case_result: dict) -> bool:
    if case_result.get("execution_error"):
        return False
    checks = [case_result["routing_passed"], not case_result["hallucination_risk"]]
    if case_result["expected_sources"]:
        checks.append(case_result["retrieval_hit"])
    if case_result["answer_generated"]:
        checks.append(case_result["answer_keyword_coverage"] >= 0.5)
    return all(checks)


def build_case_result(
    case: dict,
    predicted_intent: str,
    docs: list[dict],
    assessment,
    answer: str,
    answer_error: str | None,
    errors: list[str],
) -> dict:
    if answer_error:
        errors.append(answer_error)
    if not answer:
        answer = "\n".join(doc["content"] for doc in docs)
    result = {
        "id": case["id"],
        "category": case["category"],
        "query": case["query"],
        "expected_intent": case["expected_intent"],
        "predicted_intent": predicted_intent,
        "routing_passed": predicted_intent == case["expected_intent"],
        "expected_sources": case.get("expected_sources", []),
        "retrieval_hit": retrieval_hit(docs, case.get("expected_sources", [])),
        "answer_keyword_coverage": keyword_coverage(answer, case.get("expected_keywords", [])),
        "answer_relevance": answer_relevance(answer, case.get("expected_keywords", [])),
        "source_coverage": source_coverage(answer, case.get("expected_citations", [])),
        "faithfulness_proxy": faithfulness_proxy(answer, case.get("forbidden_keywords", []), assessment.level),
        "evidence_level": assessment.level,
        "evidence_score": assessment.score,
        "answer_generated": bool(answer) and not answer_error,
        "hallucination_risk": hallucination_risk(answer, case.get("forbidden_keywords", [])),
        "cacheable": bool(case.get("cacheable", False)),
        "degradation": case.get("degradation"),
        "execution_error": "; ".join(errors),
        "answer_preview": answer[:120],
        "retrieved_sources": [doc.get("metadata", {}).get("source", "unknown") for doc in docs],
    }
    result["passed"] = case_passed(result)
    return result


def real_cache_summary(cases: list[dict]) -> dict:
    cacheable = 0
    unsafe_reuse_count = 0
    for case in cases:
        decision = decide_cache_policy(
            case["query"],
            intent=case.get("expected_intent", "qa"),
            context={"image_bytes": b"image" if case.get("expected_intent") == "image" else None},
        )
        cacheable += int(decision.semantic_cache)
        unsafe_reuse_count += int(decision.semantic_cache and not case.get("cacheable", False))
    return {
        "total_requests": len(cases),
        "semantic_cache_allowed": cacheable,
        "semantic_hit_rate": 0.0,
        "llm_calls": None,
        "llm_call_reduction_percent": None,
        "avg_latency_reduction_percent": None,
        "unsafe_reuse_count": unsafe_reuse_count,
        "note": "real mode validates cache policy safety; hit-rate and latency require traffic replay.",
    }


def degradation_summary(results: list[dict]) -> dict:
    cases = [item for item in results if item.get("degradation")]
    passed = sum(item["passed"] for item in cases)
    return {
        "total": len(cases),
        "passed": passed,
        "pass_rate": ratio(passed, len(cases)),
        "scenarios": [
            {"scenario": item["degradation"], "case_id": item["id"], "passed": item["passed"], "observed_behavior": item["answer_preview"] or item["execution_error"]}
            for item in cases
        ],
    }


def build_empty_real_report(cases: list[dict], error: str) -> dict:
    report = build_real_report(cases, [], [error])
    report["rag"] = {
        "total_cases": 0,
        "retrieval_hit_rate": 0.0,
        "answer_keyword_coverage": 0.0,
        "hallucination_risk_rate": 0.0,
    }
    return report


def build_real_report(cases: list[dict], results: list[dict], execution_errors: list[str]) -> dict:
    rag_cases = [item for item in results if item["expected_sources"]]
    routing_passed = sum(item["routing_passed"] for item in results)
    passed_cases = sum(item["passed"] for item in results)
    tz = timezone(timedelta(hours=8))
    return {
        "generated_at": datetime.now(tz).isoformat(timespec="seconds"),
        "mode": "real",
        "summary": {"total_cases": len(results), "passed_cases": passed_cases, "pass_rate": ratio(passed_cases, len(results))},
        "rag": {
            "total_cases": len(rag_cases),
            "retrieval_hit_rate": ratio(sum(item["retrieval_hit"] for item in rag_cases), len(rag_cases)),
            "answer_keyword_coverage": ratio(sum(item["answer_keyword_coverage"] for item in results), len(results)),
            "hallucination_risk_rate": ratio(sum(item["hallucination_risk"] for item in results), len(results)),
            "evidence_by_level": {level: sum(item.get("evidence_level") == level for item in results) for level in ("high", "partial", "insufficient")},
        },
        "routing": {"total_cases": len(results), "passed": routing_passed, "accuracy": ratio(routing_passed, len(results))},
        "cache": real_cache_summary(cases),
        "degradation": degradation_summary(results),
        "execution_errors": execution_errors,
        "cases": results,
    }
