"""
向量存储服务模块

基于 ChromaDB 向量数据库 + DeepSeek 嵌入模型，封装知识库全生命周期管理：
初始化 → 文档入库（含向量化） → 语义检索 → 文档删除。

采用单例模式，全局复用同一实例，避免重复初始化向量库客户端与嵌入模型。
所有方法严格复用 langchain 与 chromadb 的原生能力，逻辑完整可运行。

使用方式:
    from app.services import VectorService

    service = VectorService.get_instance()
    service.init()
    service.add_documents(chunks, doc_id="doc-001", filename="report.pdf")
    results = service.similarity_search("如何配置数据库？", top_k=5)
    service.delete_document("doc-001")
"""

import os
import uuid
from typing import List, Optional, Dict, Any


class VectorService:
    """
    向量存储服务（单例模式）

    封装 ChromaDB PersistentClient 与 DeepSeek 嵌入模型，
    提供向量库初始化、文档入库、语义检索、文档删除全流程能力。

    特性:
      - 单例模式：全局唯一实例，get_instance() 获取
      - 从环境变量读取存储路径与模型名称，无需外部配置对象
      - 入库时自动批量生成嵌入向量
      - 检索返回最相关的前 N 条文档片段内容
      - 按文档 ID 精确删除所有关联分块

    使用方式:
        service = VectorService.get_instance()
        service.init()
        ids = service.add_documents(chunks, doc_id="doc-001", filename="readme.md")
        results = service.similarity_search("查询文本", top_k=3)
        count = service.delete_document("doc-001")
    """

    # ------------------------------------------------------------------
    # 单例
    # ------------------------------------------------------------------
    _instance = None

    @classmethod
    def get_instance(cls) -> "VectorService":
        """
        获取全局唯一实例

        首次调用时创建实例，后续调用返回同一实例。
        返回后需调用 init() 完成向量库与嵌入模型初始化。

        Returns:
            VectorService: 全局唯一实例
        """
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    # ------------------------------------------------------------------
    # 构造
    # ------------------------------------------------------------------

    def __init__(self):
        """
        初始化服务属性（不执行任何 I/O 操作）

        实际的向量库与嵌入模型初始化由 init() 方法完成。
        """
        self._client = None
        self._collection = None
        self._embeddings = None
        self._initialized = False

        # 从环境变量读取配置
        self._persist_dir = os.getenv("VECTOR_STORE_PATH", "./data/vector_store")
        self._collection_name = os.getenv(
            "CHROMA_COLLECTION_NAME", "enterprise_knowledge"
        )
        self._embedding_model = os.getenv(
            "EMBEDDING_MODEL", "BAAI/bge-small-zh-v1.5"
        )
        # 本地嵌入模型无需 API Key，但保留 DeepSeek API Key 供问答 LLM 使用
        self._api_key = os.getenv("DEEPSEEK_API_KEY", "")

    # ==================================================================
    # 初始化
    # ==================================================================

    def init(self) -> None:
        """
        初始化向量库与本地嵌入模型

        从环境变量读取向量库存储路径与嵌入模型名称，
        初始化 Chroma PersistentClient 与本地 SentenceTransformer 嵌入模型。

        仅首次调用执行实际操作，后续调用自动跳过（幂等）。

        Raises:
            RuntimeError: 向量库初始化失败（路径无权限、磁盘不足等）
        """
        if self._initialized:
            return

        # 校验 API Key（LLM 问答需要，嵌入模型本身不需要）
        if not self._api_key:
            raise ValueError(
                "DeepSeek API Key 未设置，请设置环境变量 DEEPSEEK_API_KEY"
            )

        # 初始化 Chroma PersistentClient
        try:
            import chromadb
            from chromadb.config import Settings

            os.makedirs(self._persist_dir, exist_ok=True)

            self._client = chromadb.PersistentClient(
                path=self._persist_dir,
                settings=Settings(anonymized_telemetry=False),
            )

            self._collection = self._client.get_or_create_collection(
                name=self._collection_name,
                metadata={"description": "Enterprise Knowledge Base Collection"},
            )
        except PermissionError as e:
            raise RuntimeError(
                f"Chroma 初始化失败：路径无写入权限 ({self._persist_dir})"
            ) from e
        except OSError as e:
            raise RuntimeError(
                f"Chroma 初始化失败：磁盘不足或路径不可用 ({self._persist_dir})"
            ) from e
        except Exception as e:
            raise RuntimeError(f"Chroma 初始化失败: {e}") from e

        # 初始化本地嵌入模型（SentenceTransformer）
        try:
            from sentence_transformers import SentenceTransformer

            # 如果配置了 HF_ENDPOINT（如国内镜像），优先使用
            hf_endpoint = os.getenv("HF_ENDPOINT", "")
            if hf_endpoint:
                os.environ.setdefault("HF_ENDPOINT", hf_endpoint)

            self._embeddings = SentenceTransformer(self._embedding_model)
        except Exception as e:
            raise RuntimeError(f"本地嵌入模型初始化失败: {e}") from e

        self._initialized = True

    # ==================================================================
    # 文档入库
    # ==================================================================

    def add_documents(
        self,
        chunks: List[str],
        doc_id: str,
        filename: str,
        extra_metadata: Optional[Dict[str, Any]] = None,
    ) -> List[str]:
        """
        文档分块批量入库（含自动向量化）

        接收文档分块列表与文档元数据，批量生成嵌入向量并写入 Chroma。
        每个分块自动附加元数据（doc_id、filename、chunk_index），
        可通过 extra_metadata 追加自定义字段（如 uploader、upload_time）。

        Args:
            chunks:         文档分块文本列表（由 DocumentService.parse_document 产出）
            doc_id:         文档唯一标识
            filename:       原始文件名
            extra_metadata: 额外的自定义元数据字段（合并到每个分块）

        Returns:
            List[str]: 成功入库的块 ID 列表

        Raises:
            ValueError:   分块列表为空
            RuntimeError: 向量库未初始化或入库失败
        """
        self._ensure_initialized()

        if not chunks:
            raise ValueError("文档分块列表不能为空")
        if not doc_id:
            raise ValueError("doc_id 不能为空")

        n = len(chunks)

        # 构建每个分块的元数据
        metadatas: List[Dict[str, Any]] = [
            {
                "doc_id": doc_id,
                "filename": filename,
                "chunk_index": i,
            }
            for i in range(n)
        ]

        # 合并额外元数据
        if extra_metadata:
            for meta in metadatas:
                meta.update(extra_metadata)

        # 批量生成嵌入向量
        embeddings = self._embeddings.encode(chunks, normalize_embeddings=True).tolist()

        # 生成块 ID：{doc_id}__chunk_{i}
        ids = [f"{doc_id}__chunk_{i}" for i in range(n)]

        # 写入 Chroma
        try:
            self._collection.add(
                documents=chunks,
                embeddings=embeddings,
                metadatas=metadatas,
                ids=ids,
            )
            return ids
        except Exception as e:
            raise RuntimeError(f"文档入库失败: {e}") from e

    # ==================================================================
    # 语义检索
    # ==================================================================

    def similarity_search(
        self,
        query: str,
        top_k: int = 3,
        similarity_threshold: float = 0.0,
        where: Optional[Dict[str, Any]] = None,
    ) -> List[str]:
        """
        语义相似度检索

        将用户提问文本向量化后，在 Chroma 中检索最相似的 top_k 个文档片段，
        返回最相关的前 N 条文档片段内容文本。

        Args:
            query:               用户提问文本（自然语言）
            top_k:               召回数量，默认 3
            similarity_threshold: 相似度阈值（0.0-1.0），低于此值的文档将被过滤，0 表示不过滤
            where:               ChromaDB 元数据过滤条件（可选），用于数据权限控制

        Returns:
            List[str]: 最相关的前 N 条文档片段内容（纯文本，按相似度降序）

        Raises:
            ValueError:   查询文本为空
            RuntimeError: 向量库未初始化或检索失败
        """
        self._ensure_initialized()

        if not query or not query.strip():
            raise ValueError("查询文本不能为空")
        if top_k <= 0:
            raise ValueError(f"top_k 必须 > 0，当前值: {top_k}")

        try:
            # 查询文本向量化
            query_embedding = self._embeddings.encode(query.strip(), normalize_embeddings=True).tolist()

            # 构建查询参数
            query_kwargs: Dict[str, Any] = {
                "query_embeddings": [query_embedding],
                "n_results": top_k,
                "include": ["documents", "distances"],
            }
            if where is not None:
                query_kwargs["where"] = where

            # Chroma 语义检索（chromadb 原生能力）
            results = self._collection.query(**query_kwargs)

            # 提取文档片段内容，按相似度阈值过滤
            documents: List[str] = []

            if results and results.get("documents") and results["documents"][0]:
                docs_list = results["documents"][0]
                distances = results.get("distances", [[]])[0] if results.get("distances") else []

                for i, doc_text in enumerate(docs_list):
                    if not doc_text or not doc_text.strip():
                        continue
                    # 相似度过滤: 1 - distance 近似 cosine similarity
                    if similarity_threshold > 0 and i < len(distances):
                        sim = 1.0 - distances[i]
                        if sim < similarity_threshold:
                            continue
                    documents.append(doc_text.strip())

            return documents

        except Exception as e:
            raise RuntimeError(f"语义检索执行失败: {e}") from e

    # ==================================================================
    # 语义检索（含元数据）
    # ==================================================================

    def similarity_search_with_metadata(
        self,
        query: str,
        top_k: int = 3,
        similarity_threshold: float = 0.0,
        where: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        """
        语义相似度检索（含文档元数据）

        与 similarity_search 相同的检索逻辑，但额外返回每个分块的
        doc_id、filename 等元数据，用于前端溯源展示。

        Args:
            query:               用户提问文本（自然语言）
            top_k:               召回数量，默认 3
            similarity_threshold: 相似度阈值（0.0-1.0），低于此值的文档将被过滤，0 表示不过滤
            where:               ChromaDB 元数据过滤条件（可选），用于数据权限控制

        Returns:
            List[Dict]: 最相关的前 N 条文档片段，每项包含:
                - content:     片段文本内容
                - doc_id:      来源文档唯一标识
                - filename:    来源文档原始文件名
                - chunk_index: 分块序号
                - similarity:  相似度分数（1 - cosine_distance）

        Raises:
            ValueError:   查询文本为空
            RuntimeError: 向量库未初始化或检索失败
        """
        self._ensure_initialized()

        if not query or not query.strip():
            raise ValueError("查询文本不能为空")
        if top_k <= 0:
            raise ValueError(f"top_k 必须 > 0，当前值: {top_k}")

        try:
            query_embedding = self._embeddings.encode(query.strip(), normalize_embeddings=True).tolist()

            # 构建查询参数
            query_kwargs: Dict[str, Any] = {
                "query_embeddings": [query_embedding],
                "n_results": top_k,
                "include": ["documents", "metadatas", "distances"],
            }
            if where is not None:
                query_kwargs["where"] = where

            results = self._collection.query(**query_kwargs)

            documents: List[Dict[str, Any]] = []

            if results and results.get("documents") and results["documents"][0]:
                docs_list = results["documents"][0]
                metas_list = results.get("metadatas", [[]])[0] if results.get("metadatas") else []
                distances = results.get("distances", [[]])[0] if results.get("distances") else []

                for i, doc_text in enumerate(docs_list):
                    if not doc_text or not doc_text.strip():
                        continue
                    # 计算相似度: 1 - distance 近似 cosine similarity
                    sim = 1.0 - distances[i] if i < len(distances) else 0.0
                    # 相似度阈值过滤
                    if similarity_threshold > 0 and sim < similarity_threshold:
                        continue
                    meta = metas_list[i] if i < len(metas_list) else {}
                    documents.append({
                        "content": doc_text.strip(),
                        "doc_id": meta.get("doc_id", ""),
                        "filename": meta.get("filename", ""),
                        "chunk_index": meta.get("chunk_index", -1),
                        "similarity": round(sim, 4),
                    })

            return documents

        except Exception as e:
            raise RuntimeError(f"语义检索执行失败: {e}") from e

    # ==================================================================
    # 文档删除
    # ==================================================================

    def delete_document(self, doc_id: str) -> int:
        """
        按文档 ID 删除向量库中对应的所有文档分块

        通过 Chroma metadata 过滤（where={"doc_id": doc_id}）定位
        该文档关联的所有分块，一次性全部删除，完成数据清理。

        Args:
            doc_id: 文档唯一标识

        Returns:
            int: 实际删除的分块数量

        Raises:
            ValueError:   doc_id 为空
            RuntimeError: 向量库未初始化或删除失败
        """
        self._ensure_initialized()

        if not doc_id:
            raise ValueError("doc_id 不能为空")

        try:
            # 通过 metadata 过滤找到该文档的所有分块
            results = self._collection.get(
                where={"doc_id": doc_id},
            )

            chunk_ids = results.get("ids", []) if results else []

            if not chunk_ids:
                return 0

            # 删除所有关联分块
            count_before = self._collection.count()
            self._collection.delete(ids=chunk_ids)
            count_after = self._collection.count()

            return count_before - count_after

        except Exception as e:
            raise RuntimeError(
                f"删除文档失败 (doc_id={doc_id}): {e}"
            ) from e

    # ==================================================================
    # 状态查询
    # ==================================================================

    def get_stats(self) -> Dict[str, Any]:
        """
        获取向量库统计信息

        Returns:
            Dict: 包含 collection_name、document_count、persist_dir、status
        """
        if self._collection is None:
            return {
                "collection_name": self._collection_name,
                "document_count": 0,
                "persist_directory": self._persist_dir,
                "status": "not_initialized",
            }

        try:
            return {
                "collection_name": self._collection_name,
                "document_count": self._collection.count(),
                "persist_directory": self._persist_dir,
                "status": "active",
            }
        except Exception as e:
            raise RuntimeError(f"获取统计信息失败: {e}") from e

    # ==================================================================
    # 内部辅助
    # ==================================================================

    def _ensure_initialized(self) -> None:
        """确保向量库已初始化，否则抛出 RuntimeError"""
        if not self._initialized or self._collection is None:
            raise RuntimeError("向量库未初始化，请先调用 init()")
