"""
Enterprise Knowledge Agent — FastAPI 后端入口
"""

import json
import logging

from fastapi import FastAPI, Request, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from dotenv import load_dotenv

from app.common.response import error_response, success

# 加载环境变量
load_dotenv()

# 配置全局日志格式：时间、模块、级别、消息
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)

# ---------------------------------------------------------------------------
# 路由模块导入
# ---------------------------------------------------------------------------
from app.api.auth import router as auth_router              # 身份认证路由
from app.api.knowledge import router as knowledge_router    # 知识库管理路由
from app.api.chat import router as chat_router              # 智能问答路由
from app.api.audit import router as audit_router            # 操作审计路由
from app.api.config import router as config_router        # RAG 动态配置路由
from app.api.feedback import router as feedback_router     # 问答反馈路由


# ---------------------------------------------------------------------------
# 预留模块导入位置（后续启用）
# from app.rag     import router as rag_router      # RAG 检索增强
# from app.agent   import router as agent_router    # Agent 智能体
# ---------------------------------------------------------------------------

app = FastAPI(
    title="Enterprise Knowledge Agent",
    version="0.1.0",
    description="""企业知识库智能问答系统 — 基于 RAG（检索增强生成）架构。

## 功能模块

| 分组 | 说明 |
|------|------|
| **登录** | 账号认证、JWT 令牌签发、用户信息查询 |
| **知识库** | 文档上传解析入库、列表查询、详情查看、单个/批量删除 |
| **问答** | 基于知识库检索增强的同步/流式问答、RAG 运行时配置管理 |
| **审计** | 操作审计日志的分页条件查询（仅限管理员） |

## 认证方式

除登录接口外，所有 `/api` 前缀接口需在请求头携带 JWT 令牌：
```
Authorization: Bearer <access_token>
```

## 统一响应格式

```json
{ "code": 200, "message": "success", "data": { ... } }
```
""",
    openapi_tags=[
        {
            "name": "登录",
            "description": "账号认证与用户身份管理 — 登录获取 JWT 令牌、查询当前用户信息。",
        },
        {
            "name": "知识库",
            "description": "知识库文档全生命周期管理 — 上传解析入库、分页列表查询、详情查看、单个/批量删除。",
        },
        {
            "name": "问答",
            "description": "基于 RAG 的智能问答 — 同步问答、SSE 流式问答、RAG 运行时参数动态配置。",
        },
        {
            "name": "审计",
            "description": "操作审计日志查询 — 按用户、操作类型、资源类型、时间范围等多维度组合筛选，仅限管理员访问。",
        },
        {
            "name": "反馈",
            "description": "问答反馈 — 用户对问答结果提交正向/负向反馈，用于持续优化问答质量。",
        },
        {
            "name": "系统",
            "description": "系统基础设施接口 — 健康检查、监控探针。",
        },
    ],
)

# ---------------------------------------------------------------------------
# CORS 跨域中间件
# ---------------------------------------------------------------------------
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------------------------------------------------------------------------
# 全局异常处理器
# ---------------------------------------------------------------------------

# 需要以 SSE 流式格式返回错误的接口路径列表
_SSE_STREAM_PATHS = frozenset({"/api/chat/stream"})


def _sse_error_stream(message: str) -> StreamingResponse:
    """
    生成仅包含 error + done 事件的 SSE 错误流

    用于流式接口在鉴权/限流等前置校验失败时，仍以 text/event-stream
    格式返回错误，确保前端 SSE 解析器能够正确解析错误信息。
    """
    error_body = json.dumps({"error": message}, ensure_ascii=False)

    async def _gen():
        yield f"event: error\ndata: {error_body}\n\n"
        yield "event: done\ndata: [DONE]\n\n"

    return StreamingResponse(
        _gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    """捕获 HTTPException，流式接口返回 SSE 错误流，普通接口返回统一 JSON 格式"""
    # 流式 SSE 接口：返回 SSE 错误事件流，保持格式一致性
    if request.url.path in _SSE_STREAM_PATHS:
        return _sse_error_stream(str(exc.detail))

    return error_response(
        code=exc.status_code,
        message=str(exc.detail),
        status_code=exc.status_code,
    )


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """捕获所有未处理的异常，流式接口返回 SSE 错误流，普通接口返回统一 JSON 格式"""
    if request.url.path in _SSE_STREAM_PATHS:
        return _sse_error_stream("服务器内部错误，请稍后重试")

    return error_response(
        code=500,
        message="服务器内部错误，请稍后重试",
        status_code=500,
    )


# ---------------------------------------------------------------------------
# 路由注册 — 统一 /api 前缀
# ---------------------------------------------------------------------------
app.include_router(auth_router,      prefix="/api", tags=["登录"])
app.include_router(knowledge_router,  prefix="/api", tags=["知识库"])
app.include_router(chat_router,      prefix="/api", tags=["问答"])
app.include_router(config_router,   prefix="/api", tags=["问答"])
app.include_router(audit_router,     prefix="/api", tags=["审计"])
app.include_router(feedback_router,  prefix="/api", tags=["反馈"])

# ---------------------------------------------------------------------------
# 预留路由注册（后续启用）
# app.include_router(rag_router,   prefix="/api", tags=["RAG"])
# app.include_router(agent_router, prefix="/api", tags=["Agent"])
# ---------------------------------------------------------------------------


@app.get(
    "/health",
    tags=["系统"],
    summary="服务健康检查",
    description="返回服务运行状态，用于健康探针与监控。无需认证。",
)
def health_check():
    """基础健康检查接口"""
    return success(data={"status": "ok", "service": "Enterprise Knowledge Agent"})
