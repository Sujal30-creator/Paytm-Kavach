"""Every error code produces the standard envelope with the documented status."""

import pytest

from app.core.errors import ERROR_SPECS, AppError
from app.main import create_app
from tests.conftest import SESSION_A, make_client, session_headers

# Design section 11.1, restated here on purpose: a change to a status must change this table too.
DESIGN_TABLE = {
    "validation_error": (422, None),
    "invalid_session": (422, None),
    "analysis_not_found": (404, None),
    "not_found": (404, None),
    "method_not_allowed": (405, None),
    "unsupported_media_type": (415, None),
    "payload_too_large": (413, None),
    "invalid_image": (422, None),
    "database_unavailable": (503, "5"),
    "rate_limit_exceeded": (429, "set by the limiter"),
    "service_busy": (503, "5"),
    "ai_timeout": (504, None),
    "ai_rate_limited": (429, "set by the provider hint"),
    "ai_provider_unavailable": (503, "5"),
    "ai_provider_misconfigured": (503, None),
    "ai_input_rejected": (422, None),
    "ai_output_invalid": (502, None),
    "ai_provider_error": (502, None),
    "internal_error": (500, None),
}


@pytest.fixture
def app_with_raiser(make_settings):
    app = create_app(make_settings())

    @app.get("/__raise/{code}")
    async def raise_code(code: str):
        raise AppError(code, retry_after=7) if code in ("rate_limit_exceeded",) else AppError(code)

    return app


def test_the_design_table_covers_every_phase_1_code_and_matches_the_registry():
    # Additive: Phase 2 adds codes to the registry. Every Phase 1 code stays listed here, unchanged.
    assert set(DESIGN_TABLE) == {c for c in ERROR_SPECS if c in DESIGN_TABLE}
    assert len(DESIGN_TABLE) == 19
    assert all(ERROR_SPECS[c].status == status for c, (status, _) in DESIGN_TABLE.items())
    assert set(ERROR_SPECS) - set(DESIGN_TABLE) == {
        "confirmation_not_applicable",
        "invalid_candidate",
        "unsupported_currency",
        "stale_confirmation",
        "assessment_not_found",
        "incident_not_found",
        "incident_closed",
        "invalid_transition",
        "draft_limit_reached",
    }


@pytest.mark.parametrize("code", sorted(DESIGN_TABLE))
async def test_every_code_returns_the_envelope_with_its_status(app_with_raiser, code):
    async with make_client(app_with_raiser) as client:
        response = await client.get(f"/__raise/{code}", headers={"X-Request-ID": "req-abcdef12"})
    status, retry = DESIGN_TABLE[code]
    assert response.status_code == status
    body = response.json()
    assert set(body) == {"error"}
    error = body["error"]
    assert set(error) == {"code", "message", "details", "request_id"}
    assert error["code"] == code and error["request_id"] == "req-abcdef12"
    assert error["message"] == ERROR_SPECS[code].message
    assert response.headers["X-Request-ID"] == "req-abcdef12"
    assert "Traceback" not in response.text and 'File "' not in response.text
    if retry == "5":
        assert response.headers["Retry-After"] == "5"
    elif retry is None:
        assert "Retry-After" not in response.headers


async def test_the_catch_all_hides_internal_details(make_settings):
    app = create_app(make_settings())

    @app.get("/__boom")
    async def boom():
        raise RuntimeError("SENTINEL-INTERNAL postgresql://user:pw@host/db AIzaSyFAKEKEY")

    async with make_client(app) as client:
        response = await client.get("/__boom")
    assert response.status_code == 500 and response.json()["error"]["code"] == "internal_error"
    for leaked in ("SENTINEL", "postgresql://", "AIza", "RuntimeError", "Traceback"):
        assert leaked not in response.text


ENDPOINT_FAILURES = [
    ("get", "/api/v1/nowhere", {}, 404, "not_found"),
    ("delete", "/api/v1/analysis/text", {}, 405, "method_not_allowed"),
    (
        "post",
        "/api/v1/analysis/text",
        {"headers": session_headers(), "json": {"text": "  "}},
        422,
        "validation_error",
    ),
    ("post", "/api/v1/analysis/text", {"json": {"text": "hi"}}, 422, "invalid_session"),
    ("get", "/api/v1/analysis/not-a-uuid", {"headers": session_headers()}, 422, "validation_error"),
    (
        "get",
        f"/api/v1/analysis/{'0' * 8}-0000-0000-0000-{'0' * 12}",
        {"headers": session_headers(SESSION_A)},
        404,
        "analysis_not_found",
    ),
    (
        "post",
        "/api/v1/analysis/image",
        {"headers": session_headers(), "files": {"file": ("a.png", b"junk", "image/png")}},
        415,
        "unsupported_media_type",
    ),
    (
        "post",
        "/api/v1/analysis/image",
        {
            "headers": session_headers(),
            "files": {"file": ("a.png", b"\x89PNG\r\n\x1a\nxx", "image/png")},
        },
        422,
        "invalid_image",
    ),
    (
        "post",
        "/api/v1/analysis/image",
        {"headers": session_headers(), "data": {"x": "y"}},
        422,
        "validation_error",
    ),
    (
        "post",
        "/api/v1/analysis/text",
        {"headers": session_headers(), "content": b"x" * 200_000},
        413,
        "payload_too_large",
    ),
]


@pytest.mark.parametrize(("method", "path", "kwargs", "status", "code"), ENDPOINT_FAILURES)
async def test_real_endpoint_failures_use_the_envelope(client, method, path, kwargs, status, code):
    response = await client.request(method, path, **kwargs)
    assert response.status_code == status, response.text
    error = response.json()["error"]
    assert error["code"] == code and error["request_id"] == response.headers["X-Request-ID"]
    assert set(error) == {"code", "message", "details", "request_id"}
