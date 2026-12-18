"""API tests for synthetic customer profiles and personalised anomaly evaluation."""

from decimal import Decimal

import pytest

from app.main import create_app
from tests.conftest import make_client, session_headers

PROFILES_URL = "/api/v1/demo/profiles"
ANOMALY_URL = "/api/v1/payments/anomaly"


@pytest.fixture
async def api(make_settings):
    app = create_app(make_settings())
    async with make_client(app) as client:
        yield client


async def test_demo_profiles_endpoint_returns_synthetic_personas(api):
    response = await api.get(PROFILES_URL)
    assert response.status_code == 200
    body = response.json()
    assert body["synthetic"] is True
    ids = {p["profile_id"] for p in body["profiles"]}
    assert {
        "household_customer",
        "college_student",
        "salaried_professional",
        "senior_citizen",
        "small_merchant",
        "new_customer",
    } <= ids
    household = next(p for p in body["profiles"] if p["profile_id"] == "household_customer")
    assert household["transaction_count"] == 20
    assert len(household["history_preview"]) > 0


async def test_anomaly_endpoint_requires_session_header(api):
    response = await api.post(
        ANOMALY_URL,
        json={"profile_id": "household_customer", "amount": "12000.00", "currency": "INR"},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_session"


async def test_anomaly_endpoint_flags_household_12000_electricity_payment(api):
    response = await api.post(
        ANOMALY_URL,
        json={
            "profile_id": "household_customer",
            "amount": "12000.00",
            "currency": "INR",
            "merchant_id": "mch_sunrise_power",
            "language": "en",
        },
        headers=session_headers(),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "evaluated"
    assert body["concern_level"] == "HIGH"
    assert body["isolation_forest_used"] is True
    assert body["category"] == "electricity"
    assert Decimal(body["baseline"]["median_amount"]) == Decimal("510.00")
    assert Decimal(body["baseline"]["min_amount"]) == Decimal("480.00")
    assert Decimal(body["baseline"]["max_amount"]) == Decimal("550.00")
    assert body["baseline"]["ratio_to_median"] == "23.53"
    assert "₹480 to ₹550" in body["body"]
    assert body["meta"]["synthetic_history"] is True
    assert body["meta"]["ai_used"] is False
    assert body["meta"]["payment_executed"] is False
    assert body["meta"]["verification_performed"] is False


async def test_anomaly_endpoint_supports_hindi_output(api):
    response = await api.post(
        ANOMALY_URL,
        json={
            "profile_id": "household_customer",
            "amount": "12000.00",
            "currency": "INR",
            "merchant_id": "mch_sunrise_power",
            "language": "hi",
        },
        headers=session_headers(),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["language"] == "hi"
    assert body["concern_level"] == "HIGH"
    assert "₹480" in body["body"] and "₹12,000" in body["body"]


async def test_anomaly_endpoint_reports_insufficient_history_for_new_customer(api):
    response = await api.post(
        ANOMALY_URL,
        json={
            "profile_id": "new_customer",
            "amount": "12000.00",
            "currency": "INR",
            "merchant_id": "mch_sunrise_power",
        },
        headers=session_headers(),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "insufficient_history"
    assert body["concern_level"] == "NONE"
    assert body["isolation_forest_used"] is False


async def test_anomaly_endpoint_rejects_float_unknown_profile_and_unsupported_currency(api):
    headers = session_headers()
    bad_float = await api.post(
        ANOMALY_URL,
        json={"profile_id": "household_customer", "amount": 499.5, "currency": "INR"},
        headers=headers,
    )
    assert bad_float.status_code == 422

    bad_profile = await api.post(
        ANOMALY_URL,
        json={"profile_id": "does_not_exist", "amount": "499.00", "currency": "INR"},
        headers=headers,
    )
    assert bad_profile.status_code == 422

    bad_currency = await api.post(
        ANOMALY_URL,
        json={"profile_id": "household_customer", "amount": "499.00", "currency": "USD"},
        headers=headers,
    )
    assert bad_currency.status_code == 422
    assert bad_currency.json()["error"]["code"] == "unsupported_currency"
