"""Shared LangChain streaming behavior for the business agents."""
from collections.abc import Iterable

from langchain.agents import create_agent

from agent.memory import checkpointer
from agent.streaming import extract_ai_token_content
from agent.tools.middleware import (
    log_before_model,
    memory_recall,
    monitor_tool,
    save_memory_after_model,
)
from model.factory import chat_model
from observability.tracing import start_span


class StreamingAgent:
    """Build an agent and expose the common token streaming contract."""

    agent_name = "unknown"
    default_context = {"report": False, "image_bytes": None}

    def __init__(self, system_prompt: str, tools: Iterable):
        self.agent = create_agent(
            model=chat_model,
            system_prompt=system_prompt,
            tools=list(tools),
            middleware=[monitor_tool, log_before_model, save_memory_after_model, memory_recall],
            checkpointer=checkpointer,
        )

    def execute_stream(self, query: str, context: dict | None = None, thread_id: str = "default"):
        input_dict = {"messages": [{"role": "user", "content": query}]}
        merged_context = dict(self.default_context)
        merged_context.update(context or {})
        config = {"configurable": {"thread_id": thread_id}}

        with start_span("agent.execute", {"agent.name": self.agent_name}):
            for event in self.agent.stream(
                input_dict,
                config=config,
                stream_mode="messages",
                context=merged_context,
            ):
                content = extract_ai_token_content(event)
                if content:
                    yield content
