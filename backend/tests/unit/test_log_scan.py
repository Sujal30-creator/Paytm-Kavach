"""The collision-safe log search used by the privacy tests: it must still catch real leaks."""

import json
import logging

from app.core.logging import JsonFormatter
from tests.log_scan import searchable_log_text

PIN = "4455"


def formatted(created: float, message: str = "incident.created", **fields) -> dict:
    record = logging.LogRecord("app.test", logging.INFO, __file__, 1, message, None, None)
    record.created = created
    record.fields = fields
    return json.loads(JsonFormatter().format(record))


def test_a_timestamp_whose_microseconds_contain_the_pin_is_not_a_leak():
    # 2026-12-15T17:03:14.445535+00:00: the production formatter, a deterministic clock.
    line = formatted(1797354194.445535)
    assert PIN in line["timestamp"]  # the raw JSON would have matched
    assert PIN not in searchable_log_text([line])
    assert "incident.created" in searchable_log_text([line])


def test_other_well_formed_server_metadata_containing_the_pin_is_not_a_leak():
    line = {
        "timestamp": "2026-12-15T10:00:00.000000+00:00",
        "event": "request.completed",
        "request_id": "a3294455c23742c1",
        "session_prefix": "44559bbd",
        "incident_id": "00000000-4455-4000-8000-000000004455",
        "duration_ms": 4455.12,
        "status": 200,
    }
    assert PIN not in searchable_log_text([line])
    assert "request.completed" in searchable_log_text([line])


def test_a_pin_in_the_event_message_is_detected():
    # (The production formatter would also redact "pin 4455". The scan must not rely on that.)
    line = {"timestamp": "2026-12-15T10:00:00.000000+00:00", "event": f"typed {PIN} here"}
    assert PIN in searchable_log_text([line])


def test_a_pin_in_any_free_text_or_unexpected_field_is_detected():
    base = {"timestamp": "2026-12-15T10:00:00.000000+00:00", "event": "x"}
    for line in (
        {**base, "error_type": f"ValueError{PIN}"},
        {**base, "reason": f"pin_{PIN}"},
        {**base, "route": f"/api/v1/incidents/{PIN}"},
        {**base, "anything": PIN},
    ):
        assert PIN in searchable_log_text([line]), line


def test_a_metadata_field_with_an_unexpected_shape_stays_searchable():
    base = {"event": "x"}
    for line in (
        {**base, "timestamp": f"PIN {PIN}"},
        {**base, "request_id": f"pin-{PIN}"},
        {**base, "incident_id": f"{PIN}"},
        {**base, "session_prefix": f"PIN{PIN}xyz"},
        {**base, "status": 4455},  # not an HTTP status
        {**base, "duration_ms": "4455"},  # a string, not a measurement
        {**base, "attempt": True},
    ):
        text = searchable_log_text([line])
        assert PIN in text or "true" in text, line


def test_three_digit_cvv_and_six_digit_otp_are_still_caught_in_free_text():
    base = {"timestamp": "2026-12-15T10:00:00.482913+00:00", "event": "x"}
    assert "482913" not in searchable_log_text([base])
    assert "482913" in searchable_log_text([{**base, "event": "otp 482913"}])
    assert "913" in searchable_log_text([{**base, "event": "cvv 913"}])
