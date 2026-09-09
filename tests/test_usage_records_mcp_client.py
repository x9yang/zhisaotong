from agent.tools.usage_records_mcp import UsageRecordsMcpClient
from pathlib import Path
import json


def test_client_forwards_range_to_mcp_tool():
    seen = {}
    client = UsageRecordsMcpClient(
        call_tool=lambda name, args: seen.update(name=name, args=args) or "[]"
    )

    assert client.query("1001", "2025-01", "2025-02") == "[]"
    assert seen == {
        "name": "query_usage_records",
        "args": {
            "user_id": "1001",
            "start_date": "2025-01",
            "end_date": "2025-02",
        },
    }


def test_client_queries_the_stdio_mcp_server():
    records = json.loads(UsageRecordsMcpClient().query("1001", "2025-01", "2025-01"))

    assert records
    assert {record["user_id"] for record in records} == {"1001"}
    assert {record["time"] for record in records} == {"2025-01"}


def test_query_usage_records_delegates_to_mcp_client(monkeypatch):
    monkeypatch.setenv("CHAT_API_KEY", "test-key")
    monkeypatch.setenv("EMBEDDING_API_KEY", "test-key")
    from utils.config_handler import rag_conf

    monkeypatch.setitem(rag_conf, "chat_api_key", "test-key")
    monkeypatch.setitem(rag_conf, "embedding_api_key", "test-key")
    import agent.tools.agent_tools as agent_tools

    seen = {}

    class FakeClient:
        def query(self, user_id, start_date, end_date):
            seen.update(
                user_id=user_id,
                start_date=start_date,
                end_date=end_date,
            )
            return "[]"

    monkeypatch.setattr(agent_tools, "UsageRecordsMcpClient", FakeClient)

    result = agent_tools.query_usage_records.invoke(
        {"user_id": "1001", "start_date": "2025-01", "end_date": "2025-02"}
    )

    assert result == "[]"
    assert seen == {
        "user_id": "1001",
        "start_date": "2025-01",
        "end_date": "2025-02",
    }


def test_report_prompt_describes_mcp_date_range_tool():
    prompt = Path("prompts/report_prompt.txt").read_text(encoding="utf-8")

    assert "query_usage_records" in prompt
    assert "start_date" in prompt
    assert "end_date" in prompt
    assert "MCP" in prompt
