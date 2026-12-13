"""Deterministic post-processing tests (design 5.4 and 5.5)."""

import itertools
import json
from decimal import Decimal

import pytest

from app.ai.errors import ProviderOutputInvalid
from app.ai.wire import ModelExtraction
from app.schemas.analysis import (
    AmbiguityIndicator,
    AnalysisStatus,
    Currency,
    Grounding,
    InputType,
)
from app.services.extraction_postprocess import postprocess

MAX = Decimal("10000000")


def wire(**overrides) -> ModelExtraction:
    base = dict(
        sufficient_input=True,
        detected_language="en",
        financial_intent="payment_request",
        message_category="utility_bill",
        explanation="Explanation.",
    )
    return ModelExtraction(**{**base, **overrides})


def amt(value, role, evidence=None, currency="INR"):
    return {"value": value, "role": role, "currency": currency, "evidence_text": evidence}


def run(w: ModelExtraction, text: str | None = "", input_type=InputType.TEXT):
    return postprocess(w, input_type=input_type, source_text=text, max_money_amount=MAX)


def roles(result):
    return [(str(a.amount), a.role.value, a.grounding.value) for a in result.amounts]


# ---- the approved amount cases --------------------------------------------------------------

MULTI = (
    "Your outstanding bill is INR 1500. You have already paid INR 1000. "
    "Please pay the remaining INR 500."
)


def test_clear_requested_amount_among_multiple_amounts():
    w = wire(
        amounts=[
            amt("1500", "total_due", "outstanding bill is INR 1500"),
            amt("1000", "already_paid", "already paid INR 1000"),
            amt("500", "requested", "pay the remaining INR 500"),
        ]
    )
    result, status = run(w, MULTI)
    assert status == AnalysisStatus.COMPLETED
    assert roles(result) == [
        ("1500.00", "total_due", "grounded"),
        ("1000.00", "already_paid", "grounded"),
        ("500.00", "requested", "grounded"),
    ]
    assert result.requested_amount.amount == Decimal("500.00")
    assert result.requested_amount.currency == Currency.INR
    assert result.requested_amount_grounding == Grounding.GROUNDED
    assert result.amount_ambiguity is False
    assert AmbiguityIndicator.AMOUNT_AMBIGUOUS not in result.ambiguity_indicators


def test_competing_requested_amounts_are_ambiguous_and_not_chosen():
    text = "Transfer either INR 500 or INR 1000."
    w = wire(
        amounts=[amt("500", "requested", "either INR 500"), amt("1000", "requested", "or INR 1000")]
    )
    result, _ = run(w, text)
    assert result.requested_amount is None
    assert result.requested_amount_grounding is None
    assert result.amount_ambiguity is True
    assert len(result.amounts) == 2
    assert AmbiguityIndicator.AMOUNT_AMBIGUOUS in result.ambiguity_indicators


def test_ungrounded_requested_amount_is_demoted_and_never_trusted():
    text = "Please pay your bill today."
    w = wire(amounts=[amt("5000", "requested", "pay Rs. 5000")])
    result, _ = run(w, text)
    assert result.requested_amount is None and result.requested_amount_grounding is None
    assert result.amount_ambiguity is True
    assert roles(result) == [("5000.00", "unclear", "not_grounded")]
    assert AmbiguityIndicator.REQUESTED_AMOUNT_UNGROUNDED in result.ambiguity_indicators
    assert AmbiguityIndicator.AMOUNT_AMBIGUOUS in result.ambiguity_indicators


def test_words_only_requested_amount_stays_requested_but_not_checkable():
    text = "Please pay five hundred rupees today."
    w = wire(amounts=[amt("500", "requested", "five hundred rupees")])
    result, _ = run(w, text)
    assert result.requested_amount.amount == Decimal("500.00")
    assert result.requested_amount_grounding == Grounding.NOT_CHECKABLE
    assert result.amounts[0].grounding == Grounding.NOT_CHECKABLE
    assert result.amount_ambiguity is False
    assert AmbiguityIndicator.REQUESTED_AMOUNT_UNGROUNDED not in result.ambiguity_indicators


def test_image_requested_amount_is_model_read_and_not_checkable():
    w = wire(amounts=[amt("499", "requested", "Rs. 499")])
    result, _ = run(w, None, input_type=InputType.IMAGE)
    assert result.requested_amount.amount == Decimal("499.00")
    assert result.requested_amount_grounding == Grounding.NOT_CHECKABLE
    assert result.evidence == [] or all(e.found_in_input is None for e in result.evidence)


def test_missing_amount_is_distinct_from_ambiguous_amount():
    missing, _ = run(wire(), "Please pay for the order today.")
    assert missing.requested_amount is None and missing.amount_ambiguity is False
    assert "The requested amount is not stated." in missing.missing_information
    ambiguous, _ = run(
        wire(amounts=[amt("500", "requested", "INR 500"), amt("1000", "requested", "INR 1000")]),
        "INR 500 or INR 1000",
    )
    assert ambiguous.amount_ambiguity is True
    assert "The requested amount is not stated." not in ambiguous.missing_information


def test_unclear_amounts_alone_are_ambiguous():
    result, _ = run(wire(amounts=[amt("75", "unclear", "75")]), "Balance 75 maybe")
    assert result.requested_amount is None and result.amount_ambiguity is True


def test_non_payment_intents_do_not_get_a_missing_amount_note():
    result, _ = run(
        wire(financial_intent="not_financial", message_category="not_financial"), "Lunch tomorrow?"
    )
    assert result.missing_information == []


@pytest.mark.parametrize("order", list(itertools.permutations(range(3))))
def test_requested_amount_never_depends_on_position_or_size(order):
    items = [
        amt("1500", "total_due", "INR 1500"),
        amt("1000", "already_paid", "INR 1000"),
        amt("500", "requested", "INR 500"),
    ]
    w = wire(amounts=[items[i] for i in order])
    result, _ = run(w, MULTI)
    assert result.requested_amount.amount == Decimal("500.00")


def test_the_smallest_or_largest_amount_is_not_chosen_when_roles_say_otherwise():
    text = "Pay Rs. 20000 now. Late fee Rs. 5. Total Rs. 20005."
    w = wire(
        amounts=[
            amt("5", "late_fee", "Late fee Rs. 5"),
            amt("20005", "total_due", "Total Rs. 20005"),
            amt("20000", "requested", "Pay Rs. 20000"),
        ]
    )
    result, _ = run(w, text)
    assert result.requested_amount.amount == Decimal("20000.00")


# ---- conversion and validation ------------------------------------------------------------


@pytest.mark.parametrize("value", ["-5", "abc", "1.999", "99999999999", "NaN"])
def test_unacceptable_amounts_are_malformed_output(value):
    with pytest.raises(ProviderOutputInvalid) as info:
        run(wire(amounts=[amt(value, "requested", "x")]), "x")
    assert info.value.reason.startswith("amount_")


def test_amount_json_uses_decimal_strings():
    result, _ = run(wire(amounts=[amt("499", "requested", "Rs. 499")]), "Pay Rs. 499")
    data = json.loads(result.model_dump_json())
    assert data["requested_amount"]["amount"] == "499.00"
    assert data["amounts"][0]["amount"] == "499.00"


def test_inr_without_a_marker_in_the_text_becomes_null_currency():
    result, _ = run(wire(amounts=[amt("500", "requested", "500")]), "Please send 500 today")
    assert result.requested_amount.currency is None


def test_unrecognised_currency_text_becomes_unknown():
    result, _ = run(wire(amounts=[amt("500", "requested", "500", currency="EUR")]), "send 500 EUR")
    assert result.amounts[0].currency is None


def test_amount_quote_that_is_not_verbatim_is_dropped_but_amount_kept():
    w = wire(amounts=[amt("499", "requested", "a made up quote")])
    result, _ = run(w, "Pay Rs. 499 today")
    assert result.amounts[0].evidence_text is None
    assert result.amounts[0].grounding == Grounding.GROUNDED


def test_model_supplied_server_only_indicators_are_removed():
    w = wire(
        ambiguity_indicators=[
            "amount_ambiguous",
            "requested_amount_ungrounded",
            "recipient_unclear",
        ]
    )
    result, _ = run(w, "Pay something")
    assert result.ambiguity_indicators == [AmbiguityIndicator.RECIPIENT_UNCLEAR]


# ---- evidence, truncation, minimisation ----------------------------------------------------


def test_non_verbatim_evidence_is_dropped_for_text_input():
    text = "Your bill of Rs. 499 is due."
    w = wire(evidence=["bill of Rs. 499", "The sender is definitely the bank"])
    result, _ = run(w, text)
    assert [e.text for e in result.evidence] == ["bill of Rs. 499"]
    assert result.evidence[0].found_in_input is True


def test_evidence_matching_ignores_case_and_whitespace_differences():
    w = wire(evidence=["BILL  of Rs. 499"])
    result, _ = run(w, "Your bill of Rs. 499 is due.")
    assert len(result.evidence) == 1


def test_image_evidence_is_kept_with_unknown_provenance():
    result, _ = run(wire(evidence=["Total Rs. 499"]), None, input_type=InputType.IMAGE)
    assert result.evidence[0].found_in_input is None


def test_lists_and_strings_are_truncated_to_public_limits():
    long = "x" * 380
    text = " ".join([long] * 12)
    w = wire(
        evidence=[long] * 12,
        observed_facts=[f"fact {i} " + long for i in range(12)],
        inferred_concerns=[f"concern {i} " + long for i in range(12)],
        missing_information=[f"missing {i}" for i in range(12)],
        suggested_next_steps=[f"step {i}" for i in range(10)],
        explanation="e" * 1400,
        payment_purpose="p" * 190,
    )
    result, _ = run(w, text)
    assert len(result.evidence) == 1 and len(result.evidence[0].text) == 200  # duplicates removed
    assert len(result.observed_facts) == 8 and all(len(f) <= 200 for f in result.observed_facts)
    assert len(result.inferred_concerns) == 6 and all(
        len(c) <= 240 for c in result.inferred_concerns
    )
    assert len(result.missing_information) <= 6
    assert len(result.suggested_next_steps) == 5
    assert len(result.explanation) == 600


def test_blank_scalars_become_null_and_empty_recipient_is_null():
    w = wire(claimed_organisation="   ", claimed_recipient_name="", claimed_recipient_handle="  ")
    result, _ = run(w, "x")
    assert result.claimed_organisation is None and result.claimed_recipient is None


def test_blank_explanation_gets_a_neutral_default():
    result, _ = run(wire(explanation="   "), "x")
    assert "cannot confirm" in result.explanation


# ---- redaction applies before anything is returned or stored --------------------------------


def test_sensitive_values_are_redacted_in_every_model_written_field():
    text = "Share OTP 482913 and card 4111 1111 1111 1111, pay rahul.sharma@okaxis"
    w = wire(
        claimed_organisation="Bank acct 123456789012",
        claimed_recipient_name="Rahul PAN ABCDE1234F",
        claimed_recipient_handle="rahul.sharma@okaxis",
        payment_purpose="OTP 482913",
        deadlines=["OTP 482913"],
        urgency_indicators=["call 9876543210"],
        evidence=["Share OTP 482913 and card 4111 1111 1111 1111"],
        observed_facts=["The message gives OTP 482913"],
        inferred_concerns=["card 4111 1111 1111 1111 is exposed"],
        missing_information=["pin 1234"],
        explanation="Do not share 482913 is your OTP, acct 123456789012",
        suggested_next_steps=["Block card 4111-1111-1111-1111"],
    )
    result, _ = run(w, text)
    dump = result.model_dump_json()
    for secret in (
        "482913",
        "4111 1111",
        "4111-1111",
        "123456789012",
        "ABCDE1234F",
        "9876543210",
        "rahul.sharma@okaxis",
        "1234 ",
    ):
        assert secret not in dump, secret
    assert result.claimed_recipient.handle == "ra***@okaxis"
    assert "1111" in dump  # only the last four digits may remain


def test_documented_synthetic_handle_is_kept_as_written():
    w = wire(
        claimed_recipient_handle="kyc-update@upi", observed_facts=["Asks payment to kyc-update@upi"]
    )
    result, _ = run(w, "pay kyc-update@upi")
    assert result.claimed_recipient.handle == "kyc-update@upi"
    assert "kyc-update@upi" in result.observed_facts[0]


def test_truncation_never_exposes_part_of_a_sensitive_value():
    # The long account number would straddle the 200 character cut if truncated first.
    prefix = "a" * 195
    w = wire(observed_facts=[prefix + " 123456789012"])
    result, _ = run(w, "x")
    assert "123456" not in result.observed_facts[0]


# ---- insufficient input ---------------------------------------------------------------------


def test_insufficient_input_clears_every_payment_detail():
    w = wire(
        sufficient_input=False,
        financial_intent="payment_request",
        message_category="utility_bill",
        claimed_organisation="Fake Org",
        claimed_recipient_handle="x@upi",
        payment_purpose="bill",
        amounts=[amt("999", "requested", "Rs. 999")],
        deadlines=["today"],
        urgency_indicators=["now"],
        evidence=["Rs. 999"],
        observed_facts=["invented"],
        inferred_concerns=["invented"],
        explanation="The image is blurry.",
        missing_information=["The text could not be read."],
        suggested_next_steps=["Upload a clearer screenshot."],
    )
    result, status = run(w, None, input_type=InputType.IMAGE)
    assert status == AnalysisStatus.INSUFFICIENT_INPUT
    assert result.financial_intent.value == "cannot_determine"
    assert result.message_category.value == "cannot_determine"
    assert result.amounts == [] and result.requested_amount is None
    assert result.requested_amount_grounding is None and result.amount_ambiguity is False
    assert result.claimed_organisation is None and result.claimed_recipient is None
    assert result.payment_purpose is None
    for name in (
        "deadlines",
        "urgency_indicators",
        "evidence",
        "observed_facts",
        "inferred_concerns",
    ):
        assert getattr(result, name) == []
    assert result.explanation == "The image is blurry."
    assert result.missing_information == ["The text could not be read."]
    assert result.suggested_next_steps == ["Upload a clearer screenshot."]


def test_insufficient_input_gets_defaults_when_the_model_says_nothing():
    result, status = run(wire(sufficient_input=False, explanation=""), "?")
    assert status == AnalysisStatus.INSUFFICIENT_INPUT
    assert result.missing_information and "safe or unsafe" in result.explanation


def test_insufficient_input_does_not_validate_amounts_it_discards():
    result, status = run(wire(sufficient_input=False, amounts=[amt("-1", "requested")]), "?")
    assert status == AnalysisStatus.INSUFFICIENT_INPUT and result.amounts == []


def test_sufficient_input_with_not_financial_text_is_completed():
    result, status = run(
        wire(financial_intent="not_financial", message_category="not_financial"), "Lunch?"
    )
    assert status == AnalysisStatus.COMPLETED
    assert result.financial_intent.value == "not_financial"
