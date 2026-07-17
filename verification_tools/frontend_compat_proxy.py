# -*- coding: utf-8 -*-
"""
前端路径兼容反向代理（联调验证辅助工具，非业务代码）

背景: 前端 API 层与后端路由存在契约不一致（禁止修改业务代码）:
    - auth.ts     请求 /api/auth/*          → 后端 /api/auth/*          (一致)
    - knowledge.ts 请求 /knowledge/*         → 后端 /api/knowledge/*     (缺前缀)
    - chat.ts     同步问答请求 /chat         → 后端 /api/chat/chat       (路径不符)
    - chat.ts     SSE 请求 /api/chat/stream  → 后端 /api/chat/chat/stream (路径不符)
    - audit.ts    请求 /audit/logs           → 后端 /api/audit/logs      (缺前缀)

方案: 本代理监听 8000 端口（前端 VITE_API_BASE_URL 与 vite proxy 指向处），
按上述规则重写路径后转发至 127.0.0.1:8001 的 uvicorn 后端。
支持 multipart 上传与 SSE 流式响应的透传。

用法: uvicorn frontend_compat_proxy:app --host 0.0.0.0 --port 8000
"""

import httpx
from starlette.applications import Starlette
from starlette.background import BackgroundTask
from starlette.requests import Request
from starlette.responses import StreamingResponse
from starlette.routing import Route

BACKEND = "http://127.0.0.1:8001"

_client = httpx.AsyncClient(base_url=BACKEND, timeout=httpx.Timeout(300.0))


def _rewrite_path(path: str) -> str:
    """将前端请求路径重写为后端实际路由路径"""
    # SSE 流式问答: /api/chat/stream → /api/chat/chat/stream
    if path == "/api/chat/stream":
        return "/api/chat/chat/stream"
    # 同步问答: /chat → /api/chat/chat
    if path == "/chat":
        return "/api/chat/chat"
    # 已带 /api 前缀（auth 及 vite 代理流量）: 原样透传
    if path.startswith("/api/") or path in ("/health", "/docs", "/openapi.json"):
        return path
    # knowledge / audit / chat 子路径: 补 /api 前缀
    if path.startswith(("/knowledge/", "/audit/", "/chat/")):
        return "/api" + path
    return path


async def proxy(request: Request):
    path = _rewrite_path(request.url.path)
    url = httpx.URL(path=path, query=request.url.query.encode("utf-8"))

    # 剔除 hop-by-hop 头，保留业务头（Authorization / Content-Type 等）
    headers = {
        k: v for k, v in request.headers.items()
        if k.lower() not in ("host", "content-length", "connection")
    }

    upstream = _client.build_request(
        request.method, url, headers=headers, content=request.stream()
    )
    resp = await _client.send(upstream, stream=True)

    resp_headers = {
        k: v for k, v in resp.headers.items()
        if k.lower() not in ("content-length", "transfer-encoding", "connection")
    }
    return StreamingResponse(
        resp.aiter_raw(),
        status_code=resp.status_code,
        headers=resp_headers,
        background=BackgroundTask(resp.aclose),
    )


app = Starlette(routes=[
    Route("/{path:path}", proxy,
          methods=["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS", "HEAD"]),
])
