"""
身份认证路由模块

提供账号登录、用户信息查询等认证相关接口。
所有接口统一返回 common.response 定义的标准响应格式。
权限校验通过 security.auth 模块的依赖注入完成。
"""

import logging

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.common.response import error, success
from app.security.auth import AuthService, get_current_user

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# 路由实例
# ---------------------------------------------------------------------------

router = APIRouter(prefix="/auth")

# ---------------------------------------------------------------------------
# 请求/响应数据模型
# ---------------------------------------------------------------------------


class LoginRequest(BaseModel):
    """
    登录请求体

    Attributes:
        username: 用户账号名
        password: 用户密码（明文传输，生产环境应配合 HTTPS）
    """

    username: str = Field(..., description="用户账号名", min_length=2, max_length=64)
    password: str = Field(..., description="用户密码", min_length=6, max_length=128)


class LoginResponse(BaseModel):
    """
    登录成功响应数据

    Attributes:
        access_token: 签发的 JWT 访问令牌
        token_type:   令牌类型，固定 "Bearer"
        expires_in:   令牌有效期（秒）
        user_id:      用户唯一标识
        role:         用户角色
    """

    access_token: str = Field(..., description="JWT 访问令牌")
    token_type: str = Field("Bearer", description="令牌类型")
    expires_in: int = Field(..., description="令牌有效期（秒）")
    user_id: str = Field(..., description="用户唯一标识")
    role: str = Field(..., description="用户角色")


class UserInfoResponse(BaseModel):
    """
    当前用户信息响应数据

    Attributes:
        user_id:  用户唯一标识
        username: 用户账号名
        role:     用户角色（admin / user / guest）
    """

    user_id: str = Field(..., description="用户唯一标识")
    username: str = Field(..., description="用户账号名")
    role: str = Field(..., description="用户角色")


# ---------------------------------------------------------------------------
# 开发阶段内置测试账号（无需数据库）
# ---------------------------------------------------------------------------

_TEST_ACCOUNTS: dict[str, dict[str, str]] = {
    "admin": {"user_id": "admin-001", "username": "admin", "password": "123456", "role": "admin"},
    "user": {"user_id": "user-001", "username": "user", "password": "123456", "role": "user"},
}
"""内置固定测试账号，开发/演示阶段使用，后续对接数据库后移除"""

# ---------------------------------------------------------------------------
# 接口定义
# ---------------------------------------------------------------------------


@router.post(
    "/login",
    response_model=None,
    summary="账号登录生成 JWT 令牌",
    description="校验用户名与密码，签发带有用户身份与角色的 JWT 访问令牌。",
)
async def login(body: LoginRequest):
    """
    POST /login — 账号登录

    校验流程（预留）:
        1. 根据 username 查询用户信息（对接用户数据源）
        2. 验证 password 哈希匹配
        3. 调用 AuthService.generate_token() 签发 JWT
        4. 返回 access_token 与用户基本信息

    Args:
        body: LoginRequest — 包含 username / password

    Returns:
        success_response(data=LoginResponse) — 登录成功
        error_response(code=1001)            — 用户名或密码错误
    """
    # ---- 参数空值校验 ----
    username = (body.username or "").strip()
    password = body.password or ""
    if not username or not password:
        logger.warning("用户登录失败: 用户名或密码为空, username=%s", username or "(空)")
        return error(message="用户名和密码不能为空", code=400)

    logger.info("用户尝试登录: username=%s", username)

    # ---- 校验测试账号 ----
    account = _TEST_ACCOUNTS.get(username)
    if account is None or account["password"] != password:
        logger.warning("用户登录失败: 用户名或密码错误, username=%s", username)
        return error(message="用户名或密码错误", code=401)

    # ---- 签发 JWT ----
    auth_service = AuthService()
    token = auth_service.generate_token(
        user_id=account["user_id"],
        role=account["role"],
        username=account["username"],
    )

    logger.info("用户登录成功: username=%s, role=%s", username, account["role"])

    return success(
        data={
            "access_token": token,
            "token_type": "Bearer",
            "expires_in": auth_service.token_expire_minutes * 60,
            "user_id": account["user_id"],
            "role": account["role"],
        }
    )


@router.get(
    "/user/info",
    response_model=None,
    summary="获取当前用户信息",
    description="根据请求头中的 JWT 令牌解析当前登录用户的基本信息。需要登录态。",
)
async def get_user_info(
    # 权限校验依赖预留：解析请求头 Bearer Token 并校验有效性
    current_user: dict = Depends(get_current_user),
):
    """
    GET /user/info — 获取当前用户信息

    校验流程（预留）:
        1. get_current_user 依赖自动从 Authorization 头提取并校验 JWT
        2. 从 token payload 中读取 user_id、role 等字段
        3. 可选：查询数据库获取更详细的用户资料

    Permissions:
        需要有效的 JWT 令牌（任意角色）

    Args:
        current_user: 由 get_current_user 依赖注入的用户信息字典

    Returns:
        success_response(data=UserInfoResponse) — 用户信息
        error_response(code=1002, status_code=401) — 令牌无效或已过期
    """
    # ---- 从 token payload 提取用户信息 ----
    user_id = current_user.get("user_id", "")
    username = current_user.get("username", "")
    role = current_user.get("role", "")

    logger.info("查询用户信息: user_id=%s, username=%s, role=%s", user_id, username, role)

    return success(
        data={
            "user_id": user_id,
            "username": username,
            "role": role,
        }
    )
