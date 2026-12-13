"""Exception handlers that produce the standard error envelope."""

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.errors import ERROR_SPECS, AppError

UNKNOWN_REQUEST_ID = "unknown"


def request_id_of(request: Request) -> str:
    return getattr(request.state, "request_id", UNKNOWN_REQUEST_ID)


def error_response(
    *,
    code: str,
    message: str,
    status: int,
    request_id: str,
    details: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    body = {
        "error": {"code": code, "message": message, "details": details, "request_id": request_id}
    }
    return JSONResponse(status_code=status, content=body, headers=headers)


def unhandled_exception_response(request_id: str) -> JSONResponse:
    spec = ERROR_SPECS["internal_error"]
    return error_response(
        code="internal_error", message=spec.message, status=spec.status, request_id=request_id
    )


async def _app_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, AppError)
    return error_response(
        code=exc.code,
        message=exc.message,
        status=exc.status,
        details=exc.details,
        headers=exc.headers,
        request_id=request_id_of(request),
    )


async def _validation_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    # Only locations and reasons are returned. Submitted values are never echoed.
    fields = [
        {"location": ".".join(str(part) for part in err["loc"]), "reason": err["msg"]}
        for err in exc.errors()
    ]
    spec = ERROR_SPECS["validation_error"]
    return error_response(
        code="validation_error",
        message=spec.message,
        status=spec.status,
        details={"fields": fields},
        request_id=request_id_of(request),
    )


async def _http_exception(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)
    mapping = {
        404: "not_found",
        405: "method_not_allowed",
        413: "payload_too_large",
        415: "unsupported_media_type",
    }
    code = mapping.get(exc.status_code)
    if code is None:
        # Other framework 4xx responses are reported as a generic validation problem.
        code = "validation_error" if 400 <= exc.status_code < 500 else "internal_error"
    spec = ERROR_SPECS[code]
    headers = {k: v for k, v in (exc.headers or {}).items() if k.lower() == "allow"}
    return error_response(
        code=code,
        message=spec.message,
        status=exc.status_code,
        headers=headers or None,
        request_id=request_id_of(request),
    )


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, _app_error)
    app.add_exception_handler(RequestValidationError, _validation_error)
    app.add_exception_handler(StarletteHTTPException, _http_exception)
