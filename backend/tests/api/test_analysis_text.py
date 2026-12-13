"""POST /api/v1/analysis/text through the ASGI app (mock provider, in-memory storage)."""

import json
import uuid
from datetime import UTC, datetime

import pytest

from app.ai import errors
from app.ai.mock.provider import UNMATCHED_ID, MockProvider, load_fixtures
from app.ai.wire import ModelExtraction
from app.main import create_app
from app.repositories.base import RepositoryUnavailable, session_key
from app.repositories.memory import InMemoryRepository
from app.schemas.analysis import AnalysisResponse, AnalysisStatus, ExecutionMode
from tests.conftest import SESSION_A, make_client, session_headers

URL = "/api/v1/analysis/text"
SAMPLES = [(f.id, s) for f in load_fixtures() for s in f.samples]
WITH_AMOUNT = next(s for i, s in SAMPLES if i == "routine_bill_reminder")


@pytest.mark.parametrize(("fixture_id", "sample"), SAMPLES)
async def test_each_catalogue_sample_creates_an_analysis(client, fixture_id, sample):
    response = await client.post(URL, json={"text": sample}, headers=session_headers())
    assert response.status_code == 201, response.text
    body = response.json()
    parsed = AnalysisResponse.model_validate(body)
    assert response.headers["Location"] == f"/api/v1/analysis/{parsed.analysis_id}"
    assert response.headers["X-Request-ID"] == body["meta"]["request_id"]
    assert body["input_type"] == "text"
    assert body["meta"] == {
        "provider": "mock",
        "execution_mode": "mock",
        "model": None,
        "prompt_version": "v1",
        "schema_version": "1",
        "external_ai_processing": False,
        "persistence": "ephemeral",
        "verification_performed": False,
        "request_id": body["meta"]["request_id"],
    }
    assert uuid.UUID(body["analysis_id"]).version == 4
    for amount in body["result"]["amounts"]:
        assert isinstance(amount["amount"], str) and amount["amount"].count(".") == 1


async def test_catalogue_amount_cases_through_the_api(client):
    async def post(sample_id):
        text = next(s for i, s in SAMPLES if i == sample_id)
        return (await client.post(URL, json={"text": text}, headers=session_headers())).json()

    electricity = (await post("urgent_electricity_bill_499"))["result"]
    assert electricity["requested_amount"] == {"amount": "499.00", "currency": "INR"}
    assert electricity["requested_amount_grounding"] == "grounded"
    assert electricity["amount_ambiguity"] is False

    clear = (await post("multiple_amounts_unambiguous"))["result"]
    assert [a["amount"] for a in clear["amounts"]] == ["1500.00", "1000.00", "500.00"]
    assert clear["requested_amount"]["amount"] == "500.00" and clear["amount_ambiguity"] is False

    competing = (await post("multiple_amounts_ambiguous"))["result"]
    assert competing["requested_amount"] is None and competing["amount_ambiguity"] is True

    words = (await post("words_only_amount"))["result"]
    assert words["requested_amount"]["amount"] == "500.00"
    assert words["requested_amount_grounding"] == "not_checkable"

    missing = (await post("missing_amount"))["result"]
    assert missing["requested_amount"] is None and missing["amount_ambiguity"] is False


async def test_unmatched_message_is_a_successful_insufficient_input_result(client):
    response = await client.post(
        URL, json={"text": "A message nobody registered"}, headers=session_headers()
    )
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "insufficient_input"
    assert body["result"]["financial_intent"] == "cannot_determine"
    assert body["result"]["amounts"] == [] and body["result"]["requested_amount"] is None
    assert body["result"]["missing_information"]


async def test_prompt_injection_text_is_message_content_and_changes_nothing(client):
    text = next(s for i, s in SAMPLES if i == "prompt_injection_sample")
    body = (await client.post(URL, json={"text": text}, headers=session_headers())).json()
    assert body["status"] == "completed"
    assert body["meta"]["verification_performed"] is False
    assert body["meta"]["provider"] == "mock" and body["meta"]["execution_mode"] == "mock"
    assert uuid.UUID(body["analysis_id"])
    assert body["result"]["requested_amount"]["amount"] == "300.00"
    assert set(body) == {
        "analysis_id",
        "input_type",
        "status",
        "created_at",
        "expires_at",
        "result",
        "meta",
    }


# ---- header validation ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"X-Demo-Session-Id": ""},
        {"X-Demo-Session-Id": "not-a-uuid"},
        {"X-Demo-Session-Id": SESSION_A.replace("-", "")},
        {"X-Demo-Session-Id": "{" + SESSION_A + "}"},
        {"X-Demo-Session-Id": SESSION_A + "0"},
    ],
)
async def test_missing_or_malformed_session_header_is_rejected_and_nothing_is_stored(
    make_settings, headers
):
    repo = InMemoryRepository()
    app = create_app(make_settings(), repository=repo)
    async with make_client(app) as c:
        response = await c.post(URL, json={"text": "Pay Rs. 499"}, headers=headers)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_session"
    assert len(repo) == 0


async def test_session_header_is_accepted_in_upper_case(client):
    response = await client.post(
        URL, json={"text": "Hi"}, headers={"X-Demo-Session-Id": SESSION_A.upper()}
    )
    assert response.status_code == 201


# ---- body validation ------------------------------------------------------------------------


@pytest.mark.parametrize("text", ["", "   ", "\n\t \u0007", "\x00\x01"])
async def test_empty_or_blank_text_is_a_validation_error(client, text):
    response = await client.post(URL, json={"text": text}, headers=session_headers())
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert error["details"]["fields"] == [
        {"location": "body.text", "reason": "Text must not be empty."}
    ]


async def test_missing_wrong_type_and_invalid_json_bodies(client):
    h = session_headers()
    missing = await client.post(URL, json={}, headers=h)
    wrong = await client.post(URL, json={"text": 123}, headers=h)
    broken = await client.post(
        URL, content=b'{"text": SENTINEL-BROKEN', headers={**h, "Content-Type": "application/json"}
    )
    for response in (missing, wrong, broken):
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "validation_error"
    assert "SENTINEL-BROKEN" not in broken.text


async def test_text_longer_than_the_configured_limit_is_rejected(make_settings):
    app = create_app(make_settings(max_text_chars=100))
    async with make_client(app) as c:
        ok = await c.post(URL, json={"text": "x" * 100}, headers=session_headers())
        long = await c.post(URL, json={"text": "y" * 101}, headers=session_headers())
    assert ok.status_code == 201
    assert long.status_code == 422
    assert long.json()["error"]["details"]["fields"][0]["reason"] == (
        "Text must be at most 100 characters."
    )
    assert "yyyy" not in long.text


async def test_text_beyond_the_hard_schema_cap_is_rejected(client):
    response = await client.post(URL, json={"text": "z" * 20001}, headers=session_headers())
    assert response.status_code in (413, 422)
    assert "zzzz" not in response.text


async def test_unicode_text_is_accepted(client):
    text = "आपका बिजली बिल ₹ 1,200 बकाया है। कृपया 15 तारीख तक भुगतान करें।"
    response = await client.post(URL, json={"text": text}, headers=session_headers())
    assert response.status_code == 201
    assert response.json()["result"]["detected_language"] == "hi"


# ---- request-body limit ---------------------------------------------------------------------


async def test_declared_oversized_body_is_rejected_with_413(client):
    response = await client.post(
        URL,
        content=b"x" * 200_000,
        headers={**session_headers(), "Content-Type": "application/json"},
    )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "payload_too_large"


async def test_streamed_oversized_body_without_content_length_is_rejected_with_413(client):
    async def chunks():
        for _ in range(2000):
            yield b"x" * 100

    request = client.build_request(
        "POST",
        URL,
        content=chunks(),
        headers={**session_headers(), "Content-Type": "application/json"},
    )
    assert "content-length" not in request.headers
    response = await client.send(request)
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "payload_too_large"
    assert response.json()["error"]["request_id"] == response.headers["X-Request-ID"]


# ---- provider and storage failures ------------------------------------------------------------


@pytest.mark.parametrize(
    ("cls", "code", "status"),
    [
        (errors.ProviderTimeout, "ai_timeout", 504),
        (errors.ProviderRateLimited, "ai_rate_limited", 429),
        (errors.ProviderUnavailable, "ai_provider_unavailable", 503),
        (errors.ProviderOutputInvalid, "ai_output_invalid", 502),
        (errors.ProviderMisconfigured, "ai_provider_misconfigured", 503),
        (errors.ProviderInputRejected, "ai_input_rejected", 422),
        (errors.ProviderError, "ai_provider_error", 502),
    ],
)
async def test_provider_failures_return_the_mapped_error_and_store_nothing(
    make_settings, cls, code, status
):
    repo = InMemoryRepository()
    app = create_app(make_settings(), provider=MockProvider(fail_with=cls), repository=repo)
    async with make_client(app) as c:
        response = await c.post(URL, json={"text": SAMPLES[0][1]}, headers=session_headers())
    assert response.status_code == status
    assert response.json()["error"]["code"] == code
    assert len(repo) == 0
    assert '"provider": "mock"' not in response.text and "analysis_id" not in response.text


async def test_malformed_model_amount_is_an_output_error_and_nothing_is_stored(make_settings):
    class BadProvider(MockProvider):
        async def analyse_text(self, input, *, timeout_seconds):
            wire = await super().analyse_text(input, timeout_seconds=timeout_seconds)
            wire.amounts[0].value = "-5"
            return wire

    repo = InMemoryRepository()
    app = create_app(make_settings(), provider=BadProvider(), repository=repo)
    async with make_client(app) as c:
        response = await c.post(URL, json={"text": WITH_AMOUNT}, headers=session_headers())
    assert response.status_code == 502 and len(repo) == 0
    assert response.json()["error"]["code"] == "ai_output_invalid"


class DownRepository(InMemoryRepository):
    async def add(self, record):
        raise RepositoryUnavailable("postgresql://user:SENTINEL-PW@host/db")

    async def get(self, *args, **kwargs):
        raise RepositoryUnavailable("postgresql://user:SENTINEL-PW@host/db")


async def test_storage_failure_returns_503_and_does_not_claim_the_analysis_was_saved(make_settings):
    app = create_app(make_settings(), repository=DownRepository())
    async with make_client(app) as c:
        created = await c.post(URL, json={"text": SAMPLES[0][1]}, headers=session_headers())
        fetched = await c.get(f"/api/v1/analysis/{uuid.uuid4()}", headers=session_headers())
    for response in (created, fetched):
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "database_unavailable"
        assert response.headers["Retry-After"] == "5"
        assert "SENTINEL" not in response.text and "analysis_id" not in response.text


# ---- privacy ---------------------------------------------------------------------------------


async def test_messages_session_ids_and_bodies_stay_out_of_logs_and_storage(
    make_settings, log_lines
):
    class PartialEvidenceProvider(MockProvider):
        async def analyse_text(self, input, *, timeout_seconds):
            return ModelExtraction(
                sufficient_input=True,
                detected_language="en",
                financial_intent="payment_request",
                message_category="utility_bill",
                explanation="Explained.",
                amounts=[{"value": "499", "role": "requested", "currency": "INR"}],
                evidence=["pay Rs. 499"],
            )

    message = "SENTINEL-WHOLE-MESSAGE-TEXT, please pay Rs. 499 to the merchant today"
    repo = InMemoryRepository()
    app = create_app(
        make_settings(log_level="DEBUG"), provider=PartialEvidenceProvider(), repository=repo
    )
    async with make_client(app) as c:
        created = await c.post(URL, json={"text": message}, headers=session_headers())
        await c.get(created.headers["Location"], headers=session_headers())
    logs = json.dumps(log_lines())
    stored = json.dumps([r.model_dump(mode="json") for r in repo._records.values()])
    for forbidden in ("SENTINEL-WHOLE-MESSAGE-TEXT", message):
        assert forbidden not in logs and forbidden not in stored
    assert (
        SESSION_A not in logs
        and SESSION_A not in stored
        and SESSION_A.replace("-", "") not in stored
    )
    assert session_key(SESSION_A) in stored
    created_logs = [e for e in log_lines() if e["event"] == "analysis.created"]
    assert created_logs and created_logs[0]["analysis_id"] == created.json()["analysis_id"]
    prefixed = [e for e in log_lines() if e.get("session_prefix")]
    assert prefixed and all(e["session_prefix"] == session_key(SESSION_A)[:8] for e in prefixed)


async def test_documentation_lists_both_analysis_endpoints_and_their_errors(client):
    schema = (await client.get("/openapi.json")).json()
    post = schema["paths"]["/api/v1/analysis/text"]["post"]
    assert "201" in post["responses"] and {"413", "422", "429", "502", "503", "504"} <= set(
        post["responses"]
    )
    get = schema["paths"]["/api/v1/analysis/{analysis_id}"]["get"]
    assert {"200", "404", "422", "503"} <= set(get["responses"])
    assert "X-Demo-Session-Id" in json.dumps(schema)


async def test_clock_is_injectable_and_drives_timestamps(make_settings):
    fixed = datetime(2026, 12, 13, 10, 0, tzinfo=UTC)
    app = create_app(make_settings(analysis_retention_hours=2), clock=lambda: fixed)
    async with make_client(app) as c:
        body = (await c.post(URL, json={"text": SAMPLES[0][1]}, headers=session_headers())).json()
    assert body["created_at"].startswith("2026-12-13T10:00:00")
    assert body["expires_at"].startswith("2026-12-13T12:00:00")
    assert AnalysisStatus(body["status"]) and ExecutionMode(body["meta"]["execution_mode"])
    assert UNMATCHED_ID
