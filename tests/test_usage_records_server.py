import json

import pytest


def _write_records(path):
    path.write_text(
        "user_id,feature,efficiency,consumables,comparison,time\n"
        "1001,A,90%,good,up,2025-01\n"
        "1001,B,91%,good,flat,2025-02\n"
        "1002,C,92%,good,up,2025-02\n"
        "1001,D,93%,low,down,2025-03\n",
        encoding="utf-8",
    )


def test_query_records_filters_by_user_and_inclusive_month_range(tmp_path):
    from mcp_server.usage_records_server import query_records

    source = tmp_path / "records.csv"
    _write_records(source)

    assert query_records("1001", "2025-02", "2025-03", source) == [
        {
            "user_id": "1001",
            "feature": "B",
            "efficiency": "91%",
            "consumables": "good",
            "comparison": "flat",
            "time": "2025-02",
        },
        {
            "user_id": "1001",
            "feature": "D",
            "efficiency": "93%",
            "consumables": "low",
            "comparison": "down",
            "time": "2025-03",
        },
    ]


def test_query_records_returns_empty_list_when_no_record_matches(tmp_path):
    from mcp_server.usage_records_server import query_records

    source = tmp_path / "records.csv"
    _write_records(source)

    assert query_records("9999", "2025-01", "2025-03", source) == []


@pytest.mark.parametrize(
    ("start_date", "end_date"),
    [("2025-13", "2025-12"), ("2025-03", "2025-02")],
)
def test_query_records_rejects_invalid_month_range(tmp_path, start_date, end_date):
    from mcp_server.usage_records_server import query_records

    source = tmp_path / "records.csv"
    _write_records(source)

    with pytest.raises(ValueError):
        query_records("1001", start_date, end_date, source)


def test_query_usage_records_returns_json_array(monkeypatch, tmp_path):
    from mcp_server import usage_records_server

    source = tmp_path / "records.csv"
    _write_records(source)
    monkeypatch.setattr(usage_records_server, "DEFAULT_CSV_PATH", source)

    result = usage_records_server.query_usage_records("1001", "2025-01", "2025-01")

    assert json.loads(result) == [
        {
            "user_id": "1001",
            "feature": "A",
            "efficiency": "90%",
            "consumables": "good",
            "comparison": "up",
            "time": "2025-01",
        }
    ]
