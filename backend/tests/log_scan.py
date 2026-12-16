"""Sentinel searches over structured log records without accidental numeric collisions.

A short synthetic secret such as the four-digit PIN ``4455`` can appear by chance inside a value
the server generates for every line: the microseconds of a timestamp, a random request id, a UUID
or a duration. Searching the raw JSON then fails at random. This helper removes ONLY those values,
and only when each one has exactly the shape the server produces. Everything else stays in the
searched text: the event name, every string field, error types and any metadata value with an
unexpected shape. A PIN written into a message, an exception type or any free-text field is still
found.
"""

import json
import re
from typing import Any

_TIMESTAMP = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{6})?\+00:00")
_HEX16 = re.compile(r"[0-9a-f]{16}")
_HEX8 = re.compile(r"[0-9a-f]{8}")
_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")

SHAPED_STRINGS = {
    "timestamp": _TIMESTAMP,
    "request_id": _HEX16,
    "session_prefix": _HEX8,
    "incident_id": _UUID,
    "analysis_id": _UUID,
    "assessment_id": _UUID,
}
# Server-measured numbers, each with its plausible range. An out-of-range value stays searchable.
BOUNDED_NUMBERS = {
    "duration_ms": (0, 600_000),
    "status": (100, 599),
    "attempt": (1, 10),
    "error_count": (0, 100),
}


def _is_generated(key: str, value: Any) -> bool:
    pattern = SHAPED_STRINGS.get(key)
    if pattern is not None:
        return isinstance(value, str) and pattern.fullmatch(value) is not None
    bounds = BOUNDED_NUMBERS.get(key)
    if bounds is not None:
        numeric = isinstance(value, int | float) and not isinstance(value, bool)
        return numeric and bounds[0] <= value <= bounds[1]
    return False


def searchable_records(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{k: v for k, v in r.items() if not _is_generated(k, v)} for r in records]


def searchable_log_text(records: list[dict[str, Any]]) -> str:
    """Every log record as JSON, minus well-formed server-generated metadata values."""
    return json.dumps(searchable_records(records), ensure_ascii=False)
