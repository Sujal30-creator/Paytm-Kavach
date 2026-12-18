"""Structured JSON logging with an allow-list of fields.

Content-bearing values (message text, images, headers, bodies, exception messages) are never
logged. Callers log through ``log_event`` which drops any field that is not allow-listed.
"""

import json
import logging
import re
import sys
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import IO, Any

from app.core.redaction import redact_text

LOGGER_NAME = "app"

ALLOWED_FIELDS = frozenset(
    {
        "request_id",
        "method",
        "route",
        "status",
        "duration_ms",
        "analysis_id",
        "assessment_id",
        "outcome",
        "confirmation_state",
        "incident_id",
        "incident_category",
        "incident_status",
        "draft_mode",
        "provider",
        "model",
        "prompt_version",
        "input_type",
        "attempt",
        "error_code",
        "error_type",
        "session_prefix",
        "app_env",
        "ai_provider",
        "persistence_mode",
        "version",
        # AI attempt and complaint-draft rejection diagnostics (allow-listed values only)
        "task",
        "stage",
        "field",
        "reason",
        "error_count",
        "retry_disposition",
        # Local model preparation at startup (enumerated values and a duration only)
        "source",
        "policy",
        "load_ms",
    }
)

request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)
session_prefix_var: ContextVar[str | None] = ContextVar("session_prefix", default=None)

_HANDLER_MARK = "_kavach_handler"

# Safety net only. The primary control is never passing sensitive content to the logger.
_SCRUB_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"AIza[0-9A-Za-z_\-]{20,}"), "[REDACTED]"),
    (re.compile(r"\bsk-[A-Za-z0-9_\-]{16,}"), "[REDACTED]"),
    (re.compile(r"postgres(?:ql)?(?:\+\w+)?://\S+", re.IGNORECASE), "[REDACTED]"),
    (
        re.compile(
            r"(?i)\b(api[_-]?key|authorization|bearer|password|passwd|secret|token)\b"
            r"(\s*[=:]\s*|\s+)\S+"
        ),
        r"\1=[REDACTED]",
    ),
]


def scrub_secrets(text: str) -> str:
    for pattern, replacement in _SCRUB_PATTERNS:
        text = pattern.sub(replacement, text)
    return text


def _clean_value(value: Any) -> Any:
    if isinstance(value, bool | int | float):
        return value
    if isinstance(value, str):
        return scrub_secrets(value)[:200]
    return None


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "event": scrub_secrets(redact_text(record.getMessage()))[:200],
        }
        request_id = request_id_var.get()
        if request_id:
            payload["request_id"] = request_id
        session_prefix = session_prefix_var.get()
        if session_prefix:
            payload["session_prefix"] = session_prefix
        fields = getattr(record, "fields", None)
        if isinstance(fields, dict):
            payload.update(fields)
        if record.exc_info and record.exc_info[0] is not None:
            # Only the exception type is recorded, never its message or traceback.
            payload["error_type"] = record.exc_info[0].__name__
        return json.dumps(payload, ensure_ascii=False, default=str)


def log_event(
    logger: logging.Logger, event: str, *, level: int = logging.INFO, **fields: Any
) -> None:
    """Log one event with allow-listed, simple-typed fields only."""
    clean: dict[str, Any] = {}
    for key, value in fields.items():
        if key not in ALLOWED_FIELDS:
            continue
        cleaned = _clean_value(value)
        if cleaned is not None:
            clean[key] = cleaned
    logger.log(level, event, extra={"fields": clean})


def get_logger(name: str | None = None) -> logging.Logger:
    return logging.getLogger(f"{LOGGER_NAME}.{name}" if name else LOGGER_NAME)


def build_handler(stream: IO[str] | None = None) -> logging.Handler:
    handler = logging.StreamHandler(stream or sys.stderr)
    handler.setFormatter(JsonFormatter())
    setattr(handler, _HANDLER_MARK, True)
    return handler


def configure_logging(level: str, stream: IO[str] | None = None) -> None:
    """Install the JSON handler on the application logger (idempotent)."""
    logger = logging.getLogger(LOGGER_NAME)
    for existing in list(logger.handlers):
        if getattr(existing, _HANDLER_MARK, False):
            logger.removeHandler(existing)
    logger.addHandler(build_handler(stream))
    logger.setLevel(level)
    logger.propagate = False
    # The application writes its own access log entry per request.
    access = logging.getLogger("uvicorn.access")
    access.handlers.clear()
    access.propagate = False
    access.disabled = True
