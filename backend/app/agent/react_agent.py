"""
ReAct 工作流编排核心模块

基于 LangGraph 搭建标准 ReAct（Reasoning + Acting）推理循环，
实现「思考 → 工具调用 → 观测 → 生成答案」的闭环工作流。

工作流控制流（4 节点）：
    START → reasoning_node → tool_execution_node → loop_judge_node
                                                        │
                                    ┌─────────────────────┤
                                    ↓                     ↓
                            reasoning_node        result_generate_node
                            （继续循环）                 ↓
                                                      END

    1. reasoning_node:      LLM 分析用户输入，结合上下文判断是否需要调用工具，
                            输出推理结果与工具调用指令
    2. tool_execution_node: 解析推理节点的工具调用指令，按顺序执行对应工具，
                            将检索结果与审计记录更新到全局状态
    3. loop_judge_node:     判断是否已获取足够信息回答问题，满足则标记终止
                            进入答案生成，不满足则回到推理节点继续循环
    4. result_generate_node: 基于检索结果与对话历史，生成贴合知识库内容的最终答案

循环终止条件：
    - reasoning_node 判定无需工具调用且已有检索上下文 → 进入答案生成
    - 迭代次数超过 max_iterations（默认 3 次）→ 强制终止并以当前信息生成答案
    - 发生不可恢复错误 → 异常终止并返回错误信息

权限校验：
    内置在工具执行环节，knowledge_retrieval 工具调用前校验用户角色权限。
    所有工具调用自动触发审计留痕。
"""

import os
import time
import uuid
from datetime import datetime, timezone
from typing import Any, AsyncGenerator, Literal, Optional

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.graph import END, StateGraph

from .agent_state import AgentState, ToolCallRecord, UserInfo
from .agent_tools import get_registered_tools


# ---------------------------------------------------------------------------
# 默认系统提示词
# ---------------------------------------------------------------------------

DEFAULT_SYSTEM_PROMPT = """你是一个企业知识库智能助手，基于 ReAct（推理-行动）范式工作。

## 工作方式
对于用户的问题，你需要：
1. **思考**：分析用户问题，判断是否需要从知识库检索信息
2. **行动**：如需检索，调用 knowledge_retrieval 工具查询知识库
3. **观测**：根据检索结果判断信息是否充分
4. **回答**：基于检索到的知识库内容生成准确答案

## 核心规则
- 如果问题涉及企业文档、产品手册、公司制度、技术规范等知识库内容，**必须先调用 knowledge_retrieval 工具检索**
- 如果检索结果不充分，可以调整查询关键词再次检索
- 回答问题时，**必须基于检索到的知识库内容**，不得编造知识库中没有的信息
- **回答时必须标注信息来源编号**，格式为 [1]、[2] 等，对应检索到的文档编号
- 如果知识库中没有相关信息，请如实告知用户，明确回复"根据现有知识库内容，无法解答该问题。"
- 对于简单的问候或闲聊，可以直接回答，无需调用工具
- 调用 audit_log 工具记录关键操作过程

## 回答格式
- 引用知识库内容时，标注来源编号 [1]、[2]
- 答案应清晰、准确、简洁
"""

FINAL_ANSWER_PROMPT = """基于以下信息，生成最终答案。

## 对话历史
{chat_history}

## 检索到的知识库内容
{retrieval_results}

## 用户问题
{user_input}

## 回答要求
1. 严格基于上述知识库内容回答，不得编造
2. 如果知识库内容不足以回答问题，请如实说明
3. 引用具体文档时标注来源编号，格式为 [1]、[2] 等
4. 答案应清晰、结构化、完整

请生成最终答案："""


# ---------------------------------------------------------------------------
# ReActAgent — LangGraph ReAct 工作流编排器
# ---------------------------------------------------------------------------

class ReActAgent:
    """
    ReAct Agent 工作流编排器

    基于 LangGraph 构建标准 ReAct 推理循环，自动编排 LLM 推理、工具调用、
    循环判断与最终答案生成四个阶段的执行流程。

    使用方式:
        agent = ReActAgent(
            model_name="deepseek-chat",
            max_iterations=3,
            enable_audit=True,
        )
        compiled_graph = agent.compile()

        state = AgentState(
            user_input="请帮我搜索产品手册中关于安全规范的内容",
            user_info=UserInfo(user_id="u1", username="admin", role="admin"),
        )
        final_state = compiled_graph.invoke(state)
        answer = final_state["final_answer"]
    """

    # ------------------------------------------------------------------
    # 构造与配置
    # ------------------------------------------------------------------

    def __init__(
        self,
        model_name: str = "deepseek-chat",
        model_temperature: float = 0.0,
        max_iterations: int = 3,
        enable_audit: bool = True,
        enable_permission_check: bool = True,
        system_prompt: Optional[str] = None,
    ):
        """
        初始化 ReAct Agent

        Args:
            model_name:              LLM 模型名称（如 "deepseek-chat", "gpt-4"）
            model_temperature:       模型温度参数（0-2），推理场景建议 0
            max_iterations:          ReAct 循环最大迭代次数，默认 3
            enable_audit:            是否启用全链路审计留痕
            enable_permission_check: 是否启用用户权限前置校验
            system_prompt:           自定义系统提示词，None 则使用默认
        """
        self.model_name = model_name
        self.model_temperature = model_temperature
        self.max_iterations = max_iterations
        self.enable_audit = enable_audit
        self.enable_permission_check = enable_permission_check
        self.system_prompt = system_prompt or DEFAULT_SYSTEM_PROMPT

        # 工具集：从 agent_tools 模块加载已注册的全部工具
        self._tools = get_registered_tools()

        # 构建工具名称 → 实例的映射，方便按名称快速查找
        self._tool_map: dict[str, Any] = {t.name: t for t in self._tools}

        # ------------------------------------------------------------------
        # 以下属性在 compile() 后赋值
        # ------------------------------------------------------------------
        self._llm = None  # type: Any   # LangChain ChatModel 实例
        self._llm_with_tools = None  # type: Any  # 绑定了工具集的 LLM
        self._graph = None  # type: Optional[Any]  # 编译后的工作流图

    # ------------------------------------------------------------------
    # 属性
    # ------------------------------------------------------------------

    @property
    def tools(self) -> list:
        """当前绑定的工具列表"""
        return self._tools

    @property
    def compiled_graph(self):
        """编译后的 LangGraph 工作流（compile() 调用后可用）"""
        return self._graph

    # ------------------------------------------------------------------
    # LLM 初始化
    # ------------------------------------------------------------------

    def _init_llm(self):
        """
        初始化 LLM 实例并绑定工具集

        仅在首次 compile() 时调用一次，后续复用同一实例。
        使用 langchain_deepseek 的 ChatDeepSeek 作为推理引擎。
        """
        if self._llm is not None:
            return

        from langchain_deepseek import ChatDeepSeek

        api_key = os.getenv("DEEPSEEK_API_KEY", "")
        api_base = os.getenv("DEEPSEEK_API_BASE", "https://api.deepseek.com/v1")

        self._llm = ChatDeepSeek(
            model=self.model_name,
            temperature=self.model_temperature,
            api_key=api_key,
            api_base=api_base,
        )

        # 绑定工具集，使 LLM 可按需自动生成工具调用
        if self._tools:
            self._llm_with_tools = self._llm.bind_tools(self._tools)
        else:
            self._llm_with_tools = self._llm

    # ------------------------------------------------------------------
    # 权限校验入口
    # ------------------------------------------------------------------

    async def _check_permission(self, state: AgentState) -> dict[str, Any]:
        """
        权限前置校验

        在 reasoning_node 执行前调用，校验当前用户是否有权使用 Agent 服务。
        对接到 backend/app/security/auth.py 的认证鉴权模块。

        校验维度：
            1. 用户是否已认证（user_info.is_authenticated）
            2. 用户是否拥有 agent:invoke 权限（角色至少为 user）

        Args:
            state: Agent 全局状态

        Returns:
            dict: 权限校验结果，包含 passed / denied_permissions / checked_at 字段

        Raises:
            PermissionError: 权限校验不通过
        """
        if not self.enable_permission_check:
            return {
                "permission_check_result": {
                    "passed": True,
                    "checked_at": datetime.now(timezone.utc).isoformat(),
                    "message": "权限校验已禁用",
                }
            }

        user_info = state.user_info or UserInfo()

        # 校验 1: 用户是否已认证
        if not user_info.is_authenticated():
            return {
                "permission_check_result": {
                    "passed": False,
                    "denied_permissions": ["authenticated"],
                    "checked_at": datetime.now(timezone.utc).isoformat(),
                    "message": "用户未认证，无法使用 Agent 服务",
                }
            }

        # 校验 2: 用户角色是否满足最低权限要求（至少为 user）
        from app.security.auth import AuthService

        auth_service = AuthService()
        role = user_info.role or "guest"
        if not auth_service.check_role_permission(role, "user"):
            return {
                "permission_check_result": {
                    "passed": False,
                    "denied_permissions": ["agent:invoke"],
                    "checked_at": datetime.now(timezone.utc).isoformat(),
                    "message": f"用户 {user_info.user_id} 角色 {role} 权限不足，至少需要 user 角色",
                }
            }

        return {
            "permission_check_result": {
                "passed": True,
                "denied_permissions": [],
                "checked_at": datetime.now(timezone.utc).isoformat(),
                "message": "权限校验通过",
            }
        }

    # ------------------------------------------------------------------
    # 核心节点 1：推理思考节点
    # ------------------------------------------------------------------

    async def reasoning_node(self, state: AgentState) -> dict[str, Any]:
        """
        LLM 推理思考节点（推理节点）

        将用户输入、对话历史、检索结果与上轮工具观测信息拼接为 Prompt，
        调用 DeepSeek 大模型进行 ReAct 推理，判断是否需要调用工具，
        输出推理结果与工具调用指令。

        Args:
            state: Agent 全局状态

        Returns:
            dict: 状态更新字典，包含：
                - messages:           追加的推理消息
                - pending_tool_calls: LLM 输出的工具调用指令列表
                - iteration_count:    递增后的迭代计数
        """
        try:
            user_input = state.user_input or ""
            chat_history = state.chat_history or []
            retrieval_results = state.retrieval_results or []

            # 构建消息列表
            messages = []

            # 1. 系统提示词
            messages.append(SystemMessage(content=self.system_prompt))

            # 2. 多轮对话历史
            for entry in chat_history:
                role = entry.get("role", "")
                content = entry.get("content", "")
                if role == "user":
                    messages.append(HumanMessage(content=content))
                elif role == "assistant":
                    messages.append(AIMessage(content=content))

            # 3. 已检索到的知识库内容（作为上下文注入）
            if retrieval_results:
                context_parts = ["## 已检索到的知识库内容"]
                for i, doc in enumerate(retrieval_results, 1):
                    title = doc.get("title", doc.get("metadata", {}).get("title", f"文档片段 {i}"))
                    content = doc.get("content", doc.get("document", ""))
                    score = doc.get("score", 0)
                    context_parts.append(
                        f"---\n文档 {i}: {title}\n相似度: {score:.2%}\n内容: {content}"
                    )
                context_text = "\n".join(context_parts)
                messages.append(SystemMessage(content=context_text))

            # 4. 上轮工具调用产生的观测消息（来自 state.messages 中的 ToolMessage）
            existing_messages = state.messages or []
            for msg in existing_messages:
                # 避免重复加入系统消息
                if isinstance(msg, (HumanMessage, AIMessage, ToolMessage)):
                    messages.append(msg)

            # 5. 当前用户输入（如果未在 messages 中）
            if not any(
                isinstance(m, HumanMessage) and m.content == user_input
                for m in messages
            ):
                messages.append(HumanMessage(content=user_input))

            # 调用 LLM 进行推理
            self._init_llm()
            response = await self._llm_with_tools.ainvoke(messages)

            # 解析 LLM 响应，提取工具调用指令
            pending_tool_calls = []
            if hasattr(response, "tool_calls") and response.tool_calls:
                for tc in response.tool_calls:
                    tool_name = tc.get("name", "")
                    tool_args = tc.get("args", {})
                    if tool_name and tool_name in self._tool_map:
                        pending_tool_calls.append({
                            "name": tool_name,
                            "args": tool_args,
                            "id": tc.get("id", str(uuid.uuid4())),
                        })

            # 递增迭代计数
            new_count = (state.iteration_count or 0) + 1

            return {
                "messages": [response],
                "pending_tool_calls": pending_tool_calls,
                "iteration_count": new_count,
            }

        except Exception as e:
            # 推理异常：返回错误信息，交由 loop_judge 判断终止
            error_msg = f"推理节点异常: {str(e)}"
            return {
                "messages": [AIMessage(content=error_msg)],
                "pending_tool_calls": [],
                "iteration_count": (state.iteration_count or 0) + 1,
                "termination_reason": "error",
            }

    # ------------------------------------------------------------------
    # 核心节点 2：工具执行节点
    # ------------------------------------------------------------------

    async def tool_execution_node(self, state: AgentState) -> dict[str, Any]:
        """
        工具执行节点（工具执行节点）

        解析推理节点的工具调用指令，按顺序执行对应的工具，
        将检索结果与审计结果更新到全局状态。

        节点逻辑：
            1. 从 state 中提取 pending_tool_calls
            2. 遍历工具调用，按名称匹配工具实例
            3. 依次执行工具（含超时控制与异常捕获）
            4. 记录每条工具调用的输入/输出/耗时/状态
            5. 知识库检索结果写入 retrieval_results
            6. 审计留痕：若 enable_audit=True，写入操作日志

        Args:
            state: Agent 全局状态

        Returns:
            dict: 状态更新字典，包含：
                - tool_calls:        更新后的工具调用记录列表
                - retrieval_results: 新增的检索结果
                - messages:          追加的工具调用与观测消息
        """
        pending = state.pending_tool_calls or []
        tool_records = list(state.tool_calls or [])
        retrieval_results = list(state.retrieval_results or [])
        new_messages = []
        user_info = state.user_info or UserInfo()

        for call in pending:
            tool_name = call.get("name", "")
            tool_args = call.get("args", {})
            call_id = call.get("id", "")

            record = ToolCallRecord(
                tool_name=tool_name,
                tool_input=tool_args,
                status="PENDING",
                timestamp=datetime.now(timezone.utc).isoformat(),
            )

            # 查找匹配的工具实例
            tool = self._tool_map.get(tool_name)
            if tool is None:
                record.status = "FAILURE"
                record.error_message = f"未找到工具: {tool_name}"
                tool_records.append(record)
                new_messages.append(
                    ToolMessage(
                        content=f"工具 {tool_name} 不存在",
                        tool_call_id=call_id,
                    )
                )
                continue

            # 注入用户身份信息到工具参数
            tool_args["user_id"] = user_info.user_id or ""
            tool_args["user_role"] = user_info.role or ""
            tool_args["username"] = user_info.username or ""

            # 执行工具
            start_ts = time.time()
            try:
                # 优先使用异步执行
                if hasattr(tool, "ainvoke"):
                    result = await tool.ainvoke(tool_args)
                elif hasattr(tool, "_arun"):
                    result = await tool._arun(**tool_args)
                else:
                    result = tool.invoke(tool_args)

                elapsed_ms = int((time.time() - start_ts) * 1000)
                record.status = "SUCCESS"
                record.tool_output = result
                record.duration_ms = elapsed_ms

                # 知识库检索结果特殊处理：解析并写入 retrieval_results
                if tool_name == "knowledge_retrieval" and result:
                    retrieval_results = self._parse_retrieval_result(
                        result, retrieval_results
                    )

                # 追加工具观测消息（与 reasoning_node 的 AIMessage.tool_calls 配对）
                observation = (
                    str(result)[:2000] if result else "工具执行成功，无返回内容"
                )
                new_messages.append(
                    ToolMessage(
                        content=observation,
                        tool_call_id=call_id,
                    )
                )

                # 审计留痕
                if self.enable_audit:
                    await self._write_audit(
                        user_info=user_info,
                        action=f"tool_exec:{tool_name}",
                        status="SUCCESS",
                        detail=f"耗时 {elapsed_ms}ms, 输入: {str(tool_args)[:200]}",
                    )

            except Exception as e:
                elapsed_ms = int((time.time() - start_ts) * 1000)
                record.status = "FAILURE"
                record.error_message = str(e)
                record.duration_ms = elapsed_ms

                new_messages.append(
                    ToolMessage(
                        content=f"工具执行失败: {str(e)}",
                        tool_call_id=call_id,
                    )
                )

                # 审计留痕（失败）
                if self.enable_audit:
                    await self._write_audit(
                        user_info=user_info,
                        action=f"tool_exec:{tool_name}",
                        status="FAILURE",
                        detail=f"错误: {str(e)[:200]}",
                    )

            tool_records.append(record)

        return {
            "tool_calls": tool_records,
            "retrieval_results": retrieval_results,
            "messages": new_messages,
            "pending_tool_calls": [],  # 清空待执行列表
        }

    # ------------------------------------------------------------------
    # 核心节点 3：循环判断节点
    # ------------------------------------------------------------------

    async def loop_judge_node(self, state: AgentState) -> dict[str, Any]:
        """
        循环判断节点

        判断是否已获取足够信息回答问题：
        - 满足终止条件 → 标记 is_finished = True，进入答案生成
        - 不满足 → 返回继续循环的状态，回到推理节点

        终止条件：
            1. 本轮无新的工具调用请求（LLM 认为信息已充分）
            2. 迭代次数 >= 最大迭代次数（强制终止）
            3. 发生不可恢复错误

        Args:
            state: Agent 全局状态

        Returns:
            dict: 状态更新字典，包含 is_finished、termination_reason
        """
        iteration = state.iteration_count or 0
        max_iter = state.max_iterations or self.max_iterations
        pending = state.pending_tool_calls or []
        termination = state.termination_reason or ""

        # 条件 1: 发生错误 → 强制终止
        if termination == "error":
            return {
                "is_finished": True,
                "termination_reason": "error",
            }

        # 条件 2: 达到最大迭代次数 → 强制终止
        if iteration >= max_iter:
            return {
                "is_finished": True,
                "termination_reason": "max_iterations",
            }

        # 条件 3: 本轮无待执行的工具调用 → 信息已充分，进入答案生成
        if not pending:
            return {
                "is_finished": True,
                "termination_reason": "answer_generated",
            }

        # 否则继续循环：推理节点 → 工具执行 → 循环判断
        return {
            "is_finished": False,
            "termination_reason": "continuing",
        }

    # ------------------------------------------------------------------
    # 核心节点 4：最终答案生成节点
    # ------------------------------------------------------------------

    async def result_generate_node(self, state: AgentState) -> dict[str, Any]:
        """
        最终答案生成节点

        基于全部推理上下文与检索结果，调用 LLM 生成最终答案。
        严格基于知识库内容作答，禁止编造知识库外的内容。

        Args:
            state: Agent 全局状态

        Returns:
            dict: 状态更新字典，包含：
                - final_answer:       最终生成答案文本
                - messages:           追加的最终答案消息
                - is_finished:        True
                - termination_reason: "answer_generated"
        """
        try:
            user_input = state.user_input or ""
            chat_history = state.chat_history or []
            retrieval_results = state.retrieval_results or []

            # 格式化对话历史
            history_text = ""
            for entry in chat_history[-6:]:  # 最近 3 轮
                role = entry.get("role", "")
                content = entry.get("content", "")
                history_text += f"{role}: {content}\n"
            if not history_text:
                history_text = "（无历史对话）"

            # 格式化检索结果
            retrieval_text = ""
            if retrieval_results:
                for i, doc in enumerate(retrieval_results, 1):
                    title = doc.get("title", doc.get("metadata", {}).get("title", f"文档 {i}"))
                    content = doc.get("content", doc.get("document", ""))
                    score = doc.get("score", 0)
                    retrieval_text += f"\n### 文档 {i}: {title}（相关度: {score:.2%}）\n{content}\n"
            else:
                retrieval_text = "（本次未检索到相关文档，请基于对话历史作答）"

            # 构建最终答案生成 Prompt
            prompt = FINAL_ANSWER_PROMPT.format(
                chat_history=history_text,
                retrieval_results=retrieval_text,
                user_input=user_input,
            )

            # 调用 LLM 生成答案（不带工具绑定，纯文本生成）
            self._init_llm()
            response = await self._llm.ainvoke([SystemMessage(content=prompt)])

            final_answer = response.content if hasattr(response, "content") else str(response)

            # 审计留痕
            if self.enable_audit:
                user_info = state.user_info or UserInfo()
                await self._write_audit(
                    user_info=user_info,
                    action="generate_answer",
                    status="SUCCESS",
                    detail=f"答案长度: {len(final_answer)} 字符, 迭代次数: {state.iteration_count}",
                )

            return {
                "final_answer": final_answer,
                "messages": [AIMessage(content=final_answer)],
                "is_finished": True,
                "termination_reason": "answer_generated",
            }

        except Exception as e:
            error_answer = f"抱歉，在生成答案时遇到了问题：{str(e)}。请稍后重试。"
            return {
                "final_answer": error_answer,
                "messages": [AIMessage(content=error_answer)],
                "is_finished": True,
                "termination_reason": "error",
            }

    # ------------------------------------------------------------------
    # 循环终止条件路由器（条件边函数）
    # ------------------------------------------------------------------

    def _should_continue(self, state: AgentState) -> Literal["reasoning_node", "result_generate_node"]:
        """
        循环终止条件路由器

        根据 loop_judge_node 设置的 is_finished 标记决定下一步走向：
        - is_finished = True  → 进入 result_generate_node（终止循环）
        - is_finished = False → 回到 reasoning_node（继续循环）

        Args:
            state: Agent 全局状态

        Returns:
            Literal["reasoning_node", "result_generate_node"]: 下一节点路由目标
        """
        if state.is_finished:
            return "result_generate_node"
        return "reasoning_node"

    # ------------------------------------------------------------------
    # 工作流图构建
    # ------------------------------------------------------------------

    def _build_graph(self) -> StateGraph:
        """
        构建 LangGraph StateGraph 工作流

        组装节点与条件边，形成完整的 ReAct 推理循环。

        图结构:
            START → reasoning_node → tool_execution_node → loop_judge_node
                                                                │
                                        ┌───────────────────────┤
                                        ↓                       ↓
                                reasoning_node          result_generate_node
                                （继续循环）                    ↓
                                                             END

        Returns:
            StateGraph: 组装完成但未编译的 StateGraph 实例
        """
        # 创建 StateGraph，绑定 AgentState 作为全局状态 Schema
        graph = StateGraph(AgentState)

        # 添加 4 个核心节点
        graph.add_node("reasoning_node", self.reasoning_node)
        graph.add_node("tool_execution_node", self.tool_execution_node)
        graph.add_node("loop_judge_node", self.loop_judge_node)
        graph.add_node("result_generate_node", self.result_generate_node)

        # 设置工作流入口：从推理节点开始
        graph.set_entry_point("reasoning_node")

        # 推理节点 → 工具执行节点（固定边）
        graph.add_edge("reasoning_node", "tool_execution_node")

        # 工具执行节点 → 循环判断节点（固定边）
        graph.add_edge("tool_execution_node", "loop_judge_node")

        # 循环判断节点 → 条件路由
        graph.add_conditional_edges(
            "loop_judge_node",
            self._should_continue,
            {
                "reasoning_node": "reasoning_node",
                "result_generate_node": "result_generate_node",
            },
        )

        # 答案生成节点 → 结束
        graph.add_edge("result_generate_node", END)

        return graph

    # ------------------------------------------------------------------
    # 编译工作流
    # ------------------------------------------------------------------

    def compile(self):
        """
        编译 LangGraph 工作流（compile_workflow）

        调用 _build_graph() 构建图，然后 compile() 生成可执行的 CompiledGraph。
        编译后的图可通过 compiled_graph 属性访问，也可直接使用返回值。

        Returns:
            CompiledGraph: 编译后可直接 invoke / ainvoke / stream 的可执行工作流

        Raises:
            ValueError: 工作流图构建失败（如节点未注册）
        """
        try:
            # 初始化 LLM（仅在首次 compile 时创建）
            self._init_llm()

            # 构建并编译图
            graph = self._build_graph()
            self._graph = graph.compile()
            return self._graph

        except Exception as e:
            raise ValueError(f"LangGraph 工作流编译失败: {e}") from e

    # ------------------------------------------------------------------
    # 工作流执行入口
    # ------------------------------------------------------------------

    async def run(
        self,
        user_input: str,
        chat_history: Optional[list[dict[str, Any]]] = None,
        user_info: Optional[dict[str, Any]] = None,
        **kwargs,
    ) -> dict[str, Any]:
        """
        执行 ReAct Agent 工作流（顶层入口）

        构建初始状态、执行权限校验、调用编译后的工作流图，
        返回最终答案与完整的状态快照。

        执行流程：
            1. 构建 AgentState 初始状态
            2. 若 enable_permission_check=True，调用 _check_permission
            3. 调用 compiled_graph.ainvoke(state) 执行工作流
            4. 提取 final_answer 与关键执行信息
            5. 若 enable_audit=True，写入会话级审计日志
            6. 返回最终结果

        Args:
            user_input:   用户当前轮次输入文本
            chat_history: 历史对话记录（可选）
            user_info:    用户身份信息字典（可选）
            **kwargs:     其他扩展参数，注入 state

        Returns:
            dict: {
                "answer":       str,                  # 最终答案
                "tool_calls":   list[ToolCallRecord], # 工具调用轨迹
                "iterations":   int,                  # 实际迭代次数
                "termination":  str,                  # 终止原因
                "state_snapshot": dict,               # 完整状态快照（调试用）
            }
        """
        # 确保工作流已编译
        if self._graph is None:
            self.compile()

        # 构建用户身份信息
        if user_info is None:
            user_info = {}
        ui = UserInfo(
            user_id=user_info.get("user_id", user_info.get("sub", "")),
            username=user_info.get("username", user_info.get("name", "")),
            role=user_info.get("role", "user"),
            permissions=user_info.get("permissions", []),
            department=user_info.get("department", ""),
        )

        # 格式化对话历史
        formatted_history = []
        if chat_history:
            for entry in chat_history:
                if isinstance(entry, dict):
                    formatted_history.append({
                        "role": entry.get("role", ""),
                        "content": entry.get("content", ""),
                    })

        # 构建初始状态
        state = AgentState(
            user_input=user_input,
            chat_history=formatted_history,
            user_info=ui,
            max_iterations=self.max_iterations,
            iteration_count=0,
            is_finished=False,
            tool_calls=[],
            retrieval_results=[],
            final_answer="",
            messages=[],
            pending_tool_calls=[],
            permission_check_result={},
        )

        # 注入扩展参数
        for k, v in kwargs.items():
            if hasattr(state, k) or k in state.model_fields:
                setattr(state, k, v)

        # 权限前置校验
        try:
            perm_result = await self._check_permission(state)
            perm_check = perm_result.get("permission_check_result", {})
            if not perm_check.get("passed", False):
                error_msg = perm_check.get("message", "权限校验不通过")
                return {
                    "answer": f"权限校验失败：{error_msg}",
                    "tool_calls": [],
                    "iterations": 0,
                    "termination": "permission_denied",
                    "state_snapshot": {"permission_check_result": perm_check},
                }
            state.permission_check_result = perm_check
        except Exception as e:
            return {
                "answer": f"权限校验异常：{str(e)}",
                "tool_calls": [],
                "iterations": 0,
                "termination": "error",
                "state_snapshot": {},
            }

        # 执行工作流
        try:
            final_state = await self._graph.ainvoke(state)
        except Exception as e:
            return {
                "answer": f"Agent 工作流执行异常：{str(e)}",
                "tool_calls": [],
                "iterations": state.iteration_count,
                "termination": "error",
                "state_snapshot": state.model_dump() if hasattr(state, "model_dump") else {},
            }

        # 提取结果
        answer = final_state.get("final_answer", "") if isinstance(final_state, dict) else getattr(final_state, "final_answer", "")
        tool_calls_raw = final_state.get("tool_calls", []) if isinstance(final_state, dict) else getattr(final_state, "tool_calls", [])
        iterations = final_state.get("iteration_count", 0) if isinstance(final_state, dict) else getattr(final_state, "iteration_count", 0)
        termination = final_state.get("termination_reason", "") if isinstance(final_state, dict) else getattr(final_state, "termination_reason", "")

        # 会话级审计留痕
        if self.enable_audit:
            try:
                from app.security.audit_log import AuditLogService
                audit = AuditLogService()
                audit.log_agent_session(
                    user_id=ui.user_id,
                    session_id=str(uuid.uuid4()),
                    agent_name="ReActAgent",
                    total_nodes=4,
                    total_duration_ms=0,
                    status="SUCCESS" if answer else "FAILURE",
                    extra={
                        "model": self.model_name,
                        "iterations": iterations,
                        "termination": termination,
                        "tool_count": len(tool_calls_raw) if tool_calls_raw else 0,
                    },
                )
            except Exception:
                pass  # 审计失败不影响主流程

        # 序列化 tool_calls 为字典列表
        serialized_tool_calls = []
        for tc in (tool_calls_raw or []):
            if hasattr(tc, "model_dump"):
                serialized_tool_calls.append(tc.model_dump())
            elif isinstance(tc, dict):
                serialized_tool_calls.append(tc)
            else:
                serialized_tool_calls.append({
                    "tool_name": getattr(tc, "tool_name", ""),
                    "status": getattr(tc, "status", ""),
                    "duration_ms": getattr(tc, "duration_ms", 0),
                })

        return {
            "answer": answer or "抱歉，未能生成有效回答，请稍后重试。",
            "tool_calls": serialized_tool_calls,
            "iterations": iterations,
            "termination": termination,
            "state_snapshot": final_state if isinstance(final_state, dict) else {},
        }

    async def stream(
        self,
        user_input: str,
        chat_history: Optional[list[dict[str, Any]]] = None,
        user_info: Optional[dict[str, Any]] = None,
        **kwargs,
    ):
        """
        流式执行 ReAct Agent 工作流

        使用 LangGraph 的 astream 模式，逐步产出各节点的中间结果，
        适用于需要前端实时展示推理过程的场景。

        Yields:
            dict: 每个节点的输出事件，格式：
                {
                    "node": str,       # 节点名称
                    "event": str,      # 事件类型（start / update / end）
                    "data": dict,      # 节点输出数据
                }
        """
        # 确保工作流已编译
        if self._graph is None:
            self.compile()

        # 构建用户身份信息
        if user_info is None:
            user_info = {}
        ui = UserInfo(
            user_id=user_info.get("user_id", user_info.get("sub", "")),
            username=user_info.get("username", user_info.get("name", "")),
            role=user_info.get("role", "user"),
            permissions=user_info.get("permissions", []),
            department=user_info.get("department", ""),
        )

        # 格式化对话历史
        formatted_history = []
        if chat_history:
            for entry in chat_history:
                if isinstance(entry, dict):
                    formatted_history.append({
                        "role": entry.get("role", ""),
                        "content": entry.get("content", ""),
                    })

        # 构建初始状态
        state = AgentState(
            user_input=user_input,
            chat_history=formatted_history,
            user_info=ui,
            max_iterations=self.max_iterations,
            iteration_count=0,
            is_finished=False,
            tool_calls=[],
            retrieval_results=[],
            final_answer="",
            messages=[],
            pending_tool_calls=[],
            permission_check_result={},
        )

        # 权限校验
        try:
            perm_result = await self._check_permission(state)
            perm_check = perm_result.get("permission_check_result", {})
            if not perm_check.get("passed", False):
                yield {
                    "node": "permission_check",
                    "event": "error",
                    "data": {"message": perm_check.get("message", "权限校验不通过")},
                }
                return
        except Exception as e:
            yield {
                "node": "permission_check",
                "event": "error",
                "data": {"message": str(e)},
            }
            return

        # 流式执行
        try:
            async for event in self._graph.astream(state, stream_mode="updates"):
                yield {
                    "node": event.get("node", "unknown"),
                    "event": "update",
                    "data": event,
                }
        except Exception as e:
            yield {
                "node": "workflow",
                "event": "error",
                "data": {"message": f"工作流执行异常: {str(e)}"},
            }

    # ------------------------------------------------------------------
    # 内部辅助方法
    # ------------------------------------------------------------------

    def _parse_retrieval_result(
        self,
        tool_output: str,
        existing_results: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """
        解析知识库检索工具的文本输出，提取文档条目追加到 retrieval_results

        Args:
            tool_output:       工具返回的格式化文本
            existing_results:  已有的检索结果列表

        Returns:
            list[dict[str, Any]]: 更新后的检索结果列表
        """
        # 保留已有的检索结果，同时从文本输出中提取可用的结构化信息
        new_results = list(existing_results)

        if not tool_output:
            return new_results

        # 简单解析：按 "---" 分割文档条目
        parts = tool_output.split("---")
        for part in parts[1:]:  # 跳过第一个分割前的头部
            part = part.strip()
            if not part:
                continue

            lines = part.split("\n")
            title = ""
            score = 0.0
            content_lines = []

            for line in lines:
                line = line.strip()
                if line.startswith("文档 ") and ":" in line:
                    title = line.split(":", 1)[-1].strip() if ":" in line else line
                elif line.startswith("相似度:") or line.startswith("相关度:"):
                    try:
                        pct = line.split(":", 1)[-1].strip().rstrip("%")
                        score = float(pct) / 100.0
                    except ValueError:
                        score = 0.0
                elif line.startswith("内容:") or line.startswith("片段:"):
                    content_lines.append(line.split(":", 1)[-1].strip() if ":" in line else line)
                elif line and not line.startswith("【") and not line.startswith("查询"):
                    content_lines.append(line)

            if content_lines:
                new_results.append({
                    "title": title or "检索文档",
                    "content": "\n".join(content_lines),
                    "score": score,
                    "metadata": {},
                })

        return new_results

    async def _write_audit(
        self,
        user_info: UserInfo,
        action: str,
        status: str = "SUCCESS",
        detail: str = "",
    ) -> None:
        """
        写入审计日志的内部便捷方法

        Args:
            user_info: 用户身份信息
            action:    操作描述
            status:    操作结果
            detail:    操作详情
        """
        try:
            from app.security.audit_log import AuditLogService

            audit = AuditLogService()
            audit.log_operation(
                user_id=user_info.user_id or "unknown",
                username=user_info.username or "agent_system",
                operation_type="EXECUTE",
                operation_content=action[:500],
                resource_type="agent_operation",
                role=user_info.role or "",
                status=status,
                extra={
                    "detail": detail,
                    "agent_model": self.model_name,
                    "source": "react_agent",
                },
            )
        except Exception:
            pass  # 审计失败不阻断主流程
