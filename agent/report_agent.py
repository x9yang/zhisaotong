from utils.prompt_loader import load_report_prompts
from agent.tools.agent_tools import rag_summarize, get_user_id, get_current_month, query_usage_records
from agent.streaming_agent import StreamingAgent


class ReportAgent(StreamingAgent):
    """报告生成 Agent：专门处理使用报告生成"""

    agent_name = "report"
    default_context = {"report": True, "image_bytes": None}

    def __init__(self):
        super().__init__(
            system_prompt=load_report_prompts(),
            tools=[rag_summarize, get_user_id, get_current_month, query_usage_records],
        )
