"""
智能问答路由模块 — 完整 RAG 业务链路

打通「用户提问 → 权限校验 → 知识库语义检索 → 上下文组装 →
DeepSeek 大模型生成 → 审计留痕 → 统一响应」问答全链路。

提供两类接口:
    POST /chat        — 普通同步问答，等待完整答案后一次性返回
    GET  /chat/stream — SSE 流式问答，逐 token 推送生成过程

支持多轮对话上下文传入，通过 chat_history 字段维护会话状态。
所有逻辑复用项目已有服务：VectorService（向量检索）、AuthService
（JWT 权限校验）、AuditLogService（审计留痕）、统一响应工具。
"""

import asyncio
import json
import logging
import os
import uuid
from typing import Any, AsyncGenerator, Dict, List, Optional

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from langchain_core.prompts import ChatPromptTemplate
from langchain_deepseek import ChatDeepSeek

from app.api.config_state import get_config
from app.common.rate_limiter import require_rate_limit
from app.common.response import error_response, success_response
from app.security.audit_log import AuditLogService
from app.security.auth import get_current_user
from app.services.query_rewriter import query_rewrite
from app.services.vector_service import VectorService

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# 路由实例
# ---------------------------------------------------------------------------

router = APIRouter(prefix="/chat")

# ---------------------------------------------------------------------------
# 核心模块单例初始化
# ---------------------------------------------------------------------------

# 审计日志服务（单例）
_audit_log = AuditLogService()

# 向量存储服务（单例）：实际的向量库初始化在首次检索前惰性完成（init 幂等）
_vector_service = VectorService.get_instance()

# 从环境变量读取 DeepSeek API Key（main.py 启动时已 load_dotenv）
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "")

# ---------------------------------------------------------------------------
# 动态配置辅助函数
# ---------------------------------------------------------------------------


def _resolve_config(
    top_k: int | None = None,
    similarity_threshold: float | None = None,
    temperature: float | None = None,
    system_prompt: str | None = None,
) -> dict:
    """
    合并请求参数与全局配置，返回生效的 RAG 参数。

    优先使用接口传入的参数（非 None），未传入时回退到全局配置。
    """
    cfg = get_config()
    return {
        "top_k": top_k if top_k is not None else cfg.top_k,
        "similarity_threshold": similarity_threshold if similarity_threshold is not None else cfg.similarity_threshold,
        "temperature": temperature if temperature is not None else cfg.temperature,
        "system_prompt": system_prompt if system_prompt is not None else cfg.system_prompt,
    }


def _build_prompt_template(system_prompt: str) -> ChatPromptTemplate:
    """根据动态系统提示词构建对话模板"""
    return ChatPromptTemplate.from_messages(
        [
            ("system", system_prompt),
            ("placeholder", "{chat_history}"),
            ("human", "{question}"),
        ]
    )


def _create_llm(temperature: float) -> ChatDeepSeek:
    """根据动态温度创建 DeepSeek 大模型实例"""
    return ChatDeepSeek(
        model="deepseek-chat",
        api_key=DEEPSEEK_API_KEY,
        temperature=temperature,
    )

# 知识库为空时注入的占位说明（触发系统提示词中的"无法解答"规则）
_EMPTY_CONTEXT = "（知识库中未检索到与该问题相关的内容）"

# ---------------------------------------------------------------------------
# 请求/响应数据模型
# ---------------------------------------------------------------------------


class ChatMessage(BaseModel):
    """
    单条对话消息

    Attributes:
        role:    消息角色（user / assistant / system）
        content: 消息正文
    """

    role: str = Field(..., description="消息角色", pattern=r"^(user|assistant|system)$")
    content: str = Field(..., description="消息正文")


class ChatRequest(BaseModel):
    """
    同步问答请求体

    Attributes:
        question:            用户当前轮次问题文本
        session_id:          会话唯一标识，留空则自动创建新会话
        chat_history:        历史对话记录（可选），用于多轮对话上下文
        top_k:               召回数量（可选，覆盖全局配置）
        similarity_threshold: 相似度阈值（可选，覆盖全局配置）
        temperature:          生成温度（可选，覆盖全局配置）
        system_prompt:        系统提示词（可选，覆盖全局配置）
    """

    question: str = Field(..., description="用户问题文本", min_length=1, max_length=10000)
    session_id: Optional[str] = Field(None, description="会话唯一标识")
    chat_history: Optional[List[ChatMessage]] = Field(
        None, description="历史对话记录"
    )
    top_k: Optional[int] = Field(None, ge=1, le=50, description="召回数量（覆盖全局配置）")
    similarity_threshold: Optional[float] = Field(
        None, ge=0.0, le=1.0, description="相似度阈值（覆盖全局配置）"
    )
    temperature: Optional[float] = Field(
        None, ge=0.0, le=2.0, description="生成温度（覆盖全局配置）"
    )
    system_prompt: Optional[str] = Field(
        None, min_length=1, max_length=5000, description="系统提示词（覆盖全局配置）"
    )


class ChatResponse(BaseModel):
    """
    同步问答响应数据

    Attributes:
        answer:          大模型生成的最终答案
        session_id:      本次会话唯一标识
        sources:         引用的知识库片段来源列表
        retrieval_count: 本轮检索命中的知识库片段数量
    """

    answer: str = Field(..., description="最终答案")
    session_id: str = Field(..., description="会话唯一标识")
    sources: List[dict[str, Any]] = Field([], description="引用的知识库来源")
    retrieval_count: int = Field(0, description="检索命中片段数量")


class StreamQuery(BaseModel):
    """
    SSE 流式问答查询参数

    Attributes:
        question:            用户问题文本
        session_id:          会话唯一标识，留空则自动创建
        top_k:               召回数量（可选，覆盖全局配置）
        similarity_threshold: 相似度阈值（可选，覆盖全局配置）
        temperature:          生成温度（可选，覆盖全局配置）
        system_prompt:        系统提示词（可选，覆盖全局配置）
    """

    question: str = Field(..., min_length=1, max_length=10000, description="用户问题文本")
    session_id: Optional[str] = Field(None, description="会话唯一标识")
    top_k: Optional[int] = Field(None, ge=1, le=50, description="召回数量（覆盖全局配置）")
    similarity_threshold: Optional[float] = Field(
        None, ge=0.0, le=1.0, description="相似度阈值（覆盖全局配置）"
    )
    temperature: Optional[float] = Field(
        None, ge=0.0, le=2.0, description="生成温度（覆盖全局配置）"
    )
    system_prompt: Optional[str] = Field(
        None, min_length=1, max_length=5000, description="系统提示词（覆盖全局配置）"
    )


# ---------------------------------------------------------------------------
# 内部辅助函数
# ---------------------------------------------------------------------------


def _trim_chat_history(
    chat_history: Optional[List[ChatMessage]],
    max_rounds: int = 3,
) -> list[tuple[str, str]]:
    """
    裁剪对话历史，仅保留最近 max_rounds 轮（每轮 = 1 user + 1 assistant），
    避免 token 溢出，同时保留必要的上下文连贯性。
    """
    if not chat_history:
        return []
    # 仅保留最近 N 轮对话（每轮 2 条消息：user + assistant）
    trimmed = chat_history[-(max_rounds * 2):]
    return [(m.role, m.content) for m in trimmed]


def _retrieve_chunks_with_metadata(
    question: str,
    top_k: int = 3,
    similarity_threshold: float = 0.0,
    user_role: str = "",
    user_id: str = "",
    username: str = "",
) -> List[Dict[str, Any]]:
    """
    知识库语义检索（含元数据，同步阻塞，调用方需通过 asyncio.to_thread 执行）

    首次调用时完成向量库初始化（init 幂等），随后执行相似度检索，
    返回与问题最相关的前 top_k 条文档片段，每项包含文本内容与来源元数据。

    Args:
        question:            用户问题文本
        top_k:               召回数量
        similarity_threshold: 相似度阈值（0.0-1.0），低于此值的片段将被过滤
        user_role:           当前用户角色（admin 不受数据权限限制）
        user_id:             当前用户 ID（用于数据权限过滤）
        username:            当前用户名（用于兼容旧数据）

    Returns:
        List[Dict]: 检索到的文档片段列表（可能为空），每项包含:
            - content:     片段文本内容
            - doc_id:      来源文档唯一标识
            - filename:    来源文档原始文件名
            - chunk_index: 分块序号
            - similarity:  相似度分数
    """
    _vector_service.init()

    # ---- 数据权限过滤：非管理员仅检索自己上传的文档片段 ----
    where_filter: Optional[Dict[str, Any]] = None
    if user_role != "admin" and user_id:
        # 使用 $or 兼容旧数据（仅有 uploader 字段）和新数据（有 upload_user_id 字段）
        where_filter = {
            "$or": [
                {"upload_user_id": user_id},
                {"uploader": username},
            ]
        }

    return _vector_service.similarity_search_with_metadata(
        question,
        top_k=top_k,
        similarity_threshold=similarity_threshold,
        where=where_filter,
    )


def _format_context(chunks: List[Dict[str, Any]]) -> str:
    """将检索到的文档片段拼装为提示词中的知识库上下文文本，编号格式 [1][2] 便于 AI 标注来源"""
    if not chunks:
        return _EMPTY_CONTEXT
    return "\n\n".join(
        f"[{i + 1}]\n{chunk.get('content', '')}" for i, chunk in enumerate(chunks)
    )


def _build_sources(chunks: List[Dict[str, Any]]) -> List[dict[str, Any]]:
    """将检索片段整理为响应中的引用来源列表（正文截取前 200 字符）"""
    return [
        {
            "index": i + 1,
            "doc_id": chunk.get("doc_id", ""),
            "filename": chunk.get("filename", ""),
            "content": chunk.get("content", "")[:200],
        }
        for i, chunk in enumerate(chunks)
    ]


def _record_audit(
    current_user: dict,
    session_id: str,
    question: str,
    request_ip: str = "",
    user_agent: str = "",
    retrieval_count: int = 0,
    status: str = "SUCCESS",
) -> None:
    """
    记录用户提问操作审计日志（含提问内容、操作人、IP 信息）

    写入失败静默忽略，不阻断主流程。
    """
    try:
        _audit_log.log_operation(
            user_id=current_user.get("user_id", current_user.get("sub", "")) or "unknown",
            username=current_user.get("username", "") or current_user.get("user_id", "unknown"),
            operation_type="EXECUTE",
            operation_content=f"[RAG问答] 用户提问: {(question or '')[:200]}",
            resource_type="agent_session",
            resource_id=session_id,
            request_ip=request_ip,
            user_agent=user_agent,
            role=current_user.get("role", ""),
            status=status,
            extra={
                "question": (question or "")[:200],
                "retrieval_count": retrieval_count,
                "model": "deepseek-chat",
                "session_id": session_id,
            },
        )
    except Exception:
        pass  # 审计日志写入失败不阻断主流程


# ---------------------------------------------------------------------------
# 接口定义
# ---------------------------------------------------------------------------


@router.post(
    "",
    response_model=None,
    summary="普通同步问答",
    description="基于知识库检索增强（RAG）的同步问答，等待完整答案返回。支持多轮对话上下文。",
)
async def chat(
    body: ChatRequest,
    request: Request,
    current_user: dict = Depends(get_current_user),
    _rl: bool = Depends(require_rate_limit("chat", limit=10, label="问答")),
):
    """
    POST /api/chat — 普通同步问答（完整 RAG 链路）

    处理流程:
        1. 合并请求参数与全局配置，解析生效的 RAG 参数
        2. 获取或创建 session_id（用于会话追踪与多轮关联）
        3. 调用 VectorService 对用户问题做知识库语义检索（适配 top_k 与 similarity_threshold）
        4. 将检索片段组装为知识库上下文，连同多轮历史填充动态提示词模板
        5. 调用 ChatDeepSeek 生成最终答案（适配 temperature）
        6. 整理引用来源 sources，审计留痕
        7. 统一响应格式返回 answer / session_id / sources

    Permissions:
        需要登录（user 及以上角色）

    Args:
        body:         ChatRequest — 包含 question / session_id / chat_history / 可选配置覆盖
        current_user: 当前登录用户身份信息（get_current_user 注入）

    Returns:
        success_response(data=ChatResponse) — 问答完成
        error_response(code=3001)            — RAG 链路执行异常
    """
    session_id = body.session_id or str(uuid.uuid4())
    username = current_user.get("username", "")

    # 提取请求来源信息（用于审计留痕）
    client_ip = request.client.host if request.client else ""
    user_agent = request.headers.get("user-agent", "")

    # ---- 合并请求参数与全局配置 ----
    cfg = _resolve_config(
        top_k=body.top_k,
        similarity_threshold=body.similarity_threshold,
        temperature=body.temperature,
        system_prompt=body.system_prompt,
    )

    logger.info(
        "用户 %s 发起同步问答: session_id=%s, question=%s..., top_k=%d, threshold=%.2f, temperature=%.2f",
        username, session_id, (body.question or "")[:100],
        cfg["top_k"], cfg["similarity_threshold"], cfg["temperature"],
    )

    try:
        # 0. 查询改写：消解多轮指代、补全上下文、优化检索表述
        #    改写后的问句用于向量检索，原问句保留用于答案生成
        #    异常时自动降级返回原问句，不影响主问答流程
        chat_history_dicts = (
            [{"role": m.role, "content": m.content} for m in body.chat_history]
            if body.chat_history else None
        )
        rewritten_question = await query_rewrite(
            original_question=body.question,
            chat_history=chat_history_dicts,
        )

        # 兜底校验：禁止空字符串传入检索环节
        if not rewritten_question or not rewritten_question.strip():
            logger.warning(
                "查询改写结果为空，降级使用原问句进行检索: user=%s", username
            )
            rewritten_question = body.question

        # 1. 知识库语义检索（使用改写后的问句提升召回质量）
        chunks = await asyncio.to_thread(
            _retrieve_chunks_with_metadata,
            rewritten_question,
            top_k=cfg["top_k"],
            similarity_threshold=cfg["similarity_threshold"],
            user_role=current_user.get("role", ""),
            user_id=current_user.get("user_id", ""),
            username=username,
        )

        # 2. 组装提示词：动态系统提示词 + 知识库上下文 + 多轮历史 + 原始问题
        prompt_template = _build_prompt_template(cfg["system_prompt"])
        messages = prompt_template.format_messages(
            context=_format_context(chunks),
            chat_history=_trim_chat_history(body.chat_history),
            question=body.question,
        )

        # 3. 调用 DeepSeek 大模型生成答案（动态温度）
        llm = _create_llm(cfg["temperature"])
        ai_message = await llm.ainvoke(messages)
        answer = ai_message.content if isinstance(ai_message.content, str) else str(
            ai_message.content
        )

        # 4. 同步记录用户提问操作审计日志（提问内容 / 操作人 / IP）
        _record_audit(
            current_user=current_user,
            session_id=session_id,
            question=body.question,
            request_ip=client_ip,
            user_agent=user_agent,
            retrieval_count=len(chunks),
            status="SUCCESS",
        )

        # 5. 统一成功响应
        logger.info(
            "用户 %s 同步问答完成: session_id=%s, retrieval_count=%d, answer_len=%d",
            username, session_id, len(chunks), len(answer),
        )

        return success_response(
            data=ChatResponse(
                answer=answer,
                session_id=session_id,
                sources=_build_sources(chunks),
                retrieval_count=len(chunks),
            ).model_dump()
        )

    except Exception as chat_exc:
        logger.error(
            "用户 %s 同步问答异常: session_id=%s, question=%s..., 原因: %s",
            username, session_id, (body.question or "")[:100], str(chat_exc),
        )
        # 异常时也记录审计，不向客户端暴露底层报错信息
        _record_audit(
            current_user=current_user,
            session_id=session_id,
            question=body.question,
            request_ip=client_ip,
            user_agent=user_agent,
            status="FAILURE",
        )
        return error_response(
            code=3001,
            message="问答处理异常，请稍后重试",
            status_code=500,
        )


@router.get(
    "/stream",
    response_model=None,
    summary="SSE 流式问答",
    description="基于知识库检索增强（RAG）的流式问答，以 Server-Sent Events 逐 token 推送答案。",
)
async def chat_stream(
    request: Request,
    query: StreamQuery = Depends(),
    current_user: dict = Depends(get_current_user),
    _rl: bool = Depends(require_rate_limit("chat", limit=10, label="问答")),
):
    """
    GET /api/chat/stream — SSE 流式问答（完整 RAG 链路）

    处理流程:
        1. 合并请求参数与全局配置，解析生效的 RAG 参数
        2. 获取或创建 session_id
        3. 复用同步接口检索逻辑：VectorService 语义检索（适配 top_k 与 similarity_threshold），推送 retrieval 事件
        4. 组装动态提示词后调用 ChatDeepSeek astream（适配 temperature）逐 token 推送
        5. 推送 final 事件（完整答案 + 会话信息 + 引用来源）与 done 结束标记
        6. 流式输出完成后异步记录审计日志（线程池执行，不阻塞内容传输）

    SSE 事件类型:
        - event: "retrieval" → 知识库检索完成（含命中片段数与来源摘要）
        - event: "token"     → LLM 逐 token 输出
        - event: "final"     → 最终完整答案 { answer, session_id, sources }
        - event: "sources"   → 溯源来源列表（含完整片段内容，供前端溯源展示）
        - event: "done"      → 流传输结束标记 data: [DONE]
        - event: "error"     → 异常终止

    Permissions:
        需要登录（user 及以上角色）

    Args:
        query:        StreamQuery — 包含 question / session_id / 可选配置覆盖
        current_user: 当前登录用户身份信息

    Returns:
        StreamingResponse(text/event-stream) — SSE 事件流
    """

    # ---- 合并请求参数与全局配置（在生成器外部解析，避免闭包引用问题） ----
    cfg = _resolve_config(
        top_k=query.top_k,
        similarity_threshold=query.similarity_threshold,
        temperature=query.temperature,
        system_prompt=query.system_prompt,
    )

    async def _event_generator() -> AsyncGenerator[str, None]:
        """
        SSE 事件流生成器

        依次执行检索 → 生成 → 溯源三个阶段，将检索结果、LLM token 输出、
        来源列表格式化为 SSE 标准格式逐条 yield 输出。
        """
        sid = query.session_id or str(uuid.uuid4())
        username = current_user.get("username", "")

        # 提取请求来源信息（用于审计留痕）
        client_ip = request.client.host if request.client else ""
        user_agent = request.headers.get("user-agent", "")

        logger.info(
            "用户 %s 发起流式问答: session_id=%s, question=%s..., top_k=%d, threshold=%.2f, temperature=%.2f",
            username, sid, (query.question or "")[:100],
            cfg["top_k"], cfg["similarity_threshold"], cfg["temperature"],
        )

        try:
            # ---- 0. 查询改写：优化检索表述，提升召回质量 ----
            #      StreamQuery 不含 chat_history，改写时无历史上下文
            #      异常时自动降级返回原问句，不影响流式问答主流程
            rewritten_question = await query_rewrite(
                original_question=query.question,
                chat_history=None,
            )

            # 兜底校验：禁止空字符串传入检索环节
            if not rewritten_question or not rewritten_question.strip():
                logger.warning(
                    "查询改写结果为空，降级使用原问句进行检索: user=%s", username
                )
                rewritten_question = query.question

            # ---- 1. 知识库语义检索（使用改写后的问句） ----
            chunks = await asyncio.to_thread(
                _retrieve_chunks_with_metadata,
                rewritten_question,
                top_k=cfg["top_k"],
                similarity_threshold=cfg["similarity_threshold"],
                user_role=current_user.get("role", ""),
                user_id=current_user.get("user_id", ""),
                username=username,
            )
            sources = _build_sources(chunks)

            yield "event: retrieval\n"
            yield (
                "data: "
                + json.dumps(
                    {"retrieval_count": len(chunks), "sources": sources},
                    ensure_ascii=False,
                )
                + "\n\n"
            )

            # ---- 2. 组装动态提示词并流式调用大模型 ----
            prompt_template = _build_prompt_template(cfg["system_prompt"])
            messages = prompt_template.format_messages(
                context=_format_context(chunks),
                chat_history=[],
                question=query.question,
            )

            answer_parts: list[str] = []
            llm = _create_llm(cfg["temperature"])
            async for chunk in llm.astream(messages):
                token = chunk.content
                if not isinstance(token, str):
                    token = str(token)
                if not token:
                    continue
                answer_parts.append(token)
                yield "event: token\n"
                yield (
                    "data: "
                    + json.dumps({"token": token}, ensure_ascii=False)
                    + "\n\n"
                )

            # ---- 3. 推送最终完整答案 ----
            yield "event: final\n"
            yield (
                "data: "
                + json.dumps(
                    {
                        "answer": "".join(answer_parts),
                        "session_id": sid,
                        "sources": sources,
                    },
                    ensure_ascii=False,
                )
                + "\n\n"
            )

            # ---- 4. 推送溯源来源列表（完整片段内容，供前端溯源展示） ----
            yield "event: sources\n"
            yield (
                "data: "
                + json.dumps(
                    {
                        "sources": [
                            {
                                "index": i + 1,
                                "doc_id": chunk.get("doc_id", ""),
                                "filename": chunk.get("filename", ""),
                                "content": chunk.get("content", ""),
                            }
                            for i, chunk in enumerate(chunks)
                        ]
                    },
                    ensure_ascii=False,
                )
                + "\n\n"
            )

            # ---- 5. 输出流传输结束标记（适配前端 SSE 解析逻辑） ----
            yield "event: done\n"
            yield "data: [DONE]\n\n"

            # ---- 6. 流式输出完成后异步记录审计日志（不阻塞内容传输） ----
            await asyncio.to_thread(
                _record_audit,
                current_user=current_user,
                session_id=sid,
                question=query.question,
                request_ip=client_ip,
                user_agent=user_agent,
                retrieval_count=len(chunks),
                status="SUCCESS",
            )

        except asyncio.CancelledError:
            # 客户端断开连接，记录审计后静默终止
            logger.info(
                "用户 %s 流式问答客户端断开: session_id=%s",
                username, sid,
            )
            _record_audit(
                current_user=current_user,
                session_id=sid,
                question=query.question,
                request_ip=client_ip,
                user_agent=user_agent,
                status="CANCELLED",
            )
            return

        except Exception as stream_exc:
            # RAG 链路异常：输出标准错误事件，不暴露底层报错信息
            logger.error(
                "用户 %s 流式问答异常: session_id=%s, question=%s..., 原因: %s",
                username, sid, (query.question or "")[:100], str(stream_exc),
            )
            _record_audit(
                current_user=current_user,
                session_id=sid,
                question=query.question,
                request_ip=client_ip,
                user_agent=user_agent,
                status="FAILURE",
            )
            yield "event: error\n"
            yield (
                "data: "
                + json.dumps(
                    {"error": "问答处理异常，请稍后重试"}, ensure_ascii=False
                )
                + "\n\n"
            )

    return StreamingResponse(
        _event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",  # 禁用 Nginx 缓冲
        },
    )
