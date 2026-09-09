import importlib.util


def test_fastapi_observability_routes_are_skipped_when_fastapi_missing():
    if importlib.util.find_spec("fastapi") is not None:
        return
    assert importlib.util.find_spec("fastapi") is None


if importlib.util.find_spec("fastapi") is not None:
    from fastapi.testclient import TestClient

    from api.deps import require_admin
    from api.main import app

    def test_metrics_endpoint_returns_prometheus_text():
        client = TestClient(app)

        response = client.get("/metrics")

        assert response.status_code == 200
        assert "agent_chat_requests_total" in response.text

    def test_observability_admin_endpoints_return_summary_and_health():
        app.dependency_overrides[require_admin] = lambda: {"id": 1, "role": "admin"}
        client = TestClient(app)

        summary_response = client.get("/api/admin/observability/summary")
        health_response = client.get("/api/admin/observability/health")

        app.dependency_overrides.clear()

        assert summary_response.status_code == 200
        assert "requests" in summary_response.json()
        assert health_response.status_code == 200
        assert "tracing" in health_response.json()
        assert "metrics" in health_response.json()

    def test_eval_latest_endpoint_returns_report(tmp_path, monkeypatch):
        report_path = tmp_path / "latest_report.json"
        report_path.write_text('{"mode":"offline","summary":{"total_cases":1}}', encoding="utf-8")
        monkeypatch.setattr("api.admin.EVAL_REPORT_PATH", str(report_path))
        app.dependency_overrides[require_admin] = lambda: {"id": 1, "role": "admin"}
        client = TestClient(app)

        response = client.get("/api/admin/eval/latest")

        app.dependency_overrides.clear()

        assert response.status_code == 200
        assert response.json()["mode"] == "offline"
