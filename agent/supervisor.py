import time

from langchain_core.prompts import PromptTemplate
from langchain_core.output_parsers import StrOutputParser
from model.factory import chat_model
from agent.qa_agent import QAAgent
from agent.report_agent import ReportAgent
from agent.image_agent import ImageAgent
from observability.cost import estimate_chat_cost
from observability.metrics import record_error, record_model_usage
from observability.tracing import start_span
from utils.log_format import format_request_tag
from utils.logger_handler import logger
from utils.config_handler import observability_conf, rag_conf


CLASSIFY_PROMPT = PromptTemplate.from_template(
    "你是一个意图分类器。根据用户消息，判断用户的核心意图属于以下哪一类：\n"
    "- qa：产品咨询、使用问题、故障排查、天气查询、选购建议等日常问答\n"
    "- report：生成使用报告、查看使用记录、数据分析报告\n"
    "- image：用户上传了图片需要分析、图片中识别故障、图片诊断\n\n"
    "只输出类别名称（qa/report/image），不要输出任何其他内容。\n\n"
    "用户消息：{query}"
)


class Supervisor:
    def __init__(self):
        self.classify_chain = CLASSIFY_PROMPT | chat_model | StrOutputParser()
        self.qa_agent = QAAgent()
        self.report_agent = ReportAgent()
        self.image_agent = ImageAgent()

    def _classify_intent(self, query: str, has_image: bool = False, log_tag: str = "[rid=unknown]") -> str:
        if has_image:
            logger.info("[supervisor]%s intent=image reason=has_image", log_tag)
            return "image"

        try:
            started = time.perf_counter()
            with start_span("supervisor.classify", {"chat.intent": "unknown"}):
                raw_intent = self.classify_chain.invoke({"query": query})
            latency = time.perf_counter() - started
            intent = raw_intent.strip().lower()
            estimate = estimate_chat_cost(
                model_name=rag_conf.get("chat_model_name", "unknown"),
                input_text=query,
                output_text=raw_intent,
                operation="supervisor_classify",
                pricing=observability_conf.get("model_pricing", {}),
                currency=observability_conf.get("currency", "CNY"),
            )
            record_model_usage(
                model=estimate.model,
                operation=estimate.operation,
                status="ok",
                latency_seconds=latency,
                input_tokens=estimate.input_tokens,
                output_tokens=estimate.output_tokens,
                cost=estimate.cost,
            )
            if intent in ("qa", "report", "image"):
                logger.info("[supervisor]%s intent=%s", log_tag, intent)
                return intent
        except Exception as e:
            record_error(component="supervisor", error_type=type(e).__name__)
            logger.warning("[supervisor]%s intent fallback=qa err=%s", log_tag, e)

        return "qa"

    def execute_stream(self, query: str, context: dict = None, thread_id: str = "default"):
        has_image = (context or {}).get("image_bytes") is not None
        tag = format_request_tag(context)
        intent = self._classify_intent(query, has_image=has_image, log_tag=tag)

        if intent == "report":
            yield from self.report_agent.execute_stream(query, context=context, thread_id=thread_id)
        elif intent == "image":
            yield from self.image_agent.execute_stream(query, context=context, thread_id=thread_id)
        else:
            yield from self.qa_agent.execute_stream(query, context=context, thread_id=thread_id)
