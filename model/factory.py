import utils.ssl_patch  # noqa: F401 - 必须在 DashScope/aiohttp 之前修复 SSL

from abc import ABC, abstractmethod
from typing import Optional
from langchain_core.embeddings import Embeddings
from langchain_core.language_models import BaseChatModel
from langchain_openai import ChatOpenAI
from langchain_community.embeddings import DashScopeEmbeddings
from utils.config_handler import rag_conf
from utils.logger_handler import logger

# 单例缓存，防止重复加载模型
_chat_model_instance = None
_embed_model_instance = None


class BaseModelFactory(ABC):
    @abstractmethod
    def generator(self) -> Optional[Embeddings | BaseChatModel]:
        pass


class ChatModelFactory(BaseModelFactory):
    def generator(self) -> Optional[Embeddings | BaseChatModel]:
        global _chat_model_instance
        if _chat_model_instance is not None:
            return _chat_model_instance

        model_type = rag_conf.get("model_type", "remote")

        if model_type == "local":
            from model.local_llm import QwenLocalModel
            base_path = rag_conf.get("local_base_model", "E:/models/Qwen2.5-0.5B-Instruct")
            lora_path = rag_conf.get("local_lora_model", "E:/models/qwen2.5-0.5b-react-lora")
            device = rag_conf.get("local_device", "cpu")
            logger.info(f"[factory] 使用本地模型: {lora_path} (device={device})")
            _chat_model_instance = QwenLocalModel(
                base_model_path=base_path,
                lora_path=lora_path,
                device=device,
            )
        else:
            model_name = rag_conf.get("chat_model_name", "mimo-v2.5-pro")
            api_base = rag_conf.get("chat_api_base", "https://token-plan-cn.xiaomimimo.com/v1")
            api_key = rag_conf.get("chat_api_key", "")
            logger.info(f"[factory] 使用云端模型: {model_name} @ {api_base}")
            _chat_model_instance = ChatOpenAI(
                model=model_name,
                openai_api_base=api_base,
                openai_api_key=api_key,
                streaming=True,
            )

        return _chat_model_instance


class EmbeddingsFactory(BaseModelFactory):
    def generator(self) -> Optional[Embeddings | BaseChatModel]:
        global _embed_model_instance
        if _embed_model_instance is not None:
            return _embed_model_instance

        import os
        embedding_model = rag_conf.get("embedding_model_name", "text-embedding-v4")
        dashscope_key = rag_conf.get("embedding_api_key", "")
        if dashscope_key:
            os.environ["DASHSCOPE_API_KEY"] = dashscope_key
        logger.info(f"[factory] Embedding 模型: {embedding_model} (DashScope)")
        _embed_model_instance = DashScopeEmbeddings(model=embedding_model)
        return _embed_model_instance


chat_model = ChatModelFactory().generator()
embed_model = EmbeddingsFactory().generator()

# 包装缓存层
try:
    from cache.embedding_cache import CachedEmbeddings
    from cache.llm_cache import CachedChatModel
    embed_model = CachedEmbeddings(embed_model)
    chat_model = CachedChatModel(model=chat_model)
except Exception:
    pass  # 缓存模块不可用时直接用原始模型

# 视觉模型（多模态）
vision_model = chat_model
