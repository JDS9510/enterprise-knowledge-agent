"""
操作审计路由模块

提供审计日志的分页条件查询接口，仅限 admin 角色访问。
对接 security.audit_log 模块的 AuditLogService 审计服务。
"""

import logging
from datetime import datetime
from typing import Literal, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator

from app.common.response import error_response, paginated_response
from app.security.audit_log import AuditLogEntry, AuditLogQuery, AuditLogService
from app.security.auth import require_admin

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# 路由实例
# ---------------------------------------------------------------------------

router = APIRouter(prefix="/audit")

# ---------------------------------------------------------------------------
# 响应数据模型
# ---------------------------------------------------------------------------


class AuditLogItem(BaseModel):
    """
    审计日志条目（API 响应用）

    Attributes:
        log_id:            日志唯一标识
        user_id:           操作人用户标识
        username:          操作人用户名
        operation_type:    操作类型
        operation_content: 操作内容摘要
        resource_type:     目标资源类型
        resource_id:       目标资源标识
        request_ip:        请求来源 IP
        role:              操作时的用户角色
        operation_time:    操作时间（ISO 8601）
        status:            操作结果
    """

    log_id: str = Field(..., description="日志唯一标识")
    user_id: str = Field(..., description="操作人用户标识")
    username: str = Field(..., description="操作人用户名")
    operation_type: str = Field(..., description="操作类型")
    operation_content: str = Field(..., description="操作内容摘要")
    resource_type: str = Field("", description="目标资源类型")
    resource_id: str = Field("", description="目标资源标识")
    request_ip: str = Field("", description="请求来源 IP")
    role: str = Field("", description="操作时的用户角色")
    operation_time: Optional[str] = Field(None, description="操作时间（ISO 8601）")
    status: str = Field("SUCCESS", description="操作结果")


# ---------------------------------------------------------------------------
# 查询参数模型
# ---------------------------------------------------------------------------


class AuditLogsQueryParams(BaseModel):
    """
    审计日志查询参数

    所有查询条件均为可选，支持多维度组合筛选与分页。
    时间参数自动校验 ISO 8601 格式，枚举字段自动校验取值范围。
    """

    username: Optional[str] = Field(
        None, min_length=1, max_length=64, description="按用户名模糊筛选"
    )
    user_id: Optional[str] = Field(
        None, min_length=1, max_length=64, description="按用户 ID 筛选"
    )
    operation_type: Optional[
        Literal["CREATE", "READ", "UPDATE", "DELETE", "EXECUTE"]
    ] = Field(None, description="按操作类型筛选")
    resource_type: Optional[
        Literal["document", "knowledge_base", "agent_session", "user"]
    ] = Field(None, description="按资源类型筛选")
    resource_id: Optional[str] = Field(
        None, min_length=1, max_length=128, description="按目标资源 ID 筛选"
    )
    status: Optional[
        Literal["SUCCESS", "FAILURE", "PENDING", "CANCELLED"]
    ] = Field(None, description="按操作状态筛选")
    start_time: Optional[str] = Field(
        None, description="操作时间起始（ISO 8601 格式）"
    )
    end_time: Optional[str] = Field(
        None, description="操作时间截止（ISO 8601 格式）"
    )
    page: int = Field(default=1, ge=1, description="页码")
    page_size: int = Field(default=20, ge=1, le=200, description="每页条数")
    sort_desc: bool = Field(default=True, description="是否按时间倒序")

    @field_validator("start_time", "end_time")
    @classmethod
    def validate_iso8601(cls, v: Optional[str]) -> Optional[str]:
        """校验时间字段为合法 ISO 8601 格式"""
        if v is not None:
            try:
                datetime.fromisoformat(v)
            except (ValueError, TypeError):
                raise ValueError(
                    "时间格式无效，请使用 ISO 8601 格式（如 2024-01-01T00:00:00）"
                )
        return v


# ---------------------------------------------------------------------------
# 接口定义
# ---------------------------------------------------------------------------


@router.get(
    "/logs",
    response_model=None,
    summary="分页条件查询审计日志",
    description="按用户、操作类型、资源类型、时间范围等多维度组合筛选，分页返回审计日志列表。仅限 admin 角色访问。",
)
async def query_audit_logs(
    params: AuditLogsQueryParams = Depends(),
    # admin 角色权限校验依赖注入
    admin_user: dict = Depends(require_admin),
):
    """
    GET /logs — 分页条件查询审计日志

    处理流程:
        1. require_admin 依赖自动校验当前用户是否为 admin 角色
        2. AuditLogsQueryParams 自动校验所有查询参数（含 ISO 8601 时间与枚举值）
        3. 组装 AuditLogQuery 查询条件对象
        4. 调用 AuditLogService.query_logs() 执行查询
        5. 若提供 username 参数，在应用层对结果做二次筛选
        6. 将 AuditLogEntry 列表转换为 AuditLogItem 响应模型
        7. 组装分页响应

    Permissions:
        仅限 admin 角色访问（由 require_admin 依赖注入保障）

    Args:
        params:     AuditLogsQueryParams — 所有查询筛选与分页参数
        admin_user: 由 require_admin 注入的已验证 admin 用户信息

    Returns:
        paginated_response(items=..., total=..., page=..., page_size=...) — 分页结果
        error_response(code=400) — 参数校验失败
        error_response(code=500) — 查询异常
    """
    admin_username = admin_user.get("username", "")

    logger.info(
        "管理员 %s 查询审计日志: username=%s, operation_type=%s, resource_type=%s, "
        "status=%s, page=%d, page_size=%d",
        admin_username,
        params.username or "-",
        params.operation_type or "-",
        params.resource_type or "-",
        params.status or "-",
        params.page,
        params.page_size,
    )

    # ---- 时间参数解析（Pydantic 已完成 ISO 8601 格式校验） ----
    start_dt: Optional[datetime] = (
        datetime.fromisoformat(params.start_time) if params.start_time else None
    )
    end_dt: Optional[datetime] = (
        datetime.fromisoformat(params.end_time) if params.end_time else None
    )

    # ---- 时间范围逻辑校验 ----
    if start_dt and end_dt and start_dt > end_dt:
        return error_response(
            code=400,
            message="start_time 不能晚于 end_time",
            status_code=400,
        )

    try:
        audit_service = AuditLogService()

        # ---- 构建查询条件 ----
        # 若提供了 username 参数，先拉取全量数据再本地筛选分页
        if params.username:
            query = AuditLogQuery(
                user_id=params.user_id,
                operation_type=params.operation_type,
                resource_type=params.resource_type,
                resource_id=params.resource_id,
                status=params.status,
                start_time=start_dt,
                end_time=end_dt,
                page=1,
                page_size=10000,  # 拉取全量数据供本地二次筛选
                sort_desc=params.sort_desc,
            )
        else:
            query = AuditLogQuery(
                user_id=params.user_id,
                operation_type=params.operation_type,
                resource_type=params.resource_type,
                resource_id=params.resource_id,
                status=params.status,
                start_time=start_dt,
                end_time=end_dt,
                page=params.page,
                page_size=params.page_size,
                sort_desc=params.sort_desc,
            )

        result = audit_service.query_logs(query)
        entries: list[AuditLogEntry] = result.get("items", [])

        # ---- 用户名二次筛选（AuditLogQuery 不支持 username 字段） ----
        if params.username:
            kw = params.username.strip().lower()
            entries = [
                e for e in entries
                if kw in (e.username or "").lower()
            ]

        # ---- 转换为响应模型 ----
        items = [
            AuditLogItem(
                log_id=entry.log_id,
                user_id=entry.user_id,
                username=entry.username,
                operation_type=entry.operation_type,
                operation_content=entry.operation_content,
                resource_type=entry.resource_type,
                resource_id=entry.resource_id,
                request_ip=entry.request_ip,
                role=entry.role,
                operation_time=(
                    entry.operation_time.isoformat()
                    if entry.operation_time else None
                ),
                status=entry.status,
            )
            for entry in entries
        ]

        # ---- username 筛选后的本地分页 ----
        if params.username:
            total = len(items)
            start = (params.page - 1) * params.page_size
            end = start + params.page_size
            items = items[start:end]
        else:
            total = result.get("total", len(items))

        logger.info(
            "管理员 %s 审计日志查询完成: total=%d, returned=%d",
            admin_username, total, len(items),
        )

        return paginated_response(
            items=[item.model_dump() for item in items],
            total=total,
            page=params.page,
            page_size=params.page_size,
        )

    except Exception as query_exc:
        logger.error(
            "管理员 %s 查询审计日志失败: %s",
            admin_username, str(query_exc),
        )
        return error_response(
            code=500,
            message="查询审计日志失败，请稍后重试",
            status_code=500,
        )
