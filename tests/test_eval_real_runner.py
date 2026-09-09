from eval.real_runner import RealEvaluationServices, run_real_evaluation
from eval.real_report import build_real_report


class FakeSupervisor:
    def _classify_intent(self, query, has_image=False, log_tag="[eval]"):
        if has_image:
            return "image"
        if "报告" in query:
            return "report"
        return "qa"


class FakeRagService:
    def retriever_docs(self, query):
        return [
            type(
                "Doc",
                (),
                {
                    "page_content": "边刷建议 3-6 个月更换一次，磨损时提前更换。",
                    "metadata": {"source": "扫地机器人100问.pdf"},
                },
            )()
        ]

    def rag_summarize(self, query):
        return "边刷建议 3-6 个月更换一次，磨损时提前更换。"


class ExitingRagService:
    def retriever_docs(self, query):
        raise SystemExit(1)

    def rag_summarize(self, query):
        raise SystemExit(1)


def test_real_report_builder_preserves_the_public_report_sections():
    report = build_real_report([], [], [])

    assert {"summary", "rag", "routing", "cache", "degradation", "execution_errors", "cases"} <= set(report)


def test_real_runner_uses_injected_project_services():
    cases = [
        {
            "id": "faq_edge_brush",
            "category": "faq",
            "query": "扫地机器人边刷多久换一次？",
            "expected_intent": "qa",
            "expected_keywords": ["边刷", "3-6个月", "磨损"],
            "expected_sources": ["扫地机器人100问"],
            "forbidden_keywords": ["永久不用换"],
            "cacheable": True,
        },
        {
            "id": "report_monthly",
            "category": "report",
            "query": "帮我生成这个月的扫地机器人使用报告",
            "expected_intent": "report",
            "expected_keywords": ["使用报告"],
            "expected_sources": [],
            "forbidden_keywords": ["缓存复用"],
            "cacheable": False,
        },
    ]
    services = RealEvaluationServices(supervisor=FakeSupervisor(), rag_service=FakeRagService())

    report = run_real_evaluation(cases, services=services)

    assert report["mode"] == "real"
    assert report["routing"]["accuracy"] == 1.0
    assert report["rag"]["retrieval_hit_rate"] == 1.0
    assert report["cache"]["unsafe_reuse_count"] == 0
    assert report["execution_errors"] == []
    assert report["cases"][0]["evidence_level"] == "high"
    assert "evidence_by_level" in report["rag"]


def test_real_runner_reports_service_initialization_error(monkeypatch):
    def fail_to_build_services():
        raise ModuleNotFoundError("No module named 'langchain_core'")

    monkeypatch.setattr("eval.real_runner.build_real_services", fail_to_build_services)

    report = run_real_evaluation([], services=None)

    assert report["mode"] == "real"
    assert report["summary"]["total_cases"] == 0
    assert report["execution_errors"] == []


def test_real_runner_records_system_exit_from_external_services():
    cases = [
        {
            "id": "faq_edge_brush",
            "category": "faq",
            "query": "扫地机器人边刷多久换一次？",
            "expected_intent": "qa",
            "expected_keywords": ["边刷"],
            "expected_sources": ["边刷"],
            "forbidden_keywords": [],
            "cacheable": True,
        }
    ]
    services = RealEvaluationServices(supervisor=FakeSupervisor(), rag_service=ExitingRagService())

    report = run_real_evaluation(cases, services=services)

    assert report["summary"]["total_cases"] == 1
    assert report["summary"]["passed_cases"] == 0
    assert any("SystemExit" in error for error in report["execution_errors"])
