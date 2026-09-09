"""Usage-record helper functions that do not depend on the agent runtime."""
import random

from utils.logger_handler import logger


USER_IDS = tuple(str(user_id) for user_id in range(1001, 1011))
MONTHS = tuple(f"2025-{month:02d}" for month in range(1, 13))


def choose_user_id() -> str:
    return random.choice(USER_IDS)


def choose_current_month() -> str:
    return random.choice(MONTHS)


def query_usage_records_with_client(client_type, user_id: str, start_date: str, end_date: str) -> str:
    try:
        return client_type().query(user_id, start_date, end_date)
    except Exception as error:
        logger.error("[query_usage_records] MCP 查询失败 user_id=%s err=%s", user_id, error)
        return "使用记录查询失败，请稍后重试"
