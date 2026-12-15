"""Error registry and exception handler tests."""

import httpx
import pytest
from fastapi import FastAPI
from pydantic import BaseModel

from app.core.config import Settings
from app.core.errors import ERROR_SPECS, AppError
from app.main import create_app
from tests.conftest import make_client

PHASE1_EXPECTED = {
    "validation_error": 422,
    "invalid_session": 422,
    "analysis_not_found": 404,
    "not_found": 404,
    "method_not_allowed": 405,
    "unsupported_media_type": 415,
    "payload_too_large": 413,
    "invalid_image": 422,
    "database_unavailable": 503,
    "rate_limit_exceeded": 429,
    "service_busy": 503,
    "ai_timeout": 504,
    "ai_rate_limited": 429,
    "ai_provider_unavailable": 503,
    "ai_provider_misconfigured": 503,
    "ai_input_rejected": 422,
    "ai_output_invalid": 502,
    "ai_provider_error": 502,
    "internal_error": 500,
}
PHASE2_EXPECTED = {
    "confirmation_not_applicable": 422,
    "invalid_candidate": 422,
    "unsupported_currency": 422,
    "stale_confirmation": 409,
    "assessment_not_found": 404,
}
PHASE3_EXPECTED = {
    "incident_not_found": 404,
    "incident_closed": 409,
    "invalid_transition": 409,
    "draft_limit_reached": 409,
}
EXPECTED = {**PHASE1_EXPECTED, **PHASE2_EXPECTED, **PHASE3_EXPECTED}


def test_registry_keeps_the_nineteen_phase_1_codes_unchanged():
    # Additive Phase 2 change: every Phase 1 entry must still be present with its original status.
    assert len(PHASE1_EXPECTED) == 19
    for code, status in PHASE1_EXPECTED.items():
        assert ERROR_SPECS[code].status == status


def test_registry_is_exactly_the_phase_1_to_3_codes():
    assert {code: spec.status for code, spec in ERROR_SPECS.items()} == EXPECTED


@pytest.mark.parametrize("code", sorted(EXPECTED))
def test_messages_are_fixed_plain_language_strings(code):
    error = AppError(code)
    assert error.status == EXPECTED[code]
    assert error.message and error.message[0].isupper() and error.message.endswith((".", "?"))
    assert "Traceback" not in error.message


def test_retry_after_defaults_and_override():
    assert AppError("database_unavailable").headers == {"Retry-After": "5"}
    assert AppError("service_busy").headers == {"Retry-After": "5"}
    assert AppError("rate_limit_exceeded", retry_after=12).headers == {"Retry-After": "12"}
    assert AppError("validation_error").headers == {}


class Body(BaseModel):
    text: str
    count: int = 0


def build_app(settings: Settings) -> FastAPI:
    app = create_app(settings)

    @app.post("/__test/body")
    async def body(payload: Body) -> dict:
        return {"ok": True}

    @app.get("/__test/app-error")
    async def app_error() -> None:
        raise AppError("database_unavailable", details={"hint": "retry"})

    @app.get("/__test/boom")
    async def boom() -> None:
        raise RuntimeError("secret-internal-detail-SENTINEL")

    return app


@pytest.fixture
async def err_client(make_settings):
    async with make_client(build_app(make_settings())) as c:
        yield c


def assert_envelope(response: httpx.Response, code: str, status: int) -> dict:
    assert response.status_code == status
    body = response.json()
    assert set(body) == {"error"}
    assert set(body["error"]) == {"code", "message", "details", "request_id"}
    assert body["error"]["code"] == code
    assert body["error"]["request_id"] == response.headers["X-Request-ID"]
    return body["error"]


async def test_app_error_uses_envelope_and_headers(err_client):
    response = await err_client.get("/__test/app-error")
    error = assert_envelope(response, "database_unavailable", 503)
    assert error["details"] == {"hint": "retry"}
    assert response.headers["Retry-After"] == "5"


async def test_validation_error_lists_locations_and_never_echoes_input(err_client):
    sentinel = "SENTINEL-MESSAGE-TEXT-do-not-echo"
    response = await err_client.post("/__test/body", json={"text": 123, "count": sentinel})
    error = assert_envelope(response, "validation_error", 422)
    locations = {f["location"] for f in error["details"]["fields"]}
    assert locations == {"body.text", "body.count"}
    assert sentinel not in response.text


async def test_invalid_json_body_is_a_validation_error_without_echo(err_client):
    response = await err_client.post(
        "/__test/body",
        content=b'{"text": SENTINEL-BROKEN',
        headers={"Content-Type": "application/json"},
    )
    error = assert_envelope(response, "validation_error", 422)
    assert "SENTINEL-BROKEN" not in response.text
    assert error["details"]["fields"]


async def test_unknown_route_is_a_404_envelope(err_client):
    assert_envelope(await err_client.get("/nope"), "not_found", 404)


async def test_wrong_method_is_a_405_envelope(err_client):
    response = await err_client.post("/health")
    assert_envelope(response, "method_not_allowed", 405)
    assert "GET" in response.headers.get("Allow", "")


async def test_unhandled_exception_returns_generic_500(err_client):
    response = await err_client.get("/__test/boom")
    error = assert_envelope(response, "internal_error", 500)
    assert error["message"] == ERROR_SPECS["internal_error"].message
    assert error["details"] is None
    assert "SENTINEL" not in response.text and "Traceback" not in response.text


async def test_debug_mode_still_returns_no_traceback(make_settings):
    app = build_app(make_settings(debug=True))
    async with make_client(app) as c:
        response = await c.get("/__test/boom")
    assert_envelope(response, "internal_error", 500)
    assert "Traceback" not in response.text and "SENTINEL" not in response.text
