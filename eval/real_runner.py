from __future__ import annotations

from dataclasses import dataclass
import json
import os
import subprocess
import sys
import tempfile
from typing import Any

from eval.real_report import (
    build_case_result,
    build_empty_real_report,
    build_real_report,
    document_to_dict,
)
from rag.evidence import EvidenceAssessment, assess_evidence


@dataclass
class RealEvaluationServices:
    supervisor: Any
    rag_service: Any


def build_real_services() -> RealEvaluationServices:
    from agent.supervisor import Supervisor
    from rag.rag_service import RagSummarizeService

    return RealEvaluationServices(supervisor=Supervisor(), rag_service=RagSummarizeService())


def _error_text(case_id: str, stage: str, exc: BaseException) -> str:
    return f"{case_id}:{stage}:{type(exc).__name__}:{exc}"


def _should_reraise(exc: BaseException) -> bool:
    return isinstance(exc, KeyboardInterrupt)


def _real_answer(case: dict, services: RealEvaluationServices) -> tuple[str, str | None]:
    if case.get("expected_intent") != "qa" or case.get("degradation"):
        return "", None
    try:
        return services.rag_service.rag_summarize(case["query"]), None
    except BaseException as exc:
        if _should_reraise(exc):
            raise
        return "", _error_text(case["id"], "answer", exc)


def _evaluate_real_case(case: dict, services: RealEvaluationServices) -> tuple[dict, list[str]]:
    errors = []
    has_image = case.get("expected_intent") == "image"
    try:
        predicted_intent = services.supervisor._classify_intent(case["query"], has_image=has_image, log_tag="[eval]")
    except BaseException as exc:
        if _should_reraise(exc):
            raise
        predicted_intent = "error"
        errors.append(_error_text(case["id"], "routing", exc))

    raw_docs = []
    if case.get("expected_sources") and not case.get("degradation"):
        try:
            raw_docs = services.rag_service.retriever_docs(case["query"])
        except BaseException as exc:
            if _should_reraise(exc):
                raise
            errors.append(_error_text(case["id"], "retrieval", exc))
    assessment = assess_evidence(case["query"], raw_docs) if raw_docs else EvidenceAssessment("insufficient", 0.0, "no_documents", ())
    docs = [document_to_dict(doc) for doc in raw_docs]

    answer, answer_error = _real_answer(case, services)
    result = build_case_result(case, predicted_intent, docs, assessment, answer, answer_error, errors)
    return result, errors


def run_real_evaluation(cases: list[dict], services: RealEvaluationServices | None = None) -> dict:
    if services is None:
        return run_real_evaluation_isolated(cases)
    return _run_real_evaluation_in_process(cases, services)


def run_real_evaluation_isolated(cases: list[dict]) -> dict:
    results = []
    execution_errors = []
    for case in cases:
        result, errors = _run_real_case_subprocess(case)
        results.append(result)
        execution_errors.extend(errors)
    return build_real_report(cases, results, execution_errors)


def _run_real_case_subprocess(case: dict) -> tuple[dict, list[str]]:
    with tempfile.TemporaryDirectory() as temp_dir:
        case_path = os.path.join(temp_dir, "case.json")
        result_path = os.path.join(temp_dir, "result.json")
        with open(case_path, "w", encoding="utf-8") as file:
            json.dump(case, file, ensure_ascii=False)
        env = os.environ.copy()
        env["PYTHONPATH"] = os.getcwd()
        completed = subprocess.run(
            [
                sys.executable,
                "-m",
                "eval.real_case_worker",
                "--case",
                case_path,
                "--output",
                result_path,
            ],
            cwd=os.getcwd(),
            env=env,
            capture_output=True,
            text=True,
            timeout=180,
        )
        if completed.returncode == 0 and os.path.exists(result_path):
            with open(result_path, "r", encoding="utf-8") as file:
                payload = json.load(file)
            return payload["result"], payload.get("errors", [])
        error = (
            f"{case['id']}:worker_exit:{completed.returncode}:"
            f"{(completed.stderr or completed.stdout or '').strip()[:500]}"
        )
        return _failed_worker_result(case, error), [error]


def _failed_worker_result(case: dict, error: str) -> dict:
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
        "execution_error": error,
        "answer_preview": "",
        "retrieved_sources": [],
        "passed": False,
    }
    return result


def _run_real_evaluation_in_process(cases: list[dict], services: RealEvaluationServices) -> dict:
    try:
        services = services
    except BaseException as exc:
        if _should_reraise(exc):
            raise
        return build_empty_real_report(cases, f"service_init:{type(exc).__name__}:{exc}")
    results = []
    execution_errors = []
    for case in cases:
        result, errors = _evaluate_real_case(case, services)
        results.append(result)
        execution_errors.extend(errors)
    return build_real_report(cases, results, execution_errors)
