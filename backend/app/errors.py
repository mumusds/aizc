"""Every error leaves as the contract's Error object (docs/07): code, message, retryable, trace_id, details.

Messages are short Chinese safety notices (docs/07); the interface maps `code` to its own copy. Request validation
errors list only the offending field paths, never the submitted values, so passwords and tokens cannot echo back.
"""

import logging
import traceback
import uuid
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.db import RuntimeRoleError

log = logging.getLogger("techvault.api")


def exception_summary(exc: BaseException) -> str:
    """Exception types, SQLSTATE and code locations for the log, without any exception text.

    Database diagnostics can echo the offending value (`invalid input syntax for type uuid: "..."`), and that value may
    be note text or vault ciphertext, so messages never reach the log (S-M7, ADR-028). The trace id ties the line to
    the request for replay.
    """
    parts, seen = [], set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        frames = traceback.extract_tb(current.__traceback__)[-5:]
        where = "; ".join(f"{frame.filename.rsplit('/', 1)[-1]}:{frame.lineno} {frame.name}" for frame in frames)
        sqlstate = getattr(getattr(current, "orig", None), "sqlstate", None) or getattr(current, "sqlstate", None)
        label = f"{type(current).__module__}.{type(current).__qualname__}"
        parts.append(label + (f" sqlstate={sqlstate}" if sqlstate else "") + (f" at {where}" if where else ""))
        current = current.__cause__ or current.__context__
    return " <- ".join(parts)


class ApiError(Exception):
    def __init__(
        self,
        status: int,
        code: str,
        message: str,
        *,
        retryable: bool = False,
        details: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(code)
        self.status, self.code, self.message = status, code, message
        self.retryable, self.details, self.headers = retryable, details or {}, headers


def unauthenticated() -> ApiError:
    return ApiError(401, "unauthenticated", "请先登录。")


def not_found() -> ApiError:
    # Also used for objects in another workspace, so a 404 never confirms that something exists elsewhere.
    return ApiError(404, "not_found", "不存在或无权访问。")


def rate_limited(retry_after: int) -> ApiError:
    return ApiError(
        429, "rate_limited", "尝试次数过多，请稍后再试。", retryable=True, headers={"Retry-After": str(retry_after)}
    )


def trace_id(request: Request) -> str:
    value = getattr(request.state, "trace_id", None)
    if value is None:
        value = request.state.trace_id = uuid.uuid4().hex
    return str(value)


def _response(request: Request, error: ApiError) -> JSONResponse:
    body = {
        "error": {
            "code": error.code,
            "message": error.message,
            "retryable": error.retryable,
            "trace_id": trace_id(request),
            "details": error.details,
        }
    }
    return JSONResponse(body, status_code=error.status, headers=error.headers)


_HTTP_CODES = {
    404: ("not_found", "不存在或无权访问。"),
    405: ("method_not_allowed", "不支持这个请求方法。"),
}


def install(app: FastAPI) -> None:
    @app.middleware("http")
    async def assign_trace_id(request: Request, call_next: Any) -> Any:
        request.state.trace_id = uuid.uuid4().hex
        return await call_next(request)

    @app.exception_handler(ApiError)
    async def api_error(request: Request, exc: ApiError) -> JSONResponse:
        return _response(request, exc)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, exc: RequestValidationError) -> JSONResponse:
        fields = sorted({".".join(str(part) for part in err["loc"]) for err in exc.errors()})
        return _response(request, ApiError(422, "invalid_request", "请求格式不对。", details={"fields": fields}))

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code, message = _HTTP_CODES.get(exc.status_code, ("http_error", "请求无法处理。"))
        return _response(request, ApiError(exc.status_code, code, message))

    @app.exception_handler(RuntimeRoleError)
    async def unsafe_role(request: Request, exc: RuntimeRoleError) -> JSONResponse:
        log.error("refusing to serve: %s", exc)
        return _response(request, ApiError(503, "unavailable", "服务暂不可用。", retryable=True))

    @app.exception_handler(OperationalError)
    async def database_unavailable(request: Request, exc: OperationalError) -> JSONResponse:
        # Connection refused, dropped or timed out. The message can hold the host, so only the class is logged.
        log.warning("database unavailable (trace %s): %s", trace_id(request), type(exc.orig).__name__)
        return _response(request, ApiError(503, "unavailable", "服务暂不可用。", retryable=True))

    @app.exception_handler(Exception)
    async def unexpected(request: Request, exc: Exception) -> JSONResponse:
        log.error("unhandled error (trace %s): %s", trace_id(request), exception_summary(exc))
        return _response(request, ApiError(500, "internal_error", "服务出错了。", retryable=True))
