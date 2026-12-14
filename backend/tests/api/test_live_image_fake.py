"""Screenshot analysis in Gemini mode with a fake SDK client (no network, no real inference)."""

import hashlib
from io import BytesIO

import pytest
from PIL import Image

from app.ai.mock.provider import MockProvider
from app.ai.prompts.loader import load_prompts
from app.schemas.analysis import AnalysisResponse
from tests.ai.fakes import FakeGenAIClient, ok_response, text_response
from tests.api.test_live_text_fake import api_error, gemini_app, repo_size
from tests.conftest import SESSION_B, make_client, session_headers
from tests.image_helpers import fixture_bytes, png_bytes

URL = "/api/v1/analysis/image"
PNG = fixture_bytes("en_electricity_499.png")


def send(c, data=PNG, mime="image/png", headers=None):
    return c.post(
        URL,
        files={"file": ("a.png", data, mime)},
        headers=session_headers() if headers is None else headers,
    )


async def test_the_provider_gets_one_inline_jpeg_part_and_the_image_prompt(
    make_settings, monkeypatch
):
    client = FakeGenAIClient(ok_response())
    app = gemini_app(make_settings, monkeypatch, client)
    async with make_client(app) as c:
        response = await send(c)
    assert response.status_code == 201
    (call,) = client.calls
    assert call["model"] == "synthetic-model"
    image_part, task = call["contents"]
    assert image_part.inline_data.mime_type == "image/jpeg"
    sent = image_part.inline_data.data
    assert sent != PNG and sent[:3] == b"\xff\xd8\xff"  # the re-encoded JPEG, not the upload
    with Image.open(BytesIO(sent)) as decoded:
        assert decoded.format == "JPEG" and not decoded.getexif()
    assert task == load_prompts("v1").image_task
    config = call["config"]
    assert config.response_mime_type == "application/json" and config.response_schema
    assert config.tools is None and config.automatic_function_calling is None
    assert config.http_options.timeout == 25_000


async def test_the_configured_prompt_version_is_used_and_reported(make_settings, monkeypatch):
    client = FakeGenAIClient(ok_response())
    app = gemini_app(make_settings, monkeypatch, client, prompt_version="v2")
    async with make_client(app) as c:
        body = (await send(c)).json()
    assert body["meta"]["prompt_version"] == "v2"
    assert client.calls[0]["contents"][1] == load_prompts("v2").image_task
    assert client.calls[0]["config"].system_instruction == load_prompts("v2").system


async def test_live_image_result_is_not_checkable_and_matches_the_text_schema(
    make_settings, monkeypatch
):
    client = FakeGenAIClient(ok_response())
    app = gemini_app(make_settings, monkeypatch, client)
    async with make_client(app) as c:
        response = await send(c)
        body = response.json()
        again = await c.get(response.headers["Location"], headers=session_headers())
        other = await c.get(response.headers["Location"], headers=session_headers(SESSION_B))
    AnalysisResponse.model_validate(body)
    assert body["meta"]["provider"] == "gemini" and body["meta"]["external_ai_processing"] is True
    assert body["meta"]["verification_performed"] is False
    assert body["result"]["requested_amount_grounding"] == "not_checkable"
    assert all(a["grounding"] == "not_checkable" for a in body["result"]["amounts"])
    assert again.status_code == 200 and other.status_code == 404


async def test_image_evidence_is_not_checked_against_text_and_duplicates_are_kept(
    make_settings, monkeypatch
):
    two = [
        {"value": "500", "currency": "INR", "role": "requested", "evidence_text": "a"},
        {"value": "500", "currency": "INR", "role": "late_fee", "evidence_text": "b"},
    ]
    client = FakeGenAIClient(ok_response(amounts=two))
    app = gemini_app(make_settings, monkeypatch, client)
    async with make_client(app) as c:
        body = (await send(c)).json()
    assert [a["role"] for a in body["result"]["amounts"]] == ["requested", "late_fee"]


async def test_insufficient_input_clears_details_and_is_not_a_failure(make_settings, monkeypatch):
    client = FakeGenAIClient(
        ok_response(sufficient_input=False, financial_intent="payment_request")
    )
    app = gemini_app(make_settings, monkeypatch, client)
    async with make_client(app) as c:
        response = await send(c)
    body = response.json()
    assert response.status_code == 201 and body["status"] == "insufficient_input"
    assert body["result"]["amounts"] == [] and body["result"]["requested_amount"] is None


FAILURES = [
    ("timeout", [api_error(504, "DEADLINE_EXCEEDED")] * 2, 504, "ai_timeout", 2),
    ("rate limited", [api_error(429, "RESOURCE_EXHAUSTED")] * 2, 429, "ai_rate_limited", 2),
    ("unavailable", [api_error(503, "UNAVAILABLE")] * 2, 503, "ai_provider_unavailable", 2),
    ("malformed", [text_response("nope")] * 2, 502, "ai_output_invalid", 2),
    ("bad key", [api_error(401, "UNAUTHENTICATED")], 503, "ai_provider_misconfigured", 1),
]


@pytest.mark.parametrize(("name", "script", "status", "code", "calls"), FAILURES)
async def test_failures_are_typed_unsaved_and_never_fall_back_to_mock(
    make_settings, monkeypatch, name, script, status, code, calls
):
    def forbidden(*args, **kwargs):
        raise AssertionError("the mock provider must never be used as a fallback")

    monkeypatch.setattr(MockProvider, "analyse_image", forbidden)
    client = FakeGenAIClient(*script)
    app = gemini_app(make_settings, monkeypatch, client)
    async with make_client(app) as c:
        response = await send(c)
    assert response.status_code == status and response.json()["error"]["code"] == code
    assert len(client.calls) == calls, name
    assert repo_size(app) == 0
    assert app.state.container.admission._guard.active == 0


async def test_a_transient_failure_then_success_is_one_analysis_with_one_retry(
    make_settings, monkeypatch
):
    client = FakeGenAIClient(api_error(503, "UNAVAILABLE"), ok_response())
    app = gemini_app(make_settings, monkeypatch, client)
    async with make_client(app) as c:
        assert (await send(c)).status_code == 201
    assert len(client.calls) == 2 and repo_size(app) == 1


async def test_rejected_uploads_never_reach_the_provider_or_the_quota(make_settings, monkeypatch):
    client = FakeGenAIClient(ok_response())
    app = gemini_app(make_settings, monkeypatch, client, ai_rate_limit_per_minute=1)
    async with make_client(app) as c:
        assert (await send(c, b"junk")).status_code == 415
        assert (await send(c, png_bytes(), "image/gif")).status_code == 415
        assert (await send(c, headers={})).status_code == 422
        assert (await send(c)).status_code == 201  # the single permitted live request is intact
    assert len(client.calls) == 1


async def test_the_shared_rate_limit_covers_text_and_images(make_settings, monkeypatch):
    client = FakeGenAIClient(ok_response(), ok_response())
    app = gemini_app(make_settings, monkeypatch, client, ai_rate_limit_per_minute=1)
    async with make_client(app) as c:
        assert (await send(c)).status_code == 201
        limited = await send(c)
    assert limited.status_code == 429 and limited.json()["error"]["code"] == "rate_limit_exceeded"
    assert len(client.calls) == 1


async def test_neither_bytes_nor_digests_nor_model_text_reach_logs_or_errors(
    make_settings, monkeypatch, raw_log_text
):
    client = FakeGenAIClient(api_error(400, "INVALID_ARGUMENT", "SENTINEL-VENDOR-TEXT bad"))
    app = gemini_app(make_settings, monkeypatch, client)
    async with make_client(app) as c:
        response = await send(c)
    dump = response.text + raw_log_text()
    assert "SENTINEL-VENDOR-TEXT" not in dump
    assert hashlib.sha256(PNG).hexdigest() not in dump
    assert "a.png" not in dump


async def test_the_sdk_client_is_closed_at_shutdown(make_settings, monkeypatch):
    client = FakeGenAIClient(ok_response())
    app = gemini_app(make_settings, monkeypatch, client)
    async with app.router.lifespan_context(app):
        pass
    assert client.aio.close_calls == 1
