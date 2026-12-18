"""API checks for the corrected local ML endpoints: validation, rate limit, offloading, no
amount changes and no verification claims."""

import asyncio
import time

import pytest

from app.main import create_app
from tests.conftest import make_client, session_headers

H = session_headers()
INTENT = "/api/v1/payments/intent-check"
IMPERSONATION = "/api/v1/payments/impersonation-check"
ANOMALY = "/api/v1/payments/anomaly"
SEMANTIC = "/api/v1/analysis/semantic-match"


@pytest.fixture
async def api(make_settings):
    async with make_client(create_app(make_settings())) as client:
        yield client


async def test_intent_check_requires_an_explicit_simulated_action(api):
    response = await api.post(INTENT, json={"message_text": "Your refund is ready"}, headers=H)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


async def test_intent_check_validates_extracted_financial_intent_against_the_enum(api):
    body = {"message_text": "", "simulated_action": "pay_debit"}
    bad = await api.post(
        INTENT, json={**body, "extracted_financial_intent": "bill_payment"}, headers=H
    )
    assert bad.status_code == 422
    good = await api.post(
        INTENT, json={**body, "extracted_financial_intent": "payment_request"}, headers=H
    )
    assert good.status_code == 200 and good.json()["intent_mismatch"] == "consistent"


@pytest.mark.parametrize(
    ("text", "direction", "mismatch"),
    [
        (
            "I won't be home, please pay the electricity bill of Rs 612 today.",
            "DEBIT",
            "consistent",
        ),
        ("Pay your broadband bill of Rs 799 and earn reward points.", "DEBIT", "consistent"),
        (
            "Good news! Your Rs. 2,000 order refund is approved. Approve the collect request of "
            "Rs. 2,000 in your UPI app to receive it today.",
            "CREDIT",
            "mismatch",
        ),
    ],
)
async def test_intent_check_direction(api, text, direction, mismatch):
    response = await api.post(
        INTENT,
        json={
            "message_text": text,
            "amount": "2000.00",
            "simulated_action": "approve_collect_debit",
        },
        headers=H,
    )
    body = response.json()
    assert response.status_code == 200
    assert (body["expected_direction"], body["intent_mismatch"]) == (direction, mismatch)
    assert body["amount"] == "2000.00"  # the amount is echoed, never changed
    assert body["meta"]["payment_executed"] is False


async def test_unrelated_cyrillic_and_greek_names_are_not_lookalikes(api):
    for name in ("Сергей Иванов", "Σοφία Shop", "Rаmesh Kumar"):
        body = (await api.post(IMPERSONATION, json={"selected_recipient": name}, headers=H)).json()
        assert body["concern_level"] == "NONE", name
        assert body["selected_recipient"] == name  # never rewritten
    body = (await api.post(IMPERSONATION, json={"selected_recipient": "Аmazon"}, headers=H)).json()
    assert body["concern_level"] == "HIGH" and body["matched_reference"] == "Amazon"
    assert "verified" not in (body["headline"] + body["body"] + body["guidance"]).lower().replace(
        "not verification", ""
    )


async def test_anomaly_ratio_has_two_decimal_places(api):
    body = (
        await api.post(
            ANOMALY,
            json={
                "profile_id": "household_customer",
                "amount": "12000.00",
                "merchant_id": "mch_sunrise_power",
            },
            headers=H,
        )
    ).json()
    assert body["baseline"]["ratio_to_median"] == "23.53"
    assert body["proposed_amount"] == "12000.00"


async def test_local_ml_rate_limit_returns_429_with_retry_after(make_settings):
    app = create_app(make_settings(ml_rate_limit_per_minute=2))
    async with make_client(app) as api:
        for _ in range(2):
            ok = await api.post(SEMANTIC, json={"text": "Share your OTP now"}, headers=H)
            assert ok.status_code == 200
        limited = await api.post(INTENT, json={"simulated_action": "check_only"}, headers=H)
    assert limited.status_code == 429
    assert limited.json()["error"]["code"] == "rate_limit_exceeded"
    assert int(limited.headers["Retry-After"]) >= 1


async def test_health_stays_responsive_while_local_ml_runs(make_settings, monkeypatch):
    from app.api.v1 import payments

    def slow_anomaly(*args, **kwargs):
        time.sleep(0.6)  # simulated CPU-bound model work in the worker thread
        return original(*args, **kwargs)

    original = payments.assess_payment_anomaly
    monkeypatch.setattr(payments, "assess_payment_anomaly", slow_anomaly)
    app = create_app(make_settings())
    async with make_client(app) as api:
        body = {"profile_id": "household_customer", "amount": "600.00"}
        slow = asyncio.create_task(api.post(ANOMALY, json=body, headers=H))
        await asyncio.sleep(0.05)
        started = time.perf_counter()
        health = await api.get("/health")
        health_ms = (time.perf_counter() - started) * 1000
        assert (await slow).status_code == 200
    assert health.status_code == 200
    assert health_ms < 300  # the event loop was not blocked by the 600 ms model call
