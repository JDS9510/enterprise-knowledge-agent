"""
知识库管理路由模块

提供多格式文档上传、知识库列表查询、文档删除等知识库管理接口。
文档解析与向量入库统一对接到 app.services 单例服务。
"""

import logging
import os
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, List

from fastapi import APIRouter, Depends, File, Path as FastPath, Query, UploadFile
from pydantic import BaseModel, Field

from app.common.rate_limiter import require_rate_limit
from app.common.response import error, success
from app.services import DocumentService, VectorService
from app.security.audit_log import AuditLogService
from app.security.auth import AuthService, get_current_user

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# 路由实例
# ---------------------------------------------------------------------------

router = APIRouter(prefix="/knowledge")

# ---------------------------------------------------------------------------
# 核心模块单例初始化
# ---------------------------------------------------------------------------

_audit_log = AuditLogService()
_auth_service = AuthService()

# 允许上传的文件格式（从环境变量读取，与 .env 中 SUPPORTED_FORMATS 保持一致）
def _load_allowed_extensions() -> frozenset:
    raw = os.getenv("SUPPORTED_FORMATS", ".pdf|.docx|.md|.txt")
    exts = {ext.strip().lower() for ext in raw.split("|") if ext.strip()}
    # 确保所有扩展名以 . 开头
    return frozenset({ext if ext.startswith(".") else f".{ext}" for ext in exts})

_ALLOWED_EXTENSIONS = _load_allowed_extensions()

# 上传文件临时目录
_TEMP_DIR = os.path.join(tempfile.gettempdir(), "enterprise_knowledge_uploads")


# ---------------------------------------------------------------------------
# 请求数据模型
# ---------------------------------------------------------------------------


class BatchDeleteRequest(BaseModel):
    """
    批量删除请求体

    Attributes:
        doc_ids: 待删除的文档 ID 列表，最少 1 个，最多 100 个
    """

    doc_ids: List[str] = Field(
        ...,
        min_length=1,
        max_length=100,
        description="待删除的文档 ID 列表",
    )


# ---------------------------------------------------------------------------
# 响应数据模型
# ---------------------------------------------------------------------------


class DocumentItem(BaseModel):
    """
    知识库文档列表项

    Attributes:
        doc_id:      文档唯一标识
        filename:    原始文件名
        uploader:    上传者用户名
        upload_time: 上传时间（ISO 8601 格式）
        status:      文档状态（ready / processing / error）
        file_type:   文件类型（pdf / docx / md）
        chunk_count: 文档分块数量
    """

    doc_id: str = Field(..., description="文档唯一标识")
    filename: str = Field(..., description="原始文件名")
    uploader: str = Field(..., description="上传者用户名")
    upload_time: str = Field(..., description="上传时间（ISO 8601 格式）")
    status: str = Field(..., description="文档状态")
    file_type: str = Field(..., description="文件类型")
    chunk_count: int = Field(..., description="文档分块数量")


class DocumentListData(BaseModel):
    """
    文档列表分页响应数据

    Attributes:
        items:     当前页文档列表
        total:     符合查询条件的文档总数
        page:      当前页码
        page_size: 每页条数
    """

    items: List[DocumentItem] = Field(..., description="当前页文档列表")
    total: int = Field(..., description="文档总数")
    page: int = Field(..., description="当前页码")
    page_size: int = Field(..., description="每页条数")


class DocumentUploadData(BaseModel):
    """
    文档上传成功响应数据

    Attributes:
        doc_id:      文档唯一标识
        filename:    原始文件名
        chunk_count: 分块数量
        uploader:    上传者用户名
        upload_time: 上传时间（ISO 8601 格式）
        status:      文档状态
        file_type:   文件类型（pdf / docx / md）
    """

    doc_id: str = Field(..., description="文档唯一标识")
    filename: str = Field(..., description="原始文件名")
    chunk_count: int = Field(..., description="分块数量")
    uploader: str = Field(..., description="上传者用户名")
    upload_time: str = Field(..., description="上传时间（ISO 8601 格式）")
    status: str = Field(..., description="文档状态")
    file_type: str = Field(..., description="文件类型")


class DocumentDeleteData(BaseModel):
    """
    文档删除响应数据

    Attributes:
        deleted: 已删除的文档唯一标识
    """

    deleted: str = Field(..., description="已删除的文档唯一标识")


class BatchDeleteFailedItem(BaseModel):
    """
    批量删除失败条目

    Attributes:
        doc_id: 文档 ID
        reason: 失败原因
    """

    doc_id: str = Field(..., description="文档 ID")
    reason: str = Field(..., description="失败原因")


class BatchDeleteData(BaseModel):
    """
    批量删除响应数据

    Attributes:
        deleted:         成功删除的文档 ID 列表
        failed:          删除失败的条目列表（含失败原因）
        total_requested: 请求删除的文档总数
    """

    deleted: List[str] = Field(..., description="成功删除的文档 ID 列表")
    failed: List[BatchDeleteFailedItem] = Field(
        default_factory=list, description="删除失败的条目列表"
    )
    total_requested: int = Field(..., description="请求删除的文档总数")


# ---------------------------------------------------------------------------
# 接口定义
# ---------------------------------------------------------------------------


@router.post(
    "/upload",
    response_model=None,
    summary="文档上传入库",
    description="上传一个文档文件，自动解析分块并写入向量库。支持 pdf / docx / md 格式。",
)
async def upload_document(
    file: UploadFile = File(..., description="待上传的文档文件"),
    current_user: dict = Depends(get_current_user),
    _rl: bool = Depends(require_rate_limit("upload", limit=3, label="文档上传")),
):
    """
    POST /upload — 文档上传入库

    处理流程:
        1. 校验文件类型
        2. 保存临时文件
        3. 调用 DocumentService 解析文档并分块
        4. 调用 VectorService 将分块写入向量库
        5. 自动清理临时文件
        6. 记录审计日志

    Permissions:
        需要 user 及以上角色

    Args:
        file:         上传文件（multipart/form-data）
        current_user: 当前登录用户身份信息

    Returns:
        success(data={...})  — 上传成功，返回文档 ID、文件名、分块数量
        error(code=400)      — 文件格式不支持或文件为空
        error(code=500)      — 服务器内部错误
    """
    # ---- 权限校验：需要 user 及以上角色 ----
    role = current_user.get("role", "")
    if not _auth_service.check_role_permission(role, "user"):
        logger.warning(
            "用户 %s 上传文档被拒: 权限不足, role=%s",
            current_user.get("username", ""), role,
        )
        return error(message="v2-权限不足，需要 user 及以上角色", code=403)

    # ---- 参数空值校验 ----
    if not file or not file.filename:
        return error(message="上传文件不能为空", code=400)

    filename = file.filename.strip()
    ext = Path(filename).suffix.lower()
    username = current_user.get("username", "")

    logger.info("用户 %s 开始上传文档: %s", username, filename)

    # ---- 文件格式校验 ----
    if ext not in _ALLOWED_EXTENSIONS:
        supported = "、".join(sorted(e.lstrip(".") for e in _ALLOWED_EXTENSIONS))
        return error(
            message=f"不支持的文件格式: {ext}，仅支持 {supported}",
            code=400,
        )

    # ---- 临时文件保存 ----
    os.makedirs(_TEMP_DIR, exist_ok=True)
    safe_suffix = ext if ext else ""
    tmp_fd, tmp_path = tempfile.mkstemp(suffix=safe_suffix, dir=_TEMP_DIR)
    os.close(tmp_fd)

    try:
        # 读取上传内容并写入临时文件
        content = await file.read()
        if not content:
            return error(message=f"文件内容为空: {filename}", code=400)

        # ---- 文件大小校验 ----
        max_size_mb = int(os.getenv("MAX_FILE_SIZE_MB", "50"))
        max_size_bytes = max_size_mb * 1024 * 1024
        if len(content) > max_size_bytes:
            size_mb = len(content) / (1024 * 1024)
            return error(
                message=f"文件过大（{size_mb:.1f}MB），最大允许 {max_size_mb}MB",
                code=400,
            )

        with open(tmp_path, "wb") as f:
            f.write(content)

        # ---- 文档解析与分块 ----
        try:
            doc_service = DocumentService.get_instance()
            chunks = doc_service.parse_document(tmp_path)
        except Exception as parse_exc:
            logger.error(
                "用户 %s 文档解析失败: %s, 原因: %s",
                username, filename, str(parse_exc),
            )
            # 提取用户可理解的错误原因，去掉临时文件路径等内部细节
            reason = str(parse_exc)
            # 常见场景：扫描版/图片型 PDF
            if "未提取到文本内容" in reason or "no text" in reason.lower():
                user_msg = (
                    f"文档「{filename}」无法提取文字内容，"
                    f"可能是扫描版或图片型 PDF，请使用包含文字层的 PDF 文件"
                )
            else:
                # 截取前 150 字符作为简要原因
                brief = reason.split(":")[-1].strip() if ":" in reason else reason
                if len(brief) > 150:
                    brief = brief[:150] + "..."
                user_msg = f"文档「{filename}」解析失败: {brief}"
            return error(message=user_msg, code=400)

        if not chunks:
            logger.warning("用户 %s 文档解析后无有效内容: %s", username, filename)
            return error(message=f"文档解析后无有效内容: {filename}", code=400)

        # ---- 生成文档 ID 与元数据 ----
        doc_id = str(uuid.uuid4())
        upload_time = datetime.now(timezone.utc).isoformat()
        username = current_user.get("username", "")
        user_id = current_user.get("user_id", "")

        # ---- 向量入库 ----
        try:
            vec_service = VectorService.get_instance()
            vec_service.init()
            vec_service.add_documents(
                chunks=chunks,
                doc_id=doc_id,
                filename=filename,
                extra_metadata={
                    "uploader": username,
                    "upload_user_id": user_id,
                    "upload_time": upload_time,
                    "status": "ready",
                    "file_type": ext.lstrip("."),
                },
            )
        except Exception as vec_exc:
            logger.error(
                "用户 %s 文档向量入库失败: %s (doc_id=%s), 原因: %s",
                username, filename, doc_id, str(vec_exc),
            )
            return error(message="文档向量入库失败，请稍后重试", code=500)

        # ---- 审计日志 ----
        try:
            _audit_log.log_operation(
                user_id=current_user.get("user_id", ""),
                username=username,
                operation_type="CREATE",
                operation_content=f"上传文档: {filename}",
                resource_type="document",
                resource_id=doc_id,
                role=role,
                status="SUCCESS",
                extra={
                    "file_type": ext.lstrip("."),
                    "chunk_count": len(chunks),
                },
            )
        except Exception:
            pass  # 审计日志写入失败不阻断主流程

        logger.info(
            "用户 %s 文档上传成功: %s (doc_id=%s, chunks=%d)",
            username, filename, doc_id, len(chunks),
        )

        return success(data={
            "doc_id": doc_id,
            "filename": filename,
            "chunk_count": len(chunks),
            "uploader": username,
            "upload_time": upload_time,
            "status": "ready",
            "file_type": ext.lstrip("."),
        })

    except Exception as upload_exc:
        logger.error(
            "用户 %s 文档上传异常: %s, 原因: %s",
            username, filename, str(upload_exc),
        )
        return error(message="服务器内部错误，请稍后重试", code=500)

    finally:
        # ---- 清理临时文件 ----
        try:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        except Exception:
            pass


@router.get(
    "/list",
    response_model=None,
    summary="查询知识库文档列表",
    description="查询已入库的文档列表，按上传时间倒序排列，支持分页。普通用户仅可查看自己上传的文档，admin 可查看全部。",
)
async def list_documents(
    page: Annotated[int, Query(ge=1, description="页码，从 1 开始")] = 1,
    page_size: Annotated[int, Query(ge=1, le=200, description="每页条数，默认 10")] = 10,
    current_user: dict = Depends(get_current_user),
):
    """
    GET /list — 查询知识库文档列表（分页）

    处理流程:
        1. 调用 VectorService 查询向量库中所有文档的元数据
        2. 按 doc_id 去重，按角色过滤（普通用户仅见自己）
        3. 按上传时间倒序排列
        4. 按 page / page_size 进行内存分页

    Permissions:
        需要 user 及以上角色

    Args:
        page:         页码，从 1 开始，默认 1
        page_size:    每页条数，默认 10，最大 200
        current_user: 当前登录用户身份信息

    Returns:
        success(data={items, total, page, page_size}) — 分页文档列表
        error(code=500)                                — 服务器内部错误
    """
    # ---- 权限校验：需要 user 及以上角色 ----
    role = current_user.get("role", "")
    if not _auth_service.check_role_permission(role, "user"):
        logger.warning(
            "用户 %s 查询文档列表被拒: 权限不足, role=%s",
            current_user.get("username", ""), role,
        )
        return error(message="权限不足，需要 user 及以上角色", code=403)

    logger.info(
        "用户 %s 查询文档列表: page=%d, page_size=%d",
        current_user.get("username", ""), page, page_size,
    )

    try:
        vec_service = VectorService.get_instance()
        vec_service.init()
    except Exception:
        return error(message="向量库初始化失败，请联系管理员", code=500)

    try:
        # ---- 从向量库获取全部文档条目 ----
        all_entries = vec_service._collection.get()

        # ---- 按 doc_id 去重，提取文档基础信息 ----
        docs_map: dict[str, dict] = {}
        if all_entries and all_entries.get("metadatas"):
            metadatas = all_entries["metadatas"]

            for meta in metadatas:
                if not isinstance(meta, dict):
                    continue
                doc_id = meta.get("doc_id", "")
                if not doc_id:
                    continue

                if doc_id not in docs_map:
                    docs_map[doc_id] = {
                        "doc_id": doc_id,
                        "filename": meta.get("filename", ""),
                        "uploader": meta.get("uploader", ""),
                        "upload_time": meta.get("upload_time", ""),
                        "status": meta.get("status", "ready"),
                        "file_type": meta.get("file_type", ""),
                        "chunk_count": 0,
                    }
                docs_map[doc_id]["chunk_count"] += 1

        items = list(docs_map.values())

        # ---- 按角色过滤：普通用户仅可查看自己上传的文档 ----
        if role != "admin":
            user_id = current_user.get("user_id", "")
            username = current_user.get("username", "")
            items = [
                d for d in items
                if d.get("upload_user_id") == user_id
                or (not d.get("upload_user_id") and d.get("uploader") == username)
            ]

        # ---- 排序：按上传时间倒序 ----
        items.sort(key=lambda d: d.get("upload_time", ""), reverse=True)

        # ---- 分页 ----
        total = len(items)
        start = (page - 1) * page_size
        end = start + page_size
        paged_items = items[start:end]

        return success(data={
            "items": paged_items,
            "total": total,
            "page": page,
            "page_size": page_size,
        })

    except Exception as list_exc:
        logger.error(
            "用户 %s 查询文档列表失败: %s",
            current_user.get("username", ""), str(list_exc),
        )
        return error(message="查询文档列表失败", code=500)


@router.delete(
    "/delete/{doc_id}",
    response_model=None,
    summary="删除指定知识库文档",
    description="根据文档 ID 删除向量库中的文档及其全部向量数据。admin 可删除所有文档，普通用户仅可删除自己上传的文档。",
)
async def delete_document(
    doc_id: Annotated[str, FastPath(..., min_length=1, max_length=128, description="文档唯一标识")],
    current_user: dict = Depends(get_current_user),
):
    """
    DELETE /delete/{doc_id} — 删除指定知识库文档

    处理流程:
        1. 校验参数与角色权限
        2. 校验文档是否存在，检查所有权（普通用户仅能删自己的）
        3. 调用 VectorService.delete_document 删除全部分块
        4. 记录审计日志

    Permissions:
        admin 可删除所有文档，普通用户仅可删除自己上传的文档

    Args:
        doc_id:       待删除的文档唯一标识
        current_user: 当前登录用户身份信息

    Returns:
        success(data={"deleted": doc_id}) — 删除成功
        error(code=400)                   — 参数错误
        error(code=403)                   — 权限不足
        error(code=404)                   — 文档不存在
        error(code=500)                   — 服务器内部错误
    """
    # ---- 参数空值校验 ----
    if not doc_id or not doc_id.strip():
        return error(message="文档 ID 不能为空", code=400)

    doc_id = doc_id.strip()
    role = current_user.get("role", "")
    username = current_user.get("username", "")

    logger.info("用户 %s 请求删除文档: doc_id=%s", username, doc_id)

    # ---- 权限校验：admin 或 user ----
    if not _auth_service.check_role_permission(role, "user"):
        logger.warning(
            "用户 %s 删除文档被拒: 权限不足, role=%s",
            username, role,
        )
        return error(message="权限不足，需要 user 及以上角色", code=403)

    try:
        vec_service = VectorService.get_instance()
        vec_service.init()
    except Exception:
        return error(message="向量库初始化失败，请联系管理员", code=500)

    try:
        # ---- 校验文档是否存在 ----
        existing = vec_service._collection.get(where={"doc_id": doc_id})
        if not existing or not existing.get("ids"):
            return error(message="文档不存在", code=404)

        # ---- 所有权校验：普通用户仅可删除自己上传的文档 ----
        if role != "admin":
            metadatas = existing.get("metadatas", [])
            if metadatas and isinstance(metadatas[0], dict):
                owner_uid = metadatas[0].get("upload_user_id", "")
                owner_name = metadatas[0].get("uploader", "")
                if owner_uid and owner_uid != current_user.get("user_id", ""):
                    return error(message="权限不足，仅可删除自己上传的文档", code=403)
                if not owner_uid and owner_name and owner_name != username:
                    return error(message="权限不足，仅可删除自己上传的文档", code=403)

        # ---- 提取文件名用于审计 ----
        filename = ""
        if existing.get("metadatas") and existing["metadatas"]:
            first_meta = existing["metadatas"][0]
            if isinstance(first_meta, dict):
                filename = first_meta.get("filename", "")

        deleted_count = vec_service.delete_document(doc_id)

        if deleted_count == 0:
            return error(message="文档不存在", code=404)

        # ---- 审计日志 ----
        try:
            _audit_log.log_operation(
                user_id=current_user.get("user_id", ""),
                username=username,
                operation_type="DELETE",
                operation_content=f"删除文档: {filename or doc_id}",
                resource_type="document",
                resource_id=doc_id,
                role=role,
                status="SUCCESS",
                extra={"deleted_chunks": deleted_count},
            )
        except Exception:
            pass  # 审计日志写入失败不阻断主流程

        return success(
            message=f"文档删除成功，已移除 {deleted_count} 个分块",
            data={"deleted": doc_id},
        )

    except Exception as del_exc:
        logger.error(
            "用户 %s 删除文档失败: doc_id=%s, 原因: %s",
            username, doc_id, str(del_exc),
        )
        return error(message="删除文档失败", code=500)


@router.get(
    "/{doc_id}",
    response_model=None,
    summary="查询文档详情",
    description="根据文档 ID 返回文档元数据与分块数量。普通用户仅可查看自己上传的文档详情，admin 可查看全部。",
)
async def get_document_detail(
    doc_id: Annotated[str, FastPath(..., min_length=1, max_length=128, description="文档唯一标识")],
    current_user: dict = Depends(get_current_user),
):
    """
    GET /{doc_id} — 查询文档详情

    处理流程:
        1. 校验参数与角色权限
        2. 查询向量库中该文档的所有分块
        3. 校验所有权（普通用户仅能查看自己的）
        4. 汇总返回文档元数据与分块数量

    Permissions:
        admin 可查看所有文档详情，普通用户仅可查看自己上传的文档详情

    Args:
        doc_id:       文档唯一标识
        current_user: 当前登录用户身份信息

    Returns:
        success(data={doc_id, filename, uploader, upload_time, chunk_count}) — 文档详情
        error(code=400) — 参数错误
        error(code=403) — 权限不足
        error(code=404) — 文档不存在
        error(code=500) — 服务器内部错误
    """
    # ---- 参数空值校验 ----
    if not doc_id or not doc_id.strip():
        return error(message="文档 ID 不能为空", code=400)

    doc_id = doc_id.strip()
    role = current_user.get("role", "")
    username = current_user.get("username", "")

    logger.info("用户 %s 查询文档详情: doc_id=%s", username, doc_id)

    # ---- 权限校验：需要 user 及以上角色 ----
    if not _auth_service.check_role_permission(role, "user"):
        logger.warning(
            "用户 %s 查询文档详情被拒: 权限不足, role=%s",
            username, role,
        )
        return error(message="权限不足，需要 user 及以上角色", code=403)

    try:
        vec_service = VectorService.get_instance()
        vec_service.init()
    except Exception:
        return error(message="向量库初始化失败，请联系管理员", code=500)

    try:
        # ---- 查询文档所有分块 ----
        existing = vec_service._collection.get(where={"doc_id": doc_id})

        if not existing or not existing.get("ids"):
            return error(message="文档不存在", code=404)

        chunk_ids = existing.get("ids", [])
        metadatas = existing.get("metadatas", [])

        # ---- 从第一条分块元数据中提取文档基础信息 ----
        filename = ""
        uploader = ""
        upload_time = ""
        status = "ready"
        file_type = ""

        if metadatas and isinstance(metadatas[0], dict):
            first_meta = metadatas[0]
            filename = first_meta.get("filename", "")
            uploader = first_meta.get("uploader", "")
            upload_time = first_meta.get("upload_time", "")
            status = first_meta.get("status", "ready")
            file_type = first_meta.get("file_type", "")

        # ---- 所有权校验：普通用户仅可查看自己上传的文档 ----
        if role != "admin":
            owner_uid = first_meta.get("upload_user_id", "") if metadatas and isinstance(metadatas[0], dict) else ""
            if owner_uid and owner_uid != current_user.get("user_id", ""):
                return error(message="权限不足，仅可查看自己上传的文档", code=403)
            if not owner_uid and uploader and uploader != username:
                return error(message="权限不足，仅可查看自己上传的文档", code=403)

        return success(data={
            "doc_id": doc_id,
            "filename": filename,
            "uploader": uploader,
            "upload_time": upload_time,
            "chunk_count": len(chunk_ids),
            "status": status,
            "file_type": file_type,
        })

    except Exception as detail_exc:
        logger.error(
            "用户 %s 查询文档详情失败: doc_id=%s, 原因: %s",
            username, doc_id, str(detail_exc),
        )
        return error(message="查询文档详情失败", code=500)


@router.post(
    "/batch-delete",
    response_model=None,
    summary="批量删除知识库文档",
    description="接收文档 ID 数组，批量删除多个文档。admin 可删除所有文档，普通用户仅可删除自己上传的文档。",
)
async def batch_delete_documents(
    body: BatchDeleteRequest,
    current_user: dict = Depends(get_current_user),
):
    """
    POST /batch-delete — 批量删除知识库文档

    处理流程:
        1. 校验参数与角色权限
        2. 遍历 doc_ids，逐个校验存在性与所有权
        3. 符合条件的执行删除，不符合的记录跳过原因
        4. 汇总返回成功/失败明细

    Permissions:
        admin 可删除所有文档，普通用户仅可删除自己上传的文档

    Args:
        body:         BatchDeleteRequest — 包含待删除的文档 ID 列表
        current_user: 当前登录用户身份信息

    Returns:
        success(data={deleted, failed, total_requested}) — 批量删除结果
        error(code=400) — 参数错误
        error(code=403) — 权限不足
        error(code=500) — 服务器内部错误
    """
    # ---- 参数空值校验（Pydantic 模型已保证 min_length=1，此处保留二次校验） ----
    if not body.doc_ids:
        return error(message="文档 ID 列表不能为空", code=400)

    role = current_user.get("role", "")
    username = current_user.get("username", "")

    logger.info(
        "用户 %s 请求批量删除文档: count=%d",
        username, len(body.doc_ids),
    )

    # ---- 权限校验：需要 user 及以上角色 ----
    if not _auth_service.check_role_permission(role, "user"):
        logger.warning(
            "用户 %s 批量删除文档被拒: 权限不足, role=%s",
            username, role,
        )
        return error(message="权限不足，需要 user 及以上角色", code=403)

    try:
        vec_service = VectorService.get_instance()
        vec_service.init()
    except Exception:
        return error(message="向量库初始化失败，请联系管理员", code=500)

    deleted: List[str] = []
    failed: List[dict] = []

    for doc_id in body.doc_ids:
        if not doc_id or not str(doc_id).strip():
            failed.append({"doc_id": str(doc_id) if doc_id else "", "reason": "文档 ID 不能为空"})
            continue

        doc_id_clean = str(doc_id).strip()

        try:
            # ---- 校验文档是否存在 ----
            existing = vec_service._collection.get(where={"doc_id": doc_id_clean})
            if not existing or not existing.get("ids"):
                failed.append({"doc_id": doc_id_clean, "reason": "文档不存在"})
                continue

            # ---- 所有权校验：普通用户仅可删除自己上传的文档 ----
            if role != "admin":
                metadatas = existing.get("metadatas", [])
                owner_uid = ""
                owner_name = ""
                if metadatas and isinstance(metadatas[0], dict):
                    owner_uid = metadatas[0].get("upload_user_id", "")
                    owner_name = metadatas[0].get("uploader", "")
                denied = False
                if owner_uid and owner_uid != current_user.get("user_id", ""):
                    denied = True
                if not owner_uid and owner_name and owner_name != username:
                    denied = True
                if denied:
                    failed.append({
                        "doc_id": doc_id_clean,
                        "reason": "权限不足，仅可删除自己上传的文档",
                    })
                    continue

            # ---- 提取文件名用于审计 ----
            filename = ""
            if existing.get("metadatas") and existing["metadatas"]:
                first_meta = existing["metadatas"][0]
                if isinstance(first_meta, dict):
                    filename = first_meta.get("filename", "")

            # ---- 执行删除 ----
            deleted_count = vec_service.delete_document(doc_id_clean)

            if deleted_count == 0:
                failed.append({"doc_id": doc_id_clean, "reason": "删除失败（文档可能已不存在）"})
                continue

            deleted.append(doc_id_clean)

            # ---- 审计日志 ----
            try:
                _audit_log.log_operation(
                    user_id=current_user.get("user_id", ""),
                    username=username,
                    operation_type="DELETE",
                    operation_content=f"批量删除文档: {filename or doc_id_clean}",
                    resource_type="document",
                    resource_id=doc_id_clean,
                    role=role,
                    status="SUCCESS",
                    extra={"deleted_chunks": deleted_count, "batch": True},
                )
            except Exception:
                pass  # 审计日志写入失败不阻断主流程

        except Exception:
            failed.append({"doc_id": doc_id_clean, "reason": "删除操作异常，请稍后重试"})

    return success(data={
        "deleted": deleted,
        "failed": failed,
        "total_requested": len(body.doc_ids),
    })
