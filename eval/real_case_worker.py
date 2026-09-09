from __future__ import annotations

import argparse
import json

from eval.real_runner import _evaluate_real_case, build_real_services


def main() -> None:
    parser = argparse.ArgumentParser(description="Run one real evaluation case in an isolated process.")
    parser.add_argument("--case", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    with open(args.case, "r", encoding="utf-8") as file:
        case = json.load(file)

    errors = []
    try:
        services = build_real_services()
        result, errors = _evaluate_real_case(case, services)
    except BaseException as exc:
        result = {
            "id": case["id"],
            "category": case["category"],
            "query": case["query"],
            "expected_intent": case["expected_intent"],
            "predicted_intent": "error",
            "routing_passed": False,
            "expected_sources": case.get("expected_sources", []),
            "retrieval_hit": False,
            "answer_keyword_coverage": 0.0,
            "answer_generated": False,
            "hallucination_risk": False,
            "cacheable": bool(case.get("cacheable", False)),
            "degradation": case.get("degradation"),
            "execution_error": f"{case['id']}:worker:{type(exc).__name__}:{exc}",
            "answer_preview": "",
            "retrieved_sources": [],
            "passed": False,
        }
        errors = [result["execution_error"]]

    with open(args.output, "w", encoding="utf-8") as file:
        json.dump({"result": result, "errors": errors}, file, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
