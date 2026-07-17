"""
RAG 动态配置路由模块

提供 GET /config 查询当前 RAG 配置、PUT /config 更新配置项。
所有配置存储在进程内存中，服务重启后恢复为默认值。
"""

import logging
from typing import Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.api.config_state import config_to_dict, get_config, update_config
from app.common.response import error, success
from app.security.auth import get_current_user

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# 路由实例
# ---------------------------------------------------------------------------

router = APIRouter(prefix="/config")

# ---------------------------------------------------------------------------
# 请求数据模型
# ---------------------------------------------------------------------------


class ConfigUpdateRequest(BaseModel):
    """
    RAG 配置更新请求体

    所有字段均为可选，仅更新传入的非空字段。
    """

    top_k: Optional[int] = Field(
        None,
        ge=1,
        le=50,
        description="召回数量，范围 1-50",
    )
    similarity_threshold: Optional[float] = Field(
        None,
        ge=0.0,
        le=1.0,
        description="相似度阈值，范围 0.0-1.0",
    )
    temperature: Optional[float] = Field(
        None,
        ge=0.0,
        le=2.0,
        description="大模型生成温度，范围 0.0-2.0",
    )
    system_prompt: Optional[str] = Field(
        None,
        min_length=1,
        max_length=5000,
        description="系统提示词模板，需包含 {context} 占位符",
    )


class RAGConfigResponse(BaseModel):
    """
    RAG 配置响应数据

    Attributes:
        top_k:                召回数量
        similarity_threshold: 相似度阈值
        temperature:          大模型生成温度
        system_prompt:        系统提示词模板
    """

    top_k: int = Field(..., description="召回数量（1-50）")
    similarity_threshold: float = Field(..., description="相似度阈值（0.0-1.0）")
    temperature: float = Field(..., description="大模型生成温度（0.0-2.0）")
    system_prompt: str = Field(..., description="系统提示词模板")


# ---------------------------------------------------------------------------
# 接口定义
# ---------------------------------------------------------------------------


@router.get(
    "",
    response_model=None,
    summary="查询 RAG 配置",
    description="返回当前所有 RAG 运行时配置项（召回数量、相似度阈值、生成温度、系统提示词）。",
)
async def get_rag_config(current_user: dict = Depends(get_current_user)):
    """
    GET /api/config — 查询当前 RAG 配置

    返回内存中当前生效的 RAG 配置项，包括:
        - top_k:                召回数量
        - similarity_threshold: 相似度阈值
        - temperature:          大模型生成温度
        - system_prompt:        系统提示词模板

    Permissions:
        需要登录（user 及以上角色）

    Returns:
        success(data={top_k, similarity_threshold, temperature, system_prompt})
    """
    logger.info("用户 %s 查询 RAG 配置", current_user.get("username", ""))
    return success(data=config_to_dict())


@router.put(
    "",
    response_model=None,
    summary="更新 RAG 配置",
    description="接收部分或全部配置项，更新全局 RAG 运行时配置。仅更新传入的非空字段。",
)
async def update_rag_config(
    body: ConfigUpdateRequest,
    current_user: dict = Depends(get_current_user),
):
    """
    PUT /api/config — 更新 RAG 配置

    接收部分或全部配置项，更新内存中的全局 RAG 配置。
    仅传入的字段会被更新，未传入的字段保持不变。

    参数校验:
        - top_k:                1-50 之间的整数
        - similarity_threshold: 0.0-1.0 之间的浮点数
        - temperature:          0.0-2.0 之间的浮点数
        - system_prompt:       1-5000 字符，需包含 {context} 占位符

    Permissions:
        需要 admin 角色

    Args:
        body: ConfigUpdateRequest — 包含待更新的配置项

    Returns:
        success(data={...}) — 更新成功，返回最新配置
        error(code=400)     — 参数校验失败
        error(code=403)     — 权限不足
    """
    username = current_user.get("username", "")
    role = current_user.get("role", "")

    # ---- 权限校验：仅 admin 可修改配置 ----
    if role != "admin":
        logger.warning("用户 %s 更新 RAG 配置被拒: 权限不足, role=%s", username, role)
        return error(message="权限不足，仅管理员可修改 RAG 配置", code=403)

    # ---- system_prompt 占位符校验 ----
    if body.system_prompt is not None and "{context}" not in body.system_prompt:
        return error(
            message="系统提示词必须包含 {context} 占位符，用于注入知识库检索内容",
            code=400,
        )

    # ---- 记录更新前的值用于日志 ----
    old_config = config_to_dict()

    # ---- 更新配置 ----
    updated = update_config(
        top_k=body.top_k,
        similarity_threshold=body.similarity_threshold,
        temperature=body.temperature,
        system_prompt=body.system_prompt,
    )
    new_config = config_to_dict()

    # ---- 记录变更日志 ----
    changed_fields = [k for k in new_config if new_config[k] != old_config[k]]
    logger.info(
        "用户 %s 更新 RAG 配置: 变更字段=%s",
        username, changed_fields,
    )

    return success(
        message=f"配置更新成功，变更项: {', '.join(changed_fields) if changed_fields else '无'}",
        data=new_config,
    )
