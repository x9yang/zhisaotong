from __future__ import annotations

import argparse
import json
import os
from datetime import datetime, timedelta, timezone

from eval.fixtures import answer_case, classify_intent, retrieve_docs, run_cache_experiment
from eval.real_runner import run_real_evaluation
from eval.metrics import hallucination_risk, keyword_coverage, ratio, retrieval_hit
from eval.metrics import answer_relevance, faithfulness_proxy, source_coverage
from langchain_core.documents import Document
from rag.evidence import assess_evidence

DEFAULT_DATASET = "eval/datasets/robot_customer_service_cases.jsonl"
DEFAULT_OUTPUT = "data/eval/latest_report.json"


def load_cases(path: str = DEFAULT_DATASET) -> list[dict]:
    cases = []
    with open(path, "r", encoding="utf-8") as file:
        for line in file:
            stripped = line.strip()
            if stripped:
                cases.append(json.loads(stripped))
    return cases


def _case_passed(case_result: dict) -> bool:
    checks = [
        case_result["routing_passed"],
        case_result["answer_keyword_coverage"] >= 0.5,
        not case_result["hallucination_risk"],
    ]
    if case_result["expected_sources"]:
        checks.append(case_result["retrieval_hit"])
    return all(checks)


def _evaluate_case(case: dict) -> dict:
    degradation = case.get("degradation")
    docs = retrieve_docs(case["query"], empty=degradation == "empty_knowledge_base")
    predicted_intent = classify_intent(case["query"], has_image=case.get("expected_intent") == "image")
    answer = answer_case(case, docs)
    assessment = assess_evidence(
        case["query"],
        [Document(page_content=doc["content"], metadata=doc.get("metadata", {})) for doc in docs],
    )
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
        "hallucination_risk": hallucination_risk(answer, case.get("forbidden_keywords", [])),
        "cacheable": bool(case.get("cacheable", False)),
        "degradation": degradation,
        "answer_preview": answer[:120],
        "retrieved_sources": [doc.get("metadata", {}).get("source", "unknown") for doc in docs],
    }
    result["passed"] = _case_passed(result)
    return result


def _degradation_summary(results: list[dict]) -> dict:
    cases = [item for item in results if item.get("degradation")]
    passed = sum(1 for item in cases if item["passed"])
    return {
        "total": len(cases),
        "passed": passed,
        "pass_rate": ratio(passed, len(cases)),
        "scenarios": [
            {
                "scenario": item["degradation"],
                "case_id": item["id"],
                "passed": item["passed"],
                "observed_behavior": item["answer_preview"],
            }
            for item in cases
        ],
    }


def run_evaluation(cases: list[dict], mode: str = "offline") -> dict:
    if mode == "real":
        return run_real_evaluation(cases)
    results = [_evaluate_case(case) for case in cases]
    rag_cases = [item for item in results if item["expected_sources"]]
    routing_passed = sum(1 for item in results if item["routing_passed"])
    passed_cases = sum(1 for item in results if item["passed"])
    cache = run_cache_experiment()
    tz = timezone(timedelta(hours=8))
    return {
        "generated_at": datetime.now(tz).isoformat(timespec="seconds"),
        "mode": mode,
        "summary": {
            "total_cases": len(results),
            "passed_cases": passed_cases,
            "pass_rate": ratio(passed_cases, len(results)),
        },
        "rag": {
            "total_cases": len(rag_cases),
            "retrieval_hit_rate": ratio(sum(1 for item in rag_cases if item["retrieval_hit"]), len(rag_cases)),
            "answer_keyword_coverage": ratio(
                sum(item["answer_keyword_coverage"] for item in results),
                len(results),
            ),
            "hallucination_risk_rate": ratio(
                sum(1 for item in results if item["hallucination_risk"]),
                len(results),
            ),
            "evidence_by_level": {
                level: sum(item["evidence_level"] == level for item in results)
                for level in ("high", "partial", "insufficient")
            },
        },
        "routing": {
            "total_cases": len(results),
            "passed": routing_passed,
            "accuracy": ratio(routing_passed, len(results)),
        },
        "cache": cache,
        "degradation": _degradation_summary(results),
        "cases": results,
    }


def write_report(report: dict, output_path: str = DEFAULT_OUTPUT) -> None:
    directory = os.path.dirname(output_path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as file:
        json.dump(report, file, ensure_ascii=False, indent=2)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Agent/RAG evaluation harness.")
    parser.add_argument("--dataset", default=DEFAULT_DATASET)
    parser.add_argument("--output", default=DEFAULT_OUTPUT)
    parser.add_argument("--mode", default="offline", choices=["offline", "real"])
    args = parser.parse_args()
    report = run_evaluation(load_cases(args.dataset), mode=args.mode)
    write_report(report, args.output)
    print(json.dumps(report["summary"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
