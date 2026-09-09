"""Client adapter for the local stdio usage-records MCP service."""

import asyncio
import os
import sys
from collections.abc import Callable
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


class UsageRecordsMcpClient:
    """Query usage records without coupling Agent tools to the data source."""

    def __init__(
        self,
        call_tool: Callable[[str, dict[str, str]], str] | None = None,
    ) -> None:
        self._call_tool = call_tool or self._call_stdio_tool

    def query(self, user_id: str, start_date: str, end_date: str) -> str:
        return self._call_tool(
            "query_usage_records",
            {
                "user_id": user_id,
                "start_date": start_date,
                "end_date": end_date,
            },
        )

    def _call_stdio_tool(self, name: str, arguments: dict[str, str]) -> str:
        return asyncio.run(self._call_stdio_tool_async(name, arguments))

    async def _call_stdio_tool_async(
        self, name: str, arguments: dict[str, str]
    ) -> str:
        parameters = StdioServerParameters(
            command=sys.executable,
            args=["-m", "mcp_server.usage_records_server"],
            cwd=str(Path(__file__).resolve().parents[2]),
            env=os.environ.copy(),
        )
        async with stdio_client(parameters) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                result = await session.call_tool(name, arguments)

        if result.isError:
            raise RuntimeError("MCP 使用记录服务返回错误")
        for content in result.content:
            text = getattr(content, "text", None)
            if text is not None:
                return text
        raise RuntimeError("MCP 使用记录服务未返回文本结果")
