"""Payment schemas: strict amounts, closed request shapes, and the vocabulary."""

import json
from decimal import Decimal
from uuid import uuid4

import pytest
from pydantic import BaseModel, ValidationError

from app.schemas import payment as p
from app.schemas.payment import (
    AssessmentMeta,
    AssessmentOutcome,
    AssessRequest,
    ConfirmRequest,
    ProposedPayment,
    SignalCode,
    Thresholds,
    parse_payment_amount,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("4999.00", "4999.00"),
        ("499", "499.00"),
        ("4999.000", "4999.00"),  # exactly representable, so nothing is rounded
        (4999, "4999.00"),
        (Decimal("1.5"), "1.50"),
        ("0.01", "0.01"),  # a very small valid amount
        ("99999999.99", "99999999.99"),
    ],
)
def test_valid_amounts_are_exact_two_place_decimals(raw, expected):
    parsed = parse_payment_amount(raw)
    assert isinstance(parsed, Decimal) and str(parsed) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "0",
        "0.00",
        "-1",
        "-0.01",
        "+5",
        " 5",
        "5 ",
        "",
        "abc",
        "4,999",
        "₹499",
        "1e3",
        "1E2",
        "NaN",
        "Infinity",
        "-Infinity",
        "1.234",
        "0.001",
        "100000000.00",
        "9" * 13,
        0,
        -5,
        10**30,
        True,
        False,
        4.5,
        0.1,
        None,
        [],
        {},
        Decimal("NaN"),
        Decimal("Infinity"),
        Decimal("-1"),
        Decimal("1.001"),
    ],
)
def test_invalid_amounts_are_rejected_not_rounded(raw):
    with pytest.raises(ValueError):
        parse_payment_amount(raw)


def test_the_configured_maximum_is_applied():
    assert parse_payment_amount("500.00", max_amount=Decimal("500")) == Decimal("500.00")
    with pytest.raises(ValueError, match="too large"):
        parse_payment_amount("500.01", max_amount=Decimal("500"))


def test_proposed_payment_serialises_money_as_a_two_place_string():
    payment = ProposedPayment(amount="4999", currency="inr")
    assert payment.currency == "INR"
    assert json.loads(payment.model_dump_json())["amount"] == "4999.00"


@pytest.mark.parametrize(
    "body",
    [
        {"amount": 4.5, "currency": "INR"},
        {"amount": "1.234", "currency": "INR"},
        {"amount": "0", "currency": "INR"},
        {"amount": "499", "currency": "Rupees"},
        {"amount": "499", "currency": 5},
        {"amount": "499", "currency": "INR", "confirmed": True},
        {"amount": "499", "currency": "INR", "recipient": {"merchant_id": "a", "handle": "b@c"}},
        {"amount": "499", "currency": "INR", "recipient": {"unknown_field": "x"}},
    ],
)
def test_proposed_payment_rejects_bad_shapes(body):
    with pytest.raises(ValidationError):
        ProposedPayment(**body)


def test_assess_request_has_no_way_to_claim_a_confirmation():
    base = {"analysis_id": str(uuid4()), "proposed_payment": {"amount": "499", "currency": "INR"}}
    assert AssessRequest(**base).confirmation_id is None
    for forbidden in ({"confirmed": True}, {"amount_confirmed": True}, {"expected_amount": "499"}):
        with pytest.raises(ValidationError):
            AssessRequest(**base, **forbidden)
    assert "confirmed" not in " ".join(AssessRequest.model_fields)


@pytest.mark.parametrize(
    "body",
    [
        {"action": "confirm", "candidate_id": "c1"},
        {"action": "confirm", "candidate_id": "c12"},
        {"action": "correct", "amount": "1250.00", "currency": "INR"},
    ],
)
def test_confirm_request_accepts_the_two_shapes(body):
    assert ConfirmRequest(**body).action == body["action"]


@pytest.mark.parametrize(
    "body",
    [
        {"action": "confirm"},
        {"action": "confirm", "candidate_id": "x1"},
        {"action": "confirm", "candidate_id": "c0"},
        {"action": "confirm", "candidate_id": "c1", "amount": "5"},
        {"action": "correct", "amount": "5"},
        {"action": "correct", "currency": "INR"},
        {"action": "correct", "amount": "5", "currency": "INR", "candidate_id": "c1"},
        {"action": "correct", "amount": "-5", "currency": "INR"},
        {"action": "approve", "candidate_id": "c1"},
        {"action": "confirm", "candidate_id": "c1", "confirmed": True},
    ],
)
def test_confirm_request_rejects_everything_else(body):
    with pytest.raises(ValidationError):
        ConfirmRequest(**body)


def test_vocabulary_matches_the_approved_design():
    assert {s.value for s in AssessmentOutcome} == {
        "no_detected_mismatch",
        "review_required",
        "strong_warning",
        "confirmation_required",
        "insufficient_information",
    }
    assert {s.value for s in SignalCode} == {
        "amount_mismatch",
        "significant_overpayment",
        "significant_underpayment",
        "significant_customer_correction",
        "recipient_mismatch",
        "recipient_unknown",
        "recipient_not_comparable",
        "amount_confirmation_required",
        "ambiguous_requested_amount",
        "completed_payment_context",
        "insufficient_payment_context",
        "currency_mismatch",
        "urgency_present",
    }
    assert {a.value for a in p.RecommendedAction} == {
        "review_amount",
        "review_recipient",
        "confirm_amount",
        "check_official_source",
        "cancel_payment",
    }
    assert {a.value for a in p.AmountSource} == {
        "ai_extracted",
        "grounded_text",
        "customer_confirmed",
        "customer_corrected",
    }


def test_response_models_never_expose_a_safe_or_verified_or_score_field():
    names: set[str] = set()
    for value in vars(p).values():
        if isinstance(value, type) and issubclass(value, BaseModel):
            names.update(value.model_fields)
    assert not {n for n in names if any(w in n for w in ("safe", "score", "probab", "confidence"))}
    assert {n for n in names if "verif" in n} == {"verification_performed"}


def test_metadata_flags_are_fixed_false():
    meta = AssessmentMeta(
        thresholds=Thresholds(
            significant_percent=Decimal("10"), significant_min_amount=Decimal("10.00")
        ),
        request_id="r",
    )
    assert (meta.ai_used, meta.payment_executed, meta.verification_performed) == (
        False,
        False,
        False,
    )
    for flag in ("ai_used", "payment_executed", "verification_performed"):
        with pytest.raises(ValidationError):
            AssessmentMeta(thresholds=meta.thresholds, request_id="r", **{flag: True})
