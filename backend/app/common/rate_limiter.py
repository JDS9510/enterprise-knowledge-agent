"""
简单用户级接口限流工具模块

基于用户 ID + 接口名的内存级调用频率控制，不新增第三方依赖。
每个用户独立计数，按分钟窗口（60 秒）滑动统计。

使用方式:
    from app.common.rate_limiter import require_rate_limit

    @router.post("/some-api")
    async def some_api(
        ...,
        _rl: bool = Depends(require_rate_limit("endpoint_key", limit=5, label="某某接口")),
    ):
        ...
"""

import logging
import threading
import time
from collections import defaultdict
from typing import Dict, List

from fastapi import Depends, HTTPException, status

from app.security.auth import get_current_user

logger = logging.getLogger(__name__)


class RateLimiter:
    """
    内存级用户接口限流器（线程安全）

    基于滑动时间窗口：以当前时间戳为基准，清理窗口外的旧记录，
    仅统计窗口内的有效调用次数，超出上限时拒绝请求。
    """

    def __init__(self) -> None:
        # key = "user_id:endpoint" → 最近调用时间戳列表
        self._store: Dict[str, List[float]] = defaultdict(list)
        self._lock = threading.Lock()

    def is_allowed(
        self,
        user_id: str,
        endpoint: str,
        limit: int,
        window: float = 60.0,
    ) -> bool:
        """
        判断用户是否允许调用指定接口

        Args:
            user_id:  用户唯一标识
            endpoint: 接口标识（用于区分不同接口的计数器）
            limit:    时间窗口内允许的最大调用次数
            window:   时间窗口大小（秒），默认 60 秒

        Returns:
            bool: True 表示允许调用（已记录本次），False 表示超出限制
        """
        key = f"{user_id}:{endpoint}"
        with self._lock:
            now = time.time()
            # ---- 清理窗口外的旧记录 ----
            self._store[key] = [t for t in self._store[key] if now - t < window]
            # ---- 判断是否超限 ----
            if len(self._store[key]) >= limit:
                return False
            # ---- 记录本次调用 ----
            self._store[key].append(now)
            return True


# ---------------------------------------------------------------------------
# 模块级单例
# ---------------------------------------------------------------------------

_rate_limiter = RateLimiter()


def require_rate_limit(endpoint: str, limit: int, label: str = ""):
    """
    FastAPI 依赖工厂：为指定接口创建频率限制校验依赖

    该依赖内部使用 get_current_user 获取当前用户身份，根据 user_id + endpoint
    做独立计数。超出限制时抛出 HTTP 429（由全局异常处理器转为统一错误响应），
    不会进入接口内的业务执行逻辑。

    Args:
        endpoint: 接口标识（如 "chat"、"upload"），用于区分不同计数桶
        limit:    每分钟允许的最大调用次数
        label:    接口中文名（如 "问答"、"文档上传"），用于错误提示

    Returns:
        FastAPI 依赖函数（可直接用于 Depends）
    """

    def _check(current_user: dict = Depends(get_current_user)):
        try:
            # ── 安全提取用户 ID ──
            user_id = ""
            if isinstance(current_user, dict):
                user_id = current_user.get("user_id", current_user.get("sub", ""))
                if not user_id:
                    user_id = current_user.get("username", "")
            # 无法获取用户标识时直接放行，不限流（未登录由 auth 层拦截）
            if not user_id:
                return True

            display = label or endpoint
            if not _rate_limiter.is_allowed(user_id, endpoint, limit):
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=f"请求过于频繁，{display}接口每分钟限制 {limit} 次，请稍后重试",
                )
            return True

        except HTTPException:
            # 预期的限流拒绝，继续向上抛出
            raise
        except Exception:
            # 任何非预期异常（锁错误、内存不足等）均静默放行，不影响业务
            logger.warning(
                "限流校验异常，跳过限流放行请求: endpoint=%s, limit=%d",
                endpoint, limit, exc_info=True,
            )
            return True

    return _check
