from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest

from app.schemas.incident import CustomerFacts, NeedsInfo, PaymentStatus, Provenance
from app.services.incidents.facts import (
    FactsError,
    build_context,
    check_incident_date,
    compute_discrepancy,
    intended_provenance,
    missing_information,
    resolve_financial_facts,
    sanitise_description,
)
from tests.payment_helpers import make_result
from tests.payment_repository_contract import make_assessment
from tests.repository_contract import make_record

TODAY = date(2026, 12, 15)


def test_description_is_normalised_and_capped():
    out = sanitise_description("  Paid  the   bill\r\n\r\n\r\n\r\ntwice ", max_chars=500)
    assert out.text == "Paid the bill\n\ntwice"
    assert out.warnings == ()
    capped = sanitise_description("a" * 700, max_chars=500)
    assert len(capped.text) == 500 and capped.warnings == ("description_truncated",)
    assert sanitise_description(None, max_chars=500).text is None
    assert sanitise_description("   ", max_chars=500).text is None


def test_description_secrets_are_redacted_without_echo():
    out = sanitise_description("My OTP is 482913 and I paid", max_chars=500)
    assert "482913" not in out.text
    assert out.warnings == ("sensitive_value_removed",)


def test_incident_date_window():
    assert check_incident_date(None, today=TODAY) is None
    assert check_incident_date(TODAY, today=TODAY) == TODAY
    assert check_incident_date(date(2025, 12, 14), today=TODAY) == date(2025, 12, 14)
    with pytest.raises(FactsError) as future:
        check_incident_date(date(2026, 12, 16), today=TODAY)
    assert future.value.code == "incident_date_in_future"
    with pytest.raises(FactsError) as old:
        check_incident_date(date(2025, 12, 13), today=TODAY)
    assert old.value.code == "incident_date_too_old"


def test_empty_context():
    context = build_context(None, None)
    assert not context.analysis_available and context.prefilled_intended_amount is None


def test_context_from_analysis_and_assessment_uses_structured_fields_only():
    analysis = make_record()
    context = build_context(analysis, None)
    assert context.financial_intent == "payment_request"
    assert context.prefilled_intended_amount.amount == Decimal("499.00")
    assert context.prefilled_intended_amount.provenance is Provenance.PREFILLED_FROM_ANALYSIS
    assessment = make_assessment(analysis.id)
    both = build_context(analysis, assessment)
    assert both.prefilled_intended_amount.provenance is Provenance.PREFILLED_FROM_ASSESSMENT
    assert both.prefilled_intended_amount.source
    assert both.proposed_amount.amount == Decimal("4999.00")
    assert both.proposed_amount.provenance is Provenance.PROPOSED_PAYMENT
    assert "amount_mismatch" in both.assessment_signals


def test_only_inr_or_unstated_currency_is_prefilled():
    other = make_record()
    result = make_result(requested="10.00", requested_currency="other", grounding="grounded")
    other = other.model_copy(update={"result": result})
    assert build_context(other, None).prefilled_intended_amount is None


def test_intended_provenance_is_computed_by_value_equality():
    context = build_context(make_record(), make_assessment(uuid4()))
    assert intended_provenance(None, context) is None
    assert intended_provenance(Decimal("499.00"), context) is Provenance.PREFILLED_FROM_ASSESSMENT
    assert intended_provenance(Decimal("500.00"), context) is Provenance.CUSTOMER_ENTERED
    # The proposed amount is never a source for the intended amount.
    assert intended_provenance(Decimal("4999.00"), context) is Provenance.CUSTOMER_ENTERED


@pytest.mark.parametrize(
    ("reported", "intended", "difference", "direction"),
    [
        ("4999", "499", "4500.00", "over"),
        ("499", "4999", "4500.00", "under"),
        ("499", "499", "0.00", "equal"),
        ("499.01", "499.00", "0.01", "over"),
    ],
)
def test_discrepancy_uses_exact_decimal_comparison(reported, intended, difference, direction):
    result = compute_discrepancy(
        PaymentStatus.MADE_BY_CUSTOMER, Decimal(reported), Decimal(intended)
    )
    assert result.difference == Decimal(difference)
    assert result.direction == direction
    assert result.basis == "customer_reported"


@pytest.mark.parametrize("status", ["not_made", "unknown"])
def test_no_discrepancy_unless_a_payment_was_made(status):
    assert compute_discrepancy(PaymentStatus(status), Decimal("4999"), Decimal("499")) is None


def test_no_discrepancy_with_a_missing_amount():
    assert compute_discrepancy(PaymentStatus.MADE_BY_CUSTOMER, None, Decimal("499")) is None
    assert compute_discrepancy(PaymentStatus.MADE_BY_CUSTOMER, Decimal("499"), None) is None


def test_resolve_financial_facts_combines_the_parts():
    facts = CustomerFacts(
        payment_status="made_by_customer", reported_amount="4999", intended_amount="499"
    )
    resolved = resolve_financial_facts(facts, build_context(None, None))
    assert resolved.discrepancy.difference == Decimal("4500.00")
    assert resolved.intended_provenance is Provenance.CUSTOMER_ENTERED


def test_missing_information():
    assert missing_information(CustomerFacts()) == [
        NeedsInfo.PAYMENT_STATUS,
        NeedsInfo.SENSITIVE_INFO_SHARED,
    ]
    assert (
        missing_information(CustomerFacts(payment_status="not_made", sensitive_info_shared="no"))
        == []
    )
    made = CustomerFacts(
        payment_status="made_by_customer",
        sensitive_info_shared="no",
        reported_problems=["wrong_amount"],
    )
    assert missing_information(made) == [
        NeedsInfo.REPORTED_AMOUNT,
        NeedsInfo.INTENDED_AMOUNT,
        NeedsInfo.INCIDENT_DATE,
        NeedsInfo.PAYMENT_METHOD,
    ]


def test_description_limit_setting_has_a_default_and_bounds(make_settings):
    from pydantic import ValidationError

    assert make_settings().max_incident_description_chars == 500
    for bad in (99, 1001):
        with pytest.raises(ValidationError):
            make_settings(max_incident_description_chars=bad)


def test_incident_log_fields_are_allow_listed():
    from app.core.logging import ALLOWED_FIELDS

    assert {"incident_id", "incident_category", "incident_status", "draft_mode"} <= ALLOWED_FIELDS


def test_today_is_the_india_calendar_date_not_the_utc_date():
    from datetime import UTC, datetime

    from app.services.incidents.facts import customer_today

    # 19:30 UTC on 15 December is 01:00 IST on 16 December.
    late = datetime(2026, 12, 15, 19, 30, tzinfo=UTC)
    assert customer_today(late) == date(2026, 12, 16)
    assert check_incident_date(date(2026, 12, 16), today=customer_today(late))
    with pytest.raises(FactsError):
        check_incident_date(date(2026, 12, 17), today=customer_today(late))
    # 10:00 UTC on 15 December is still 15 December in India: the 16th is in the future.
    midday = datetime(2026, 12, 15, 10, 0, tzinfo=UTC)
    assert customer_today(midday) == date(2026, 12, 15)
    with pytest.raises(FactsError):
        check_incident_date(date(2026, 12, 16), today=customer_today(midday))
    with pytest.raises(ValueError):
        customer_today(datetime(2026, 12, 15, 10, 0))


async def test_an_incident_dated_today_in_india_is_accepted_just_after_midnight_ist(make_settings):
    from datetime import UTC, datetime

    from tests.incident_api_helpers import api, build_app, create_body

    clock_time = datetime(2026, 12, 15, 19, 30, tzinfo=UTC)  # 01:00 IST on 16 December
    app = build_app(make_settings, clock=lambda: clock_time)
    async with api(app) as c:
        ok = await c.post(
            "/api/v1/incidents",
            json=create_body(incident_date="2026-12-16"),
            headers={"X-Demo-Session-Id": "11111111-1111-4111-8111-111111111111"},
        )
        future = await c.post(
            "/api/v1/incidents",
            json=create_body(incident_date="2026-12-17"),
            headers={"X-Demo-Session-Id": "11111111-1111-4111-8111-111111111111"},
        )
    assert ok.status_code == 201, ok.text
    assert future.status_code == 422
    assert future.json()["error"]["details"]["fields"][0]["reason"] == "incident_date_in_future"
