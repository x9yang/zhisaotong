"""Stable compatibility facade for the project's LangChain tools."""
from langchain_core.tools import tool

from agent.tools.image_tools import analyze_robot_image
from agent.tools.knowledge_tools import rag, rag_summarize
from agent.tools.usage_records_mcp import UsageRecordsMcpClient
from agent.tools.usage_tools import (
    MONTHS,
    USER_IDS,
    choose_current_month,
    choose_user_id,
    query_usage_records_with_client,
)
from agent.tools.weather_tools import get_user_location, get_weather


user_ids = list(USER_IDS)
month_arr = list(MONTHS)


@tool(description="获取用户的ID，以纯字符串形式返回")
def get_user_id() -> str:
    return choose_user_id()


@tool(description="获取当前月份，以纯字符串形式返回")
def get_current_month() -> str:
    return choose_current_month()


@tool(description="通过 MCP 查询指定用户在起止月份（YYYY-MM，含边界）内的机器人使用记录。")
def query_usage_records(user_id: str, start_date: str, end_date: str) -> str:
    return query_usage_records_with_client(UsageRecordsMcpClient, user_id, start_date, end_date)


__all__ = [
    "analyze_robot_image",
    "get_current_month",
    "get_user_id",
    "get_user_location",
    "get_weather",
    "query_usage_records",
    "rag_summarize",
]
