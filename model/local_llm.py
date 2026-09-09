"""本地微调 Qwen2.5-0.5B + LoRA 模型，兼容 LangChain Agent 工具调用"""
import re
import json
import os
from typing import Any, Iterator, List, Optional
from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.tools import BaseTool
from utils.logger_handler import logger

# 工具名 → 第一个参数名的映射（用于兜底解析）
_TOOL_PARAM_MAP = {
    "rag_summarize": "query",
    "get_weather": "city",
    "query_usage_records": "user_id",
    "analyze_robot_image": "image_base64",
}

# 与训练数据一致的短提示词（微调模型必须用这个，不能用 main_prompt.txt）
_LOCAL_SYSTEM_PROMPT = """你是扫地机器人和扫拖一体机器人的专业智能客服，具备自主的ReAct思考与工具调用能力。可用工具：
1. rag_summarize(query: str) - 从向量库检索扫地机器人专业资料
2. get_weather(city: str) - 获取指定城市天气
3. get_user_location() - 获取用户所在城市
4. get_user_id() - 获取用户ID
5. get_current_month() - 获取当前月份
6. query_usage_records(user_id: str, start_date: str, end_date: str) - 通过 MCP 获取用户在时间范围内的使用记录
7. analyze_robot_image(image_base64: str) - 分析扫地机器人图片

报告生成必须先调用 get_user_id；用户未指定时间时再调用 get_current_month，并将该月份同时作为 start_date 和 end_date；最后调用 query_usage_records。"""


class QwenLocalModel(BaseChatModel):
    """加载本地 Qwen2.5-0.5B-Instruct + LoRA 微调模型，输出 ReAct 格式的工具调用"""

    model: Any = None  # type: ignore
    tokenizer: Any = None  # type: ignore
    device: str = "cpu"
    max_new_tokens: int = 512

    def __init__(self, base_model_path: str, lora_path: str, device: str = "cpu", **kwargs):
        super().__init__(**kwargs)
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer
        from peft import PeftModel

        self.device = device
        logger.info(f"[local_llm] 加载基础模型: {base_model_path}")

        self.tokenizer = AutoTokenizer.from_pretrained(base_model_path, trust_remote_code=True)

        dtype = torch.float16 if device != "cpu" else torch.float32
        base_model = AutoModelForCausalLM.from_pretrained(
            base_model_path,
            torch_dtype=dtype,
            device_map="auto" if device == "cuda" else None,
            trust_remote_code=True,
        )

        logger.info(f"[local_llm] 加载 LoRA adapter: {lora_path}")
        self.model = PeftModel.from_pretrained(base_model, lora_path)

        if device == "cpu":
            self.model = self.model.to("cpu")

        self.model.eval()
        logger.info("[local_llm] 模型加载完成")

    def _convert_messages(self, messages: List[BaseMessage]) -> List[dict]:
        """将 LangChain 消息转为 Qwen chat template 格式，强制使用训练数据一致的短提示词"""
        result = []
        for m in messages:
            if isinstance(m, SystemMessage):
                # 强制替换为与训练数据一致的短提示词，忽略 agent 传入的长提示词
                result.append({"role": "system", "content": _LOCAL_SYSTEM_PROMPT})
            elif isinstance(m, HumanMessage):
                result.append({"role": "user", "content": m.content})
            elif isinstance(m, AIMessage):
                content = m.content or ""
                # 如果之前有 tool_calls，格式化为模型能理解的文本
                if hasattr(m, 'tool_calls') and m.tool_calls:
                    for tc in m.tool_calls:
                        content += f"\nAction: {tc['name']}\nAction Input: {json.dumps(tc['args'], ensure_ascii=False)}"
                result.append({"role": "assistant", "content": content})
            elif isinstance(m, ToolMessage):
                # 与训练数据格式一致：用 role=tool
                result.append({"role": "tool", "content": m.content})
        return result

    def _parse_response(self, text: str) -> AIMessage:
        """解析模型输出：检测 Action/Action Input 格式，转为 tool_calls"""
        text = text.strip()

        # 统一中文冒号为英文冒号
        normalized = text.replace("：", ":")

        # 匹配 Action: xxx (换行或空格) Action Input: yyy
        # 支持同一行或换行两种格式
        pattern = r'Action:\s*(\w+)\s*(?:\n|(?=Action\s+Input))\s*Action\s*Input:\s*(\{.*?\}|\S+)'
        match = re.search(pattern, normalized, re.DOTALL)

        if match:
            tool_name = match.group(1).strip()
            tool_args_str = match.group(2).strip()
        else:
            # fallback: 分别找 Action 和 Action Input
            action_match = re.search(r'Action:\s*(\w+)', normalized)
            input_match = re.search(r'Action\s*Input:\s*(\{.*?\})', normalized, re.DOTALL)
            if action_match and input_match:
                tool_name = action_match.group(1).strip()
                tool_args_str = input_match.group(1).strip()
            else:
                return AIMessage(content=text)

        # 解析 JSON 参数
        try:
            parsed = json.loads(tool_args_str)
            tool_args = parsed if isinstance(parsed, dict) else {_TOOL_PARAM_MAP.get(tool_name, "query"): str(parsed)}
        except json.JSONDecodeError:
            # 尝试提取 JSON 部分
            json_match = re.search(r'\{[^}]+\}', tool_args_str)
            if json_match:
                try:
                    tool_args = json.loads(json_match.group())
                except json.JSONDecodeError:
                    tool_args = {_TOOL_PARAM_MAP.get(tool_name, "query"): tool_args_str}
            else:
                tool_args = {_TOOL_PARAM_MAP.get(tool_name, "query"): tool_args_str}

        return AIMessage(
            content=text,
            tool_calls=[{"name": tool_name, "args": tool_args, "id": f"call_{hash(tool_name)}"}],
        )

    def _generate(
        self,
        messages: List[BaseMessage],
        stop: Optional[List[str]] = None,
        run_manager: Optional[CallbackManagerForLLMRun] = None,
        **kwargs: Any,
    ) -> ChatResult:
        converted = self._convert_messages(messages)

        # 用 Qwen chat template 格式化
        try:
            prompt = self.tokenizer.apply_chat_template(
                converted,
                tokenize=False,
                add_generation_prompt=True,
            )
        except Exception:
            # fallback: 手动拼接
            prompt = ""
            for m in converted:
                prompt += f"<|im_start|>{m['role']}\n{m['content']}<|im_end|>\n"
            prompt += "<|im_start|>assistant\n"

        inputs = self.tokenizer(prompt, return_tensors="pt").to(self.model.device)
        outputs = self.model.generate(
            **inputs,
            max_new_tokens=self.max_new_tokens,
            do_sample=False,
            temperature=0.0,
            pad_token_id=self.tokenizer.pad_token_id,
        )
        response = self.tokenizer.decode(
            outputs[0][inputs.input_ids.shape[1]:],
            skip_special_tokens=True,
        )
        # 移除 eos token
        response = response.replace("<|im_end|>", "").strip()

        logger.debug(f"[local_llm] 模型原始输出:\n{response[:300]}")
        message = self._parse_response(response)
        has_tc = bool(getattr(message, 'tool_calls', None))
        logger.info(f"[local_llm] 生成完成, tool_calls={has_tc}")
        if has_tc:
            logger.info(f"[local_llm] 解析到工具调用: {message.tool_calls[0]['name']}")
        return ChatResult(generations=[ChatGeneration(message=message)])

    def bind_tools(
        self,
        tools: List[Any],
        **kwargs: Any,
    ) -> "QwenLocalModel":
        """绑定工具 - 将工具描述注入 system prompt（微调模型通过 prompt 感知工具）"""
        return self

    @property
    def _llm_type(self) -> str:
        return "qwen-local-lora"

    @property
    def _identifying_params(self) -> dict:
        return {"model": "qwen2.5-0.5b-react-lora", "device": self.device}
