"""
查询改写服务模块

提供基于大模型的用户提问改写能力，消解多轮对话中的指代、补全省略的上下文、
优化检索关键词表述，从而提升 RAG 向量检索的召回质量。

设计原则:
  - 复用现有 langchain_deepseek.ChatDeepSeek 客户端，不引入额外依赖
  - 异常自动降级：任何改写失败均返回原始问句，不影响主问答流程
  - 检索用改写问句，生成答案用原始问句（保留用户原始语义）

使用方式:
    from app.services.query_rewriter import query_rewrite

    rewritten = await query_rewrite(
        original_question="它怎么部署？",
        chat_history=[
            {"role": "user", "content": "你们用什么数据库？"},
            {"role": "assistant", "content": "我们使用 PostgreSQL 16。"},
        ],
    )
    # rewritten ≈ "PostgreSQL 16 怎么部署？"
"""

import logging
import os
from typing import List, Optional

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_deepseek import ChatDeepSeek

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# 查询改写系统提示词
# ---------------------------------------------------------------------------

_QUERY_REWRITE_SYSTEM_PROMPT = """你是一个检索查询优化助手。你的任务是将用户的对话式提问改写为适合知识库语义检索的标准问句。

## 改写规则
1. **消解多轮指代**：将"它"、"这个"、"那个"、"这些"、"其"等指代词替换为对话历史中出现的具体实体名称
2. **补全省略上下文**：如果用户问题省略了主体（如只问"怎么配置？"），从对话历史中推断并补全
3. **优化检索表述**：将口语化、闲聊式表达转换为简洁、关键词明确的标准检索问句
4. **保持原意**：不添加用户未提及的信息，不改变问题的核心意图，不进行回答

## 输出格式
- 仅输出改写后的问句文本，不要添加任何解释、引号、前缀或格式标记
- 如果用户问题已经是清晰的独立检索问句，直接原样返回
- 如果对话历史为空或无法推断上下文，保持原问题不变"""


async def query_rewrite(
    original_question: str,
    chat_history: Optional[List[dict]] = None,
    api_key: Optional[str] = None,
    model: str = "deepseek-chat",
    temperature: float = 0.0,
) -> str:
    """
    改写用户提问为标准检索问句

    利用大模型消解多轮对话中的指代、补全省略上下文、优化检索关键词表述，
    提升后续向量检索的召回质量。

    特性:
      - 复用现有 ChatDeepSeek 客户端，无额外依赖
      - 异常自动降级：任何异常（网络、API Key、模型错误）均返回原始问句
      - 改写失败不阻断主问答流程

    Args:
        original_question: 用户原始提问文本（保留用于答案生成）
        chat_history:      历史对话记录，格式 [{"role": "user/assistant", "content": "..."}]
                           None 或空列表表示首轮对话
        api_key:           DeepSeek API Key，不传则从环境变量 DEEPSEEK_API_KEY 读取
        model:             改写使用的模型名称，默认 "deepseek-chat"
        temperature:       生成温度，默认 0.0（确定性输出，保证改写稳定）

    Returns:
        str: 改写后的检索问句。发生任何异常时静默降级返回原始问句。
    """
    try:
        # ── 获取 API Key ──
        if not api_key:
            api_key = os.getenv("DEEPSEEK_API_KEY", "")
        if not api_key:
            logger.warning("查询改写: DEEPSEEK_API_KEY 未配置，使用原问句")
            return original_question

        # ── 构建改写消息 ──
        messages = [SystemMessage(content=_QUERY_REWRITE_SYSTEM_PROMPT)]

        # 注入对话历史上下文（最近 3 轮，帮助消解指代）
        if chat_history:
            history_parts: List[str] = []
            for entry in chat_history[-6:]:  # 最近 3 轮 = 最多 6 条消息
                role = entry.get("role", "")
                content = entry.get("content", "")
                if role == "user":
                    history_parts.append(f"用户: {content}")
                elif role == "assistant":
                    history_parts.append(f"助手: {content}")
            if history_parts:
                history_text = "\n".join(history_parts)
                messages.append(SystemMessage(
                    content=f"## 对话历史（用于消解指代与补全上下文）\n{history_text}"
                ))

        # 当前问题
        messages.append(HumanMessage(
            content=(
                f"## 当前用户问题\n{original_question}\n\n"
                "请输出改写后的检索问句："
            )
        ))

        # ── 调用大模型改写 ──
        llm = ChatDeepSeek(
            model=model,
            api_key=api_key,
            temperature=temperature,
        )
        response = await llm.ainvoke(messages)

        # ── 安全提取响应内容 ──
        # 防御 response.content 为 None、空列表等异常类型
        raw_content = response.content
        if raw_content is None:
            logger.warning("查询改写: LLM 返回 content 为 None，使用原问句")
            return original_question
        if isinstance(raw_content, str):
            rewritten = raw_content.strip()
        else:
            rewritten = str(raw_content).strip()

        # 防御 str() 转换后产生 "None" 字符串等无意义结果
        if not rewritten or rewritten.lower() in ("none", "null", "undefined"):
            logger.warning("查询改写: LLM 返回无效内容「%s」，使用原问句", rewritten)
            return original_question

        # ── 清理输出格式 ──
        # 去除可能的引号包裹
        if len(rewritten) >= 2:
            if (rewritten.startswith('"') and rewritten.endswith('"')) or \
               (rewritten.startswith("'") and rewritten.endswith("'")):
                rewritten = rewritten[1:-1].strip()
        # 去除可能的 "改写后：" 等前缀
        for prefix in ("改写后：", "改写后:", "检索问句：", "检索问句:", "改写结果："):
            if rewritten.startswith(prefix):
                rewritten = rewritten[len(prefix):].strip()

        # ── 降级判断 ──
        if not rewritten:
            logger.warning("查询改写: LLM 返回空内容，使用原问句")
            return original_question

        if rewritten == original_question:
            logger.info("查询改写: 问句已是标准检索表述，无需改写")
        else:
            logger.info(
                "查询改写完成: 原=「%s」→ 改写=「%s」",
                original_question[:100], rewritten[:100],
            )

        return rewritten

    except Exception as e:
        # 任何异常均静默降级，返回原始问句，不影响主问答流程
        logger.warning("查询改写异常，降级使用原问句: %s", str(e))
        return original_question
