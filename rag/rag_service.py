
"""
总结服务类：用户提问，搜索参考资料，将提问和参考资料提交给模型，让模型总结回复
"""
import time

from langchain_core.documents import Document
from langchain_core.output_parsers import StrOutputParser
from rag.vector_store import VectorStoreService
from utils.prompt_loader import load_rag_prompts
from langchain_core.prompts import PromptTemplate
from model.factory import chat_model
from rag.evidence import EvidenceAssessment, assess_evidence
from observability.cost import estimate_chat_cost
from observability.metrics import record_error, record_model_usage, record_rag_evidence, record_rag_retrieval
from observability.events import emit_event
from observability.tracing import start_span
from utils.log_format import preview_text, summarize_doc_sources
from utils.logger_handler import logger
from utils.config_handler import observability_conf, rag_conf


def print_prompt(prompt):
    logger.debug("[rag prompt]\n%s", prompt.to_string())
    return prompt


class RagSummarizeService(object):
    def __init__(self):
        self.vector_store = VectorStoreService()
        self.retriever = self.vector_store.get_retriever()
        self.prompt_text = load_rag_prompts()
        self.prompt_template = PromptTemplate.from_template(self.prompt_text)
        self.model = chat_model
        self.chain = self._init_chain()
        self.rewrite_chain = self._init_rewrite_chain()

    def _init_chain(self):
        chain = self.prompt_template | print_prompt | self.model | StrOutputParser()
        return chain

    def _init_rewrite_chain(self):
        rewrite_prompt = PromptTemplate.from_template(
            "你是检索词改写助手。将用户口语化问题改写为精准的向量检索关键词，"
            "输出1-2个核心技术短语，不要解释、不要多余文字。"
            "用户问题：{query}"
        )
        return rewrite_prompt | self.model | StrOutputParser()

    def _rewrite_query(self, query: str) -> str:
        try:
            started = time.perf_counter()
            with start_span("rag.rewrite"):
                raw_rewritten = self.rewrite_chain.invoke({"query": query})
            latency = time.perf_counter() - started
            rewritten = raw_rewritten.strip()
            estimate = estimate_chat_cost(
                model_name=rag_conf.get("chat_model_name", "unknown"),
                input_text=query,
                output_text=raw_rewritten,
                operation="rag_rewrite",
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
            if rewritten:
                logger.info(f"[rag rewrite] '{query}' -> '{rewritten}'")
                return rewritten
        except Exception as e:
            record_error(component="rag_rewrite", error_type=type(e).__name__)
            logger.warning(f"[rag rewrite]改写失败，使用原始query: {e}")
        return query

    def retriever_docs(self, query: str) -> list[Document]:
        started = time.perf_counter()
        with start_span("rag.retrieve"):
            docs = self.retriever.invoke(query)
        record_rag_retrieval(docs_count=len(docs), latency_seconds=time.perf_counter() - started)
        return docs

    @staticmethod
    def _format_context(context_docs: list[Document]) -> str:
        return "".join(
            f"【参考资料{index}】: 参考资料：{doc.page_content} | 参考元数据：{doc.metadata}\n"
            for index, doc in enumerate(context_docs, start=1)
        )

    def _invoke_summary(self, query: str, context: str) -> str:
        started = time.perf_counter()
        with start_span("rag.summarize"):
            answer = self.chain.invoke({"input": query, "context": context})
        estimate = estimate_chat_cost(
            model_name=rag_conf.get("chat_model_name", "unknown"),
            input_text=f"{query}\n{context}",
            output_text=answer,
            operation="rag_summarize",
            pricing=observability_conf.get("model_pricing", {}),
            currency=observability_conf.get("currency", "CNY"),
        )
        record_model_usage(
            model=estimate.model,
            operation=estimate.operation,
            status="ok",
            latency_seconds=time.perf_counter() - started,
            input_tokens=estimate.input_tokens,
            output_tokens=estimate.output_tokens,
            cost=estimate.cost,
        )
        return answer

    def retrieve_with_evidence(self, search_query: str, evidence_query: str | None = None) -> tuple[list[Document], EvidenceAssessment]:
        context_docs = self.retriever_docs(search_query)
        assessment = assess_evidence(evidence_query or search_query, context_docs)
        record_rag_evidence(assessment.level, assessment.score)
        emit_event(
            "rag.evidence_assessed",
            evidence_level=assessment.level,
            evidence_score=assessment.score,
            source_count=len(assessment.sources),
        )
        return context_docs, assessment

    def rag_summarize(self, query: str) -> str:
        search_query = self._rewrite_query(query)
        context_docs, assessment = self.retrieve_with_evidence(search_query, evidence_query=query)
        logger.info(
            "[rag] retrieved docs=%s query=\"%s\" search=\"%s\" sources=%s",
            len(context_docs),
            preview_text(query, 80),
            preview_text(search_query, 80),
            summarize_doc_sources(context_docs),
        )
        sources = "、".join(assessment.sources) or "未命名资料"
        if assessment.level == "insufficient":
            return (
                "【证据状态：insufficient】知识库证据不足，暂不能确认该问题。"
                f"请提供设备型号、故障现象或相关图片。来源：{sources}"
            )

        answer = self._invoke_summary(query, self._format_context(context_docs))
        qualifier = "" if assessment.level == "high" else "\n现有资料仅部分覆盖该问题，请结合设备型号确认。"
        return f"【证据状态：{assessment.level}】{answer}{qualifier}\n【来源：{sources}】"


if __name__ == '__main__':
    rag = RagSummarizeService()

    print(rag.rag_summarize("小户型适合哪些扫地机器人"))
