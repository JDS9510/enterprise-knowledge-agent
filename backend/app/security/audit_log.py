"""
全链路操作审计模块

记录所有用户操作与企业知识库交互流水，支持分页条件查询与导出。
预留 Agent 工作流适配接口，后续 LangGraph 节点可直接调用实现全链路留痕。
"""

import csv
import io
import json
import os
import threading
import uuid
from datetime import datetime, timedelta
from typing import Any, Optional

from dataclasses import asdict, dataclass, field


# ---------------------------------------------------------------------------
# 审计日志数据结构
# ---------------------------------------------------------------------------

@dataclass
class AuditLogEntry:
    """
    单条审计日志记录

    涵盖操作全维度信息：谁、何时、从哪、做了什么、结果如何。
    """

    log_id: str = ""
    """日志唯一标识（UUID）"""

    user_id: str = ""
    """操作人用户标识"""

    username: str = ""
    """操作人用户名（便于人工查阅）"""

    operation_type: str = ""
    """操作类型：CREATE / READ / UPDATE / DELETE / EXECUTE"""

    operation_content: str = ""
    """操作描述：具体操作内容摘要"""

    resource_type: str = ""
    """资源类型：document / knowledge_base / agent_session / user"""

    resource_id: str = ""
    """操作目标资源标识"""

    request_ip: str = ""
    """请求来源 IP"""

    user_agent: str = ""
    """请求 User-Agent"""

    role: str = ""
    """操作时的用户角色"""

    operation_time: Optional[datetime] = None
    """操作时间戳（UTC）"""

    status: str = "SUCCESS"
    """操作结果：SUCCESS / FAILURE / PENDING"""

    extra: dict[str, Any] = field(default_factory=dict)
    """扩展字段（存储请求参数、耗时、异常信息等）"""


# ---------------------------------------------------------------------------
# 审计日志查询参数
# ---------------------------------------------------------------------------

@dataclass
class AuditLogQuery:
    """
    审计日志分页条件查询参数

    支持按时间范围、操作人、操作类型、资源类型等多维度组合筛选。
    """

    user_id: Optional[str] = None
    """按用户 ID 筛选"""

    operation_type: Optional[str] = None
    """按操作类型筛选"""

    resource_type: Optional[str] = None
    """按资源类型筛选"""

    resource_id: Optional[str] = None
    """按目标资源 ID 筛选"""

    status: Optional[str] = None
    """按操作状态筛选"""

    start_time: Optional[datetime] = None
    """操作时间起始（含）"""

    end_time: Optional[datetime] = None
    """操作时间截止（含）"""

    page: int = 1
    """页码（从 1 开始）"""

    page_size: int = 20
    """每页条数（1-200）"""

    sort_desc: bool = True
    """是否按时间倒序排列"""


# ---------------------------------------------------------------------------
# AuditLogService
# ---------------------------------------------------------------------------

class AuditLogService:
    """
    全链路操作审计服务（单例模式）

    提供操作日志的写入与分页条件查询能力。采用本地 JSON 文件持久化存储，
    可被业务接口、定时任务、Agent 工作流节点等多场景复用。

    使用方式:
        audit = AuditLogService()
        audit.log_operation(
            user_id="u1",
            username="admin",
            operation_type="CREATE",
            operation_content="上传文档: 产品手册.pdf",
            resource_type="document",
            resource_id="doc_abc",
            request_ip="192.168.1.1",
        )
        page = audit.query_logs(AuditLogQuery(user_id="u1", page=1, page_size=20))
    """

    _instance: Optional["AuditLogService"] = None
    _lock: threading.Lock = threading.Lock()

    def __new__(cls) -> "AuditLogService":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self) -> None:
        if self._initialized:
            return
        # 日志文件路径：backend/audit_logs.json
        # 当前文件位于 backend/app/security/audit_log.py，向上三层到 backend/
        _current_dir = os.path.dirname(os.path.abspath(__file__))  # backend/app/security
        _backend_dir = os.path.dirname(os.path.dirname(_current_dir))  # backend
        self._log_file: str = os.path.join(_backend_dir, "audit_logs.json")
        self._initialized = True

    # ------------------------------------------------------------------
    # 配置属性
    # ------------------------------------------------------------------

    @property
    def log_storage_backend(self) -> str:
        """
        审计日志存储后端标识

        返回 "memory" | "sqlite" | "postgresql"，由环境变量 AUDIT_LOG_BACKEND 控制。
        默认 "memory"，仅用于开发调试；生产环境应切换为持久化存储。
        """
        return os.getenv("AUDIT_LOG_BACKEND", "memory")

    # ------------------------------------------------------------------
    # 内部辅助方法
    # ------------------------------------------------------------------

    def _read_logs(self) -> list[AuditLogEntry]:
        """从本地 JSON 文件读取所有日志记录"""
        if not os.path.exists(self._log_file):
            return []
        try:
            with open(self._log_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, list):
                return []
            entries: list[AuditLogEntry] = []
            for item in data:
                try:
                    entries.append(self._dict_to_entry(item))
                except Exception:
                    # 跳过损坏的日志条目
                    continue
            return entries
        except (json.JSONDecodeError, IOError):
            return []

    def _write_logs(self, logs: list[AuditLogEntry]) -> None:
        """将日志列表写入本地 JSON 文件"""
        data = [self._entry_to_dict(entry) for entry in logs]
        with open(self._log_file, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2, default=str)

    @staticmethod
    def _entry_to_dict(entry: AuditLogEntry) -> dict[str, Any]:
        """将 AuditLogEntry 序列化为字典"""
        d = asdict(entry)
        if entry.operation_time is not None:
            d["operation_time"] = entry.operation_time.isoformat()
        return d

    @staticmethod
    def _dict_to_entry(d: dict[str, Any]) -> AuditLogEntry:
        """从字典反序列化为 AuditLogEntry"""
        if d.get("operation_time") and isinstance(d["operation_time"], str):
            d["operation_time"] = datetime.fromisoformat(d["operation_time"])
        # 确保 extra 是字典
        if "extra" not in d or not isinstance(d.get("extra"), dict):
            d["extra"] = {}
        return AuditLogEntry(**{
            k: v for k, v in d.items()
            if k in AuditLogEntry.__dataclass_fields__
        })

    # ------------------------------------------------------------------
    # 日志写入
    # ------------------------------------------------------------------

    def log_operation(
        self,
        user_id: str,
        username: str,
        operation_type: str,
        operation_content: str,
        resource_type: str = "",
        resource_id: str = "",
        request_ip: str = "",
        user_agent: str = "",
        role: str = "",
        status: str = "SUCCESS",
        extra: Optional[dict[str, Any]] = None,
    ) -> str:
        """
        写入单条操作审计日志

        记录一次完整操作的全维度信息，包括操作人、操作类型、目标资源、
        请求来源及操作结果。该方法为异步安全设计，日志写入失败不影响主业务流程。

        Args:
            user_id:           操作人唯一标识
            username:          操作人用户名
            operation_type:    操作类型（CREATE / READ / UPDATE / DELETE / EXECUTE）
            operation_content: 操作内容摘要
            resource_type:     目标资源类型
            resource_id:       目标资源标识
            request_ip:        请求来源 IP
            user_agent:        客户端 User-Agent
            role:              操作时的角色
            status:            操作结果（SUCCESS / FAILURE / PENDING）
            extra:             扩展信息字典

        Returns:
            str: 生成的操作日志 ID

        Raises:
            ValueError: 必填字段为空
        """
        if not user_id:
            raise ValueError("user_id 不能为空")
        if not username:
            raise ValueError("username 不能为空")
        if not operation_type:
            raise ValueError("operation_type 不能为空")
        if not operation_content:
            raise ValueError("operation_content 不能为空")

        log_id = str(uuid.uuid4())
        entry = AuditLogEntry(
            log_id=log_id,
            user_id=user_id,
            username=username,
            operation_type=operation_type,
            operation_content=operation_content,
            resource_type=resource_type or "",
            resource_id=resource_id or "",
            request_ip=request_ip or "",
            user_agent=user_agent or "",
            role=role or "",
            operation_time=datetime.utcnow(),
            status=status or "SUCCESS",
            extra=extra or {},
        )

        try:
            with self._lock:
                logs = self._read_logs()
                logs.append(entry)
                self._write_logs(logs)
        except Exception:
            # 日志写入失败不应阻断主业务流程
            pass

        return log_id

    # ------------------------------------------------------------------
    # 日志查询
    # ------------------------------------------------------------------

    def query_logs(
        self,
        query: AuditLogQuery,
    ) -> dict[str, Any]:
        """
        分页条件查询审计日志

        支持按用户、操作类型、资源类型、时间范围等多维度组合筛选，
        返回分页结果与总条数。

        Args:
            query: 查询条件封装对象

        Returns:
            dict: {
                "items":     list[AuditLogEntry],   # 当前页日志列表
                "total":     int,                    # 符合条件的总条数
                "page":      int,                    # 当前页码
                "page_size": int,                    # 每页条数
            }
        """
        try:
            logs = self._read_logs()
        except Exception:
            return {
                "items": [],
                "total": 0,
                "page": query.page,
                "page_size": query.page_size,
            }

        # --- 条件筛选 ---
        filtered = logs

        if query.user_id:
            filtered = [e for e in filtered if e.user_id == query.user_id]

        if query.operation_type:
            filtered = [
                e for e in filtered if e.operation_type == query.operation_type
            ]

        if query.resource_type:
            filtered = [e for e in filtered if e.resource_type == query.resource_type]

        if query.resource_id:
            filtered = [e for e in filtered if e.resource_id == query.resource_id]

        if query.status:
            filtered = [e for e in filtered if e.status == query.status]

        if query.start_time:
            filtered = [
                e
                for e in filtered
                if e.operation_time is not None
                and e.operation_time >= query.start_time
            ]

        if query.end_time:
            filtered = [
                e
                for e in filtered
                if e.operation_time is not None
                and e.operation_time <= query.end_time
            ]

        # --- 排序 ---
        filtered.sort(
            key=lambda e: e.operation_time or datetime.min,
            reverse=query.sort_desc,
        )

        # --- 分页 ---
        total = len(filtered)
        page = max(1, query.page)
        page_size = max(1, min(query.page_size, 200))
        start = (page - 1) * page_size
        end = start + page_size
        items = filtered[start:end]

        return {
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
        }

    def query_logs_by_user(
        self,
        user_id: str,
        start_time: Optional[datetime] = None,
        end_time: Optional[datetime] = None,
        page: int = 1,
        page_size: int = 50,
    ) -> dict[str, Any]:
        """
        按用户查询操作日志（便捷方法）

        对 query_logs 的快捷封装，仅按用户维度筛选。

        Args:
            user_id:    目标用户标识
            start_time: 操作时间起始
            end_time:   操作时间截止
            page:       页码
            page_size:  每页条数

        Returns:
            dict: 同 query_logs 返回值结构
        """
        query = AuditLogQuery(
            user_id=user_id,
            start_time=start_time,
            end_time=end_time,
            page=page,
            page_size=page_size,
        )
        return self.query_logs(query)

    # ------------------------------------------------------------------
    # 日志维护
    # ------------------------------------------------------------------

    def export_logs(
        self,
        query: AuditLogQuery,
        format: str = "json",
    ) -> str:
        """
        导出审计日志

        将符合查询条件的日志导出为指定格式，用于合规审查或离线分析。

        Args:
            query:  查询条件
            format: 导出格式（"json" | "csv"）

        Returns:
            str: 导出文件路径
        """
        result = self.query_logs(query)
        # 导出所有符合条件的记录（不分页）
        # 重新获取全部数据用于导出
        all_query = AuditLogQuery(
            user_id=query.user_id,
            operation_type=query.operation_type,
            resource_type=query.resource_type,
            resource_id=query.resource_id,
            status=query.status,
            start_time=query.start_time,
            end_time=query.end_time,
            page=1,
            page_size=10000,  # 导出上限
            sort_desc=query.sort_desc,
        )
        all_result = self.query_logs(all_query)
        items: list[AuditLogEntry] = all_result.get("items", [])

        # 生成导出文件名
        export_dir = os.path.dirname(self._log_file)
        timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
        filename = f"audit_export_{timestamp}.{format}"
        filepath = os.path.join(export_dir, filename)

        if format == "csv":
            with open(filepath, "w", encoding="utf-8-sig", newline="") as f:
                if items:
                    fieldnames = [
                        "log_id",
                        "user_id",
                        "username",
                        "operation_type",
                        "operation_content",
                        "resource_type",
                        "resource_id",
                        "request_ip",
                        "user_agent",
                        "role",
                        "operation_time",
                        "status",
                    ]
                    writer = csv.DictWriter(f, fieldnames=fieldnames)
                    writer.writeheader()
                    for entry in items:
                        d = self._entry_to_dict(entry)
                        # 展平 extra 为 JSON 字符串
                        d["extra"] = json.dumps(d.get("extra", {}), ensure_ascii=False)
                        row = {k: d.get(k, "") for k in fieldnames}
                        writer.writerow(row)
                else:
                    f.write("")  # 空文件

        else:  # json
            data = [self._entry_to_dict(e) for e in items]
            export_obj = {
                "export_time": datetime.utcnow().isoformat(),
                "total": len(items),
                "items": data,
            }
            with open(filepath, "w", encoding="utf-8") as f:
                json.dump(export_obj, f, ensure_ascii=False, indent=2, default=str)

        return filepath

    def clean_expired_logs(self, retention_days: int = 90) -> int:
        """
        清理过期审计日志

        根据保留天数删除过期记录，用于控制存储容量。

        Args:
            retention_days: 日志保留天数（默认 90 天）

        Returns:
            int: 清理的日志条数
        """
        cutoff = datetime.utcnow() - timedelta(days=retention_days)

        with self._lock:
            logs = self._read_logs()
            original_count = len(logs)
            kept_logs = [
                e
                for e in logs
                if e.operation_time is None or e.operation_time >= cutoff
            ]
            removed_count = original_count - len(kept_logs)

            if removed_count > 0:
                self._write_logs(kept_logs)

        return removed_count

    # ------------------------------------------------------------------
    # Agent 工作流适配
    # ------------------------------------------------------------------

    def log_agent_operation(
        self,
        user_id: str,
        agent_name: str,
        node_name: str,
        input_summary: str,
        output_summary: str = "",
        duration_ms: int = 0,
        status: str = "SUCCESS",
        extra: Optional[dict[str, Any]] = None,
    ) -> str:
        """
        Agent 工作流节点操作留痕

        专为 LangGraph / Agent 工作流设计，记录每个节点执行的输入、输出与耗时。
        后续 LangGraph 节点可在 execute 前后调用此方法，实现全操作链路可追溯。

        典型用法（LangGraph 节点内）:
            audit.log_agent_operation(
                user_id=state.user_id,
                agent_name="rag_agent",
                node_name="retrieve_docs",
                input_summary=str(state.query),
                output_summary=f"检索到 {len(docs)} 篇文档",
                duration_ms=elapsed_ms,
            )

        Args:
            user_id:        操作人标识
            agent_name:     Agent 名称（如 "rag_agent"）
            node_name:      工作流节点名称（如 "retrieve_docs"）
            input_summary:  节点输入摘要
            output_summary: 节点输出摘要
            duration_ms:    节点执行耗时（毫秒）
            status:         执行结果
            extra:          扩展信息（如 token 用量、模型名称等）

        Returns:
            str: 生成的操作日志 ID
        """
        agent_extra = extra or {}
        agent_extra.update({
            "agent_name": agent_name,
            "node_name": node_name,
            "input_summary": input_summary,
            "output_summary": output_summary,
            "duration_ms": duration_ms,
        })

        operation_content = f"[Agent] {agent_name}/{node_name}: {input_summary[:200]}"
        if output_summary:
            operation_content += f" -> {output_summary[:200]}"

        return self.log_operation(
            user_id=user_id,
            username=f"agent:{agent_name}",
            operation_type="EXECUTE",
            operation_content=operation_content,
            resource_type="agent_node",
            resource_id=f"{agent_name}/{node_name}",
            status=status,
            extra=agent_extra,
        )

    def log_agent_session(
        self,
        user_id: str,
        session_id: str,
        agent_name: str,
        total_nodes: int = 0,
        total_duration_ms: int = 0,
        status: str = "SUCCESS",
        extra: Optional[dict[str, Any]] = None,
    ) -> str:
        """
        Agent 会话级别操作留痕

        在一轮 Agent 对话结束后调用，记录整个会话的聚合信息。

        Args:
            user_id:           操作人标识
            session_id:        会话唯一标识
            agent_name:        Agent 名称
            total_nodes:       执行节点总数
            total_duration_ms: 总耗时（毫秒）
            status:            会话整体结果
            extra:             扩展信息

        Returns:
            str: 生成的操作日志 ID
        """
        session_extra = extra or {}
        session_extra.update({
            "agent_name": agent_name,
            "session_id": session_id,
            "total_nodes": total_nodes,
            "total_duration_ms": total_duration_ms,
        })

        operation_content = (
            f"[Agent Session] {agent_name}: session={session_id}, "
            f"nodes={total_nodes}, duration={total_duration_ms}ms"
        )

        return self.log_operation(
            user_id=user_id,
            username=f"agent:{agent_name}",
            operation_type="EXECUTE",
            operation_content=operation_content,
            resource_type="agent_session",
            resource_id=session_id,
            status=status,
            extra=session_extra,
        )
