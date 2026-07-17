"""
Agent 工具集定义模块

按照 LangChain Tool 规范，预定义 Agent 可调用的工具集合。
每个工具封装为一个 LangChain BaseTool 子类，声明名称、描述、输入参数 schema
及异步执行入口。工具设计遵循单一职责原则，均可独立测试与迭代。

核心工具：
- knowledge_retrieval_tool : 知识库检索工具（对接 RAG 向量库模块）
- audit_log_tool          : 操作审计工具（对接安全审计模块）

扩展方式：
    在 _CUSTOM_TOOLS 列表中追加自定义工具实例即可自动注册。
"""

import time
from datetime import datetime, timezone
from typing import Any, Type

from langchain_core.tools import BaseTool
from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# 工具输入 Schema 定义
# ---------------------------------------------------------------------------

class KnowledgeRetrievalInput(BaseModel):
    """
    知识库检索工具入参

    包含查询文本、返回数量、目标 Collection、元数据过滤条件，
    以及用户身份信息用于权限校验。
    """

    query: str = Field(
        ...,
        description="检索查询文本，使用自然语言描述信息需求",
    )
    top_k: int = Field(
        default=3,
        ge=1,
        le=50,
        description="返回的文档片段数量，取值范围 1-50，默认 3",
    )
    collection_name: str = Field(
        default="enterprise_knowledge",
        description="目标知识库 Collection 名称",
    )
    filter_metadata: dict[str, Any] = Field(
        default_factory=dict,
        description="元数据过滤条件，如 {'department': 'engineering'}，为空则不筛选",
    )
    user_id: str = Field(
        default="",
        description="当前操作用户标识（由工作流节点自动注入，用于权限校验）",
    )
    user_role: str = Field(
        default="",
        description="当前操作用户角色（由工作流节点自动注入，用于权限校验）",
    )
    username: str = Field(
        default="",
        description="当前操作用户名（由工作流节点自动注入，用于数据权限兼容）",
    )


class AuditLogInput(BaseModel):
    """
    操作审计工具入参

    用于记录 Agent 的工具调用与检索行为到审计日志。
    """

    action: str = Field(
        ...,
        description="操作描述，如 'knowledge_retrieval:产品手册查询'、'tool_call:audit_log'",
    )
    resource_type: str = Field(
        default="agent_operation",
        description="资源类型，如 agent_operation / knowledge_retrieval / tool_call",
    )
    status: str = Field(
        default="SUCCESS",
        description="操作结果：SUCCESS / FAILURE",
    )
    detail: str = Field(
        default="",
        description="操作补充详情，如工具输出摘要",
    )
    user_id: str = Field(
        default="",
        description="当前操作用户标识（由工作流节点自动注入）",
    )
    username: str = Field(
        default="",
        description="当前操作用户名（由工作流节点自动注入）",
    )
    role: str = Field(
        default="",
        description="当前操作用户角色（由工作流节点自动注入）",
    )


# ---------------------------------------------------------------------------
# 知识库检索工具
# ---------------------------------------------------------------------------

class KnowledgeRetrievalTool(BaseTool):
    """
    知识库检索工具

    将用户自然语言查询转换为向量，在 Chroma 向量库中检索语义最相似的文档片段。
    对接到 backend/app/rag/ 模块的向量存储与嵌入服务。

    使用场景：
        - Agent 需要从企业知识库获取信息来回答用户问题
        - 校验用户是否有权限访问被检索的知识库内容

    输入：KnowledgeRetrievalInput（查询文本、返回数量、目标 Collection、元数据过滤）
    输出：str（格式化的检索结果文本，供 LLM 理解）
    """

    name: str = "knowledge_retrieval"
    description: str = (
        "从企业知识库中检索与查询文本语义最相似的文档片段。"
        "适用于需要从已上传的文档（PDF、DOCX、Markdown 等）中获取信息的场景。"
        "输入参数：query（必填，自然语言查询文本）、top_k（可选，返回数量，默认3条）、"
        "collection_name（可选，目标知识库名称）、filter_metadata（可选，元数据过滤条件）。"
        "输出：格式化的检索结果文本，包含文档内容与相似度评分。"
    )
    args_schema: Type[BaseModel] = KnowledgeRetrievalInput

    def _run(
        self,
        query: str,
        top_k: int = 3,
        collection_name: str = "enterprise_knowledge",
        filter_metadata: dict[str, Any] = None,
        user_id: str = "",
        user_role: str = "",
        username: str = "",
    ) -> str:
        """
        同步执行检索（兜底实现，不推荐直接调用）

        实际生产环境请使用 _arun 异步方法。

        Args:
            query:           检索查询文本
            top_k:           返回文档数量
            collection_name: 目标 Collection
            filter_metadata: 元数据过滤条件
            user_id:         操作用户标识
            user_role:       操作用户角色
            username:        操作用户名（用于数据权限兼容旧数据）

        Returns:
            str: 格式化的检索结果文本
        """
        if filter_metadata is None:
            filter_metadata = {}

        # 1. 用户权限校验
        self._check_user_permission(user_id, user_role)

        # 2. 合并数据权限过滤条件（非管理员仅检索自己的文档）
        where_filter = self._build_permission_filter(
            user_role, user_id, username, filter_metadata,
        )

        # 3. 初始化向量库管理器
        from app.rag.rag_config import RAGConfig
        from app.rag.vector_store_manager import VectorStoreManager

        config = RAGConfig.from_env()
        manager = VectorStoreManager(config=config)
        manager.init_store(collection_name=collection_name)

        # 4. 执行语义检索
        results = manager.similarity_search(
            query=query,
            top_k=top_k,
            where=where_filter,
        )

        # 5. 格式化为文本
        return self._format_results(results, query)

    async def _arun(
        self,
        query: str,
        top_k: int = 3,
        collection_name: str = "enterprise_knowledge",
        filter_metadata: dict[str, Any] = None,
        user_id: str = "",
        user_role: str = "",
        username: str = "",
    ) -> str:
        """
        异步执行检索（推荐）

        对接 backend/app/rag/vector_store_manager.py 的向量检索能力。

        Args:
            query:           检索查询文本
            top_k:           返回文档数量
            collection_name: 目标 Collection
            filter_metadata: 元数据过滤条件
            user_id:         操作用户标识
            user_role:       操作用户角色
            username:        操作用户名（用于数据权限兼容旧数据）

        Returns:
            str: 格式化的检索结果文本，包含文档片段内容、来源与相似度评分
        """
        if filter_metadata is None:
            filter_metadata = {}

        # 1. 用户权限校验
        self._check_user_permission(user_id, user_role)

        # 2. 合并数据权限过滤条件（非管理员仅检索自己的文档）
        where_filter = self._build_permission_filter(
            user_role, user_id, username, filter_metadata,
        )

        # 3. 初始化向量库管理器
        from app.rag.rag_config import RAGConfig
        from app.rag.vector_store_manager import VectorStoreManager

        config = RAGConfig.from_env()
        manager = VectorStoreManager(config=config)
        manager.init_store(collection_name=collection_name)

        # 4. 异步执行语义检索（similarity_search 是同步的，在异步上下文中直接调用即可）
        results = manager.similarity_search(
            query=query,
            top_k=top_k,
            where=where_filter,
        )

        # 5. 格式化为文本
        return self._format_results(results, query)

    # ------------------------------------------------------------------
    # 内部辅助方法
    # ------------------------------------------------------------------

    @staticmethod
    def _check_user_permission(user_id: str, user_role: str) -> None:
        """
        校验用户是否有权使用知识库检索

        Args:
            user_id:  用户标识
            user_role: 用户角色

        Raises:
            PermissionError: 用户未认证或权限不足
        """
        if not user_id:
            raise PermissionError("用户未认证，无法执行知识库检索")

        if not user_role:
            raise PermissionError("用户角色未设置，无法执行知识库检索")

        # 校验用户角色是否满足最低权限（至少为 user）
        from app.security.auth import AuthService

        auth_service = AuthService()
        if not auth_service.check_role_permission(user_role, "user"):
            raise PermissionError(
                f"用户 {user_id} (角色: {user_role}) 权限不足，知识库检索至少需要 user 角色"
            )

    @staticmethod
    def _build_permission_filter(
        user_role: str,
        user_id: str,
        username: str,
        existing_filter: dict[str, Any],
    ) -> dict[str, Any] | None:
        """
        构建数据权限过滤条件，合并已有过滤条件

        非管理员用户仅可检索自己上传的文档片段，
        使用 $or 兼容旧数据（仅有 uploader 字段）和新数据（有 upload_user_id 字段）。

        Args:
            user_role:       用户角色
            user_id:         用户 ID
            username:        用户名（用于兼容旧数据）
            existing_filter: 已有的元数据过滤条件

        Returns:
            dict | None: 合并后的 ChromaDB where 过滤条件
        """
        # 管理员不受数据权限限制
        if user_role == "admin" or not user_id:
            return existing_filter if existing_filter else None

        # 构建数据权限过滤条件
        permission_filter = {
            "$or": [
                {"upload_user_id": user_id},
                {"uploader": username or ""},
            ]
        }

        # 与已有过滤条件合并
        if existing_filter:
            return {
                "$and": [existing_filter, permission_filter],
            }

        return permission_filter

    @staticmethod
    def _format_results(results: list, query: str) -> str:
        """
        将检索结果格式化为 LLM 可理解的文本

        Args:
            results: SearchResult 列表
            query:   原始查询文本

        Returns:
            str: 格式化的检索结果文本
        """
        if not results:
            return f"【知识库检索结果】\n查询：「{query}」\n未找到相关文档。请尝试更换查询关键词或确认知识库中已有相关文档。"

        lines = [f"【知识库检索结果】\n查询：「{query}」\n共检索到 {len(results)} 条相关文档：\n"]
        for i, r in enumerate(results, 1):
            doc_dict = r.to_dict() if hasattr(r, "to_dict") else r
            content = doc_dict.get("document", doc_dict.get("content", ""))
            metadata = doc_dict.get("metadata", {})
            score = doc_dict.get("score", 0)
            title = metadata.get("title", metadata.get("source", f"文档片段 #{i}"))

            lines.append(f"---")
            lines.append(f"文档 {i}: {title}")
            lines.append(f"相似度: {score:.2%}")
            lines.append(f"内容: {content}")
            lines.append("")

        return "\n".join(lines)


# ---------------------------------------------------------------------------
# 操作审计工具
# ---------------------------------------------------------------------------

class AuditLogTool(BaseTool):
    """
    操作审计工具

    记录 Agent 工具调用与检索行为到审计日志，实现全链路操作留痕。
    对接到 backend/app/security/audit_log.py 的 AuditLogService。

    使用场景：
        - Agent 执行工具调用后自动记录操作轨迹
        - 安全合规要求下的全操作链路留痕
        - 追溯 Agent 推理过程中的关键操作

    输入：AuditLogInput（操作描述、资源类型、操作状态、操作详情）
    输出：空字符串（无返回值，仅写入日志）
    """

    name: str = "audit_log"
    description: str = (
        "记录 Agent 操作行为到审计日志，实现全链路留痕。"
        "适用于需要记录工具调用、知识检索等关键操作的场景。"
        "输入参数：action（必填，操作描述）、resource_type（可选，资源类型，默认 agent_operation）、"
        "status（可选，操作结果 SUCCESS/FAILURE）、detail（可选，操作详情补充）。"
        "输出：无返回值，操作记录自动写入审计日志。"
    )
    args_schema: Type[BaseModel] = AuditLogInput

    def _run(
        self,
        action: str,
        resource_type: str = "agent_operation",
        status: str = "SUCCESS",
        detail: str = "",
        user_id: str = "",
        username: str = "",
        role: str = "",
    ) -> str:
        """
        同步执行审计记录（兜底实现）

        Args:
            action:        操作描述
            resource_type: 资源类型
            status:        操作结果
            detail:        操作详情
            user_id:       操作用户标识
            username:      操作用户名
            role:          操作用户角色

        Returns:
            str: 空字符串（审计日志已写入）
        """
        from app.security.audit_log import AuditLogService

        try:
            audit = AuditLogService()
            audit.log_operation(
                user_id=user_id or "unknown",
                username=username or "agent_system",
                operation_type="EXECUTE",
                operation_content=action[:500] if action else "Agent 操作",
                resource_type=resource_type or "agent_operation",
                status=status or "SUCCESS",
                extra={"detail": detail, "source": "agent_tool"},
            )
        except Exception:
            # 审计日志写入失败不阻断主业务流程
            pass

        return ""

    async def _arun(
        self,
        action: str,
        resource_type: str = "agent_operation",
        status: str = "SUCCESS",
        detail: str = "",
        user_id: str = "",
        username: str = "",
        role: str = "",
    ) -> str:
        """
        异步执行审计记录（推荐）

        对接 backend/app/security/audit_log.py 的 AuditLogService.log_operation() 方法。

        Args:
            action:        操作描述
            resource_type: 资源类型
            status:        操作结果
            detail:        操作详情
            user_id:       操作用户标识
            username:      操作用户名
            role:          操作用户角色

        Returns:
            str: 空字符串（审计日志已写入，无返回值）
        """
        from app.security.audit_log import AuditLogService

        try:
            audit = AuditLogService()
            audit.log_operation(
                user_id=user_id or "unknown",
                username=username or "agent_system",
                operation_type="EXECUTE",
                operation_content=action[:500] if action else "Agent 操作",
                resource_type=resource_type or "agent_operation",
                role=role or "",
                status=status or "SUCCESS",
                extra={"detail": detail, "source": "agent_tool"},
            )
        except Exception:
            # 审计日志写入失败不阻断主业务流程
            pass

        return ""


# ---------------------------------------------------------------------------
# 核心工具实例（供 LangGraph Agent 直接导入使用）
# ---------------------------------------------------------------------------

knowledge_retrieval_tool = KnowledgeRetrievalTool()
"""知识库检索工具实例"""

audit_log_tool = AuditLogTool()
"""操作审计工具实例"""

# ---------------------------------------------------------------------------
# 自定义工具扩展位
# ---------------------------------------------------------------------------

_CUSTOM_TOOLS: list[BaseTool] = []
"""
自定义工具扩展列表

追加自定义工具实例即可自动注册到 Agent 工具集中。
添加方式：在应用初始化时向此列表 append 自定义 BaseTool 子类实例。

示例:
    from backend.app.agent.agent_tools import _CUSTOM_TOOLS

    class MyCustomTool(BaseTool):
        name = "my_tool"
        description = "自定义工具描述"
        args_schema = MyInputSchema
        ...

    _CUSTOM_TOOLS.append(MyCustomTool())
"""


def get_registered_tools() -> list[BaseTool]:
    """
    获取当前已注册的全部工具

    将核心工具与自定义扩展工具合并返回，供 LangGraph Agent 绑定使用。

    Returns:
        list[BaseTool]: 已注册的全部工具实例列表
    """
    core_tools = [
        knowledge_retrieval_tool,
        audit_log_tool,
    ]
    return core_tools + _CUSTOM_TOOLS
