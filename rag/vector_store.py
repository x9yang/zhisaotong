from langchain_chroma import Chroma
from langchain_core.documents import Document
from utils.config_handler import chroma_conf
from model.factory import embed_model
from langchain_text_splitters import RecursiveCharacterTextSplitter
from utils.path_tool import get_abs_path
from utils.file_handler import pdf_loader, pdf_loader_advanced, txt_loader, listdir_with_allowed_type, get_file_md5_hex
from utils.logger_handler import logger
import os
import hashlib
import re


class VectorStoreService:
    def __init__(self):
        self.vector_store = Chroma(
            collection_name=chroma_conf["collection_name"],
            embedding_function=embed_model,
            persist_directory=get_abs_path(chroma_conf["persist_directory"]),
        )

        self.spliter = RecursiveCharacterTextSplitter(
            chunk_size=chroma_conf["chunk_size"],
            chunk_overlap=chroma_conf["chunk_overlap"],
            separators=chroma_conf["separators"],
            length_function=len,
        )

    @staticmethod
    def _split_by_natural_boundaries(documents: list[Document], target_size: int = 200, min_size: int = 50) -> list[Document]:
        """
        按文档自然分段切分（段落、空行、章节标题等）
        改一段只影响一个chunk，不会连锁反应到其他chunk
        """
        # 分段符：空行、章节标题、时间戳、数字编号等
        boundary_pattern = re.compile(
            r'\n{2,}'              # 连续空行（段落分隔）
            r'|\n(?=###\s)'        # ### 章节标题
            r'|\n(?=第[一二三四五六七八九十\d]+[章篇节])'  # 中文章节
            r'|\n(?=\[\d{2}:\d{2})'  # [00:01:23] 时间戳
            r'|\n(?=\d+\.\s)'      # 数字编号
            r'|\n(?=【.*?】)'       # 【标题】
        )

        chunks = []
        for doc in documents:
            content = doc.page_content
            metadata = doc.metadata.copy()

            # 按自然分界切分
            parts = boundary_pattern.split(content)

            for part in parts:
                part = part.strip()
                if not part:
                    continue
                # 太长的段落再按句子切
                if len(part) > target_size * 2:
                    sentences = re.split(r'(?<=[。！？\.\!\?])\s*', part)
                    buf = ""
                    for s in sentences:
                        if len(buf) + len(s) > target_size and buf:
                            chunks.append(Document(page_content=buf.strip(), metadata=metadata))
                            buf = s
                        else:
                            buf += s
                    if buf.strip():
                        chunks.append(Document(page_content=buf.strip(), metadata=metadata))
                else:
                    chunks.append(Document(page_content=part, metadata=metadata))

        # 合并过短的chunk（避免碎片化）
        merged = []
        for chunk in chunks:
            if merged and len(merged[-1].page_content) < min_size:
                merged[-1] = Document(
                    page_content=merged[-1].page_content + "\n" + chunk.page_content,
                    metadata=chunk.metadata,
                )
            else:
                merged.append(chunk)

        return merged

    def get_retriever(self):
        return self.vector_store.as_retriever(search_kwargs={"k": chroma_conf["k"]})

    def load_document(self):
        """
        从数据文件夹内读取数据文件，转为向量存入向量库
        支持增量更新：文件修改后自动删除旧chunks并重新入库
        :return: None
        """
        md5_store_path = get_abs_path(chroma_conf["md5_hex_store"])

        # 读取已有的 {文件路径: md5} 映射
        file_md5_map: dict[str, str] = {}
        if os.path.exists(md5_store_path):
            with open(md5_store_path, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if ":" in line:
                        filepath, md5 = line.split(":", 1)
                        file_md5_map[filepath] = md5

        def save_file_md5(filepath: str, md5: str):
            file_md5_map[filepath] = md5
            with open(md5_store_path, "w", encoding="utf-8") as f:
                for fp, m in file_md5_map.items():
                    f.write(f"{fp}:{m}\n")

        def get_file_documents(read_path: str):
            if read_path.endswith("txt"):
                return txt_loader(read_path)
            if read_path.endswith("pdf"):
                try:
                    return pdf_loader_advanced(read_path)
                except Exception as e:
                    logger.warning(f"[加载知识库]高级PDF加载失败，回退到基础加载: {e}")
                    return pdf_loader(read_path)
            return []

        allowed_files_path: tuple[...] = listdir_with_allowed_type(
            get_abs_path(chroma_conf["data_path"]),
            tuple(chroma_conf["allow_knowledge_file_type"]),
        )

        for path in allowed_files_path:
            md5_hex = get_file_md5_hex(path) or ""
            if not md5_hex:
                logger.warning(f"[加载知识库]{path}计算MD5失败，跳过")
                continue

            # MD5没变 → 跳过
            if file_md5_map.get(path) == md5_hex:
                logger.info(f"[加载知识库]{path}内容未变化，跳过")
                continue

            try:
                documents: list[Document] = get_file_documents(path)

                if not documents:
                    logger.warning(f"[加载知识库]{path}内没有有效文本内容，跳过")
                    continue

                # pdf_pipeline产出的文档已有chunk_type，跳过二次分块
                if documents[0].metadata.get("chunk_type"):
                    split_document = documents
                else:
                    # 优先用自然分段（段落、章节、时间戳等）
                    split_document = self._split_by_natural_boundaries(documents)
                    # 自然分段结果太少时，回退到固定切分兜底
                    if len(split_document) < 2:
                        split_document = self.spliter.split_documents(documents)

                if not split_document:
                    logger.warning(f"[加载知识库]{path}分片后没有有效文本内容，跳过")
                    continue

                # 文件修改过 → chunk级增量更新
                if path in file_md5_map:
                    added, deleted, kept = self._incremental_update(path, split_document)
                    logger.info(f"[加载知识库]{path}增量更新: 新增{added}, 删除{deleted}, 保留{kept}")
                else:
                    self.vector_store.add_documents(split_document)

                # 记录文件路径和MD5
                save_file_md5(path, md5_hex)

                logger.info(f"[加载知识库]{path} 内容加载成功")
            except Exception as e:
                logger.error(f"[加载知识库]{path}加载失败：{str(e)}", exc_info=True)
                continue

    def _get_chunks_by_source(self, filepath: str) -> dict:
        """获取指定文件在向量库中的所有chunks"""
        try:
            return self.vector_store.get(where={"source": filepath})
        except Exception:
            all_data = self.vector_store.get()
            filtered_ids = []
            filtered_docs = []
            filtered_metas = []
            for i, meta in enumerate(all_data.get("metadatas", [])):
                if meta and meta.get("source") == filepath:
                    filtered_ids.append(all_data["ids"][i])
                    filtered_docs.append(all_data["documents"][i] if all_data.get("documents") else "")
                    filtered_metas.append(meta)
            return {"ids": filtered_ids, "documents": filtered_docs, "metadatas": filtered_metas}

    @staticmethod
    def _chunk_hash(content: str) -> str:
        """计算chunk内容的哈希值"""
        return hashlib.md5(content.encode("utf-8")).hexdigest()

    def _incremental_update(self, filepath: str, new_chunks: list[Document]) -> tuple[int, int, int]:
        """
        chunk级增量更新：只更新变化的chunk，保留不变的
        返回 (新增数, 删除数, 保留数)
        """
        # 1. 取出旧chunks
        old_data = self._get_chunks_by_source(filepath)
        old_ids = old_data.get("ids", [])
        old_docs = old_data.get("documents", [])

        # 2. 计算旧chunk的 {内容哈希: id} 映射
        old_hash_map: dict[str, str] = {}
        for i, doc_content in enumerate(old_docs):
            h = self._chunk_hash(doc_content)
            old_hash_map[h] = old_ids[i]

        # 3. 计算新chunk的 {内容哈希: chunk} 映射
        new_hash_map: dict[str, Document] = {}
        for chunk in new_chunks:
            h = self._chunk_hash(chunk.page_content)
            new_hash_map[h] = chunk

        old_hashes = set(old_hash_map.keys())
        new_hashes = set(new_hash_map.keys())

        # 4. 找出需要删除的（旧有、新无）
        to_delete_hashes = old_hashes - new_hashes
        to_delete_ids = [old_hash_map[h] for h in to_delete_hashes]

        # 5. 找出需要新增的（新有、旧无）
        to_add_chunks = [new_hash_map[h] for h in (new_hashes - old_hashes)]

        # 6. 执行删除和新增
        if to_delete_ids:
            self.vector_store.delete(ids=to_delete_ids)

        if to_add_chunks:
            self.vector_store.add_documents(to_add_chunks)

        kept = len(old_hashes & new_hashes)
        return len(to_add_chunks), len(to_delete_ids), kept


if __name__ == '__main__':
    vs = VectorStoreService()

    vs.load_document()

    retriever = vs.get_retriever()

    res = retriever.invoke("迷路")
    for r in res:
        print(r.page_content)
        print("-"*20)
