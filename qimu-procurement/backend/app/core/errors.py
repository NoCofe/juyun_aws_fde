"""统一错误格式（契约第 2 节）：{"error": {"code": "...", "message": "中文说明", "details": {}}}。

各单元只抛 AppError，不自己拼错误响应。
"""

import logging
from collections.abc import Awaitable, Callable
from typing import Any

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger(__name__)

WRITE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


class AppError(Exception):
    """业务或权限错误。http_status 决定 HTTP 状态码，code 是机器可读的错误码。"""

    def __init__(
        self,
        http_status: int,
        code: str,
        message: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.http_status = http_status
        self.code = code
        self.message = message
        self.details: dict[str, Any] = details or {}


def error_response(
    http_status: int, code: str, message: str, details: dict[str, Any] | None = None
) -> JSONResponse:
    body = {"error": {"code": code, "message": message, "details": details or {}}}
    return JSONResponse(status_code=http_status, content=body)


_HTTP_CODES: dict[int, tuple[str, str]] = {
    400: ("BAD_REQUEST", "请求不合法"),
    401: ("UNAUTHENTICATED", "未登录或会话已过期"),
    403: ("FORBIDDEN", "没有权限"),
    404: ("NOT_FOUND", "不存在"),
    405: ("METHOD_NOT_ALLOWED", "不支持的请求方法"),
}


async def _app_error_handler(_: Request, exc: Exception) -> Response:
    assert isinstance(exc, AppError)
    return error_response(exc.http_status, exc.code, exc.message, exc.details)


async def _validation_error_handler(_: Request, exc: Exception) -> Response:
    assert isinstance(exc, RequestValidationError)
    errors = [
        {"loc": [str(part) for part in item.get("loc", ())], "msg": str(item.get("msg", ""))}
        for item in exc.errors()
    ]
    return error_response(400, "BAD_REQUEST", "请求参数不正确", {"errors": errors})


async def _http_error_handler(_: Request, exc: Exception) -> Response:
    assert isinstance(exc, StarletteHTTPException)
    code, message = _HTTP_CODES.get(exc.status_code, ("HTTP_ERROR", "请求失败"))
    return error_response(exc.status_code, code, message)


async def _unhandled_error_handler(request: Request, exc: Exception) -> Response:
    logger.exception("未处理的错误：%s %s", request.method, request.url.path)
    return error_response(500, "INTERNAL_ERROR", "服务器内部错误")


def _is_json(request: Request) -> bool:
    media_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    return media_type == "application/json"


async def require_json_body(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """所有写请求（含无请求体）必须声明 application/json，阻止跨站简单请求。"""
    # MCP is stateless and rejects DELETE itself (no session to terminate).
    # JSON is still required for its POST messages, and no other route is exempt.
    if request.url.path == "/mcp" and request.method == "DELETE":
        return await call_next(request)
    if request.method in WRITE_METHODS and not _is_json(request):
        return error_response(400, "BAD_REQUEST", "请求体必须是 application/json")
    return await call_next(request)


def install_error_handling(app: FastAPI) -> None:
    app.add_exception_handler(AppError, _app_error_handler)
    app.add_exception_handler(RequestValidationError, _validation_error_handler)
    app.add_exception_handler(StarletteHTTPException, _http_error_handler)
    app.add_exception_handler(Exception, _unhandled_error_handler)
    app.middleware("http")(require_json_body)
