"""
Agent 全局状态定义模块

基于 Pydantic BaseModel 重定义 AgentState 类，适配 LangGraph 工作流状态传递规范。
保留原有全部字段，补充字段类型校验。

LangGraph 状态更新规则：
- 节点函数接收 state 并返回局部更新 dict
- LangGraph 自动按字段合并（reducer 策略）
- messages 字段使用 add_messages reducer 实现追加语义
"""

from typing import Annotated, Any, Optional, Sequence

from langgraph.graph import add_messages
from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# 用户身份信息
# ---------------------------------------------------------------------------

class UserInfo(BaseModel):
    """
    用户身份信息

    来自上游认证中间件，注入 AgentState 供各节点做权限判定与审计留痕。
    """

    user_id: str = ""
    """用户唯一标识"""

    username: str = ""
    """用户名（便于日志人工查阅）"""

    role: str = ""
    """用户角色（admin / editor / viewer）"""

    permissions: list[str] = Field(default_factory=list)
    """用户拥有的权限码列表，如 ["doc:read", "doc:upload", "kb:manage"]"""

    department: str = ""
    """部门信息（用于数据隔离与审计分组）"""

    def is_authenticated(self) -> bool:
        """是否已认证"""
        return bool(self.user_id)

    def has_permission(self, permission: str) -> bool:
        """
        检查是否拥有指定权限

        Args:
            permission: 权限码，如 "doc:read"

        Returns:
            bool: 是否拥有该权限
        """
        return permission in self.permissions

    def to_dict(self) -> dict[str, Any]:
        """
        转换为字典（兼容旧版 dict 消费方）

        Returns:
            dict[str, Any]: 用户信息字典
        """
        return {
            "user_id": self.user_id,
            "username": self.username,
            "role": self.role,
            "permissions": self.permissions,
            "department": self.department,
        }


# ---------------------------------------------------------------------------
# 工具调用记录
# ---------------------------------------------------------------------------

class ToolCallRecord(BaseModel):
    """
    单次工具调用记录

    记录工具名称、输入参数、输出结果与执行耗时，用于审计追溯与调试。
    """

    tool_name: str = ""
    """工具名称"""

    tool_input: dict[str, Any] = Field(default_factory=dict)
    """工具输入参数"""

    tool_output: Any = None
    """工具输出结果"""

    status: str = "PENDING"
    """执行状态：PENDING / SUCCESS / FAILURE"""

    error_message: str = ""
    """失败时的错误信息"""

    duration_ms: int = 0
    """执行耗时（毫秒）"""

    timestamp: str = ""
    """调用时间戳（ISO 格式）"""


# ---------------------------------------------------------------------------
# Agent 全局状态
# ---------------------------------------------------------------------------

class AgentState(BaseModel):
    """
    Agent 全局状态

    基于 Pydantic BaseModel 定义，作为 LangGraph StateGraph 的全局状态对象，
    在工作流所有节点间传递。messages 字段使用 LangGraph add_messages reducer
    实现消息追加而非覆盖。

    使用方式:
        state = AgentState(
            user_input="请帮我检索知识库中的产品手册",
            user_info=UserInfo(user_id="u1", username="admin", role="admin"),
        )

        # 在 LangGraph 节点中：
        def some_node(state: AgentState) -> dict:
            user_input = state.user_input
            # ... 业务逻辑 ...
            return {"retrieval_results": [...], "tool_calls": [...]}
    """

    # ------------------------------------------------------------------
    # 对话消息（LangGraph 内置 reducer）
    # ------------------------------------------------------------------
    messages: Annotated[list[Any], add_messages] = Field(
        default_factory=list,
        description="对话消息列表，使用 add_messages reducer 实现追加语义",
    )

    # ------------------------------------------------------------------
    # 用户输入
    # ------------------------------------------------------------------
    user_input: str = Field(
        default="",
        description="当前轮次的用户原始输入文本",
    )

    # ------------------------------------------------------------------
    # 对话历史
    # ------------------------------------------------------------------
    chat_history: list[dict[str, Any]] = Field(
        default_factory=list,
        description=(
            "多轮对话历史记录，存储格式: "
            '[{"role": "user/assistant", "content": "..."}, ...]'
        ),
    )

    # ------------------------------------------------------------------
    # 工具调用记录
    # ------------------------------------------------------------------
    tool_calls: list[ToolCallRecord] = Field(
        default_factory=list,
        description="当前轮次产生的工具调用轨迹，按执行顺序排列",
    )

    # ------------------------------------------------------------------
    # 检索结果
    # ------------------------------------------------------------------
    retrieval_results: list[dict[str, Any]] = Field(
        default_factory=list,
        description=(
            "RAG 知识库检索结果，存储格式: "
            '[{"doc_id": "doc_001", "title": "...", "content": "...", "score": 0.92, "metadata": {...}}, ...]'
        ),
    )

    # ------------------------------------------------------------------
    # 最终输出
    # ------------------------------------------------------------------
    final_answer: str = Field(
        default="",
        description="Agent 本轮对话的最终生成答案",
    )

    # ------------------------------------------------------------------
    # 用户身份信息
    # ------------------------------------------------------------------
    user_info: UserInfo = Field(
        default_factory=UserInfo,
        description="当前操作用户的身份信息，由上游认证中间件注入",
    )

    # ------------------------------------------------------------------
    # 工作流控制
    # ------------------------------------------------------------------
    is_finished: bool = Field(
        default=False,
        description="推理循环终止标记，True 时结束循环进入答案生成",
    )

    iteration_count: int = Field(
        default=0,
        description="当前 ReAct 循环迭代次数（用于防止无限循环）",
    )

    max_iterations: int = Field(
        default=3,
        description="最大允许迭代次数（超过则强制终止）",
    )

    termination_reason: str = Field(
        default="",
        description="循环终止原因：answer_generated / max_iterations / error",
    )

    # ------------------------------------------------------------------
    # 权限校验
    # ------------------------------------------------------------------
    permission_check_result: dict[str, Any] = Field(
        default_factory=dict,
        description=(
            "权限校验结果缓存，存储格式: "
            '{"passed": True, "denied_permissions": [], "checked_at": "..."}'
        ),
    )

    # ------------------------------------------------------------------
    # 待执行的工具调用指令（由 reasoning_node 写入，tool_execution_node 消费）
    # ------------------------------------------------------------------
    pending_tool_calls: list[dict[str, Any]] = Field(
        default_factory=list,
        description=(
            "当前轮次推理节点输出的待执行工具调用指令，"
            '格式: [{"name": "knowledge_retrieval", "args": {...}}, ...]'
        ),
    )

    class Config:
        """Pydantic 配置：允许任意类型字段"""
        arbitrary_types_allowed = True
