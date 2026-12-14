"""Context eligibility and expected-amount resolution, on real mock analyses."""

from decimal import Decimal

import pytest

from app.schemas.analysis import AnalysisStatus, InputType
from app.schemas.payment import AmountSource, ConfirmationState
from app.services.payments.context import ContextKind, build_context
from tests.payment_helpers import (
    amount,
    confirmation,
    context_for,
    make_result,
    mock_image,
    mock_text,
)

TEXT, IMAGE = InputType.TEXT, InputType.IMAGE
DONE = AnalysisStatus.COMPLETED


def ctx(result, input_type=TEXT, status=DONE, trusted=None):
    return build_context(result, input_type=input_type, status=status, confirmation=trusted)


def test_a_grounded_unambiguous_text_amount_is_used_directly():  # rule A
    c = context_for(mock_text("urgent_electricity_bill_499"))
    assert c.kind is ContextKind.PAYABLE and c.confirmation_state is ConfirmationState.NOT_NEEDED
    assert (
        c.expected.amount == Decimal("499.00") and c.expected.source is AmountSource.GROUNDED_TEXT
    )


def test_an_image_amount_requires_confirmation_and_is_not_an_expected_amount():  # rule B
    c = context_for(mock_image("hi_electricity_1200"))
    assert c.kind is ContextKind.PAYABLE and c.expected is None
    assert c.confirmation_state is ConfirmationState.REQUIRED and c.reason == "image_amount"
    assert [(x.candidate_id, str(x.amount), x.source) for x in c.candidates] == [
        ("c1", "1200.00", AmountSource.AI_EXTRACTED)
    ]
    assert "amount_read_from_image" in c.limitations


def test_a_words_only_amount_requires_confirmation():  # rule C
    c = context_for(mock_text("words_only_amount"))
    assert c.expected is None and c.reason == "words_only_amount"
    assert c.confirmation_state is ConfirmationState.REQUIRED


def test_competing_requested_amounts_are_never_auto_selected():  # rule D
    c = context_for(mock_text("multiple_amounts_ambiguous"))
    assert c.expected is None and c.competing_requested is True
    assert c.reason == "competing_requested_amounts"
    assert [str(x.amount) for x in c.candidates] == ["500.00", "1000.00"]  # not first, not largest


def test_a_missing_amount_is_not_manufactured():  # rule E
    c = context_for(mock_text("missing_amount"))
    assert (c.kind, c.reason, c.expected) == (ContextKind.INSUFFICIENT, "no_amount_stated", None)


@pytest.mark.parametrize(
    ("fixture", "reason"),
    [
        ("not_financial", "no_payment_request"),  # rule F
        (
            "suspicious_account_verification",
            "no_payment_request",
        ),  # a credential request is not a bill
    ],
)
def test_unrelated_or_non_payment_text_is_not_an_ordinary_payment_request(fixture, reason):
    c = context_for(mock_text(fixture))
    assert c.kind is ContextKind.INSUFFICIENT and c.reason == reason and c.expected is None


def test_a_completed_payment_message_is_recognised():  # rule G
    c = context_for(mock_image("payment_confirmation"))
    assert c.kind is ContextKind.COMPLETED_PAYMENT and c.expected is None and not c.candidates


def test_an_unreadable_screenshot_is_insufficient():  # rule H
    c = context_for(mock_image("unreadable_obscured"))
    assert c.kind is ContextKind.INSUFFICIENT and c.reason == "unreadable_or_insufficient"


def test_server_side_confirmation_supplies_the_expected_amount_for_an_image():  # rule I
    c = context_for(mock_image("hi_electricity_1200"), confirmation("1200.00"))
    assert c.expected.amount == Decimal("1200.00")
    assert c.expected.source is AmountSource.CUSTOMER_CONFIRMED
    assert c.confirmation_state is ConfirmationState.CUSTOMER_CONFIRMED and c.candidates


def test_a_correction_overrides_even_a_grounded_amount_and_is_labelled():
    trusted = confirmation("599.00", kind=ConfirmationState.CUSTOMER_CORRECTED)
    c = context_for(mock_text("urgent_electricity_bill_499"), trusted)
    assert c.expected.amount == Decimal("599.00")
    assert c.expected.source is AmountSource.CUSTOMER_CORRECTED
    assert "customer_corrected_amount" in c.limitations


@pytest.mark.parametrize("analysis", [("payment_confirmation", "image"), ("not_financial", "text")])
def test_a_confirmation_cannot_create_a_context_for_a_non_payable_analysis(analysis):
    name, kind = analysis
    data = mock_image(name) if kind == "image" else mock_text(name)
    c = context_for(data, confirmation("100.00"))
    assert c.expected is None and c.confirmation_state is ConfirmationState.NOT_APPLICABLE


def test_ungrounded_and_unclear_amounts_need_confirmation_with_precise_reasons():
    ungrounded = make_result(
        amounts=[amount("499.00", "requested", grounding="not_grounded")],
        requested="499.00",
        grounding="not_grounded",
    )
    # An unsupported amount is never a candidate, so nothing can be confirmed (design section 5).
    assert ctx(ungrounded).kind is ContextKind.INSUFFICIENT
    assert ctx(ungrounded).reason == "unsupported_amount_only"
    unclear_only = make_result(amounts=[amount("750.00", "unclear")])
    c = ctx(unclear_only)
    assert c.reason == "no_requested_amount" and c.candidates[0].role.value == "unclear"


def test_ambiguity_takes_precedence_over_the_image_reason_and_contradictions_stay_unresolved():
    both = make_result(
        amounts=[
            amount("500.00", "requested", grounding="not_checkable"),
            amount("1000.00", "requested", grounding="not_checkable"),
        ],
        ambiguity=True,
    )
    assert ctx(both, IMAGE).reason == "competing_requested_amounts"
    contradictory = make_result(
        amounts=[amount("499.00", "requested")],
        requested="499.00",
        grounding="grounded",
        ambiguity=True,
    )
    assert ctx(contradictory).expected is None  # a grounded amount flagged ambiguous is not used


def test_candidates_are_requested_or_unclear_roles_only_in_stored_order():
    result = make_result(
        amounts=[
            amount("1500.00", "total_due"),
            amount("500.00", "requested"),
            amount("100.00", "late_fee"),
            amount("750.00", "unclear"),
        ],
        requested="500.00",
        grounding="grounded",
    )
    assert [(c.candidate_id, str(c.amount)) for c in ctx(result).candidates] == [
        ("c1", "500.00"),
        ("c2", "750.00"),
    ]


def test_building_a_context_never_modifies_the_analysis():
    result, status, input_type = mock_text("multiple_amounts_unambiguous")
    before = result.model_copy(deep=True)
    build_context(result, input_type=input_type, status=status, confirmation=confirmation("500.00"))
    assert result == before


def test_urgency_is_carried_as_a_fact_only():
    c = context_for(mock_text("urgent_electricity_bill_499"))
    assert c.urgency_present is True and c.expected is not None


# ---- candidate eligibility (refinement B) ---------------------------------------------------


@pytest.mark.parametrize(
    ("grounding", "selectable"),
    [("grounded", True), ("not_checkable", True), ("not_grounded", False)],
)
@pytest.mark.parametrize("role", ["requested", "unclear"])
def test_only_supported_amounts_are_selectable_candidates(role, grounding, selectable):
    result = make_result(
        amounts=[amount("500.00", role, grounding=grounding), amount("700.00", "requested")],
        requested=None,
        grounding=None,
        ambiguity=True,
    )
    c = ctx(result, IMAGE if grounding == "not_checkable" else TEXT)
    assert [str(x.amount) for x in c.candidates] == (
        ["500.00", "700.00"] if selectable else ["700.00"]
    )


def test_a_not_grounded_amount_takes_no_candidate_id_and_is_never_promoted():
    result = make_result(
        amounts=[
            amount("999.00", "requested", grounding="not_grounded"),
            amount("500.00", "requested"),
            amount("800.00", "unclear"),
        ],
        ambiguity=True,
    )
    c = ctx(result)
    assert [(x.candidate_id, str(x.amount)) for x in c.candidates] == [
        ("c1", "500.00"),
        ("c2", "800.00"),
    ]
    assert c.expected is None and c.confirmation_state is ConfirmationState.REQUIRED


def test_the_five_grounding_situations_are_distinguished():
    grounded = ctx(
        make_result(
            amounts=[amount("499.00", "requested")], requested="499.00", grounding="grounded"
        )
    )
    image = ctx(mock_image("hi_electricity_1200")[0], IMAGE)
    words = context_for(mock_text("words_only_amount"))
    competing = context_for(mock_text("multiple_amounts_ambiguous"))
    unsupported = ctx(
        make_result(
            amounts=[amount("499.00", "requested", grounding="not_grounded")],
            requested="499.00",
            grounding="not_grounded",
        )
    )
    assert grounded.confirmation_state is ConfirmationState.NOT_NEEDED
    assert (image.reason, words.reason, competing.reason) == (
        "image_amount",
        "words_only_amount",
        "competing_requested_amounts",
    )
    assert all(
        c.confirmation_state is ConfirmationState.REQUIRED for c in (image, words, competing)
    )
    assert unsupported.kind is ContextKind.INSUFFICIENT and unsupported.candidates == ()
