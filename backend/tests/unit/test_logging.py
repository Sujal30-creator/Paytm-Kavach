"""Structured logging tests."""

import io
import json
import logging

from app.core.logging import (
    configure_logging,
    get_logger,
    log_event,
    request_id_var,
    scrub_secrets,
)

FAKE_KEY = "AIzaSyFAKEFAKEFAKEFAKEFAKEFAKEFAKE12345"


def test_log_event_emits_one_json_object_with_allow_listed_fields_only(log_lines):
    logger = get_logger("unit")
    logger.setLevel(logging.DEBUG)
    log_event(
        logger,
        "something.happened",
        status=200,
        route="/health",
        message_text="SENTINEL-MESSAGE",  # not allow-listed
        body={"text": "SENTINEL-BODY"},  # not allow-listed
        duration_ms=1.5,
    )
    (line,) = log_lines()
    assert line["event"] == "something.happened"
    assert line["status"] == 200 and line["route"] == "/health" and line["duration_ms"] == 1.5
    assert "message_text" not in line and "body" not in line
    assert "SENTINEL" not in json.dumps(line)
    assert {"timestamp", "level", "logger"} <= set(line)


def test_log_event_drops_non_simple_values(log_lines):
    log_event(get_logger("unit"), "x", route=["not", "simple"], status=500)
    (line,) = log_lines()
    assert "route" not in line and line["status"] == 500


def test_request_id_from_context_is_included(log_lines):
    token = request_id_var.set("req-context-123")
    try:
        log_event(get_logger("unit"), "ctx")
    finally:
        request_id_var.reset(token)
    assert log_lines()[0]["request_id"] == "req-context-123"


def test_exceptions_log_the_type_only(log_lines):
    logger = get_logger("unit")
    try:
        raise ValueError("SENTINEL-EXCEPTION-MESSAGE")
    except ValueError:
        logger.error("failed", exc_info=True)
    (line,) = log_lines()
    assert line["error_type"] == "ValueError"
    assert "SENTINEL" not in json.dumps(line)


def test_secret_patterns_are_scrubbed():
    assert FAKE_KEY not in scrub_secrets(f"key is {FAKE_KEY}")
    assert "hunter2" not in scrub_secrets("password=hunter2")
    assert "fakepass" not in scrub_secrets("url postgresql+asyncpg://u:fakepass@h.test/db end")
    assert "sk-abcdefghijklmnopqrstuvwxyz" not in scrub_secrets("sk-abcdefghijklmnopqrstuvwxyz")


def test_secrets_in_event_text_are_scrubbed_by_the_formatter(log_lines):
    get_logger("unit").info("calling with api_key=%s", FAKE_KEY)
    assert FAKE_KEY not in json.dumps(log_lines())


def test_configure_logging_is_idempotent_and_disables_uvicorn_access_log():
    stream = io.StringIO()
    logger = logging.getLogger("app")
    before = len([h for h in logger.handlers if not getattr(h, "_kavach_handler", False)])
    logger.setLevel(logging.NOTSET)
    configure_logging("WARNING", stream=stream)
    configure_logging("WARNING", stream=stream)
    marked = [h for h in logger.handlers if getattr(h, "_kavach_handler", False)]
    assert len(marked) == 1
    assert logger.level == logging.WARNING and logger.propagate is False
    assert logging.getLogger("uvicorn.access").disabled is True
    logger.removeHandler(marked[0])
    logger.setLevel(logging.NOTSET)
    assert len(logger.handlers) == before
    get_logger("unit").warning("hello")  # no handler of ours left, must not raise
