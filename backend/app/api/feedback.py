"""
问答反馈路由模块

提供用户对问答结果提交正向/负向反馈的 API 接口。
反馈数据独立存储于 feedback_records.json，不侵入现有问答逻辑。

接口:
    POST /feedback/submit — 提交问答反馈
"""

import logging
from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from app.common.response import error, success
from app.security.auth import get_current_user
from app.services.feedback_service import FeedbackService

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# 路由实例
# ---------------------------------------------------------------------------

router = APIRouter(prefix="/feedback")

# ---------------------------------------------------------------------------
# 服务单例
# ---------------------------------------------------------------------------

_feedback_service = FeedbackService()

# ---------------------------------------------------------------------------
# 请求数据模型
# ---------------------------------------------------------------------------


class FeedbackSubmitRequest(BaseModel):
    """
    反馈提交请求体

    Attributes:
        question:      用户原始问题文本
        answer_id:     关联的问答会话标识（对应 chat 接口的 session_id）
        feedback_type: 反馈类型 — positive（正向）/ negative（负向）
    """

    question: str = Field(
        ..., min_length=1, max_length=5000, description="用户原始问题文本"
    )
    answer_id: str = Field(
        ..., min_length=1, max_length=128, description="关联的问答会话标识"
    )
    feedback_type: Literal["positive", "negative"] = Field(
        ..., description="反馈类型：positive=正向，negative=负向"
    )


# ---------------------------------------------------------------------------
# 接口定义
# ---------------------------------------------------------------------------


@router.post(
    "/submit",
    response_model=None,
    summary="提交问答反馈",
    description="用户对某次问答结果提交正向或负向反馈。反馈数据仅做存储，不做复杂处理。",
)
async def submit_feedback(
    body: FeedbackSubmitRequest,
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    """
    POST /api/feedback/submit — 提交问答反馈

    处理流程:
        1. JWT 令牌校验（get_current_user 依赖注入，任何登录用户均可提交）
        2. Pydantic 自动校验请求体字段（必填、长度、枚举值）
        3. 调用 FeedbackService.submit_feedback() 持久化存储
        4. 返回统一成功/失败响应

    Permissions:
        需要登录（user 及以上角色均可提交）

    Args:
        body:         FeedbackSubmitRequest — 包含 question / answer_id / feedback_type
        current_user: 当前登录用户身份信息（get_current_user 注入）

    Returns:
        success(data={"feedback_id": "..."}) — 反馈提交成功
        error(message="...", code=500)       — 存储异常
    """
    user_id = current_user.get("user_id", "") or current_user.get("sub", "") or "unknown"
    username = current_user.get("username", "") or user_id

    logger.info(
        "用户 %s 提交反馈: answer_id=%s, feedback_type=%s, question=%s...",
        username, body.answer_id, body.feedback_type, body.question[:80],
    )

    try:
        feedback_id = _feedback_service.submit_feedback(
            question=body.question,
            answer_id=body.answer_id,
            feedback_type=body.feedback_type,
            user_id=user_id,
            username=username,
        )

        logger.info(
            "用户 %s 反馈提交成功: feedback_id=%s", username, feedback_id,
        )

        return success(
            data={"feedback_id": feedback_id},
            message="反馈提交成功",
        )

    except ValueError as val_err:
        # 参数校验异常（由 FeedbackService 内部校验抛出）
        logger.warning(
            "用户 %s 反馈参数校验失败: %s", username, str(val_err),
        )
        return error(message=str(val_err), code=400)

    except Exception as submit_exc:
        logger.error(
            "用户 %s 反馈提交异常: %s", username, str(submit_exc),
        )
        return error(message="反馈提交失败，请稍后重试", code=500)
