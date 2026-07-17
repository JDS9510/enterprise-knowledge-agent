"""
RAG 配置管理模块

统一加载向量库路径、嵌入模型名称、分块参数等环境配置。
所有配置从环境变量中读取，无硬编码。
"""

import os
from dataclasses import dataclass, field


@dataclass
class RAGConfig:
    """
    RAG 全局配置（单例模式）

    从环境变量加载所有 RAG 相关配置，提供合理的默认值。
    配置项涵盖：向量数据库、嵌入模型、文档分块、检索参数四大类。

    使用方式:
        config = RAGConfig.from_env()   # 全局唯一实例（单例）
        config = RAGConfig()            # 新建实例（仅在测试等场景使用）
    """

    # ------------------------------------------------------------------
    # 向量数据库配置
    # ------------------------------------------------------------------
    chroma_persist_directory: str = field(
        default_factory=lambda: os.getenv("VECTOR_STORE_PATH", "./chroma_db")
    )
    """Chroma 向量库持久化路径（环境变量: VECTOR_STORE_PATH）"""

    chroma_collection_name: str = field(
        default_factory=lambda: os.getenv("CHROMA_COLLECTION_NAME", "enterprise_knowledge")
    )
    """默认 Collection 名称"""

    # ------------------------------------------------------------------
    # 嵌入模型配置
    # ------------------------------------------------------------------
    embedding_model: str = field(
        default_factory=lambda: os.getenv("EMBEDDING_MODEL", "deepseek-embedding")
    )
    """嵌入模型名称（环境变量: EMBEDDING_MODEL）"""

    embedding_api_base: str = field(
        default_factory=lambda: os.getenv("EMBEDDING_API_BASE", "https://api.deepseek.com/v1")
    )
    """嵌入模型 API 地址"""

    embedding_api_key: str = field(
        default_factory=lambda: os.getenv("DEEPSEEK_API_KEY", "")
    )
    """嵌入模型 API Key（环境变量: DEEPSEEK_API_KEY）"""

    embedding_dimension: int = field(
        default_factory=lambda: int(os.getenv("EMBEDDING_DIMENSION", "1536"))
    )
    """嵌入向量维度"""

    # ------------------------------------------------------------------
    # 文档分块配置
    # ------------------------------------------------------------------
    chunk_size: int = field(
        default_factory=lambda: int(os.getenv("CHUNK_SIZE", "500"))
    )
    """文本分块大小（字符数），默认 500"""

    chunk_overlap: int = field(
        default_factory=lambda: int(os.getenv("CHUNK_OVERLAP", "50"))
    )
    """相邻文本块重叠字符数，默认 50"""

    chunk_separators: list[str] = field(
        default_factory=lambda: os.getenv("CHUNK_SEPARATORS", "\n\n|\n|。|. | ").split("|")
    )
    """分块分隔符优先级列表"""

    # ------------------------------------------------------------------
    # 检索配置
    # ------------------------------------------------------------------
    top_k: int = field(
        default_factory=lambda: int(os.getenv("RAG_TOP_K", "3"))
    )
    """检索返回的 top-k 文档数，默认 3"""

    similarity_threshold: float = field(
        default_factory=lambda: float(os.getenv("SIMILARITY_THRESHOLD", "0.0"))
    )
    """相似度阈值（低于此值的文档将被过滤，0 表示不过滤）"""

    # ------------------------------------------------------------------
    # 文档解析配置
    # ------------------------------------------------------------------
    max_file_size_mb: int = field(
        default_factory=lambda: int(os.getenv("MAX_FILE_SIZE_MB", "50"))
    )
    """上传文件最大大小（MB）"""

    supported_formats: list[str] = field(
        default_factory=lambda: os.getenv(
            "SUPPORTED_FORMATS", ".pdf|.docx|.md|.txt"
        ).split("|")
    )
    """支持上传的文档格式列表"""

    # ------------------------------------------------------------------
    # 批量处理配置
    # ------------------------------------------------------------------
    batch_size: int = field(
        default_factory=lambda: int(os.getenv("RAG_BATCH_SIZE", "32"))
    )
    """批量向量化与入库的批次大小"""

    # ------------------------------------------------------------------
    # 单例模式
    # ------------------------------------------------------------------

    @classmethod
    def from_env(cls) -> "RAGConfig":
        """
        从环境变量创建配置实例（单例模式）

        读取系统环境变量，构建完整的 RAGConfig 对象。
        未设置的配置项将使用 dataclass field 中定义的默认值。
        全局仅初始化一次，后续调用返回同一实例。

        Returns:
            RAGConfig: 全局唯一配置实例
        """
        # 单例模式：使用类属性 _instance 存储全局唯一实例
        if not hasattr(cls, "_instance") or cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def to_dict(self) -> dict:
        """
        将配置导出为字典（隐藏敏感信息）

        Returns:
            dict: 配置键值对，API Key 等敏感字段以掩码形式展示
        """
        return {
            "chroma_persist_directory": self.chroma_persist_directory,
            "chroma_collection_name": self.chroma_collection_name,
            "embedding_model": self.embedding_model,
            "embedding_api_base": self.embedding_api_base,
            # 敏感信息掩码处理
            "embedding_api_key": "***" + self.embedding_api_key[-4:] if len(self.embedding_api_key) > 4 else "***",
            "embedding_dimension": self.embedding_dimension,
            "chunk_size": self.chunk_size,
            "chunk_overlap": self.chunk_overlap,
            "chunk_separators": self.chunk_separators,
            "top_k": self.top_k,
            "similarity_threshold": self.similarity_threshold,
            "max_file_size_mb": self.max_file_size_mb,
            "supported_formats": self.supported_formats,
            "batch_size": self.batch_size,
        }
