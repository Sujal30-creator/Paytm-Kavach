"""Gemini mode through the normal FastAPI entry point, with a fake SDK client (no network)."""

import asyncio
import json
from decimal import Decimal

import pytest
from google.genai import errors as genai_errors

from app.ai.mock.provider import MockProvider, load_fixtures
from app.ai.retry import RetryRuntime
from app.main import create_app
from app.schemas.analysis import AnalysisResponse
from tests.ai.fakes import (
    SYNTHETIC_KEY,
    FakeGenAIClient,
    blocked_prompt_response,
    extraction_dict,
    extraction_json,
    ok_response,
    text_response,
)
from tests.conftest import SESSION_A, SESSION_B, make_client, session_headers

URL = "/api/v1/analysis/text"
FIXTURES = {f.id: f for f in load_fixtures()}
ELECTRICITY = FIXTURES["urgent_electricity_bill_499"].samples[0]


def api_error(code, status="", message="msg", **extra):
    cls = genai_errors.ServerError if code >= 500 else genai_errors.ClientError
    return cls(code, {"error": {"code": code, "status": status, "message": message, **extra}})


def fixture_response(fixture_id):
    data = FIXTURES[fixture_id].extraction.model_dump(mode="json")
    return text_response(json.dumps(data))


def gemini_app(make_settings, monkeypatch, client, **settings):
    """Build the app from Gemini settings. Only the SDK client is faked."""
    monkeypatch.setattr("app.ai.gemini.build_gemini_client", lambda *a, **k: client)
    cfg = make_settings(
        ai_provider="gemini",
        gemini_api_key=SYNTHETIC_KEY,
        gemini_model="synthetic-model",
        **settings,
    )
    app = create_app(cfg)
    sleeps: list[float] = []

    async def instant_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    app.state.container.retry_runtime = RetryRuntime(sleep=instant_sleep, uniform=lambda a, b: a)
    app.state.sleeps = sleeps
    return app


def repo_size(app) -> int:
    return len(app.state.container.repository)


def same_structure(a, b, path="$") -> None:
    """Assert two JSON values have the same keys and scalar types (null matches any scalar)."""
    if isinstance(a, dict) and isinstance(b, dict):
        assert set(a) == set(b), f"{path}: {sorted(set(a) ^ set(b))}"
        for key in a:
            same_structure(a[key], b[key], f"{path}.{key}")
    elif isinstance(a, list) and isinstance(b, list):
        for x, y in zip(a, b, strict=False):
            same_structure(x, y, f"{path}[]")
    elif a is not None and b is not None:
        assert type(a) is type(b), f"{path}: {type(a).__name__} vs {type(b).__name__}"


async def test_gemini_response_has_the_same_public_structure_as_mock(make_settings, monkeypatch):
    client = FakeGenAIClient(fixture_response("urgent_electricity_bill_499"))
    gem = gemini_app(make_settings, monkeypatch, client)
    mock = create_app(make_settings())
    async with make_client(gem) as g, make_client(mock) as m:
        live = await g.post(URL, json={"text": ELECTRICITY}, headers=session_headers())
        offline = await m.post(URL, json={"text": ELECTRICITY}, headers=session_headers())
    assert live.status_code == offline.status_code == 201
    a, b = live.json(), offline.json()
    same_structure(a, b)
    assert a["meta"]["model"] == "synthetic-model" and b["meta"]["model"] is None
    assert a["result"] == b["result"]  # identical extraction gives an identical public result
    assert AnalysisResponse.model_validate(a)
    assert live.headers["Location"] == f"/api/v1/analysis/{a['analysis_id']}"


async def test_gemini_metadata_reflects_the_configured_live_execution(make_settings, monkeypatch):
    client = FakeGenAIClient(ok_response())
    app = gemini_app(make_settings, monkeypatch, client)
    async with make_client(app) as c:
        body = (await c.post(URL, json={"text": "pay Rs. 499"}, headers=session_headers())).json()
    assert body["meta"] == {
        "provider": "gemini",
        "execution_mode": "live",
        "model": "synthetic-model",
        "prompt_version": "v1",
        "schema_version": "1",
        "external_ai_processing": True,
        "persistence": "ephemeral",
        "verification_performed": False,
        "request_id": body["meta"]["request_id"],
    }


async def test_saved_gemini_analysis_is_retrievable_by_the_same_session_only(
    make_settings, monkeypatch
):
    app = gemini_app(make_settings, monkeypatch, FakeGenAIClient(ok_response()))
    async with make_client(app) as c:
        created = await c.post(URL, json={"text": "pay Rs. 499"}, headers=session_headers())
        same = await c.get(created.headers["Location"], headers=session_headers(SESSION_A))
        other = await c.get(created.headers["Location"], headers=session_headers(SESSION_B))
    assert same.status_code == 200 and same.json()["meta"]["provider"] == "gemini"
    assert other.status_code == 404 and other.json()["error"]["code"] == "analysis_not_found"


async def test_provider_receives_the_default_attempt_timeout_and_the_normalised_text(
    make_settings, monkeypatch
):
    client = FakeGenAIClient(ok_response())
    app = gemini_app(make_settings, monkeypatch, client)
    async with make_client(app) as c:
        await c.post(URL, json={"text": "  pay   Rs. 499  "}, headers=session_headers())
    call = client.calls[0]
    assert call["config"].http_options.timeout == 25_000
    assert "pay Rs. 499" in call["contents"][0] and "pay   Rs." not in call["contents"][0]


# ---- failures: typed error, nothing stored, no mock substitution ---------------------------------

FAILURES = [
    ("timeout", [api_error(504, "DEADLINE_EXCEEDED")] * 2, 504, "ai_timeout", 2),
    ("unavailable", [api_error(503, "UNAVAILABLE")] * 2, 503, "ai_provider_unavailable", 2),
    ("rate limited", [api_error(429, "RESOURCE_EXHAUSTED")] * 2, 429, "ai_rate_limited", 2),
    (
        "bad credentials",
        [api_error(400, "INVALID_ARGUMENT", "API key not valid")],
        503,
        "ai_provider_misconfigured",
        1,
    ),
    ("unauthenticated", [api_error(401, "UNAUTHENTICATED")], 503, "ai_provider_misconfigured", 1),
    ("model unavailable", [api_error(404, "NOT_FOUND")], 503, "ai_provider_misconfigured", 1),
    ("input rejected", [api_error(400, "INVALID_ARGUMENT", "bad")], 422, "ai_input_rejected", 1),
    ("blocked prompt", [blocked_prompt_response()], 422, "ai_input_rejected", 1),
    ("malformed twice", [text_response("nope")] * 2, 502, "ai_output_invalid", 2),
    ("empty twice", [text_response(None)] * 2, 502, "ai_output_invalid", 2),
    (
        "bad amount twice",
        [ok_response(amounts=[{"value": "-5", "role": "requested"}])] * 2,
        502,
        "ai_output_invalid",
        2,
    ),
    ("unexpected", [RuntimeError("SENTINEL-SDK-INTERNALS")], 502, "ai_provider_error", 1),
]


@pytest.mark.parametrize(("name", "script", "status", "code", "calls"), FAILURES)
async def test_provider_failures_return_the_mapped_error_and_never_a_mock_result(
    make_settings, monkeypatch, name, script, status, code, calls
):
    def forbidden(*args, **kwargs):
        raise AssertionError("the mock provider must never be used as a fallback")

    monkeypatch.setattr(MockProvider, "analyse_text", forbidden)
    client = FakeGenAIClient(*script)
    app = gemini_app(make_settings, monkeypatch, client)
    async with make_client(app) as c:
        response = await c.post(URL, json={"text": ELECTRICITY}, headers=session_headers())
    assert response.status_code == status, name
    assert response.json()["error"]["code"] == code
    assert len(client.calls) == calls, name
    assert repo_size(app) == 0
    assert "analysis_id" not in response.text and "mock" not in response.text.lower()
    assert "SENTINEL" not in response.text and "synthetic-model" not in response.text
    assert app.state.container.admission._guard.active == 0  # the slot was released


async def test_a_transient_failure_followed_by_success_is_one_successful_analysis(
    make_settings, monkeypatch
):
    client = FakeGenAIClient(api_error(503, "UNAVAILABLE"), ok_response())
    app = gemini_app(make_settings, monkeypatch, client)
    async with make_client(app) as c:
        response = await c.post(URL, json={"text": "pay Rs. 499"}, headers=session_headers())
    assert response.status_code == 201 and response.json()["meta"]["provider"] == "gemini"
    assert len(client.calls) == 2 and repo_size(app) == 1 and len(app.state.sleeps) == 1


async def test_malformed_output_followed_by_valid_output_uses_the_single_retry(
    make_settings, monkeypatch
):
    client = FakeGenAIClient(text_response("{broken"), ok_response())
    app = gemini_app(make_settings, monkeypatch, client)
    async with make_client(app) as c:
        response = await c.post(URL, json={"text": "pay Rs. 499"}, headers=session_headers())
    assert response.status_code == 201 and len(client.calls) == 2


async def test_rate_limit_retry_after_hint_is_honoured_when_it_fits(make_settings, monkeypatch):
    hint = [{"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "7s"}]
    client = FakeGenAIClient(api_error(429, "RESOURCE_EXHAUSTED", details=hint), ok_response())
    app = gemini_app(make_settings, monkeypatch, client)
    async with make_client(app) as c:
        response = await c.post(URL, json={"text": "pay Rs. 499"}, headers=session_headers())
    assert response.status_code == 201 and app.state.sleeps == [7.0]


async def test_a_retry_after_hint_beyond_the_budget_fails_without_waiting(
    make_settings, monkeypatch
):
    hint = [{"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "300s"}]
    client = FakeGenAIClient(api_error(429, "RESOURCE_EXHAUSTED", details=hint))
    app = gemini_app(make_settings, monkeypatch, client)
    async with make_client(app) as c:
        response = await c.post(URL, json={"text": "pay Rs. 499"}, headers=session_headers())
    assert response.status_code == 429 and response.json()["error"]["code"] == "ai_rate_limited"
    assert response.headers["Retry-After"] == "300" and app.state.sleeps == []


async def test_failure_logs_and_responses_contain_no_secrets_or_message_text(
    make_settings, monkeypatch, log_lines
):
    message = "SENTINEL-PRIVATE-MESSAGE pay Rs. 499"
    leaky = api_error(400, "INVALID_ARGUMENT", f"API key not valid {SYNTHETIC_KEY} {message}")
    app = gemini_app(make_settings, monkeypatch, FakeGenAIClient(leaky), log_level="DEBUG")
    async with make_client(app) as c:
        response = await c.post(URL, json={"text": message}, headers=session_headers())
    everything = response.text + json.dumps(log_lines())
    for forbidden in (SYNTHETIC_KEY, "SENTINEL-PRIVATE-MESSAGE", SESSION_A):
        assert forbidden not in everything


# ---- grounding with live-style output ----------


async def test_an_invented_amount_is_never_treated_as_a_grounded_request(
    make_settings, monkeypatch
):
    invented = ok_response(
        amounts=[
            {"value": "9999", "currency": "INR", "role": "requested", "evidence_text": "Rs. 9999"}
        ]
    )
    app = gemini_app(make_settings, monkeypatch, FakeGenAIClient(invented))
    async with make_client(app) as c:
        body = (
            await c.post(
                URL, json={"text": "Please pay your bill, Rs. 499 only."}, headers=session_headers()
            )
        ).json()
    result = body["result"]
    assert result["requested_amount"] is None and result["requested_amount_grounding"] is None
    assert result["amount_ambiguity"] is True
    assert (
        result["amounts"][0]["role"] == "unclear"
        and result["amounts"][0]["grounding"] == "not_grounded"
    )
    assert "requested_amount_ungrounded" in result["ambiguity_indicators"]


@pytest.mark.parametrize(
    ("value", "text", "expected"),
    [
        ("₹1,500", "Pay ₹1,500 today", "1500.00"),
        ("Rs.499", "Pay Rs.499 today", "499.00"),
        ("INR 1,500", "Pay INR 1,500 today", "1500.00"),
        ("1500.0", "Pay Rs. 1500 today", "1500.00"),
        ("1500.00", "Pay Rs. 1500 today", "1500.00"),
        ("१५००", "भुगतान ₹ १५०० आज", "1500.00"),
        ("1,50,000", "Pay Rs. 1,50,000 today", "150000.00"),
    ],
)
async def test_provider_formatting_variants_are_accepted_and_grounded(
    make_settings, monkeypatch, value, text, expected
):
    reply = ok_response(
        amounts=[{"value": value, "currency": "INR", "role": "requested", "evidence_text": None}],
        evidence=[],
    )
    app = gemini_app(make_settings, monkeypatch, FakeGenAIClient(reply))
    async with make_client(app) as c:
        body = (await c.post(URL, json={"text": text}, headers=session_headers())).json()
    result = body["result"]
    assert result["requested_amount"]["amount"] == expected
    assert Decimal(result["requested_amount"]["amount"]) == Decimal(expected)
    assert result["requested_amount_grounding"] == "grounded"


async def test_words_only_requested_amount_stays_unverified_in_live_mode(
    make_settings, monkeypatch
):
    reply = ok_response(
        amounts=[
            {
                "value": "500",
                "currency": "INR",
                "role": "requested",
                "evidence_text": "five hundred rupees",
            }
        ],
        evidence=[],
    )
    app = gemini_app(make_settings, monkeypatch, FakeGenAIClient(reply))
    async with make_client(app) as c:
        body = (
            await c.post(
                URL,
                json={"text": "Please pay five hundred rupees today."},
                headers=session_headers(),
            )
        ).json()
    assert body["result"]["requested_amount"]["amount"] == "500.00"
    assert body["result"]["requested_amount_grounding"] == "not_checkable"


async def test_model_supplied_server_fields_cannot_change_the_response(make_settings, monkeypatch):
    forged = text_response(
        extraction_json(
            analysis_id="00000000-0000-0000-0000-000000000000",
            status="insufficient_input",
            provider="mock",
            execution_mode="mock",
            verification_performed=True,
            requested_amount={"amount": "1", "currency": "INR"},
        )
    )
    app = gemini_app(make_settings, monkeypatch, FakeGenAIClient(forged))
    async with make_client(app) as c:
        body = (await c.post(URL, json={"text": "pay Rs. 499"}, headers=session_headers())).json()
    assert body["analysis_id"] != "00000000-0000-0000-0000-000000000000"
    assert body["status"] == "completed" and body["meta"]["provider"] == "gemini"
    assert body["meta"]["verification_performed"] is False
    assert body["result"]["requested_amount"]["amount"] == "499.00"


async def test_insufficient_input_from_the_model_is_a_successful_result_not_a_failure(
    make_settings, monkeypatch
):
    reply = text_response(
        json.dumps(
            extraction_dict(sufficient_input=False, amounts=[], evidence=[], explanation="Unclear.")
        )
    )
    app = gemini_app(make_settings, monkeypatch, FakeGenAIClient(reply))
    async with make_client(app) as c:
        response = await c.post(URL, json={"text": "???"}, headers=session_headers())
    assert response.status_code == 201 and response.json()["status"] == "insufficient_input"
    assert repo_size(app) == 1


# ---- cost controls ----------


async def test_the_live_request_limit_applies_globally_and_ignores_the_session_id(
    make_settings, monkeypatch
):
    client = FakeGenAIClient(*[ok_response() for _ in range(5)])
    app = gemini_app(make_settings, monkeypatch, client, ai_rate_limit_per_minute=3)
    statuses = []
    async with make_client(app) as c:
        for i in range(5):
            session = f"3f2b6c1e-8f1a-4d0e-9a52-6a0c0d6f2b{i:02d}"  # a new session every time
            r = await c.post(URL, json={"text": "pay Rs. 499"}, headers=session_headers(session))
            statuses.append((r.status_code, r.json().get("error", {}).get("code")))
    assert statuses[:3] == [(201, None)] * 3
    assert statuses[3:] == [(429, "rate_limit_exceeded")] * 2
    assert len(client.calls) == 3  # rejected requests never reached the provider


async def test_rate_limited_response_carries_retry_after(make_settings, monkeypatch):
    app = gemini_app(
        make_settings, monkeypatch, FakeGenAIClient(ok_response()), ai_rate_limit_per_minute=1
    )
    async with make_client(app) as c:
        await c.post(URL, json={"text": "pay Rs. 499"}, headers=session_headers())
        limited = await c.post(URL, json={"text": "pay Rs. 499"}, headers=session_headers())
    assert limited.status_code == 429 and 1 <= int(limited.headers["Retry-After"]) <= 60


async def test_invalid_requests_consume_no_live_quota(make_settings, monkeypatch):
    client = FakeGenAIClient(ok_response())
    app = gemini_app(make_settings, monkeypatch, client, ai_rate_limit_per_minute=1)
    async with make_client(app) as c:
        for bad in ({"text": "   "}, {"text": 5}, {}):
            assert (await c.post(URL, json=bad, headers=session_headers())).status_code == 422
        assert (await c.post(URL, json={"text": "x"})).status_code == 422  # no session header
        assert (
            await c.post(URL, json={"text": "pay Rs. 499"}, headers=session_headers())
        ).status_code == 201


async def test_mock_requests_consume_no_live_quota_and_ignore_the_limits(make_settings):
    app = create_app(make_settings(ai_rate_limit_per_minute=1, ai_max_concurrency=1))
    assert app.state.container.admission is None
    async with make_client(app) as c:
        statuses = [
            (await c.post(URL, json={"text": ELECTRICITY}, headers=session_headers())).status_code
            for _ in range(6)
        ]
    assert statuses == [201] * 6


async def test_concurrent_live_requests_are_capped_and_the_slot_is_released(
    make_settings, monkeypatch
):
    release = asyncio.Event()
    entered = asyncio.Event()

    async def slow_ok():
        entered.set()
        await release.wait()
        return ok_response()

    client = FakeGenAIClient(slow_ok, ok_response())
    app = gemini_app(make_settings, monkeypatch, client, ai_max_concurrency=1)
    async with make_client(app) as c:
        first = asyncio.create_task(
            c.post(URL, json={"text": "pay Rs. 499"}, headers=session_headers())
        )
        await entered.wait()
        busy = await c.post(URL, json={"text": "pay Rs. 499"}, headers=session_headers())
        assert busy.status_code == 503 and busy.json()["error"]["code"] == "service_busy"
        assert busy.headers["Retry-After"] == "5"
        assert len(client.calls) == 1  # the busy request never reached the provider
        release.set()
        assert (await first).status_code == 201
        assert (
            await c.post(URL, json={"text": "pay Rs. 499"}, headers=session_headers())
        ).status_code == 201


async def test_a_cancelled_live_request_releases_its_slot(make_settings, monkeypatch):
    entered = asyncio.Event()

    async def hang():
        entered.set()
        await asyncio.sleep(60)

    app = gemini_app(make_settings, monkeypatch, FakeGenAIClient(hang), ai_max_concurrency=1)
    async with make_client(app) as c:
        task = asyncio.create_task(
            c.post(URL, json={"text": "pay Rs. 499"}, headers=session_headers())
        )
        await entered.wait()
        assert app.state.container.admission._guard.active == 1
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        await asyncio.sleep(0.05)
    assert app.state.container.admission._guard.active == 0


# ---- readiness, lifecycle, startup ----------


async def test_readiness_reports_gemini_configured_without_any_sdk_call(make_settings, monkeypatch):
    client = FakeGenAIClient()
    app = gemini_app(make_settings, monkeypatch, client)
    async with make_client(app) as c:
        response = await c.get("/api/v1/health/ready")
        await c.get("/health")
    body = response.json()
    assert response.status_code == 200
    assert body["modes"]["ai_provider"] == "gemini" and body["modes"]["ai_execution_mode"] == "live"
    assert body["dependencies"]["ai_provider"] == {"status": "configured"}
    assert body["dependencies"]["analysis_store"] == {"status": "operational"}
    assert client.calls == []
    assert SYNTHETIC_KEY not in response.text


async def test_the_sdk_client_is_closed_when_the_application_shuts_down(make_settings, monkeypatch):
    client = FakeGenAIClient()
    app = gemini_app(make_settings, monkeypatch, client)
    async with app.router.lifespan_context(app):
        assert client.closed is False
    assert client.aio.close_calls == 1


def test_a_missing_prompt_template_fails_startup_without_leaking_secrets(
    make_settings, monkeypatch, tmp_path
):
    import shutil

    from app.ai.prompts import loader
    from app.core.config import PROMPTS_DIR, ConfigurationError

    base = tmp_path / "prompts"
    shutil.copytree(PROMPTS_DIR / "v1", base / "v1")
    (base / "v1" / "system.md").unlink()
    monkeypatch.setattr(loader, "PROMPTS_DIR", base)
    loader._load_cached.cache_clear()
    cfg = make_settings(
        ai_provider="gemini", gemini_api_key=SYNTHETIC_KEY, gemini_model="synthetic-model"
    )
    try:
        with pytest.raises(ConfigurationError) as info:
            create_app(cfg)
    finally:
        loader._load_cached.cache_clear()
    assert "PROMPT_VERSION" in str(info.value) and "system.md" in str(info.value)
    assert SYNTHETIC_KEY not in str(info.value)


def test_gemini_with_postgres_starts_with_a_lazy_postgres_repository(make_settings, monkeypatch):
    # Changed in milestone 1.7: PostgreSQL support exists, so this combination now starts.
    from app.repositories.postgres import PostgresRepository

    monkeypatch.setattr("app.ai.gemini.build_gemini_client", lambda *a, **k: FakeGenAIClient())
    cfg = make_settings(
        ai_provider="gemini",
        gemini_api_key=SYNTHETIC_KEY,
        gemini_model="m",
        persistence_mode="postgres",
        database_url="postgresql+asyncpg://u:p@h.test:5432/db",
    )
    container = create_app(cfg).state.container  # opens no connection
    assert isinstance(container.repository, PostgresRepository)
    assert container.provider.name == "gemini"


def test_the_approved_default_budget_and_limits_are_wired(make_settings, monkeypatch):
    app = gemini_app(make_settings, monkeypatch, FakeGenAIClient())
    policy = app.state.container.retry_policy
    assert (policy.total_timeout, policy.attempt_timeout, policy.max_retries) == (45, 25, 1)
    assert app.state.container.settings.ai_max_concurrency == 4
    assert app.state.container.settings.ai_rate_limit_per_minute == 20


# ---- amounts omitted by the model, and prompt version selection ----


def omitted_amounts_response():
    data = extraction_dict()
    del data["amounts"]
    return text_response(json.dumps(data))


async def test_a_response_that_omits_amounts_is_retried_once_then_recovers(
    make_settings, monkeypatch
):
    client = FakeGenAIClient(omitted_amounts_response(), ok_response())
    app = gemini_app(make_settings, monkeypatch, client)
    async with make_client(app) as c:
        response = await c.post(URL, json={"text": "pay Rs. 499"}, headers=session_headers())
    assert response.status_code == 201 and len(client.calls) == 2
    assert response.json()["result"]["requested_amount"]["amount"] == "499.00"


async def test_a_response_that_keeps_omitting_amounts_is_an_error_not_an_empty_result(
    make_settings, monkeypatch
):
    client = FakeGenAIClient(omitted_amounts_response(), omitted_amounts_response())
    app = gemini_app(make_settings, monkeypatch, client)
    async with make_client(app) as c:
        response = await c.post(URL, json={"text": "pay Rs. 499"}, headers=session_headers())
    assert response.status_code == 502 and response.json()["error"]["code"] == "ai_output_invalid"
    assert repo_size(app) == 0


@pytest.mark.parametrize("version", ["v1", "v2"])
async def test_the_configured_prompt_version_is_used_and_reported(
    make_settings, monkeypatch, version
):
    from app.ai.prompts.loader import load_prompts

    client = FakeGenAIClient(ok_response())
    app = gemini_app(make_settings, monkeypatch, client, prompt_version=version)
    async with make_client(app) as c:
        body = (await c.post(URL, json={"text": "pay Rs. 499"}, headers=session_headers())).json()
    assert body["meta"]["prompt_version"] == version
    assert client.calls[0]["config"].system_instruction == load_prompts(version).system


async def test_a_duplicated_requested_amount_from_the_model_is_not_reported_as_ambiguous(
    make_settings, monkeypatch
):
    duplicated = ok_response(
        amounts=[
            {"value": "499", "currency": "INR", "role": "requested", "evidence_text": "Rs. 499"},
            {"value": "499.00", "currency": "INR", "role": "requested", "evidence_text": None},
        ],
        evidence=[],
    )
    app = gemini_app(make_settings, monkeypatch, FakeGenAIClient(duplicated))
    async with make_client(app) as c:
        body = (
            await c.post(URL, json={"text": "Pay Rs. 499 now."}, headers=session_headers())
        ).json()
    assert body["result"]["requested_amount"]["amount"] == "499.00"
    assert body["result"]["amount_ambiguity"] is False and len(body["result"]["amounts"]) == 1
