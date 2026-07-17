"""
服务层模块

提供文档解析（DocumentService）、向量存储（VectorService）与查询改写（query_rewrite）
三大核心服务，供接口层全局复用。

使用方式:
    from app.services import DocumentService, VectorService, query_rewrite

    doc_service = DocumentService.get_instance()
    vec_service = VectorService.get_instance()
    rewritten = await query_rewrite(original_question, chat_history)
"""

from .document_service import DocumentService
from .query_rewriter import query_rewrite
from .vector_service import VectorService

__all__ = ["DocumentService", "VectorService", "query_rewrite"]
