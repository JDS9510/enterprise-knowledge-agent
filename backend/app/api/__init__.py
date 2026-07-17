"""
api — 业务路由模块

统一存放所有业务路由模块，每个模块独立管理一类业务域的路由定义。
通过 main.py 统一注册到 FastAPI 应用实例。

模块分组（与 Swagger 文档 openapi_tags 对齐）:
  - auth.py       → 登录（身份认证与用户信息）
  - knowledge.py  → 知识库（文档上传、列表、详情、删除）
  - chat.py       → 问答（同步问答、SSE 流式问答）
  - config.py     → 问答（RAG 运行时配置管理）
  - audit.py      → 审计（操作日志分页条件查询）
  - config_state.py → RAG 配置内存级状态管理（非路由模块）
"""

from . import audit, auth, chat, config, feedback, knowledge

__all__ = ["auth", "knowledge", "chat", "config", "audit", "feedback"]
