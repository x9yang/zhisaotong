from utils.prompt_loader import load_image_prompts
from agent.tools.agent_tools import analyze_robot_image, rag_summarize
from agent.streaming_agent import StreamingAgent


class ImageAgent(StreamingAgent):
    """图片分析 Agent：专门处理扫地机器人故障图片分析"""

    agent_name = "image"
    default_context = {"report": False, "image_bytes": None}

    def __init__(self):
        super().__init__(
            system_prompt=load_image_prompts(),
            tools=[analyze_robot_image, rag_summarize],
        )
