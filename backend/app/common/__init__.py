"""
common — 公共工具模块

提供统一响应格式、异常处理等跨模块复用基础设施。
"""

from .response import (
    error,
    error_response,
    paginated_response,
    success,
    success_response,
)

__all__ = [
    "error",
    "error_response",
    "paginated_response",
    "success",
    "success_response",
]
