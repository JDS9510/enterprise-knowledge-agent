"""
身份认证与分级权限管控模块

提供 JWT 令牌签发/校验、三级角色权限控制，以及 FastAPI 全局依赖注入入口。
所有密钥与配置统一从 .env 读取，不硬编码。
"""

import os
from datetime import datetime, timedelta
from typing import Optional

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt


# ---------------------------------------------------------------------------
# 角色枚举
# ---------------------------------------------------------------------------

VALID_ROLES = frozenset({"admin", "user", "guest"})
"""三级角色：admin（管理员）、user（普通用户）、guest（访客）"""

# 角色继承链：admin → user → guest
ROLE_HIERARCHY: dict[str, int] = {
    "guest": 0,
    "user": 1,
    "admin": 2,
}
"""角色权重，高权角色自动拥有低权角色的所有权限"""


# ---------------------------------------------------------------------------
# AuthService
# ---------------------------------------------------------------------------

class AuthService:
    """
    身份认证与分级权限管控服务（单例模式）

    统一从环境变量 JWT_SECRET_KEY 获取签名密钥，提供令牌生命周期管理
    与三级角色权限校验能力。所有方法均为纯逻辑接口，无外部副作用依赖。

    使用方式:
        auth = AuthService()
        token = auth.generate_token(user_id="u1", role="admin")
        payload = auth.verify_token(token)
        auth.check_role_permission(role="user", required_role="admin")
    """

    _instance: Optional["AuthService"] = None

    def __new__(cls) -> "AuthService":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self) -> None:
        if self._initialized:
            return
        self._secret_key: str = os.getenv("JWT_SECRET_KEY", "")
        self._algorithm: str = "HS256"
        self._token_expire_minutes: int = int(
            os.getenv("JWT_EXPIRE_MINUTES", "1440")
        )  # 默认 24 小时
        self._initialized = True

    # ------------------------------------------------------------------
    # 配置属性
    # ------------------------------------------------------------------

    @property
    def secret_key(self) -> str:
        """从 .env 读取 JWT 签名密钥"""
        return self._secret_key

    @property
    def algorithm(self) -> str:
        """JWT 签名算法"""
        return self._algorithm

    @property
    def token_expire_minutes(self) -> int:
        """Token 默认过期时间（分钟）"""
        return self._token_expire_minutes

    # ------------------------------------------------------------------
    # 令牌管理
    # ------------------------------------------------------------------

    def generate_token(
        self,
        user_id: str,
        role: str,
        username: str = "",
        expires_delta: Optional[timedelta] = None,
    ) -> str:
        """
        签发 JWT 访问令牌

        使用 JWT_SECRET_KEY 对 payload 签名，生成包含用户身份与角色
        的加密令牌，用于后续接口请求验证。

        Args:
            user_id:       用户唯一标识
            role:          用户角色，必须为 "admin" / "user" / "guest" 之一
            username:      用户名（可选）
            expires_delta: 自定义过期时长，None 则使用默认配置

        Returns:
            str: 签发的 JWT 令牌字符串

        Raises:
            ValueError: role 不在 VALID_ROLES 中
        """
        if not user_id:
            raise ValueError("user_id 不能为空")
        if role not in VALID_ROLES:
            raise ValueError(f"无效的角色: {role}，必须为 {VALID_ROLES} 之一")

        expire = datetime.utcnow() + (
            expires_delta
            if expires_delta is not None
            else timedelta(minutes=self._token_expire_minutes)
        )

        payload = {
            "user_id": user_id,
            "username": username or "",
            "role": role,
            "exp": expire,
            "iat": datetime.utcnow(),
        }

        token: str = jwt.encode(payload, self._secret_key, algorithm=self._algorithm)
        return token

    def verify_token(self, token: str) -> Optional[dict]:
        """
        校验 JWT 令牌合法性

        解析并验证 token 签名、过期时间，返回解码后的 payload。
        校验失败时返回 None。

        Args:
            token: 待校验的 JWT 令牌字符串

        Returns:
            dict | None: 解码后的 payload，至少包含 user_id、role、exp 字段；
                         校验失败返回 None
        """
        if not token:
            return None

        try:
            payload: dict = jwt.decode(
                token, self._secret_key, algorithms=[self._algorithm]
            )
            # 确保必要字段存在
            if "user_id" not in payload or "role" not in payload:
                return None
            return payload
        except JWTError:
            return None
        except Exception:
            return None

    # ------------------------------------------------------------------
    # 权限校验
    # ------------------------------------------------------------------

    def check_role_permission(
        self,
        role: str,
        required_role: str,
    ) -> bool:
        """
        三级角色权限校验

        基于角色权重链（ROLE_HIERARCHY）判断当前角色是否满足最低权限要求。
        高权角色自动拥有低权角色权限（admin > user > guest）。

        Args:
            role:          当前用户的角色标识
            required_role: 接口/资源所需的最低角色

        Returns:
            bool: True 表示权限满足，False 表示权限不足

        Raises:
            ValueError: role 或 required_role 不在 VALID_ROLES 中
        """
        if role not in VALID_ROLES:
            raise ValueError(f"无效的角色: {role}，必须为 {VALID_ROLES} 之一")
        if required_role not in VALID_ROLES:
            raise ValueError(
                f"无效的所需权限角色: {required_role}，必须为 {VALID_ROLES} 之一"
            )

        return ROLE_HIERARCHY.get(role, -1) >= ROLE_HIERARCHY.get(required_role, -1)

    def require_role(self, role: str, required_role: str) -> None:
        """
        断言当前角色满足所需权限，不满足则直接抛出 403

        这是 check_role_permission 的便捷封装，适用于接口内快速拦截。

        Args:
            role:          当前用户的角色标识
            required_role: 接口/资源所需的最低角色

        Raises:
            HTTPException 403: 权限不足
        """
        if not self.check_role_permission(role, required_role):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"权限不足：当前角色 {role} 不满足所需的最低权限 {required_role}",
            )


# ---------------------------------------------------------------------------
# 认证依赖注入
# ---------------------------------------------------------------------------

_bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer_scheme),
) -> dict:
    """
    FastAPI 依赖注入：全局权限校验入口

    从请求头 Authorization: Bearer <token> 中提取并验证 JWT 令牌，
    返回当前请求的用户身份信息。所有需要登录保护的接口路由均复用此依赖。

    用法:
        @app.get("/api/secure")
        def secure_endpoint(user: dict = Depends(get_current_user)):
            ...

    Args:
        request:     FastAPI Request 对象
        credentials: HTTP Bearer 令牌凭证（自动提取）

    Returns:
        dict: 当前用户信息，至少包含:
            - user_id (str): 用户唯一标识
            - role (str):    用户角色

    Raises:
        HTTPException 401: 未提供令牌或令牌无效
    """
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="未提供认证令牌，请在 Authorization 头中携带 Bearer token",
        )

    auth_service = AuthService()
    payload = auth_service.verify_token(credentials.credentials)

    if payload is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="令牌无效或已过期，请重新登录获取新令牌",
        )

    return payload


def require_admin(
    user: dict = Depends(get_current_user),
) -> dict:
    """
    依赖注入：要求当前用户为 admin 角色

    基于 get_current_user 的二次封装，仅允许管理员调用。
    使用方法同 get_current_user。

    Args:
        user: 由 get_current_user 解析的用户信息

    Returns:
        dict: 已验证的 admin 用户信息

    Raises:
        HTTPException 403: 当前用户非 admin
    """
    auth_service = AuthService()
    auth_service.require_role(user.get("role", ""), "admin")
    return user
