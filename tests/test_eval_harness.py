import json

from eval.harness import load_cases, run_evaluation, write_report


def test_load_cases_reads_jsonl_dataset():
    cases = load_cases("eval/datasets/robot_customer_service_cases.jsonl")

    assert len(cases) >= 10
    assert cases[0]["id"] == "faq_edge_brush"


def test_run_evaluation_builds_expected_sections():
    cases = [
        {
            "id": "faq_edge_brush",
            "category": "faq",
            "query": "扫地机器人边刷多久换一次？",
            "expected_intent": "qa",
            "expected_keywords": ["边刷", "3-6个月"],
            "expected_sources": ["边刷"],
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

    report = run_evaluation(cases, mode="offline")

    assert report["mode"] == "offline"
    assert report["summary"]["total_cases"] == 2
    assert report["routing"]["accuracy"] == 1.0
    assert "retrieval_hit_rate" in report["rag"]
    assert "semantic_hit_rate" in report["cache"]
    assert "evidence_level" in report["cases"][0]
    assert "source_coverage" in report["cases"][0]
    assert "evidence_by_level" in report["rag"]
    assert report["degradation"]["total"] == 0


def test_write_report_creates_json_file(tmp_path):
    path = tmp_path / "latest_report.json"
    report = run_evaluation([], mode="offline")

    write_report(report, str(path))

    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["mode"] == "offline"
    assert saved["summary"]["total_cases"] == 0


def test_run_evaluation_dispatches_real_mode(monkeypatch):
    called = {}

    def fake_real_runner(cases):
        called["cases"] = cases
        return {"mode": "real", "summary": {"total_cases": len(cases)}}

    monkeypatch.setattr("eval.harness.run_real_evaluation", fake_real_runner)

    report = run_evaluation([{"id": "case-1"}], mode="real")

    assert report["mode"] == "real"
    assert called["cases"] == [{"id": "case-1"}]
