"""Tool for analyzing the image persisted by the chat upload service."""
import base64
from pathlib import Path

from langchain_core.tools import tool

from utils.path_tool import get_abs_path
from utils.logger_handler import logger


IMAGE_TEMP_PATH = Path(get_abs_path("data/_upload_image.bin"))


@tool(description="分析用户上传的扫地机器人图片，识别故障类型、异常状态并给出维修建议。用户上传图片时调用此工具，无需传参，工具会自动获取图片")
def analyze_robot_image() -> str:
    try:
        image_bytes = IMAGE_TEMP_PATH.read_bytes() if IMAGE_TEMP_PATH.exists() else None
        if not image_bytes:
            return "未检测到上传的图片，请先上传图片再分析"
        from dashscope import MultiModalConversation

        response = MultiModalConversation.call(
            model="qwen-vl-max",
            messages=[{
                "role": "user",
                "content": [
                    {"image": f"data:image/jpeg;base64,{base64.b64encode(image_bytes).decode()}"},
                    {"text": "请分析这张扫地机器人的图片，识别可能的故障类型、异常状态，并给出具体的维修或保养建议。如果图片中没有明显异常，请说明机器人的当前状态。"},
                ],
            }],
        )
        if response.status_code == 200:
            return response.output.choices[0].message.content[0]["text"]
        logger.error("[analyze_robot_image]API错误: %s - %s", response.code, response.message)
    except Exception as error:
        logger.error("[analyze_robot_image]图片分析失败：%s", error)
    return "图片分析失败，请稍后重试"
