"""
RAG 动态配置 — 内存级状态管理

全局单例存储 RAG 运行时配置项，不依赖数据库或外部存储。
所有配置在服务启动时从 .env 环境变量读取初始值，运行期间可通过 API 动态修改。
"""

import os
from dataclasses import dataclass, field


# ---------------------------------------------------------------------------
# 默认系统提示词（与 chat.py 中 _SYSTEM_PROMPT 保持一致）
# ---------------------------------------------------------------------------

_DEFAULT_SYSTEM_PROMPT = """你是企业知识库智能问答助手，请严格遵守以下规则回答用户问题：

1. 你只能基于下方【知识库内容】中提供的信息回答问题，绝对禁止编造、\
猜测或使用知识库之外的信息作答。
2. 回答问题时，必须标注信息来源编号，格式为 [1]、[2] 等，\
对应【知识库内容】中的片段编号。
3. 如果【知识库内容】为空，或其中没有与用户问题相关的信息，\
你必须明确告知用户："根据现有知识库内容，无法解答该问题。"，不得强行作答。
4. 回答内容应准确、严谨、条理清晰，可适当引用知识库原文关键信息。
5. 回答语言必须与用户提问语言保持一致（中文提问用中文回答，英文提问用英文回答）。

【知识库内容】
{context}
"""


# ---------------------------------------------------------------------------
# 从 .env 读取初始配置值（服务重启后恢复为 .env 中的值）
# ---------------------------------------------------------------------------

def _env_int(key: str, default: int) -> int:
    """从环境变量读取整数值，解析失败时返回默认值"""
    try:
        return int(os.getenv(key, str(default)))
    except (ValueError, TypeError):
        return default


def _env_float(key: str, default: float) -> float:
    """从环境变量读取浮点数值，解析失败时返回默认值"""
    try:
        return float(os.getenv(key, str(default)))
    except (ValueError, TypeError):
        return default


# ---------------------------------------------------------------------------
# 全局默认配置
# ---------------------------------------------------------------------------

@dataclass
class RAGConfigState:
    """
    RAG 运行时配置（内存级单例）

    Attributes:
        top_k:                召回数量，默认从 RAG_TOP_K 环境变量读取，回退 3
        similarity_threshold: 相似度阈值，默认从 SIMILARITY_THRESHOLD 环境变量读取，回退 0.0
        temperature:          大模型生成温度，默认 0.1
        system_prompt:        系统提示词模板，需包含 {context} 占位符
    """

    top_k: int = field(default_factory=lambda: _env_int("RAG_TOP_K", 3))
    similarity_threshold: float = field(
        default_factory=lambda: _env_float("SIMILARITY_THRESHOLD", 0.0)
    )
    temperature: float = 0.1
    system_prompt: str = field(default_factory=lambda: _DEFAULT_SYSTEM_PROMPT)


# ---------------------------------------------------------------------------
# 全局单例（模块级变量，进程内存存储）
# ---------------------------------------------------------------------------

_config: RAGConfigState = RAGConfigState()


def get_config() -> RAGConfigState:
    """获取当前全局 RAG 配置（返回单例引用）"""
    return _config


def update_config(
    top_k: int | None = None,
    similarity_threshold: float | None = None,
    temperature: float | None = None,
    system_prompt: str | None = None,
) -> RAGConfigState:
    """
    更新全局 RAG 配置（仅更新传入的非 None 字段）

    Args:
        top_k:                召回数量
        similarity_threshold: 相似度阈值
        temperature:          生成温度
        system_prompt:        系统提示词

    Returns:
        RAGConfigState: 更新后的配置
    """
    global _config
    if top_k is not None:
        _config.top_k = top_k
    if similarity_threshold is not None:
        _config.similarity_threshold = similarity_threshold
    if temperature is not None:
        _config.temperature = temperature
    if system_prompt is not None:
        _config.system_prompt = system_prompt
    return _config


def reset_config() -> RAGConfigState:
    """重置为默认配置（用于测试）"""
    global _config
    _config = RAGConfigState()
    return _config


def config_to_dict() -> dict:
    """将当前配置导出为字典"""
    return {
        "top_k": _config.top_k,
        "similarity_threshold": _config.similarity_threshold,
        "temperature": _config.temperature,
        "system_prompt": _config.system_prompt,
    }
