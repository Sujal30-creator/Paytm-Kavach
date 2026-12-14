"""The twelve integrated offline walkthroughs: real engine, directory, confirmation, mock data.

Everything here is offline and synthetic. Analyses come from the mock provider and the real
post-processing. No model, database or network is involved and nothing is stored. Trusted
confirmations are produced by the real confirmation rules, not hand-built.
"""

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest

from app.core.errors import AppError
from app.schemas.payment import (
    AmountSource,
    ConfirmationState,
    ConfirmRequest,
    RecipientInput,
    RecipientStatus,
    RelatedAmountReason,
)
from app.schemas.payment import AssessmentOutcome as O
from app.services.payments.assess import assess_payment
from app.services.payments.confirmation import (
    apply_confirmation,
    check_pinned_reference,
    trusted_confirmation,
)
from app.services.payments.context import build_context
from app.services.payments.recipient import compare_recipient
from tests.payment_helpers import mock_image, mock_text

T0 = datetime(2026, 12, 14, 10, 0, tzinfo=UTC)
EXPIRES = T0 + timedelta(hours=24)
ANALYSIS_ID = uuid4()
SESSION = "session-a"
MAX = Decimal("10000000")


def confirm(analysis, body, current=None, new_id=uuid4, now=T0):
    result, status, input_type = analysis
    return apply_confirmation(
        result,
        input_type=input_type,
        status=status,
        analysis_id=ANALYSIS_ID,
        session_key=SESSION,
        analysis_expires_at=EXPIRES,
        request=ConfirmRequest(**body),
        current=current,
        now=now,
        max_amount=MAX,
        new_id=new_id,
    )


def assess(analysis, proposed, recipient=None, record=None):
    """What the Milestone 2.4 service will do: resolve trust, compare recipients, assess."""
    result, status, input_type = analysis
    trusted = trusted_confirmation(record, analysis_id=ANALYSIS_ID, now=T0)
    context = build_context(result, input_type=input_type, status=status, confirmation=trusted)
    view = compare_recipient(result, recipient)
    return assess_payment(
        context, proposed_amount=Decimal(proposed), proposed_currency="INR", recipient=view
    )


def codes(detail):
    return [s.code.value for s in detail.signals]


def severity(detail, code):
    return next(s.severity.value for s in detail.signals if s.code.value == code)


def merchant(merchant_id):
    return RecipientInput(merchant_id=merchant_id)


def no_claims(detail):
    text = f"{detail.warning.headline} {detail.warning.body}".lower()
    for word in ("verified", "authenticated", "genuine", "safe", "scam", "fraud"):
        assert word not in text


# 1 ------------------------------------------------------------------------------------------------
def test_scenario_1_correct_payment_to_the_matching_synthetic_payee():
    detail = assess(
        mock_text("pay_electricity_499_pending"), "499.00", merchant("mch_sunrise_power")
    )
    assert detail.outcome is O.NO_DETECTED_MISMATCH
    assert (
        detail.amounts.comparison.exact_match
        and str(detail.amounts.comparison.difference) == "0.00"
    )
    assert detail.recipient.status is RecipientStatus.IDENTIFIER_MATCH
    assert codes(detail) == []
    assert "matches a synthetic demo directory entry" in detail.warning.body
    assert detail.recommended_actions == []
    no_claims(detail)


# 2 ------------------------------------------------------------------------------------------------
def test_scenario_2_extra_zero_to_the_matching_synthetic_payee():
    detail = assess(
        mock_text("pay_electricity_499_pending"), "4999.00", merchant("mch_sunrise_power")
    )
    comparison = detail.amounts.comparison
    assert detail.outcome is O.STRONG_WARNING
    assert (str(comparison.difference), comparison.direction.value) == ("4500.00", "over")
    assert str(comparison.relative_percent) == "901.80"
    assert codes(detail) == ["significant_overpayment", "amount_mismatch"]
    assert detail.recipient.status is RecipientStatus.IDENTIFIER_MATCH
    assert "You may be paying ₹4,500 extra" in detail.warning.body
    no_claims(detail)


# 3 ------------------------------------------------------------------------------------------------
def test_scenario_3_wrong_recipient_with_the_same_amount():
    detail = assess(mock_text("pay_gas_799_to_handle"), "799.00", merchant("mch_greenfield_water"))
    assert detail.outcome is O.STRONG_WARNING
    assert (detail.recipient.status, detail.recipient.reason) == (
        RecipientStatus.MISMATCH,
        "identifier_conflict",
    )
    assert detail.recipient.expected.merchant_id == "mch_nilgiri_gas"
    assert detail.recipient.proposed.merchant_id == "mch_greenfield_water"
    assert codes(detail) == ["recipient_mismatch"]  # no invented monetary discrepancy
    assert (
        detail.amounts.comparison.exact_match
        and str(detail.amounts.comparison.difference) == "0.00"
    )
    assert "points to Nilgiri Gas Services, but the payee you chose is Greenfield Water Board" in (
        detail.warning.body
    )
    no_claims(detail)


# 4 ------------------------------------------------------------------------------------------------
def test_scenario_4_unknown_recipient_with_a_matching_amount_needs_review():
    detail = assess(mock_text("pay_broadband_1950"), "1950.00", merchant("mch_skyline_broadband"))
    assert detail.outcome is O.REVIEW_REQUIRED
    assert (detail.recipient.status, detail.recipient.reason) == (
        RecipientStatus.NOT_COMPARABLE,
        "expected_missing",
    )
    assert codes(detail) == ["recipient_not_comparable"]
    assert severity(detail, "recipient_not_comparable") == "review"
    assert (
        "matches the amount mentioned, but the recipient check is incomplete" in detail.warning.body
    )
    assert "does not name a recipient" in detail.warning.body
    assert "recipient_mismatch" not in codes(detail)  # no confirmed conflict is claimed
    no_claims(detail)


def test_scenario_4b_an_unlisted_payee_is_unknown_not_a_conflict():
    detail = assess(
        mock_text("pay_electricity_499_pending"), "499.00", RecipientInput(handle="someone@upi")
    )
    assert detail.outcome is O.REVIEW_REQUIRED
    assert (detail.recipient.status, detail.recipient.reason) == (
        RecipientStatus.UNKNOWN,
        "proposed_unlisted",
    )
    assert "not in the synthetic demo directory" in detail.warning.body
    assert "someone@upi" not in json.dumps(detail.model_dump(mode="json"))


# 5 ------------------------------------------------------------------------------------------------
def test_scenario_5_screenshot_before_confirmation():
    detail = assess(mock_image("hi_electricity_1200"), "12000.00", merchant("mch_ujala_vidyut"))
    assert detail.outcome is O.CONFIRMATION_REQUIRED
    assert detail.amounts.expected is None and detail.amounts.comparison is None
    assert [(c.candidate_id, str(c.amount), c.source) for c in detail.confirmation.candidates] == [
        ("c1", "1200.00", AmountSource.AI_EXTRACTED)
    ]
    assert not {"amount_mismatch", "significant_overpayment"} & set(codes(detail))
    assert severity(detail, "recipient_not_comparable") == "info"  # no blanket recipient review yet


# 6 ------------------------------------------------------------------------------------------------
def test_scenario_6_screenshot_after_confirmation():
    analysis = mock_image("hi_electricity_1200")
    record = confirm(analysis, {"action": "confirm", "candidate_id": "c1"})
    detail = assess(analysis, "12000.00", merchant("mch_ujala_vidyut"), record)
    assert detail.outcome is O.STRONG_WARNING
    assert str(detail.amounts.comparison.difference) == "10800.00"
    assert detail.amounts.expected.source is AmountSource.CUSTOMER_CONFIRMED
    assert detail.confirmation.state is ConfirmationState.CUSTOMER_CONFIRMED
    assert detail.confirmation.confirmation_id == record.confirmation_id
    assert "You confirmed ₹1,200" in detail.warning.body
    no_claims(detail)


# 7 ------------------------------------------------------------------------------------------------
def test_scenario_7_competing_amounts_need_a_choice_and_the_choice_is_used():
    analysis = mock_text("multiple_amounts_ambiguous")
    before = assess(analysis, "500.00")
    assert before.outcome is O.CONFIRMATION_REQUIRED and before.amounts.expected is None
    assert [str(c.amount) for c in before.confirmation.candidates] == ["500.00", "1000.00"]
    assert "ambiguous_requested_amount" in codes(before)

    chosen = confirm(analysis, {"action": "confirm", "candidate_id": "c2"})
    detail = assess(analysis, "1000.00", record=chosen)
    assert str(detail.amounts.expected.amount) == "1000.00"
    assert detail.amounts.comparison.exact_match
    assert detail.amounts.expected.source is AmountSource.CUSTOMER_CONFIRMED
    other = assess(
        analysis, "500.00", record=chosen
    )  # the unchosen candidate is now just a mismatch
    assert (
        str(other.amounts.expected.amount) == "1000.00" and not other.amounts.comparison.exact_match
    )


# 8 ------------------------------------------------------------------------------------------------
def test_scenario_8_corrected_screenshot_amount_stays_visible():
    analysis = mock_image("hi_electricity_1200")
    record = confirm(analysis, {"action": "correct", "amount": "1250.00", "currency": "INR"})
    detail = assess(analysis, "1250.00", merchant("mch_ujala_vidyut"), record)
    expected = detail.amounts.expected
    assert str(expected.amount) == "1250.00" and expected.source is AmountSource.CUSTOMER_CORRECTED
    assert (
        str(expected.original_extracted_amount) == "1200.00"
    )  # the original stays distinguishable
    assert detail.amounts.comparison.exact_match
    assert detail.confirmation.state is ConfirmationState.CUSTOMER_CORRECTED
    assert "customer_corrected_amount" in detail.limitations
    assert "You corrected the amount from ₹1,200 (as read from the screenshot) to ₹1,250." in (
        detail.warning.body
    )
    # recipient uncertainty is independent of the correction: names match, identifiers do not
    assert detail.recipient.status is RecipientStatus.NAME_ONLY_MATCH
    assert detail.outcome is O.REVIEW_REQUIRED
    assert severity(detail, "recipient_not_comparable") == "review"
    no_claims(detail)


def test_scenario_8b_a_correction_that_explains_away_a_mismatch_is_still_visible():
    analysis = mock_image("hi_electricity_1200")
    record = confirm(analysis, {"action": "correct", "amount": "12000.00", "currency": "INR"})
    detail = assess(analysis, "12000.00", merchant("mch_ujala_vidyut"), record)
    assert detail.amounts.comparison.exact_match  # the customer's baseline matches the payment...
    assert (
        "You corrected the amount from ₹1,200" in detail.warning.body
    )  # ...and says what it replaced
    assert str(detail.amounts.expected.original_extracted_amount) == "1200.00"


# 9 ------------------------------------------------------------------------------------------------
def test_scenario_9_the_original_total_is_entered_by_mistake():
    detail = assess(mock_text("multiple_amounts_unambiguous"), "1500.00")
    assert detail.outcome is O.STRONG_WARNING
    assert str(detail.amounts.expected.amount) == "500.00"  # the baseline is never replaced
    assert str(detail.amounts.comparison.difference) == "1000.00"
    related = detail.amounts.comparison.related_amount
    assert related.reason is RelatedAmountReason.TOTAL_DUE and str(related.paid_amount) == "1000.00"
    assert "You appear to have entered the total due" in detail.warning.body


# 10 -----------------------------------------------------------------------------------------------
def test_scenario_10_a_completed_payment_message_is_not_a_new_payment_request():
    detail = assess(
        mock_text("pay_confirmation_water"), "1250.00", merchant("mch_greenfield_water")
    )
    assert detail.outcome is O.REVIEW_REQUIRED
    assert detail.amounts.expected is None and detail.amounts.comparison is None
    assert "completed_payment_context" in codes(detail)
    assert "Check before paying again" in detail.warning.body
    assert detail.confirmation.state is ConfirmationState.NOT_APPLICABLE
    assert detail.confirmation.candidates == []  # no requested amount was fabricated
    assert severity(detail, "recipient_not_comparable") == "info"  # no blanket recipient review


# 11 -----------------------------------------------------------------------------------------------
def test_scenario_11_excessive_amount_and_conflicting_payee_are_both_reported_once():
    detail = assess(
        mock_text("pay_electricity_499_pending"), "4999.00", merchant("mch_greenfield_water")
    )
    assert detail.outcome is O.STRONG_WARNING
    assert codes(detail) == ["significant_overpayment", "recipient_mismatch", "amount_mismatch"]
    assert len(codes(detail)) == len(set(codes(detail)))  # no duplicates
    assert detail.recommended_actions[0].value == "review_amount"
    assert "review_recipient" in [a.value for a in detail.recommended_actions]
    assert "You may be paying ₹4,500 extra" in detail.warning.body
    assert "points to Sunrise Power Ltd" in detail.warning.body
    only_amount = assess(
        mock_text("pay_electricity_499_pending"), "4999.00", merchant("mch_sunrise_power")
    )
    assert detail.outcome is only_amount.outcome  # two strong reasons do not inflate the outcome


# 12 -----------------------------------------------------------------------------------------------
def test_scenario_12_idempotent_confirmation_revisions_and_stale_references():
    analysis = mock_text("multiple_amounts_ambiguous")
    ids = iter(UUID(int=n) for n in range(1, 10))
    first = confirm(analysis, {"action": "confirm", "candidate_id": "c1"}, new_id=lambda: next(ids))
    again = confirm(
        analysis,
        {"action": "confirm", "candidate_id": "c1"},
        first,
        new_id=lambda: next(ids),
        now=T0 + timedelta(minutes=1),
    )
    assert again is first and again.revision == 1  # no unnecessary revision

    changed = confirm(
        analysis,
        {"action": "confirm", "candidate_id": "c2"},
        first,
        new_id=lambda: next(ids),
        now=T0 + timedelta(minutes=2),
    )
    assert changed.revision == 2 and changed.confirmation_id != first.confirmation_id
    check_pinned_reference(changed, changed.confirmation_id)
    with pytest.raises(AppError) as info:
        check_pinned_reference(changed, first.confirmation_id)  # the old reference is now stale
    assert info.value.code == "stale_confirmation"
    assert assess(analysis, "1000.00", record=changed).amounts.expected.amount == Decimal("1000.00")


# cross-cutting ------------------------------------------------------------------------------------
def test_no_ai_call_and_no_raw_input_or_typed_handle_in_any_result(monkeypatch):
    from app.ai.mock.provider import MockProvider

    analyses = [mock_text("pay_electricity_499_pending"), mock_image("hi_electricity_1200")]

    async def forbidden(*args, **kwargs):
        raise AssertionError("payment assessment must never call a provider")

    monkeypatch.setattr(MockProvider, "analyse_text", forbidden)
    monkeypatch.setattr(MockProvider, "analyse_image", forbidden)
    message = (
        "Your electricity bill of INR 499 is pending. Please complete payment to sunrise.power"
    )
    for analysis in analyses:
        detail = assess(analysis, "499.00", RecipientInput(handle="typed.person@upi"))
        dumped = json.dumps(detail.model_dump(mode="json"), ensure_ascii=False)
        assert "typed.person" not in dumped and message not in dumped
        assert detail.model_dump(mode="json")["recipient"]["proposed"]["kind"] == "unlisted"


def test_the_recipient_rules_apply_equally_to_a_confirmed_amount():
    analysis = mock_image("hi_electricity_1200")
    record = confirm(analysis, {"action": "confirm", "candidate_id": "c1"})
    wrong = assess(analysis, "1200.00", merchant("mch_sunrise_power"), record)
    assert wrong.outcome is O.REVIEW_REQUIRED  # the name-based conflict is review level, not strong
    assert (wrong.recipient.status, wrong.recipient.reason) == (
        RecipientStatus.MISMATCH,
        "name_conflict",
    )
