"""Customer confirmation rules: candidates, confirm, correct, repeat, replace, stale, expiry."""

from dataclasses import FrozenInstanceError
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from itertools import count
from uuid import UUID, uuid4

import pytest

from app.core.errors import AppError
from app.schemas.payment import AmountSource, ConfirmationState, ConfirmRequest
from app.services.payments.confirmation import (
    apply_confirmation,
    check_pinned_reference,
    trusted_confirmation,
)
from app.services.payments.context import build_context
from tests.payment_helpers import amount, make_result, mock_image, mock_text

T0 = datetime(2026, 12, 14, 10, 0, tzinfo=UTC)
EXPIRES = T0 + timedelta(hours=24)
ANALYSIS_ID = uuid4()
SESSION = "session-a"
MAX = Decimal("10000000")


def ids():
    counter = count(1)
    return lambda: UUID(int=next(counter))


def confirm(
    analysis, body, current=None, *, now=T0, analysis_id=ANALYSIS_ID, expires=EXPIRES, new_id=None
):
    result, status, input_type = analysis
    return apply_confirmation(
        result,
        input_type=input_type,
        status=status,
        analysis_id=analysis_id,
        session_key=SESSION,
        analysis_expires_at=expires,
        request=ConfirmRequest(**body),
        current=current,
        now=now,
        max_amount=MAX,
        new_id=new_id or ids(),
    )


PICK = {"action": "confirm", "candidate_id": "c1"}


def code_of(exc_info):
    return exc_info.value.code


# ---- A to D: what can be confirmed -------------------------------------------------------------


def test_a_screenshot_amount_can_be_confirmed_and_is_labelled_customer_confirmed():  # A
    record = confirm(mock_image("hi_electricity_1200"), PICK)
    assert record.kind is ConfirmationState.CUSTOMER_CONFIRMED
    assert (record.amount, record.currency, record.revision) == (Decimal("1200.00"), "INR", 1)
    assert (record.candidate_id, record.extracted_amount, record.differs_from_extracted) == (
        "c1",
        Decimal("1200.00"),
        False,
    )
    assert record.expires_at == EXPIRES  # the analysis expiry, never longer


def test_a_words_only_amount_can_be_confirmed():  # B
    record = confirm(mock_text("words_only_amount"), PICK)
    assert (
        record.amount == Decimal("500.00") and record.kind is ConfirmationState.CUSTOMER_CONFIRMED
    )


@pytest.mark.parametrize(("candidate", "value"), [("c1", "500.00"), ("c2", "1000.00")])
def test_one_of_several_competing_amounts_can_be_chosen(candidate, value):  # C
    analysis = mock_text("multiple_amounts_ambiguous")
    record = confirm(analysis, {"action": "confirm", "candidate_id": candidate})
    assert str(record.amount) == value
    # The chosen candidate becomes the expected amount. Nothing else is selected for the customer.
    result, status, input_type = analysis
    from app.services.payments.confirmation import trusted_confirmation as trust

    context = build_context(
        result,
        input_type=input_type,
        status=status,
        confirmation=trust(record, analysis_id=ANALYSIS_ID, now=T0),
    )
    assert str(context.expected.amount) == value
    assert context.expected.source is AmountSource.CUSTOMER_CONFIRMED


def test_a_misread_amount_can_be_corrected_and_the_original_reading_is_kept():  # D
    record = confirm(
        mock_image("hi_electricity_1200"),
        {"action": "correct", "amount": "1250.00", "currency": "INR"},
    )
    assert record.kind is ConfirmationState.CUSTOMER_CORRECTED
    assert record.amount == Decimal("1250.00")
    assert record.extracted_amount == Decimal("1200.00") and record.differs_from_extracted is True
    assert record.candidate_id is None


def test_correcting_to_a_value_that_equals_a_candidate_is_not_flagged_as_different():
    record = confirm(
        mock_image("hi_electricity_1200"),
        {"action": "correct", "amount": "1200", "currency": "INR"},
    )
    assert (
        record.differs_from_extracted is False
        and record.kind is ConfirmationState.CUSTOMER_CORRECTED
    )


def test_correcting_among_competing_amounts_does_not_pretend_one_was_the_original():
    record = confirm(
        mock_text("multiple_amounts_ambiguous"),
        {"action": "correct", "amount": "750.00", "currency": "INR"},
    )
    assert record.extracted_amount is None and record.differs_from_extracted is True


# ---- candidates --------------------------------------------------------------------------------


def test_candidates_are_derived_from_the_stored_analysis_and_are_stable():
    analysis = mock_text("multiple_amounts_ambiguous")
    first = build_context(analysis[0], input_type=analysis[2], status=analysis[1])
    second = build_context(analysis[0], input_type=analysis[2], status=analysis[1])
    assert first.candidates == second.candidates
    assert [(c.candidate_id, str(c.amount)) for c in first.candidates] == [
        ("c1", "500.00"),
        ("c2", "1000.00"),
    ]


def test_the_same_candidate_id_resolves_per_analysis_never_across_analyses():
    a = confirm(
        mock_text("multiple_amounts_ambiguous"), {"action": "confirm", "candidate_id": "c2"}
    )
    b = confirm(mock_image("hi_electricity_1200"), {"action": "confirm", "candidate_id": "c1"})
    assert (str(a.amount), str(b.amount)) == ("1000.00", "1200.00")
    with pytest.raises(AppError) as info:  # the screenshot has only c1
        confirm(mock_image("hi_electricity_1200"), {"action": "confirm", "candidate_id": "c2"})
    assert code_of(info) == "invalid_candidate"


# ---- G, I, J: rejections -----------------------------------------------------------------------


@pytest.mark.parametrize("candidate", ["c2", "c9", "c10"])
def test_unavailable_candidates_are_rejected(candidate):  # G
    with pytest.raises(AppError) as info:
        confirm(mock_image("hi_electricity_1200"), {"action": "confirm", "candidate_id": candidate})
    assert code_of(info) == "invalid_candidate"


def foreign_currency_analysis():
    result = make_result(
        amounts=[amount("499.00", "requested", currency="other")],
        requested="499.00",
        grounding="grounded",
        requested_currency="other",
    )
    from app.schemas.analysis import AnalysisStatus, InputType

    return result, AnalysisStatus.COMPLETED, InputType.TEXT


def test_unsupported_currencies_are_rejected():  # I
    with pytest.raises(AppError) as info:  # a candidate in another currency
        confirm(foreign_currency_analysis(), PICK)
    assert code_of(info) == "unsupported_currency"
    with pytest.raises(AppError) as info:  # no candidate can be corrected into INR
        confirm(
            foreign_currency_analysis(), {"action": "correct", "amount": "5", "currency": "INR"}
        )
    assert code_of(info) == "unsupported_currency"
    with pytest.raises(AppError) as info:  # a correction in another currency
        confirm(
            mock_image("hi_electricity_1200"),
            {"action": "correct", "amount": "5", "currency": "USD"},
        )
    assert code_of(info) == "unsupported_currency"


def test_a_correction_above_the_configured_maximum_is_rejected():
    with pytest.raises(AppError) as info:
        confirm(
            mock_image("hi_electricity_1200"),
            {"action": "correct", "amount": "10000000.01", "currency": "INR"},
        )
    assert code_of(info) == "validation_error"


@pytest.mark.parametrize(
    "analysis",
    [
        lambda: mock_text("not_financial"),
        lambda: mock_text("missing_amount"),
        lambda: mock_text("suspicious_account_verification"),
        lambda: mock_image("payment_confirmation"),
        lambda: mock_image("unreadable_obscured"),
    ],
    ids=["unrelated", "no_amount", "credential_request", "completed_payment", "unreadable"],
)
@pytest.mark.parametrize(
    "body",
    [PICK, {"action": "correct", "amount": "100.00", "currency": "INR"}],
    ids=["confirm", "correct"],
)
def test_nothing_can_be_confirmed_without_an_eligible_payment_context(analysis, body):  # J
    with pytest.raises(AppError) as info:
        confirm(analysis(), body)
    assert code_of(info) == "confirmation_not_applicable"


# ---- E, F: idempotence and replacement ---------------------------------------------------------


def test_repeating_the_same_confirmation_changes_nothing():  # E
    analysis = mock_image("hi_electricity_1200")
    first = confirm(analysis, PICK)
    again = confirm(analysis, PICK, first, now=T0 + timedelta(minutes=5))
    assert again is first and again.revision == 1


def test_repeating_the_same_correction_is_idempotent_too():
    analysis = mock_image("hi_electricity_1200")
    body = {"action": "correct", "amount": "1250.00", "currency": "INR"}
    first = confirm(analysis, body)
    assert confirm(analysis, {**body, "amount": "1250"}, first) is first


def test_a_different_value_replaces_the_confirmation_with_a_new_revision():  # F
    analysis = mock_text("multiple_amounts_ambiguous")
    first = confirm(analysis, PICK, new_id=ids())
    later = T0 + timedelta(minutes=10)
    second = confirm(
        analysis,
        {"action": "confirm", "candidate_id": "c2"},
        first,
        now=later,
        new_id=lambda: UUID(int=99),
    )
    assert second.confirmation_id != first.confirmation_id and second.revision == 2
    assert str(second.amount) == "1000.00"
    assert second.created_at == first.created_at and second.updated_at == later
    assert (
        second.expires_at == EXPIRES == first.expires_at
    )  # a replacement never extends the expiry


def test_the_same_number_with_different_provenance_is_a_new_revision():
    analysis = mock_image("hi_electricity_1200")
    confirmed = confirm(analysis, PICK)
    corrected = confirm(
        analysis, {"action": "correct", "amount": "1200.00", "currency": "INR"}, confirmed
    )
    assert corrected.revision == 2 and corrected.kind is ConfirmationState.CUSTOMER_CORRECTED


# ---- H: stale references and cross-analysis ----------------------------------------------------


def test_a_pinned_confirmation_must_be_the_current_one():  # H
    analysis = mock_text("multiple_amounts_ambiguous")
    first = confirm(analysis, PICK)
    second = confirm(
        analysis, {"action": "confirm", "candidate_id": "c2"}, first, new_id=lambda: UUID(int=2)
    )
    check_pinned_reference(second, None)  # no pin is always fine
    check_pinned_reference(second, second.confirmation_id)
    for current, pinned in ((second, first.confirmation_id), (None, first.confirmation_id)):
        with pytest.raises(AppError) as info:
            check_pinned_reference(current, pinned)
        assert code_of(info) == "stale_confirmation"


def test_a_confirmation_from_another_analysis_cannot_be_applied_or_trusted():
    other = confirm(mock_image("hi_electricity_1200"), PICK, analysis_id=uuid4())
    with pytest.raises(AppError) as info:
        confirm(mock_image("hi_electricity_1200"), PICK, other)  # ANALYSIS_ID differs from other's
    assert code_of(info) == "stale_confirmation"
    assert trusted_confirmation(other, analysis_id=ANALYSIS_ID, now=T0) is None


# ---- expiry ------------------------------------------------------------------------------------


def test_a_confirmation_is_trusted_only_until_the_analysis_expires():
    record = confirm(mock_image("hi_electricity_1200"), PICK)
    assert trusted_confirmation(
        record, analysis_id=ANALYSIS_ID, now=EXPIRES - timedelta(microseconds=1)
    )
    assert trusted_confirmation(record, analysis_id=ANALYSIS_ID, now=EXPIRES) is None
    assert (
        trusted_confirmation(record, analysis_id=ANALYSIS_ID, now=EXPIRES + timedelta(hours=1))
        is None
    )
    assert trusted_confirmation(None, analysis_id=ANALYSIS_ID, now=T0) is None


def test_nothing_can_be_confirmed_once_the_analysis_has_expired():
    with pytest.raises(AppError) as info:
        confirm(mock_image("hi_electricity_1200"), PICK, now=EXPIRES)
    assert code_of(info) == "analysis_not_found"
    assert confirm(mock_image("hi_electricity_1200"), PICK, now=EXPIRES - timedelta(seconds=1))


# ---- K and provenance --------------------------------------------------------------------------


def test_the_original_analysis_is_never_modified_and_records_are_immutable():  # K
    result, status, input_type = mock_image("hi_electricity_1200")
    before = result.model_copy(deep=True)
    record = apply_confirmation(
        result,
        input_type=input_type,
        status=status,
        analysis_id=ANALYSIS_ID,
        session_key=SESSION,
        analysis_expires_at=EXPIRES,
        request=ConfirmRequest(**PICK),
        current=None,
        now=T0,
        max_amount=MAX,
    )
    assert result == before
    with pytest.raises(FrozenInstanceError):
        record.amount = Decimal("1.00")


def test_provenance_is_kept_apart_and_a_correction_shows_the_original_reading():
    analysis = mock_image("hi_electricity_1200")
    result, status, input_type = analysis
    confirmed = trusted_confirmation(confirm(analysis, PICK), analysis_id=ANALYSIS_ID, now=T0)
    corrected = trusted_confirmation(
        confirm(analysis, {"action": "correct", "amount": "1250.00", "currency": "INR"}),
        analysis_id=ANALYSIS_ID,
        now=T0,
    )
    c1 = build_context(result, input_type=input_type, status=status, confirmation=confirmed)
    c2 = build_context(result, input_type=input_type, status=status, confirmation=corrected)
    assert c1.expected.source is AmountSource.CUSTOMER_CONFIRMED
    assert c1.expected.original_extracted_amount is None
    assert c2.expected.source is AmountSource.CUSTOMER_CORRECTED
    assert str(c2.expected.original_extracted_amount) == "1200.00"
    assert "customer_corrected_amount" in c2.limitations
    # the extracted candidate itself is still reported as extracted, not as customer data
    assert c2.candidates[0].source is AmountSource.AI_EXTRACTED


def test_confirmation_never_consults_a_model():
    from app.ai.mock.provider import MockProvider

    analysis = mock_image("hi_electricity_1200")

    async def forbidden(*args, **kwargs):
        raise AssertionError("a confirmation must never call a provider")

    original = (MockProvider.analyse_text, MockProvider.analyse_image)
    MockProvider.analyse_text = MockProvider.analyse_image = forbidden
    try:
        assert confirm(analysis, PICK)
    finally:
        MockProvider.analyse_text, MockProvider.analyse_image = original
