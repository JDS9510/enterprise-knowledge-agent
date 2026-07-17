"""
统一响应工具模块

为所有 API 接口提供标准化的成功/失败响应格式函数。
所有路由模块统一复用本模块定义的响应规范，确保前后端接口契约一致。

响应格式规范:
    成功响应:
        {
            "code": 200,
            "message": "success",
            "data": <任意类型>
        }

    失败响应:
        {
            "code": <错误码>,
            "message": "<错误描述>",
            "data": null
        }

    分页响应（data 字段扩展）:
        {
            "code": 200,
            "message": "success",
            "data": {
                "items": [...],
                "total": <总数>,
                "page": <当前页码>,
                "page_size": <每页条数>
            }
        }
"""

from typing import Any, Optional

from fastapi.responses import JSONResponse


# ---------------------------------------------------------------------------
# 标准化响应格式
# ---------------------------------------------------------------------------

def success_response(
    data: Any = None,
    message: str = "success",
    status_code: int = 200,
) -> JSONResponse:
    """
    标准化成功响应

    所有业务接口成功返回时统一调用此函数，保证响应格式一致。

    Args:
        data:       返回的业务数据，可为 dict / list / str / None
        message:    成功提示信息，默认 "success"
        status_code: HTTP 状态码，默认 200

    Returns:
        JSONResponse: 包含标准化 JSON body 的 FastAPI 响应对象

    示例:
        return success_response(data={"user_id": "u1", "role": "admin"})
        return success_response(data=page_result)
    """
    body: dict[str, Any] = {
        "code": 200,
        "message": message,
        "data": data,
    }
    return JSONResponse(content=body, status_code=status_code)


def error_response(
    code: int = -1,
    message: str = "error",
    data: Any = None,
    status_code: int = 400,
) -> JSONResponse:
    """
    标准化失败响应

    所有业务接口异常/校验失败时统一调用此函数，保证错误格式一致。

    Args:
        code:       业务错误码，默认 -1（通用错误）
        message:    错误描述信息
        data:       附加错误数据（如字段校验详情），默认 None
        status_code: HTTP 状态码，默认 400

    Returns:
        JSONResponse: 包含标准化错误 JSON body 的 FastAPI 响应对象

    示例:
        return error_response(code=1001, message="用户名或密码错误", status_code=401)
        return error_response(code=2001, message="文档不存在", status_code=404)
    """
    body: dict[str, Any] = {
        "code": code,
        "message": message,
        "data": data,
    }
    return JSONResponse(content=body, status_code=status_code)


# ---------------------------------------------------------------------------
# 便捷响应函数（推荐新接口使用）
# ---------------------------------------------------------------------------

def success(data: Any = None, message: str = "success") -> dict[str, Any]:
    """
    成功响应便捷函数

    返回标准化成功响应字典，FastAPI 自动序列化为 JSON。
    所有新接口推荐使用此函数。

    Args:
        data:    返回的业务数据，可为 dict / list / str / None
        message: 成功提示信息，默认 "success"

    Returns:
        dict: {"code": 200, "message": message, "data": data}

    示例:
        return success(data={"user_id": "u1", "role": "admin"})
        return success(message="操作成功")
    """
    return {"code": 200, "message": message, "data": data}


def error(message: str = "error", code: int = 400) -> dict[str, Any]:
    """
    失败响应便捷函数

    返回标准化失败响应字典，FastAPI 自动序列化为 JSON。
    所有新接口推荐使用此函数。

    Args:
        message: 错误描述信息
        code:    业务错误码，默认 400

    Returns:
        dict: {"code": code, "message": message, "data": None}

    示例:
        return error(message="用户名或密码错误", code=401)
        return error(message="参数不能为空", code=400)
    """
    return {"code": code, "message": message, "data": None}


# ---------------------------------------------------------------------------
# 分页响应便捷函数
# ---------------------------------------------------------------------------

def paginated_response(
    items: list[Any],
    total: int,
    page: int,
    page_size: int,
    message: str = "success",
) -> JSONResponse:
    """
    标准化分页成功响应

    对 success_response 的分页场景封装，自动组装分页数据结构。

    Args:
        items:     当前页数据列表
        total:     符合查询条件的总记录数
        page:      当前页码（从 1 开始）
        page_size: 每页条数
        message:   成功提示信息

    Returns:
        JSONResponse: 标准化分页响应

    示例:
        return paginated_response(
            items=log_list, total=150, page=1, page_size=20,
        )
    """
    return success_response(
        data={
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
        },
        message=message,
    )
