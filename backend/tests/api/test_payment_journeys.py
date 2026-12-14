"""Whole customer journeys, privacy and isolation across the payment endpoints (Task 13)."""

import json
import logging
from datetime import UTC, datetime

import pytest

from app.main import create_app
from tests.api.test_payments import (
    ASSESS,
    CountingProvider,
    analyse_image,
    analyse_text,
    assess,
    confirm,
    confirm_url,
)
from tests.conftest import SESSION_A, SESSION_B, make_client, session_headers
from tests.payment_journey import run_journey

T0 = datetime(2026, 12, 14, 10, 0, tzinfo=UTC)


@pytest.fixture
async def api(make_settings):
    app = create_app(make_settings(), clock=lambda: T0, provider=CountingProvider())
    async with make_client(app) as client:
        yield client


@pytest.fixture
def journey_app(make_settings):
    return create_app(make_settings(), clock=lambda: T0, provider=CountingProvider())


async def test_the_full_journey_gives_the_expected_outcomes(journey_app):
    async with make_client(journey_app) as api:
        steps = await run_journey(api)
    by_label = {label: (status, body) for label, status, body in steps}
    assert by_label["merchants"][0] == 200
    assert by_label["text overpayment"][1]["outcome"] == "strong_warning"
    assert by_label["text overpayment (saved)"][1]["outcome"] == "strong_warning"
    assert by_label["text other session"][0] == 404
    assert by_label["image before confirmation"][1]["outcome"] == "confirmation_required"
    assert by_label["invalid candidate"][1]["error"]["code"] == "invalid_candidate"
    assert by_label["confirm c1"][1]["revision"] == by_label["confirm c1 again"][1]["revision"] == 1
    assert (
        by_label["confirm c1"][1]["confirmation_id"]
        == by_label["confirm c1 again"][1]["confirmation_id"]
    )
    after = by_label["image after confirmation"][1]
    assert after["outcome"] == "strong_warning" and after["warning"]["language"] == "hi"
    assert by_label["correct to 12000"][1]["revision"] == 2
    assert "significant_customer_correction" in [
        s["code"] for s in by_label["significant correction"][1]["signals"]
    ]
    assert by_label["significant correction"][1]["outcome"] == "review_required"
    assert by_label["stale pin"][0] == 409
    historical = by_label["historical assessment after correction"][1]
    assert historical["amounts"]["expected"]["source"] == "customer_confirmed"
    assert historical["amounts"]["expected"]["amount"] == "1200.00"
    assert by_label["other session confirm"][0] == 404
    assert by_label["competing amounts"][1]["outcome"] == "confirmation_required"
    assert by_label["competing amounts resolved"][1]["amounts"]["comparison"]["exact_match"]
    assert by_label["completed payment"][1]["outcome"] == "review_required"
    assert by_label["missing recipient"][1]["recipient"]["status"] == "not_comparable"


async def test_the_journey_is_deterministic(make_settings):
    results = []
    for _ in range(2):
        app = create_app(make_settings(), clock=lambda: T0, provider=CountingProvider())
        async with make_client(app) as api:
            results.append(await run_journey(api))
    assert results[0] == results[1]


async def test_the_journey_never_calls_the_ai_provider_after_analysis(journey_app):
    provider = journey_app.state.container.provider
    async with make_client(journey_app) as api:
        await run_journey(api)
    assert provider.calls == 4  # exactly the four analysis submissions, nothing else


# ---- recipient situations through the API ---------------------------------------------------
@pytest.mark.parametrize(
    ("recipient", "status", "signal"),
    [
        ({"merchant_id": "mch_sunrise_power"}, "identifier_match", None),
        ({"merchant_id": "mch_greenfield_water"}, "mismatch", "recipient_mismatch"),
        ({"handle": "unlisted@upi"}, "unknown", "recipient_unknown"),
        ({"handle": "name****@upi"}, "not_comparable", "recipient_not_comparable"),
        (None, "not_comparable", "recipient_not_comparable"),
    ],
    ids=["match", "conflict", "unknown", "masked", "missing"],
)
async def test_recipient_situations(api, recipient, status, signal):
    analysis = await analyse_text(api, "pay_electricity_499_pending")
    payload = {"amount": "499.00", "currency": "INR"}
    if recipient:
        payload["recipient"] = recipient
    body = (
        await api.post(
            ASSESS,
            json={"analysis_id": analysis, "proposed_payment": payload},
            headers=session_headers(),
        )
    ).json()
    assert body["recipient"]["status"] == status
    assert (signal in [s["code"] for s in body["signals"]]) is (signal is not None)
    assert "someone" not in json.dumps(body) and "unlisted@upi" not in json.dumps(body)


# ---- privacy ----------------------------------------------------------------------------------
SENTINEL_HANDLE = "sentinel.person@sentinelbank"
SENTINEL_NAME = "Sentinel Private Payee"


async def test_no_sentinel_reaches_logs_stored_records_or_error_bodies(
    make_settings, log_lines, raw_log_text
):
    logging.getLogger("app").setLevel(logging.DEBUG)
    app = create_app(
        make_settings(log_level="DEBUG"), clock=lambda: T0, provider=CountingProvider()
    )
    texts = []
    async with make_client(app) as api:
        analysis = await analyse_image(api)
        for recipient in ({"handle": SENTINEL_HANDLE}, {"display_name": SENTINEL_NAME}):
            response = await api.post(
                ASSESS,
                json={
                    "analysis_id": analysis,
                    "proposed_payment": {
                        "amount": "1200.00",
                        "currency": "INR",
                        "recipient": recipient,
                    },
                },
                headers=session_headers(),
            )
            texts.append(response.text)
        for bad in (
            {"action": "confirm", "candidate_id": SENTINEL_HANDLE},
            {"action": SENTINEL_NAME},
        ):
            texts.append((await confirm(api, analysis, bad)).text)
        texts.append((await assess(api, analysis, "1200.00", SENTINEL_NAME)).text)
        store = app.state.container.payment_repository
        stored = repr(store._assessments) + repr(store._confirmations)
    everything = raw_log_text()
    for sentinel in (SENTINEL_HANDLE, SENTINEL_NAME, SESSION_A):
        assert sentinel not in everything, sentinel
        assert sentinel not in stored, sentinel
    assert SENTINEL_HANDLE not in "".join(texts)  # never echoed in a body either
    assert "payment.assessed" in everything


async def test_no_endpoint_response_contains_the_session_id_or_its_hash(api):
    from app.repositories.base import session_key

    analysis = await analyse_image(api)
    responses = [
        await confirm(api, analysis, {"action": "confirm", "candidate_id": "c1"}),
        await assess(api, analysis, "1200.00", "mch_ujala_vidyut"),
    ]
    for response in responses:
        assert SESSION_A not in response.text and session_key(SESSION_A) not in response.text


# ---- isolation and lifecycle ----------------------------------------------------------------
async def test_two_sessions_do_not_share_confirmations(api):
    mine = await analyse_image(api)
    theirs = await analyse_image(api, session=SESSION_B)
    await confirm(api, mine, {"action": "confirm", "candidate_id": "c1"})
    other = (await assess(api, theirs, "12000.00", "mch_ujala_vidyut", session=SESSION_B)).json()
    assert other["outcome"] == "confirmation_required"  # session A's confirmation is invisible
    assert (
        await confirm(api, mine, {"action": "confirm", "candidate_id": "c1"}, SESSION_B)
    ).status_code == 404


async def test_a_confirmation_of_one_analysis_never_applies_to_another(api):
    first, second = await analyse_image(api), await analyse_image(api)
    await confirm(api, first, {"action": "confirm", "candidate_id": "c1"})
    body = (await assess(api, second, "1200.00", "mch_ujala_vidyut")).json()
    assert body["confirmation"]["state"] == "required"


async def test_every_error_uses_the_envelope_with_a_matching_request_id(api):
    analysis = await analyse_image(api)
    bad = [
        await confirm(api, analysis, {"action": "confirm", "candidate_id": "c9"}),
        await confirm(api, analysis, {}),
        await assess(api, analysis, "0"),
        await api.post(ASSESS, json={}, headers=session_headers()),
        await api.get("/api/v1/payments/assessments/not-a-uuid", headers=session_headers()),
        await api.post(confirm_url(analysis), json={"action": "confirm", "candidate_id": "c1"}),
    ]
    for response in bad:
        error = response.json()["error"]
        assert set(error) == {"code", "message", "details", "request_id"}
        assert error["request_id"] == response.headers["X-Request-ID"]
        assert response.status_code in (404, 409, 413, 422, 503)
