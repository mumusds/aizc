"""Every error leaves as the contract's Error object (docs/07): code, message, retryable, trace_id, details.

CODES is the error code table: each code has one HTTP status and one retryable flag, whoever raises it, and a
default message. Messages are short Chinese safety notices (docs/07); a call site may give a more specific one, and
the interface maps `code` to its own copy. Nothing internal reaches a response: request validation errors list only
the offending field paths, never the submitted values, so passwords and tokens cannot echo back; any other exception
becomes internal_error (or unavailable, for the database), logged with its trace id but not returned.
"""

import logging
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Receive, Scope, Send

from app.db import RuntimeRoleError
from app.logsafe import exception_summary, install_log_redaction

log = logging.getLogger("techvault.api")


@dataclass(frozen=True)
class Code:
    status: int
    message: str  # the default safety notice
    retryable: bool = False


CODES: Mapping[str, Code] = MappingProxyType(
    {
        "unauthenticated": Code(401, "请先登录。"),
        "invalid_credentials": Code(401, "用户名或密码不对。"),
        "insufficient_scope": Code(403, "权限不足。"),
        "session_required": Code(403, "这个操作只能在网页上登录后进行。"),
        "csrf_failed": Code(403, "页面已过期，请刷新后重试。"),
        "origin_mismatch": Code(403, "请求来源不被允许。"),
        "bootstrap_forbidden": Code(403, "初始化密钥不对。"),
        "not_found": Code(404, "不存在或无权访问。"),  # also for another workspace's objects: never confirms they exist
        "method_not_allowed": Code(405, "不支持这个请求方法。"),
        "already_initialized": Code(409, "已经初始化过了。"),
        "provider_in_use": Code(409, "模型条目被嵌入档案引用。"),
        # A save that is no longer in progress cancelled, or a job that is not a failed save job retried, or one that
        # has used its attempts (ADR-040).
        "invalid_state": Code(409, "现在的状态不能这样操作。"),
        "idempotency_conflict": Code(409, "这个幂等键已经用于另一份不同的请求。"),
        # A probe confirmed for a version of a model entry that is no longer its version (ADR-036 point 6).
        "provider_changed": Code(409, "模型条目已经改动，请重新确认这次测试。"),
        "precondition_failed": Code(412, "内容已被修改，请刷新后重试。"),
        "payload_too_large": Code(413, "内容超出大小限制。"),
        "unsupported_media_type": Code(415, "不支持这种类型。"),
        "invalid_request": Code(422, "请求格式不对。"),
        "cursor_expired": Code(422, "翻页已过期，请重新搜索。"),  # docs/07: a page cursor serves for a short time
        "current_password_invalid": Code(422, "当前密码不对。"),
        # Plaintext secrets in a short input (docs/07 section 1, docs/32 section 5): not saved; the command bar and the
        # extension encrypt on the device. Which inputs count is T001's and T037's.
        "secret_in_plaintext": Code(422, "内容里有明文密钥，没有保存。请在知藏的命令栏或扩展里保存，它们在本机加密。"),
        "rate_limited": Code(429, "尝试次数过多，请稍后再试。", retryable=True),
        "internal_error": Code(500, "服务出错了。", retryable=True),
        "unavailable": Code(503, "服务暂不可用。", retryable=True),
        # No secret_key in app_config.json: a model key cannot be stored (ADR-036 point 1).
        "encryption_unavailable": Code(503, "服务端没有配置加密密钥，暂时不能保存模型密钥。"),
    }
)
HTTP_ERROR = "http_error"  # any other status the framework itself raises; its status is the framework's


class ApiError(Exception):
    """An error from the code table; raising a code that is not in it fails at once (KeyError).

    Its code is read-only, and its status and retryable flag are read from the table each time: no caller can turn
    a 412 into anything else.
    """

    def __init__(
        self,
        code: str,
        message: str | None = None,
        *,
        details: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        spec = CODES[code]
        super().__init__(code)
        self._code = code
        self.message = message or spec.message
        self.details, self.headers = details or {}, headers

    @property
    def code(self) -> str:
        return self._code

    @property
    def status(self) -> int:
        return CODES[self._code].status

    @property
    def retryable(self) -> bool:
        return CODES[self._code].retryable


def unauthenticated() -> ApiError:
    return ApiError("unauthenticated")


def not_found() -> ApiError:
    return ApiError("not_found")


def rate_limited(retry_after: int) -> ApiError:
    return ApiError("rate_limited", headers={"Retry-After": str(retry_after)})


def trace_id(request: Request) -> str:
    value = getattr(request.state, "trace_id", None)
    if value is None:
        value = request.state.trace_id = uuid.uuid4().hex
    return str(value)


def _response(request: Request, error: ApiError) -> JSONResponse:
    return _body(request, error.status, error.code, error.message, error.retryable, error.details, error.headers)


def error_response(request: Request, error: ApiError) -> JSONResponse:
    """The error body the handlers give, for code that answers before a route runs (an ASGI middleware)."""
    return _response(request, error)


def _body(
    request: Request,
    status: int,
    code: str,
    message: str,
    retryable: bool,
    details: dict[str, Any],
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    trace = trace_id(request)
    body = {"error": {"code": code, "message": message, "retryable": retryable, "trace_id": trace, "details": details}}
    return JSONResponse(body, status_code=status, headers=headers)


_HTTP_CODES = {404: "not_found", 405: "method_not_allowed"}
_KEPT_HEADERS = ("allow", "retry-after", "www-authenticate")  # still true of the new body; content headers are not


class TraceId:
    """An ASGI middleware: each HTTP request's trace id (trace_id), given before anything reads it. A plain one, not
    Starlette's BaseHTTPMiddleware (@app.middleware("http")): that one hands the reply on through a stream of its own
    and takes the server's receive from the application, so a streamed reply is read a piece ahead of a slow client
    (two pieces of an original in memory, ADR-051 point 2). This one passes receive and send on as they are."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            scope.setdefault("state", {})["trace_id"] = uuid.uuid4().hex
        await self.app(scope, receive, send)


def install(app: FastAPI) -> None:
    install_log_redaction()
    app.add_middleware(TraceId)

    @app.exception_handler(ApiError)
    async def api_error(request: Request, exc: ApiError) -> JSONResponse:
        return _response(request, exc)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, exc: RequestValidationError) -> JSONResponse:
        fields = sorted({".".join(str(part) for part in err["loc"]) for err in exc.errors()})
        return _response(request, ApiError("invalid_request", details={"fields": fields}))

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        headers = {name: value for name, value in (exc.headers or {}).items() if name.lower() in _KEPT_HEADERS}
        if exc.status_code in _HTTP_CODES:
            return _response(request, ApiError(_HTTP_CODES[exc.status_code], headers=headers))
        retryable = exc.status_code == 429 or exc.status_code >= 500
        return _body(request, exc.status_code, HTTP_ERROR, "请求无法处理。", retryable, {}, headers)

    @app.exception_handler(RuntimeRoleError)
    async def unsafe_role(request: Request, exc: RuntimeRoleError) -> JSONResponse:
        log.error("refusing to serve (trace %s): %s", trace_id(request), exc)
        return _response(request, ApiError("unavailable"))

    @app.exception_handler(OperationalError)
    async def database_unavailable(request: Request, exc: OperationalError) -> JSONResponse:
        # Connection refused, dropped or timed out. The message can hold the host, so only the class is logged.
        log.warning("database unavailable (trace %s): %s", trace_id(request), type(exc.orig).__name__)
        return _response(request, ApiError("unavailable"))

    @app.exception_handler(Exception)
    async def unexpected(request: Request, exc: Exception) -> JSONResponse:
        log.error("unhandled error (trace %s): %s", trace_id(request), exception_summary(exc))
        return _response(request, ApiError("internal_error"))
