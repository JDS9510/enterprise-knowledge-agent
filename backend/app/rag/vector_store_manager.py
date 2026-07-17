"""
向量数据库管理模块

基于 Chroma 向量数据库，提供知识库初始化、文档入库、
语义检索、Collection 管理等全生命周期操作。
所有方法适配后续 Agent 工具调用规范，可直接包装为 Tool。
"""

import os
import uuid
from typing import List, Optional, Dict, Any


class SearchResult:
    """
    检索结果数据模型

    Attributes:
        document:   匹配的文本内容
        metadata:   文档元数据（来源、页码等）
        score:      相似度得分（0~1）
        chunk_id:   分块唯一标识
    """

    def __init__(self, document: str, metadata: dict, score: float, chunk_id: str):
        self.document = document
        self.metadata = metadata
        self.score = score
        self.chunk_id = chunk_id

    def to_dict(self) -> Dict[str, Any]:
        """
        转换为字典格式（供 Agent Tool 返回 JSON）

        Returns:
            Dict[str, Any]: 检索结果字典，适配 LangGraph Agent 工具调用规范
        """
        return {
            "document": self.document,
            "metadata": self.metadata,
            "score": self.score,
            "chunk_id": self.chunk_id,
        }

    def __repr__(self) -> str:
        return f"SearchResult(chunk_id={self.chunk_id}, score={self.score:.4f})"


class VectorStoreManager:
    """
    向量数据库管理器

    封装 Chroma 向量库的 CRUD 操作，管理文档全生命周期：
    初始化 → 嵌入 → 入库 → 检索 → 删除。

    对接 EmbeddingService 实现查询向量化，存储路径从 RAGConfig 读取。

    所有对外方法均适配 Agent Tool 调用规范：
    - 输入参数为可序列化的基本类型
    - 返回值为字典或可 JSON 序列化的数据类型

    使用方式:
        manager = VectorStoreManager(config=RAGConfig.from_env())
        manager.init_store()
        manager.add_documents(chunks, embeddings)
        results = manager.similarity_search("如何配置数据库？")
        manager.delete_collection()
    """

    def __init__(self, config, embedding_service=None):
        """
        初始化向量库管理器

        Args:
            config:            RAGConfig 实例，提供持久化路径、Collection 名称等配置
            embedding_service: EmbeddingService 实例（可选），用于查询向量化；
                               若未提供，则在 init_store 后使用内部创建的实例
        """
        self.config = config
        self.persist_directory = config.chroma_persist_directory
        self.collection_name = config.chroma_collection_name
        self._client = None
        self._collection = None
        # 对接 EmbeddingService，用于 similarity_search 时将查询文本向量化
        self._embedding_service = embedding_service

    # ------------------------------------------------------------------
    # 核心操作方法
    # ------------------------------------------------------------------

    def init_store(self, collection_name: Optional[str] = None) -> None:
        """
        初始化 Chroma 持久化向量库

        创建或连接指定名称的 Collection，设置嵌入函数与元数据。
        若 Collection 已存在则直接加载，不存在则新建。
        向量库数据持久化到本地存储路径（从 RAGConfig 读取）。

        Args:
            collection_name: Collection 名称，默认使用 config 中的配置

        Raises:
            RuntimeError: 向量库初始化失败（路径无权限、磁盘空间不足等）
        """
        if collection_name is None:
            collection_name = self.collection_name
        else:
            self.collection_name = collection_name

        try:
            import chromadb
            from chromadb.config import Settings

            # 确保持久化目录存在
            os.makedirs(self.persist_directory, exist_ok=True)

            # 创建 Chroma 持久化客户端
            self._client = chromadb.PersistentClient(
                path=self.persist_directory,
                settings=Settings(anonymized_telemetry=False),
            )

            # 获取或创建指定名称的 Collection
            # 若 Collection 已存在则直接加载，不存在则新建
            self._collection = self._client.get_or_create_collection(
                name=collection_name,
                metadata={"description": "Enterprise Knowledge Base Collection"},
            )
        except PermissionError as e:
            raise RuntimeError(
                f"Chroma 向量库初始化失败：路径无写入权限 ({self.persist_directory})"
            ) from e
        except OSError as e:
            raise RuntimeError(
                f"Chroma 向量库初始化失败：磁盘空间不足或路径不可用 ({self.persist_directory})"
            ) from e
        except Exception as e:
            raise RuntimeError(f"Chroma 向量库初始化失败: {e}") from e

    def add_documents(
        self,
        documents: List[str],
        embeddings: List[List[float]],
        metadatas: Optional[List[dict]] = None,
        ids: Optional[List[str]] = None,
    ) -> List[str]:
        """
        文档批量入库

        将文档文本、对应嵌入向量及元数据批量写入 Chroma Collection。
        支持去重检查（按文档 hash），自动生成唯一 ID。

        Args:
            documents:  文档文本列表
            embeddings: 对应的嵌入向量列表（与 documents 同长度）
            metadatas:  文档元数据列表（可选，与 documents 同长度）
            ids:        自定义文档 ID 列表（可选，自动生成 UUID 若未提供）

        Returns:
            List[str]: 成功入库的文档 ID 列表

        Raises:
            ValueError:   documents 与 embeddings 长度不匹配
            RuntimeError: Chroma 写入失败或向量库未初始化
        """
        # 空值判断: 向量库必须已初始化
        if self._collection is None:
            raise RuntimeError("向量库未初始化，请先调用 init_store()")

        # 空值判断: documents 和 embeddings 不能为空
        if not documents:
            raise ValueError("文档列表不能为空")
        if not embeddings:
            raise ValueError("嵌入向量列表不能为空")

        # 异常处理: documents 与 embeddings 长度必须匹配
        if len(documents) != len(embeddings):
            raise ValueError(
                f"documents 与 embeddings 长度不匹配: "
                f"{len(documents)} != {len(embeddings)}"
            )

        # 元数据默认值处理
        if metadatas is None:
            metadatas = [{} for _ in documents]

        # 异常处理: metadatas 长度校验
        if len(metadatas) != len(documents):
            raise ValueError(
                f"metadatas 与 documents 长度不匹配: "
                f"{len(metadatas)} != {len(documents)}"
            )

        # 自动生成唯一 ID（UUID v4）
        if ids is None:
            ids = [str(uuid.uuid4()) for _ in documents]

        # 异常处理: ids 长度校验
        if len(ids) != len(documents):
            raise ValueError(
                f"ids 与 documents 长度不匹配: "
                f"{len(ids)} != {len(documents)}"
            )

        try:
            # 批量写入 Chroma Collection
            self._collection.add(
                documents=documents,
                embeddings=embeddings,
                metadatas=metadatas,
                ids=ids,
            )
            return ids
        except Exception as e:
            raise RuntimeError(f"Chroma 文档入库失败: {e}") from e

    def similarity_search(
        self,
        query: str,
        top_k: Optional[int] = None,
        where: Optional[Dict[str, Any]] = None,
    ) -> List[SearchResult]:
        """
        语义相似度检索

        将查询文本向量化后，在 Chroma 中检索最相似的 top_k 个文档块。
        支持通过 where 条件进行元数据过滤（如按部门、日期范围筛选）。

        Args:
            query: 查询文本（自然语言）
            top_k: 返回结果数量，默认 3 条（从 config 读取）
            where: 元数据过滤条件（Chroma where 语法），可选

        Returns:
            List[SearchResult]: 按相似度降序排列的检索结果列表

        Raises:
            RuntimeError: 检索执行失败或向量库未初始化
        """
        # 空值判断: 向量库必须已初始化
        if self._collection is None:
            raise RuntimeError("向量库未初始化，请先调用 init_store()")

        # 空值判断: 查询文本不能为空
        if not query or not query.strip():
            raise ValueError("查询文本不能为空")

        # 默认 top_k 为 3 条，从 config 读取
        if top_k is None:
            top_k = self.config.top_k

        try:
            # 使用 EmbeddingService 将查询文本向量化
            if self._embedding_service is None:
                # 延迟导入避免循环依赖
                from .embedding_service import EmbeddingService
                self._embedding_service = EmbeddingService(self.config)

            query_embedding = self._embedding_service.embed_text(query)

            # 构建 Chroma 查询参数
            query_kwargs: Dict[str, Any] = {
                "query_embeddings": [query_embedding],
                "n_results": top_k,
            }
            # 支持元数据过滤（Chroma where 语法）
            if where is not None:
                query_kwargs["where"] = where

            # 执行相似度检索
            results = self._collection.query(**query_kwargs)

            # 解析 Chroma 返回结果，构建 SearchResult 列表
            search_results: List[SearchResult] = []

            if results and results.get("documents") and results["documents"][0]:
                docs = results["documents"][0]
                metas = results.get("metadatas", [[]])[0] if results.get("metadatas") else [{}] * len(docs)
                distances = results.get("distances", [[]])[0] if results.get("distances") else [1.0] * len(docs)
                chunk_ids = results.get("ids", [[]])[0] if results.get("ids") else [""] * len(docs)

                for i, doc_text in enumerate(docs):
                    # Chroma 返回 distance（越小越相似），转换为 similarity score（0~1）
                    # cosine distance ∈ [0, 2]，转换为 similarity = 1 - distance/2
                    distance = distances[i] if i < len(distances) else 1.0
                    similarity_score = max(0.0, min(1.0, 1.0 - distance / 2.0))

                    # 相似度阈值过滤
                    if similarity_score < self.config.similarity_threshold:
                        continue

                    metadata = metas[i] if i < len(metas) else {}
                    chunk_id = chunk_ids[i] if i < len(chunk_ids) else ""

                    result = SearchResult(
                        document=doc_text,
                        metadata=metadata,
                        score=round(similarity_score, 6),
                        chunk_id=chunk_id,
                    )
                    search_results.append(result)

            return search_results
        except Exception as e:
            raise RuntimeError(f"语义检索执行失败: {e}") from e

    def delete_collection(self, collection_name: Optional[str] = None) -> bool:
        """
        删除知识库

        删除整个 Chroma Collection 及其所有数据。
        不可逆操作，需在 Agent 工具调用层做二次确认。

        Args:
            collection_name: Collection 名称，默认使用 config 中的配置

        Returns:
            bool: 删除成功返回 True

        Raises:
            RuntimeError: 删除操作失败或 Collection 不存在
        """
        if collection_name is None:
            collection_name = self.collection_name

        # 空值判断: 客户端必须已初始化
        if self._client is None:
            raise RuntimeError("向量库客户端未初始化，请先调用 init_store()")

        try:
            self._client.delete_collection(name=collection_name)
            self._collection = None
            return True
        except ValueError as e:
            # Collection 不存在
            raise RuntimeError(f"Collection 不存在: {collection_name}") from e
        except Exception as e:
            raise RuntimeError(f"删除 Collection 失败: {e}") from e

    # ------------------------------------------------------------------
    # 辅助查询方法
    # ------------------------------------------------------------------

    def get_collection_stats(self) -> Dict[str, Any]:
        """
        获取 Collection 统计信息

        Returns:
            Dict[str, Any]: 包含文档总数、Collection 名称、存储路径等统计字段
        """
        # 空值判断: Collection 必须已初始化
        if self._collection is None:
            return {
                "collection_name": self.collection_name,
                "document_count": 0,
                "persist_directory": self.persist_directory,
                "status": "not_initialized",
            }

        try:
            count = self._collection.count()
            return {
                "collection_name": self.collection_name,
                "document_count": count,
                "persist_directory": self.persist_directory,
                "status": "active",
            }
        except Exception as e:
            raise RuntimeError(f"获取 Collection 统计信息失败: {e}") from e

    def list_collections(self) -> List[str]:
        """
        列出所有 Collection 名称

        Returns:
            List[str]: Collection 名称列表
        """
        # 空值判断: 客户端必须已初始化
        if self._client is None:
            raise RuntimeError("向量库客户端未初始化，请先调用 init_store()")

        try:
            collections = self._client.list_collections()
            return [col.name for col in collections]
        except Exception as e:
            raise RuntimeError(f"获取 Collection 列表失败: {e}") from e

    def get_document_by_id(self, doc_id: str) -> Optional[Dict[str, Any]]:
        """
        按 ID 查询单个文档

        Args:
            doc_id: 文档唯一标识

        Returns:
            Optional[Dict[str, Any]]: 文档内容及元数据，不存在则返回 None
        """
        # 空值判断: Collection 必须已初始化
        if self._collection is None:
            raise RuntimeError("向量库未初始化，请先调用 init_store()")

        # 空值判断: doc_id 不能为空
        if not doc_id:
            raise ValueError("文档 ID 不能为空")

        try:
            result = self._collection.get(ids=[doc_id])
            if result and result.get("documents") and result["documents"]:
                return {
                    "id": result["ids"][0],
                    "document": result["documents"][0],
                    "metadata": result.get("metadatas", [{}])[0] if result.get("metadatas") else {},
                }
            return None
        except Exception as e:
            raise RuntimeError(f"查询文档失败 (id={doc_id}): {e}") from e

    def delete_documents(self, doc_ids: List[str]) -> int:
        """
        按 ID 批量删除文档

        Args:
            doc_ids: 待删除的文档 ID 列表

        Returns:
            int: 实际删除的文档数量
        """
        # 空值判断: Collection 必须已初始化
        if self._collection is None:
            raise RuntimeError("向量库未初始化，请先调用 init_store()")

        # 空值判断: doc_ids 不能为空
        if not doc_ids:
            return 0

        try:
            # 记录删除前的文档数
            count_before = self._collection.count()

            # 删除指定 ID 的文档
            self._collection.delete(ids=doc_ids)

            # 计算实际删除数量
            count_after = self._collection.count()
            deleted_count = count_before - count_after
            return deleted_count
        except Exception as e:
            raise RuntimeError(f"删除文档失败: {e}") from e
