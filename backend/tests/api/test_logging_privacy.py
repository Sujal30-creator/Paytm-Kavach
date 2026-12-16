"""Sentinel values never reach logs, error responses or stored records (DEBUG level)."""

import json

import pytest
from PIL.PngImagePlugin import PngInfo

from app.ai.errors import ProviderUnavailable
from app.ai.mock.provider import MockProvider
from app.main import create_app
from tests.ai.fakes import FakeGenAIClient, extraction_dict, ok_response, text_response
from tests.api.test_live_text_fake import api_error, gemini_app
from tests.api.test_postgres_modes import StubRepository
from tests.conftest import SESSION_A, make_client, session_headers
from tests.image_helpers import encode, sample
from tests.log_scan import searchable_log_text

OTP = "482913"
MESSAGE = f"SENTINEL-MESSAGE-7731 your OTP is {OTP}. Pay Rs. 499 to the merchant today."
METADATA = "SENTINEL-IMAGE-METADATA-9902"
FILENAME = "sentinel-filename-5541.png"
SECRETS = (OTP, "SENTINEL-MESSAGE-7731", METADATA, FILENAME, SESSION_A)


def png_with_metadata() -> bytes:
    info = PngInfo()
    info.add_text("Comment", METADATA)
    return encode(sample(), "PNG", pnginfo=info)


def assert_absent(blob: str, *extra: str) -> None:
    for secret in (*SECRETS, *extra):
        assert secret not in blob, secret


def stored_text(app) -> str:
    repository = app.state.container.repository
    records = getattr(repository, "_records", None) or getattr(repository, "records", {})
    return json.dumps([r.model_dump(mode="json") for r in records.values()], default=str)


def evidence_with_otp():
    return ok_response(
        evidence=[f"your OTP is {OTP}", "Pay Rs. 499 to the merchant today"],
        observed_facts=[f"The message quotes the OTP {OTP}."],
    )


@pytest.fixture
def debug_settings(make_settings):
    return {"log_level": "DEBUG"}


async def test_text_and_image_success_flows(make_settings, monkeypatch, log_lines):
    from tests.ai.fakes import SYNTHETIC_KEY

    client = FakeGenAIClient(evidence_with_otp(), ok_response())
    app = gemini_app(make_settings, monkeypatch, client, log_level="DEBUG")
    async with make_client(app) as c:
        text = await c.post(
            "/api/v1/analysis/text", json={"text": MESSAGE}, headers=session_headers()
        )
        image = await c.post(
            "/api/v1/analysis/image",
            files={"file": (FILENAME, png_with_metadata(), "image/png")},
            headers=session_headers(),
        )
        fetched = await c.get(text.headers["Location"], headers=session_headers())
    assert (text.status_code, image.status_code, fetched.status_code) == (201, 201, 200)
    blob = searchable_log_text(log_lines())
    assert_absent(blob, SYNTHETIC_KEY)
    assert_absent(text.text + image.text + fetched.text + stored_text(app), SYNTHETIC_KEY)
    assert "analysis.created" in blob  # the flows really logged something


@pytest.mark.parametrize(
    "script",
    [
        [api_error(400, "INVALID_ARGUMENT", f"bad {OTP} SENTINEL-MESSAGE-7731")],
        [api_error(503, "UNAVAILABLE", "x")] * 2,
        [text_response(f"not json {OTP}")] * 2,
    ],
    ids=["input_rejected", "unavailable", "malformed"],
)
async def test_provider_failure_flows(make_settings, monkeypatch, log_lines, script):
    app = gemini_app(make_settings, monkeypatch, FakeGenAIClient(*script), log_level="DEBUG")
    async with make_client(app) as c:
        text = await c.post(
            "/api/v1/analysis/text", json={"text": MESSAGE}, headers=session_headers()
        )
        image = await c.post(
            "/api/v1/analysis/image",
            files={"file": (FILENAME, png_with_metadata(), "image/png")},
            headers=session_headers(),
        )
    assert text.status_code >= 400
    assert_absent(searchable_log_text(log_lines()) + text.text + image.text + stored_text(app))


async def test_rejected_upload_and_storage_failure_flows(make_settings, log_lines):
    app = create_app(
        make_settings(log_level="DEBUG"),
        repository=StubRepository(up=False),
        provider=MockProvider(),
    )
    async with make_client(app) as c:
        bad = await c.post(
            "/api/v1/analysis/image",
            files={"file": (FILENAME, b"not an image " + METADATA.encode(), "image/png")},
            headers=session_headers(),
        )
        down = await c.post(
            "/api/v1/analysis/text", json={"text": MESSAGE}, headers=session_headers()
        )
        invalid = await c.post(
            "/api/v1/analysis/text", json={"text": 5, "note": MESSAGE}, headers=session_headers()
        )
    assert (bad.status_code, down.status_code, invalid.status_code) == (415, 503, 422)
    assert_absent(searchable_log_text(log_lines()) + bad.text + down.text + invalid.text)


async def test_provider_error_text_never_reaches_the_logs(make_settings, log_lines):
    class Failing(MockProvider):
        async def analyse_text(self, input, *, timeout_seconds):
            raise ProviderUnavailable(f"SENTINEL-MESSAGE-7731 {OTP}")

    app = create_app(make_settings(log_level="DEBUG"), provider=Failing())
    async with make_client(app) as c:
        response = await c.post(
            "/api/v1/analysis/text", json={"text": MESSAGE}, headers=session_headers()
        )
    assert response.status_code == 503
    assert_absent(searchable_log_text(log_lines()) + response.text)


async def test_the_otp_is_masked_in_stored_and_returned_evidence(make_settings, monkeypatch):
    client = FakeGenAIClient(evidence_with_otp())
    app = gemini_app(make_settings, monkeypatch, client)
    async with make_client(app) as c:
        response = await c.post(
            "/api/v1/analysis/text", json={"text": MESSAGE}, headers=session_headers()
        )
    assert response.status_code == 201
    assert OTP not in response.text and OTP not in stored_text(app)
    assert extraction_dict()  # the helper still builds a valid payload


async def test_logs_refer_to_a_session_only_by_a_hash_prefix(make_settings, log_lines):
    app = create_app(make_settings(log_level="DEBUG"))
    async with make_client(app) as c:
        await c.post("/api/v1/analysis/text", json={"text": "hello"}, headers=session_headers())
    blob = searchable_log_text(log_lines())
    assert SESSION_A not in blob and SESSION_A.replace("-", "") not in blob
