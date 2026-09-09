import csv
import json
from datetime import datetime
from pathlib import Path

from mcp.server.fastmcp import FastMCP


_FIELD_NAMES = {
    "user_id": ("user_id", "用户ID"),
    "feature": ("feature", "特征"),
    "efficiency": ("efficiency", "清洁效率"),
    "consumables": ("consumables", "耗材"),
    "comparison": ("comparison", "对比"),
    "time": ("time", "时间"),
}

DEFAULT_CSV_PATH = Path(__file__).resolve().parents[1] / "data" / "external" / "records.csv"
mcp = FastMCP("usage-records")


def _validate_month(value: str) -> str:
    try:
        datetime.strptime(value, "%Y-%m")
    except (TypeError, ValueError) as exc:
        raise ValueError("日期必须是 YYYY-MM 格式") from exc
    return value


def _field(row: dict[str, str], name: str) -> str:
    for source_name in _FIELD_NAMES[name]:
        if source_name in row:
            return (row[source_name] or "").strip()
    raise ValueError(f"使用记录缺少字段：{name}")


def query_records(
    user_id: str, start_date: str, end_date: str, csv_path: Path
) -> list[dict[str, str]]:
    start_date = _validate_month(start_date)
    end_date = _validate_month(end_date)
    if start_date > end_date:
        raise ValueError("开始日期不能晚于结束日期")

    with csv_path.open(encoding="utf-8-sig", newline="") as file:
        rows = csv.DictReader(file)
        records = []
        for row in rows:
            record = {name: _field(row, name) for name in _FIELD_NAMES}
            if (
                record["user_id"] == user_id
                and start_date <= record["time"] <= end_date
            ):
                records.append(record)
    return records


@mcp.tool()
def query_usage_records(user_id: str, start_date: str, end_date: str) -> str:
    """查询指定用户在起止月份（含边界）内的扫地机器人使用记录。"""
    records = query_records(user_id, start_date, end_date, DEFAULT_CSV_PATH)
    return json.dumps(records, ensure_ascii=False)


if __name__ == "__main__":
    mcp.run(transport="stdio")
