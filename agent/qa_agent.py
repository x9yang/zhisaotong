from utils.prompt_loader import load_qa_prompts
from agent.tools.agent_tools import rag_summarize, get_weather, get_user_location
from agent.streaming_agent import StreamingAgent


class QAAgent(StreamingAgent):
    """产品问答 Agent：处理产品咨询、天气查询、故障排查等"""

    agent_name = "qa"
    default_context = {"report": False, "image_bytes": None}

    def __init__(self):
        super().__init__(
            system_prompt=load_qa_prompts(),
            tools=[rag_summarize, get_weather, get_user_location],
        )
