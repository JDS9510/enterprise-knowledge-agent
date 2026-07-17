"""
问答反馈存储服务模块

提供用户对问答结果的反馈记录持久化存储能力。
采用本地 JSON 文件存储，与 AuditLogService 保持一致的存储模式。

反馈类型:
    - positive: 正向反馈（回答满意）
    - negative: 负向反馈（回答不满意）

仅做存储，不做复杂处理（如自动触发模型微调等）。
"""

import json
import os
import threading
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any, Optional


# ---------------------------------------------------------------------------
# 反馈数据结构
# ---------------------------------------------------------------------------

@dataclass
class FeedbackEntry:
    """
    单条反馈记录

    记录用户对某次问答的反馈评价，关联到具体的问答会话。
    """

    feedback_id: str = ""
    """反馈唯一标识（UUID）"""

    question: str = ""
    """用户原始问题文本"""

    answer_id: str = ""
    """关联的问答会话标识（对应 chat 接口的 session_id）"""

    feedback_type: str = ""
    """反馈类型：positive（正向）/ negative（负向）"""

    user_id: str = ""
    """提交反馈的用户唯一标识"""

    username: str = ""
    """提交反馈的用户名（便于人工查阅）"""

    created_at: Optional[datetime] = None
    """反馈创建时间（UTC）"""


# ---------------------------------------------------------------------------
# FeedbackService
# ---------------------------------------------------------------------------

class FeedbackService:
    """
    问答反馈存储服务（单例模式）

    提供反馈记录的写入能力。采用本地 JSON 文件持久化，
    线程安全，写入失败不抛异常、不阻断主流程。

    使用方式:
        svc = FeedbackService()
        fid = svc.submit_feedback(
            question="什么是 RAG？",
            answer_id="session-uuid-xxx",
            feedback_type="positive",
            user_id="u1",
            username="admin",
        )
    """

    _instance: Optional["FeedbackService"] = None
    _lock: threading.Lock = threading.Lock()

    def __new__(cls) -> "FeedbackService":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self) -> None:
        if self._initialized:
            return
        # 存储文件路径：backend/feedback_records.json
        # 当前文件位于 backend/app/services/feedback_service.py，向上两层到 backend/
        _current_dir = os.path.dirname(os.path.abspath(__file__))  # backend/app/services
        _backend_dir = os.path.dirname(os.path.dirname(_current_dir))  # backend
        self._storage_file: str = os.path.join(_backend_dir, "feedback_records.json")
        self._initialized = True

    # ------------------------------------------------------------------
    # 内部辅助方法
    # ------------------------------------------------------------------

    def _read_feedbacks(self) -> list[FeedbackEntry]:
        """从本地 JSON 文件读取所有反馈记录"""
        if not os.path.exists(self._storage_file):
            return []
        try:
            with open(self._storage_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, list):
                return []
            entries: list[FeedbackEntry] = []
            for item in data:
                try:
                    entries.append(self._dict_to_entry(item))
                except Exception:
                    # 跳过损坏的记录
                    continue
            return entries
        except (json.JSONDecodeError, IOError):
            return []

    def _write_feedbacks(self, feedbacks: list[FeedbackEntry]) -> None:
        """将反馈列表写入本地 JSON 文件"""
        data = [self._entry_to_dict(entry) for entry in feedbacks]
        with open(self._storage_file, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2, default=str)

    @staticmethod
    def _entry_to_dict(entry: FeedbackEntry) -> dict[str, Any]:
        """将 FeedbackEntry 序列化为字典"""
        d = asdict(entry)
        if entry.created_at is not None:
            d["created_at"] = entry.created_at.isoformat()
        return d

    @staticmethod
    def _dict_to_entry(d: dict[str, Any]) -> FeedbackEntry:
        """从字典反序列化为 FeedbackEntry"""
        if d.get("created_at") and isinstance(d["created_at"], str):
            d["created_at"] = datetime.fromisoformat(d["created_at"])
        return FeedbackEntry(**{
            k: v for k, v in d.items()
            if k in FeedbackEntry.__dataclass_fields__
        })

    # ------------------------------------------------------------------
    # 反馈提交
    # ------------------------------------------------------------------

    def submit_feedback(
        self,
        question: str,
        answer_id: str,
        feedback_type: str,
        user_id: str,
        username: str = "",
    ) -> str:
        """
        提交一条问答反馈记录

        Args:
            question:      用户原始问题文本
            answer_id:     关联的问答会话标识（对应 chat 接口的 session_id）
            feedback_type: 反馈类型，必须为 "positive" 或 "negative"
            user_id:       提交反馈的用户唯一标识
            username:      提交反馈的用户名

        Returns:
            str: 生成的反馈记录 ID

        Raises:
            ValueError: 必填字段为空或反馈类型非法
        """
        if not question:
            raise ValueError("question 不能为空")
        if not answer_id:
            raise ValueError("answer_id 不能为空")
        if feedback_type not in ("positive", "negative"):
            raise ValueError("feedback_type 必须为 positive 或 negative")
        if not user_id:
            raise ValueError("user_id 不能为空")

        feedback_id = str(uuid.uuid4())
        entry = FeedbackEntry(
            feedback_id=feedback_id,
            question=question,
            answer_id=answer_id,
            feedback_type=feedback_type,
            user_id=user_id,
            username=username or "",
            created_at=datetime.utcnow(),
        )

        try:
            with self._lock:
                feedbacks = self._read_feedbacks()
                feedbacks.append(entry)
                self._write_feedbacks(feedbacks)
        except Exception:
            # 写入失败不阻断主流程
            pass

        return feedback_id
