"""API tests for Feature 4 (Impersonation Check) and Feature 5 (Intent Check)."""

import pytest

from app.main import create_app
from tests.conftest import make_client, session_headers

IMPERSONATION_URL = "/api/v1/payments/impersonation-check"
INTENT_URL = "/api/v1/payments/intent-check"


@pytest.fixture
async def api(make_settings):
    app = create_app(make_settings())
    async with make_client(app) as client:
        yield client


async def test_impersonation_endpoint_requires_session_header(api):
    response = await api.post(
        IMPERSONATION_URL,
        json={"selected_recipient": "Sunrlse Power Ltd", "expected_recipient": "Sunrise Power Ltd"},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_session"


async def test_impersonation_endpoint_detects_lookalike_and_supports_hindi(api):
    response = await api.post(
        IMPERSONATION_URL,
        json={
            "selected_recipient": "Sunrlse Power Ltd",
            "expected_recipient": "Sunrise Power Ltd",
            "language": "en",
        },
        headers=session_headers(),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "lookalike_detected"
    assert body["concern_level"] in ("HIGH", "MEDIUM")
    assert body["expected_recipient"] == "Sunrise Power Ltd"
    assert body["selected_recipient"] == "Sunrlse Power Ltd"
    assert body["meta"] == {
        "ai_used": False,
        "payment_executed": False,
        "verification_performed": False,
        "request_id": body["meta"]["request_id"],
    }

    hi_response = await api.post(
        IMPERSONATION_URL,
        json={
            "selected_recipient": "Amaz0n",
            "expected_recipient": "Amazon",
            "language": "hi",
        },
        headers=session_headers(),
    )
    assert hi_response.status_code == 200
    assert hi_response.json()["language"] == "hi"
    assert hi_response.json()["status"] == "lookalike_detected"


async def test_intent_endpoint_flags_refund_collect_request_mismatch(api):
    response = await api.post(
        INTENT_URL,
        json={
            "message_text": (
                "Congratulations! Your ₹2,000 refund has been approved. Enter your UPI PIN "
                "or accept the payment request to receive ₹2,000."
            ),
            "amount": "2000.00",
            "currency": "INR",
            "simulated_action": "approve_collect_debit",
            "language": "en",
        },
        headers=session_headers(),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["detected_intent"] == "REFUND"
    assert body["expected_direction"] == "CREDIT"
    assert body["proposed_direction"] == "DEBIT"
    assert body["intent_mismatch"] == "mismatch"
    assert body["concern_level"] == "HIGH"
    assert body["meta"]["ai_used"] is False
    assert body["meta"]["payment_executed"] is False


async def test_intent_endpoint_rejects_float_amount_and_supports_check_only(api):
    bad = await api.post(
        INTENT_URL,
        json={
            "message_text": "Your refund is ready.",
            "amount": 2000.0,
            "simulated_action": "pay_debit",
        },
        headers=session_headers(),
    )
    assert bad.status_code == 422

    check_only = await api.post(
        INTENT_URL,
        json={
            "message_text": "Scan QR to receive ₹15,000 for your laptop.",
            "amount": "15000.00",
            "simulated_action": "check_only",
            "language": "hi",
        },
        headers=session_headers(),
    )
    assert check_only.status_code == 200
    data = check_only.json()
    assert data["expected_direction"] == "CREDIT"
    assert data["proposed_direction"] != "DEBIT"
    assert data["intent_mismatch"] == "uncertain"
    assert data["language"] == "hi"
