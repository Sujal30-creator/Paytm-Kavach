"""Unit tests for personalised payment anomaly detection (Isolation Forest + Median/MAD)."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from pydantic import BaseModel

from app.ml.anomaly_detector import (
    FEATURE_NAMES,
    detect_payment_anomaly,
)
from app.ml.personas import CustomerPersona, HistoricalTransaction, get_persona, list_personas
from app.schemas import anomaly as anomaly_schemas


def test_all_required_synthetic_personas_exist():
    ids = {p.profile_id for p in list_personas()}
    assert {
        "household_customer",
        "college_student",
        "salaried_professional",
        "senior_citizen",
        "small_merchant",
        "new_customer",
    } <= ids


def test_household_customer_electricity_12000_matches_prompt_scenario():
    persona = get_persona("household_customer")
    assert persona is not None

    result = detect_payment_anomaly(
        persona,
        amount=Decimal("12000.00"),
        category="electricity",
        merchant_id="mch_sunrise_power",
    )

    assert result.status == "evaluated"
    assert result.concern_level == "HIGH"
    assert result.method == "isolation_forest_and_baseline"
    assert result.isolation_forest_used is True
    assert result.baseline.scope == "category_and_recipient"
    assert result.baseline.sample_count == 5
    assert result.baseline.min_amount == Decimal("480.00")
    assert result.baseline.max_amount == Decimal("550.00")
    assert result.baseline.median_amount == Decimal("510.00")
    assert result.baseline.mad_amount == Decimal("15.00")
    assert result.baseline.ratio_to_median == Decimal("23.53")
    assert tuple(result.feature_names) == FEATURE_NAMES
    assert len(result.feature_names) == 9
    assert "₹480 to ₹550" in result.body
    assert "₹12,000" in result.body
    assert "23.53×" in result.body
    assert "₹510" in result.body
    assert "unusual for you" in result.headline.lower()
    assert "outstanding dues" in result.guidance.lower()
    codes = {i.code for i in result.indicators}
    assert "amount_above_baseline" in codes
    assert "isolation_forest_outlier" in codes


def test_household_customer_normal_electricity_payment_is_not_flagged():
    persona = get_persona("household_customer")
    assert persona is not None

    result = detect_payment_anomaly(
        persona,
        amount=Decimal("515.00"),
        category="electricity",
        merchant_id="mch_sunrise_power",
        occurred_at=datetime(2026, 12, 15, 11, 0, tzinfo=UTC),
    )

    assert result.status == "evaluated"
    assert result.concern_level == "NONE"
    assert result.baseline.median_amount == Decimal("510.00")
    assert result.baseline.ratio_to_median == Decimal("1.01")


def test_sparse_history_uses_statistical_baseline_not_isolation_forest():
    base = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
    txs = tuple(
        HistoricalTransaction(
            transaction_id=f"sp-{i}",
            occurred_at=base + timedelta(days=i * 10),
            amount=Decimal(amt),
            currency="INR",
            category="electricity",
            merchant_id="mch_sunrise_power",
            recipient_label="Sunrise Power Ltd",
        )
        for i, amt in enumerate(("500.00", "520.00", "510.00", "490.00"))
    )
    sparse = CustomerPersona(
        profile_id="sparse_test",
        display_name="Sparse",
        display_name_hi="कम इतिहास",
        typical_behaviour="4 payments",
        typical_behaviour_hi="4 भुगतान",
        transactions=txs,
    )

    result = detect_payment_anomaly(
        sparse,
        amount=Decimal("5000.00"),
        category="electricity",
        merchant_id="mch_sunrise_power",
    )

    assert result.status == "evaluated"
    assert result.method == "statistical_baseline"
    assert result.isolation_forest_used is False
    assert result.concern_level == "HIGH"
    assert result.baseline.median_amount == Decimal("505.00")


def test_new_customer_returns_insufficient_history():
    persona = get_persona("new_customer")
    assert persona is not None

    result = detect_payment_anomaly(
        persona,
        amount=Decimal("12000.00"),
        category="electricity",
        merchant_id="mch_sunrise_power",
    )

    assert result.status == "insufficient_history"
    assert result.method == "insufficient_history"
    assert result.isolation_forest_used is False
    assert result.concern_level == "NONE"
    assert result.baseline.sample_count == 2


def test_unusual_hour_and_new_recipient_raise_deviation_indicators():
    persona = get_persona("senior_citizen")
    assert persona is not None

    result = detect_payment_anomaly(
        persona,
        amount=Decimal("3500.00"),
        category="education",
        merchant_id="mch_lakeview_academy",
        occurred_at=datetime(2026, 12, 15, 2, 0, tzinfo=UTC),
    )

    codes = {i.code for i in result.indicators}
    assert "new_recipient" in codes
    assert "unusual_hour" in codes
    assert result.concern_level in ("MEDIUM", "HIGH")


@pytest.mark.parametrize("profile_id", [p.profile_id for p in list_personas()])
def test_all_personas_evaluate_deterministically(profile_id):
    persona = get_persona(profile_id)
    assert persona is not None
    r1 = detect_payment_anomaly(persona, amount=Decimal("500.00"), category="local_retail")
    r2 = detect_payment_anomaly(persona, amount=Decimal("500.00"), category="local_retail")
    assert r1 == r2


def test_anomaly_schemas_never_expose_forbidden_words():
    names: set[str] = set()
    for value in vars(anomaly_schemas).values():
        if isinstance(value, type) and issubclass(value, BaseModel):
            names.update(value.model_fields)
    forbidden = ("safe", "score", "probab", "confidence", "risk")
    assert not {n for n in names if any(w in n for w in forbidden)}
    assert {n for n in names if "verif" in n} == {"verification_performed"}
