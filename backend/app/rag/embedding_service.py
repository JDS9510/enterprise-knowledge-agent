"""
文本嵌入服务模块

对接 DeepSeek 嵌入模型，将文本和文档块转换为向量表示，
为向量检索提供语义相似度计算基础。
"""

from typing import List, Optional


class EmbeddingService:
    """
    文本嵌入服务

    封装 DeepSeek Embedding API（基于 langchain-deepseek），
    提供单文本与批量文档的向量化能力。
    嵌入模型实例仅在类初始化时创建一次，避免重复创建。

    使用方式:
        service = EmbeddingService(config=RAGConfig.from_env())
        vector = service.embed_text("你好，世界")
        vectors = service.embed_documents([chunk1, chunk2, chunk3])
    """

    def __init__(self, config):
        """
        初始化嵌入服务

        创建 DeepSeekEmbeddings 实例并验证 API Key 有效性。
        嵌入模型实例仅在初始化时创建一次。

        Args:
            config: RAGConfig 实例，提供嵌入模型名称、API 地址、密钥等配置
        """
        self.config = config
        self.model_name = config.embedding_model
        self.api_base = config.embedding_api_base
        self.api_key = config.embedding_api_key

        # 空值判断: API Key 不能为空
        if not self.api_key:
            raise ValueError(
                "DeepSeek API Key 未设置，请设置环境变量 DEEPSEEK_API_KEY"
            )

        # 实例化嵌入模型仅在类初始化时执行一次，避免重复创建实例
        from langchain_deepseek import DeepSeekEmbeddings

        self._embedding_model = DeepSeekEmbeddings(
            model=self.model_name,
            api_base=self.api_base,
            api_key=self.api_key,
        )

    # ------------------------------------------------------------------
    # 核心嵌入方法
    # ------------------------------------------------------------------

    def embed_text(self, text: str) -> List[float]:
        """
        单文本向量化

        将单段文本转换为固定维度的浮点向量。

        Args:
            text: 待向量化的文本（UTF-8 编码）

        Returns:
            List[float]: 嵌入向量数组

        Raises:
            ValueError:      文本为空或超出长度限制
            ConnectionError: API 连接失败
            RuntimeError:    嵌入服务返回异常
        """
        # 空值判断: 文本不能为空
        if not text or not text.strip():
            raise ValueError("嵌入文本不能为空")

        try:
            # 对超长文本先做截断处理
            truncated = self.truncate_text(text)
            # embed_query 返回单个向量 List[float]
            vector = self._embedding_model.embed_query(truncated)
            return vector
        except Exception as e:
            # 异常处理: 区分连接错误与服务错误
            error_msg = str(e).lower()
            if "connection" in error_msg or "timeout" in error_msg:
                raise ConnectionError(f"DeepSeek API 连接失败: {e}") from e
            raise RuntimeError(f"文本嵌入失败: {e}") from e

    def embed_documents(
        self,
        documents: List[str],
        batch_size: Optional[int] = None,
    ) -> List[List[float]]:
        """
        批量文档向量化

        将多段文本批量转换为向量列表，支持分批处理以控制 API 调用频率。
        当 batch_size 未指定时，使用 config 中的默认值。

        Args:
            documents:  待向量化的文本列表
            batch_size: 每批处理的文档数，默认从 config 读取

        Returns:
            List[List[float]]: 向量列表，与输入 documents 一一对应

        Raises:
            ValueError:      documents 为空
            ConnectionError: API 连接失败
            RuntimeError:    嵌入服务返回异常
        """
        # 空值判断: documents 不能为空
        if not documents:
            raise ValueError("嵌入文档列表不能为空")

        # 过滤空文本，记录原始索引以便对齐结果
        valid_texts: List[str] = []
        empty_indices: set = set()
        for idx, doc in enumerate(documents):
            if doc and doc.strip():
                valid_texts.append(doc.strip())
            else:
                empty_indices.add(idx)

        # 异常处理: 全部为空则报错
        if not valid_texts:
            raise ValueError("所有嵌入文档均为空文本")

        if batch_size is None:
            batch_size = self.config.batch_size

        try:
            all_vectors: List[List[float]] = []

            # 分批调用 API，避免单次请求过大
            for i in range(0, len(valid_texts), batch_size):
                batch = valid_texts[i : i + batch_size]
                # embed_documents 返回 List[List[float]]
                batch_vectors = self._embedding_model.embed_documents(batch)
                all_vectors.extend(batch_vectors)

            # 将空文本对应的位置插入零向量（维度对齐）
            if empty_indices:
                dim = self.get_embedding_dimension()
                for empty_idx in sorted(empty_indices):
                    all_vectors.insert(empty_idx, [0.0] * dim)

            return all_vectors
        except Exception as e:
            error_msg = str(e).lower()
            if "connection" in error_msg or "timeout" in error_msg:
                raise ConnectionError(f"DeepSeek API 连接失败: {e}") from e
            raise RuntimeError(f"批量文档嵌入失败: {e}") from e

    # ------------------------------------------------------------------
    # 辅助方法
    # ------------------------------------------------------------------

    def get_embedding_dimension(self) -> int:
        """
        获取当前嵌入模型的向量维度

        Returns:
            int: 嵌入向量维度，如 1536
        """
        # 通过 embed_query 一个短文本获取实际维度，结果缓存
        if not hasattr(self, "_cached_dimension"):
            try:
                sample_vector = self._embedding_model.embed_query("dimension check")
                self._cached_dimension = len(sample_vector)
            except Exception:
                # 异常处理: API 不可用时回退到配置中的维度
                self._cached_dimension = self.config.embedding_dimension
        return self._cached_dimension

    def truncate_text(self, text: str, max_tokens: int = 8192) -> str:
        """
        截断过长文本以符合模型输入限制

        按 token 估算截断（非精确 tokenizer，按字符数粗略估算），
        保证文本在模型最大输入范围内。
        估算规则: 中文约 1.5 字符/token，英文约 4 字符/token，
        取保守值 2 字符/token。

        Args:
            text:       原始文本
            max_tokens: 最大允许 token 数

        Returns:
            str: 截断后的文本
        """
        # 空值判断: 文本为空直接返回
        if not text:
            return text

        # 按保守比例（2 字符 ≈ 1 token）估算最大字符数
        max_chars = max_tokens * 2
        if len(text) <= max_chars:
            return text

        # 截断并在末尾添加省略标记
        return text[:max_chars] + "\n\n[文本过长已被截断...]"

    def health_check(self) -> bool:
        """
        嵌入服务健康检查

        调用 API 测试连通性，验证 API Key 有效性。

        Returns:
            bool: 服务可用且认证通过返回 True，否则 False
        """
        try:
            # 发送一个简短的测试嵌入请求
            self._embedding_model.embed_query("health check")
            return True
        except Exception:
            return False
