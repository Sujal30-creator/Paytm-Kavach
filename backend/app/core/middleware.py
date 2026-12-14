"""Request context middleware: request IDs, access logging and the 500 envelope."""

import re
import time
import uuid

from fastapi import HTTPException
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.error_handlers import error_response, unhandled_exception_response
from app.core.errors import ERROR_SPECS
from app.core.logging import get_logger, log_event, request_id_var, session_prefix_var

REQUEST_ID_HEADER = "X-Request-ID"
_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{8,64}$")
logger = get_logger("request")


def _incoming_request_id(scope: Scope) -> str | None:
    for name, value in scope.get("headers", []):
        if name == b"x-request-id":
            candidate = value.decode("latin-1")
            return candidate if _REQUEST_ID_RE.match(candidate) else None
    return None


def _route_template(scope: Scope) -> str:
    """Path with matched path parameters replaced by their names (never raw identifiers)."""
    if "endpoint" not in scope:
        return "unmatched"
    path: str = scope.get("path", "")
    for name, value in (scope.get("path_params") or {}).items():
        head, sep, tail = path.rpartition(str(value))
        if sep:
            path = f"{head}{{{name}}}{tail}"
    return path


class RequestContextMiddleware:
    """Pure ASGI middleware. Never reads or logs request or response bodies."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = _incoming_request_id(scope) or uuid.uuid4().hex[:16]
        scope.setdefault("state", {})["request_id"] = request_id
        id_token = request_id_var.set(request_id)
        session_token = session_prefix_var.set(None)
        started = time.perf_counter()
        status = 500
        response_started = False

        async def send_wrapper(message: Message) -> None:
            nonlocal status, response_started
            if message["type"] == "http.response.start":
                response_started = True
                status = message["status"]
                message.setdefault("headers", [])
                MutableHeaders(scope=message)[REQUEST_ID_HEADER] = request_id
            await send(message)

        try:
            try:
                await self.app(scope, receive, send_wrapper)
            except Exception as exc:
                # Only the exception type is logged. Its message may contain user input.
                log_event(
                    logger,
                    "request.unhandled_error",
                    level=40,
                    error_type=type(exc).__name__,
                    error_code="internal_error",
                )
                if response_started:
                    raise
                response = unhandled_exception_response(request_id)
                await response(scope, receive, send_wrapper)
        finally:
            route = _route_template(scope)
            log_event(
                logger,
                "request.completed",
                method=scope.get("method", ""),
                route=route,
                status=status,
                duration_ms=round((time.perf_counter() - started) * 1000, 2),
            )
            request_id_var.reset(id_token)
            session_prefix_var.reset(session_token)


class BodyLimitMiddleware:
    """Limit request bodies by the bytes actually received, not only by ``Content-Length``.

    ``limits`` maps ``(METHOD, path)`` to a maximum body size in bytes. A declared
    ``Content-Length`` above the limit is rejected before the body is read. For every request
    the received bytes are counted, and a 413 is raised as soon as the limit is exceeded, which
    stops JSON and multipart parsing early, including for chunked requests with no length.
    """

    def __init__(
        self,
        app: ASGIApp,
        limits: dict[tuple[str, str], int],
        pattern_limits: list[tuple[str, re.Pattern[str], int]] | None = None,
    ) -> None:
        self.app = app
        self.limits = limits
        # (METHOD, compiled full-match pattern, bytes) for routes with a path parameter.
        self.pattern_limits = pattern_limits or []

    def _limit_for(self, method: str, path: str) -> int | None:
        exact = self.limits.get((method, path))
        if exact is not None:
            return exact
        for pattern_method, pattern, size in self.pattern_limits:
            if pattern_method == method and pattern.fullmatch(path):
                return size
        return None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        limit = self._limit_for(scope["method"], scope["path"])
        if limit is None:
            await self.app(scope, receive, send)
            return

        declared = _declared_length(scope)
        if declared is not None and declared > limit:
            spec = ERROR_SPECS["payload_too_large"]
            request_id = scope.get("state", {}).get("request_id", "unknown")
            response = error_response(
                code="payload_too_large",
                message=spec.message,
                status=spec.status,
                request_id=request_id,
            )
            await response(scope, receive, send)
            return

        received = 0

        async def counting_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    raise HTTPException(status_code=413)
            return message

        await self.app(scope, counting_receive, send)


def _declared_length(scope: Scope) -> int | None:
    for name, value in scope.get("headers", []):
        if name == b"content-length":
            try:
                return int(value)
            except ValueError:
                return None
    return None
