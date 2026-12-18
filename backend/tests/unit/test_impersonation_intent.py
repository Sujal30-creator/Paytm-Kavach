"""Unit tests for Feature 4 (Recipient Impersonation) and Feature 5 (Intent Direction)."""

from decimal import Decimal

import pytest

from app.ml.impersonation_detector import (
    char_ngram_similarity,
    detect_recipient_impersonation,
    jaro_winkler_similarity,
    levenshtein_distance,
)
from app.ml.intent_direction import (
    SIMULATED_ACTION_CHECK_ONLY,
    SIMULATED_ACTION_COLLECT_DEBIT,
    SIMULATED_ACTION_PAY_DEBIT,
    assess_intent_direction,
    classify_message_intent,
)
from app.schemas.protection_checks import (
    CheckConcernLevel,
    ImpersonationCheckRequest,
    ImpersonationCheckResponse,
    IntentCheckRequest,
    IntentCheckResponse,
)
from app.services.payments.merchants import load_directory

FORBIDDEN_WORDS = ("risk", "safe", "verified", "confidence", "score", "probability")
ALLOWED_NAMES = {"verification_performed"}


@pytest.mark.parametrize(
    ("expected", "selected"),
    [
        ("Sunrise Power Ltd", "Sunrlse Power Ltd"),
        ("Amazon", "Amaz0n"),
        ("Flipkart", "Flipkarrt"),
        ("Paytm Support", "Paytm Supp0rt"),
        ("Ujala Electricity", "UjaIa Electricity"),
    ],
)
def test_lookalike_examples_detected(expected: str, selected: str) -> None:
    directory = load_directory()
    result = detect_recipient_impersonation(
        selected,
        expected_recipient=expected,
        directory=directory,
    )
    assert result.status == "lookalike_detected"
    assert result.concern_level in ("HIGH", "MEDIUM")
    assert result.selected_recipient == selected
    assert len(result.techniques_triggered) > 0
    # Presented as a reason to verify independently, never as proof
    assert "verify" in result.guidance.lower()


def test_cyrillic_homoglyph_lookalike_detected() -> None:
    # Cyrillic 'а' (\u0430) substituted for Latin 'a' in Amazon
    selected = "Am\u0430zon"
    result = detect_recipient_impersonation(selected, expected_recipient="Amazon")
    assert result.status == "lookalike_detected"
    assert "unicode_confusable" in result.techniques_triggered


def test_exact_directory_match_not_flagged_as_lookalike() -> None:
    directory = load_directory()
    result = detect_recipient_impersonation(
        "Sunrise Power Ltd",
        expected_recipient="Sunrise Power Ltd",
        directory=directory,
    )
    assert result.status == "no_lookalike_detected"
    assert result.concern_level == "NONE"


def test_completely_different_recipient_not_flagged_as_lookalike() -> None:
    directory = load_directory()
    result = detect_recipient_impersonation(
        "Kaveri Water Board",
        expected_recipient="Sunrise Power Ltd",
        directory=directory,
    )
    assert result.status == "no_lookalike_detected"


def test_string_similarity_primitives() -> None:
    assert levenshtein_distance("Amazon", "Amaz0n") == 1
    assert jaro_winkler_similarity("Flipkart", "Flipkarrt") > 0.90
    assert char_ngram_similarity("Sunrise Power Ltd", "Sunrlse Power Ltd") > 0.65


def test_refund_2000_collect_trap_flags_intent_mismatch() -> None:
    msg = (
        "Congratulations! Your ₹2,000 refund has been approved. Enter your UPI PIN or "
        "accept the payment request to receive ₹2,000."
    )
    detected, direction = classify_message_intent(msg)
    assert detected == "REFUND"
    assert direction == "CREDIT"
    result = assess_intent_direction(
        message_text=msg,
        amount=Decimal("2000.00"),
        simulated_action=SIMULATED_ACTION_COLLECT_DEBIT,
    )
    assert result.expected_direction == "CREDIT"
    assert result.proposed_direction == "DEBIT"
    assert result.intent_mismatch == "mismatch"
    assert result.concern_level == "HIGH"
    assert "expected to receive" in result.headline.lower()
    assert "outgoing payment" in result.body.lower()
    assert "2,000" in result.expected_action_label
    assert "2,000" in result.proposed_action_label


def test_marketplace_laptop_15000_qr_flags_intent_mismatch() -> None:
    msg = "I am buying your laptop for ₹15,000. Scan the QR code to receive the money immediately."
    detected, direction = classify_message_intent(msg)
    assert detected == "RECEIVE"
    assert direction == "CREDIT"
    result = assess_intent_direction(
        message_text=msg,
        amount=Decimal("15000.00"),
        simulated_action=SIMULATED_ACTION_PAY_DEBIT,
    )
    assert result.expected_direction == "CREDIT"
    assert result.proposed_direction == "DEBIT"
    assert result.intent_mismatch == "mismatch"
    assert result.concern_level == "HIGH"


def test_check_only_never_claims_debit() -> None:
    msg = "Your ₹2,000 refund has been approved. Enter UPI PIN to receive ₹2,000."
    result = assess_intent_direction(
        message_text=msg,
        amount=Decimal("2000.00"),
        simulated_action=SIMULATED_ACTION_CHECK_ONLY,
    )
    assert result.expected_direction == "CREDIT"
    assert result.proposed_direction != "DEBIT"
    assert result.intent_mismatch == "uncertain"
    assert "pay" not in result.proposed_action_label.lower()


def test_normal_bill_payment_is_consistent() -> None:
    msg = "Your Sunrise Power electricity bill of ₹510 is due on 20 Dec."
    result = assess_intent_direction(
        message_text=msg,
        extracted_financial_intent="PAY",
        amount=Decimal("510.00"),
        simulated_action=SIMULATED_ACTION_PAY_DEBIT,
    )
    assert result.expected_direction == "DEBIT"
    assert result.proposed_direction == "DEBIT"
    assert result.intent_mismatch == "consistent"
    assert result.concern_level == "NONE"
    assert CheckConcernLevel(result.concern_level) == CheckConcernLevel.NONE


def test_protection_check_schemas_contain_no_forbidden_field_names() -> None:
    for model in (
        ImpersonationCheckRequest,
        ImpersonationCheckResponse,
        IntentCheckRequest,
        IntentCheckResponse,
    ):
        for name in model.model_fields:
            if name in ALLOWED_NAMES:
                continue
            for word in FORBIDDEN_WORDS:
                assert word not in name.lower(), (
                    f"Forbidden word '{word}' in {model.__name__}.{name}"
                )
