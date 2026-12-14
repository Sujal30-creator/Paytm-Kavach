"""Deterministic handling of amount roles and role-related model outputs.

IMPORTANT: these tests feed SIMULATED model outputs to the real post-processing. They prove what
Python does with a given set of roles. They cannot show how well Gemini assigns those roles; only
the opt-in live evaluation can. Each case states the roles the model is assumed to have returned.
"""

from decimal import Decimal

import pytest

from app.ai.wire import ModelExtraction
from app.schemas.analysis import AmbiguityIndicator, Grounding, InputType
from app.services.extraction_postprocess import postprocess

MAX = Decimal("10000000")


def run(amounts, text, **overrides):
    base = dict(
        sufficient_input=True,
        detected_language="en",
        financial_intent="payment_request",
        message_category="utility_bill",
        explanation="Explained.",
        amounts=amounts,
    )
    wire = ModelExtraction(**{**base, **overrides})
    return postprocess(wire, input_type=InputType.TEXT, source_text=text, max_money_amount=MAX)[0]


def amt(value, role, evidence=None, currency="INR"):
    return {"value": value, "role": role, "currency": currency, "evidence_text": evidence}


def requested(result):
    return str(result.requested_amount.amount) if result.requested_amount else None


# ---- the model labelled the amount as requested ----


def test_bill_amount_with_a_separate_explicit_payment_instruction():
    text = "Your broadband invoice of Rs. 1,299 is generated. Kindly pay it using the company app."
    result = run([amt("1299", "requested", "invoice of Rs. 1,299")], text)
    assert requested(result) == "1299.00" and result.amount_ambiguity is False
    assert result.requested_amount_grounding == Grounding.GROUNDED


def test_future_deadline_with_an_explicit_request():
    text = "Water bill Rs. 860. Please pay before 5 Feb."
    result = run([amt("860", "requested", "Water bill Rs. 860")], text, deadlines=["before 5 Feb"])
    assert requested(result) == "860.00" and result.deadlines == ["before 5 Feb"]


def test_total_and_a_distinct_remaining_payment():
    text = "Your fee is Rs. 4,500. You paid Rs. 2,000. Pay the balance of Rs. 2,500 by Friday."
    result = run(
        [
            amt("4500", "total_due", "fee is Rs. 4,500"),
            amt("2000", "already_paid", "paid Rs. 2,000"),
            amt("2500", "requested", "balance of Rs. 2,500"),
        ],
        text,
    )
    assert requested(result) == "2500.00" and result.amount_ambiguity is False
    assert [a.role.value for a in result.amounts] == ["total_due", "already_paid", "requested"]


def test_multiple_competing_requested_payments_stay_ambiguous():
    text = "Pay either Rs. 300 or Rs. 600 to continue."
    result = run([amt("300", "requested", "Rs. 300"), amt("600", "requested", "Rs. 600")], text)
    assert result.requested_amount is None and result.amount_ambiguity is True
    assert AmbiguityIndicator.AMOUNT_AMBIGUOUS in result.ambiguity_indicators


def test_hindi_payment_request():
    text = "आपका पानी का बिल ₹ 860 है। कृपया 10 तारीख तक जमा करें।"
    result = run(
        [amt("860", "requested", "₹ 860")],
        text,
        detected_language="hi",
        payment_purpose="पानी का बिल",
    )
    assert requested(result) == "860.00" and result.requested_amount_grounding == Grounding.GROUNDED


def test_hinglish_payment_request():
    text = "Aapka gas bill Rs 1,150 aa gaya hai, kripya 12 tak pay kar dein."
    result = run([amt("1150", "requested", "bill Rs 1,150")], text, detected_language="hinglish")
    assert requested(result) == "1150.00"


def test_amount_written_only_in_words_stays_requested_but_unverified():
    text = "Please deposit two thousand rupees by Monday."
    result = run([amt("2000", "requested", "two thousand rupees")], text)
    assert requested(result) == "2000.00"
    assert result.requested_amount_grounding == Grounding.NOT_CHECKABLE


def test_an_ungrounded_amount_is_never_a_trusted_request():
    text = "Please pay your pending bill by Monday."
    result = run([amt("750", "requested", "pay Rs. 750")], text)
    assert result.requested_amount is None and result.amount_ambiguity is True
    assert result.amounts[0].role.value == "unclear"
    assert result.amounts[0].grounding == Grounding.NOT_GROUNDED
    assert AmbiguityIndicator.REQUESTED_AMOUNT_UNGROUNDED in result.ambiguity_indicators


# ---- the model labelled the amount as something else: no blanket promotion ----


def test_balance_notification_without_a_payment_instruction_creates_no_request():
    text = "Your outstanding bill is Rs. 860."
    result = run(
        [amt("860", "total_due", "bill is Rs. 860")], text, financial_intent="informational"
    )
    assert result.requested_amount is None and result.requested_amount_grounding is None
    assert result.amount_ambiguity is False
    assert [a.role.value for a in result.amounts] == ["total_due"]


def test_a_single_total_due_is_not_promoted_to_requested_even_for_a_payment_request():
    text = "Your bill is Rs. 860. Please pay it soon."
    result = run([amt("860", "total_due", "bill is Rs. 860")], text)  # simulated role mistake
    assert result.requested_amount is None and result.amount_ambiguity is False
    assert result.amounts[0].role.value == "total_due"
    assert "The requested amount is not stated." in result.missing_information


@pytest.mark.parametrize("role", ["total_due", "reference", "other", "minimum_due", "late_fee"])
def test_the_only_amount_in_a_message_is_never_selected_automatically(role):
    result = run([amt("860", role, "Rs. 860")], "Pay Rs. 860 now")
    assert result.requested_amount is None


def test_an_unclear_only_amount_is_ambiguous_not_requested():
    result = run([amt("860", "unclear", "Rs. 860")], "Pay Rs. 860 now")
    assert result.requested_amount is None and result.amount_ambiguity is True


def test_completed_payment_creates_no_new_request():
    text = "We received your payment of Rs. 700 on 3 Jan. Thank you."
    result = run(
        [amt("700", "already_paid", "payment of Rs. 700")], text, financial_intent="informational"
    )
    assert result.requested_amount is None and result.amount_ambiguity is False
    assert result.amounts[0].role.value == "already_paid"
    assert "The requested amount is not stated." not in result.missing_information


def test_payment_confirmation_beside_a_new_request_keeps_each_role():
    text = "We received Rs. 700. Please pay the new invoice of Rs. 950."
    result = run(
        [
            amt("700", "already_paid", "received Rs. 700"),
            amt("950", "requested", "invoice of Rs. 950"),
        ],
        text,
    )
    assert requested(result) == "950.00"
    assert {a.role.value for a in result.amounts} == {"already_paid", "requested"}


def test_a_remaining_balance_the_message_never_states_is_not_calculated():
    text = "Your fee is Rs. 4,500 and you paid Rs. 2,000. Please pay the balance."
    result = run(
        [
            amt("4500", "total_due", "fee is Rs. 4,500"),
            amt("2000", "already_paid", "paid Rs. 2,000"),
        ],
        text,
    )
    assert requested(result) is None
    assert Decimal("2500.00") not in {a.amount for a in result.amounts}
    assert "The requested amount is not stated." in result.missing_information


# ---- one mention, several roles; duplicates ----


def test_the_same_amount_under_requested_and_total_due_still_yields_the_request():
    text = "Your bill is Rs. 860. Please pay it."
    result = run(
        [amt("860", "total_due", "bill is Rs. 860"), amt("860", "requested", "pay it")], text
    )
    assert requested(result) == "860.00" and result.amount_ambiguity is False


# ---- duplicate extraction (one mention listed twice) versus separate mentions -------------------
# Scenario A collapses. Scenario B keeps both obligations. When the evidence cannot tell, the
# uncertainty is preserved: a repeated requested amount is reported as ambiguous.


def test_scenario_a_the_same_mention_extracted_twice_is_collapsed():
    text = "Please pay Rs. 860 today."
    result = run(
        [amt("860", "requested", "pay Rs. 860"), amt("860.00", "requested", "pay Rs. 860")], text
    )
    assert requested(result) == "860.00" and result.amount_ambiguity is False
    assert len(result.amounts) == 1


def test_scenario_a_two_quotes_around_a_number_that_occurs_once_are_one_mention():
    text = "Please pay Rs. 860 today."
    result = run(
        [amt("860", "requested", "pay Rs. 860"), amt("860", "requested", "Rs. 860 today")], text
    )
    assert requested(result) == "860.00" and len(result.amounts) == 1


def test_scenario_a_one_located_context_quote_is_one_mention_even_if_the_number_repeats():
    text = "Please pay Rs. 860 today. Rs. 860 is due."
    quote = "Please pay Rs. 860 today"
    result = run([amt("860", "requested", quote), amt("860", "requested", quote)], text)
    assert requested(result) == "860.00" and result.amount_ambiguity is False
    assert len(result.amounts) == 1


def test_scenario_b_two_separate_payment_obligations_are_both_preserved():
    text = "Please pay INR 500 towards maintenance and INR 500 towards the electricity bill."
    result = run(
        [
            amt("500", "requested", "INR 500 towards maintenance"),
            amt("500", "requested", "INR 500 towards the electricity bill"),
        ],
        text,
    )
    assert len(result.amounts) == 2
    assert [a.evidence_text for a in result.amounts] == [
        "INR 500 towards maintenance",
        "INR 500 towards the electricity bill",
    ]
    assert result.requested_amount is None and result.requested_amount_grounding is None
    assert result.amount_ambiguity is True
    assert AmbiguityIndicator.AMOUNT_AMBIGUOUS in result.ambiguity_indicators


def test_scenario_b_never_creates_a_combined_amount():
    text = "Please pay INR 500 towards maintenance and INR 500 towards the electricity bill."
    result = run(
        [
            amt("500", "requested", "INR 500 towards maintenance"),
            amt("500", "requested", "INR 500 towards the electricity bill"),
        ],
        text,
    )
    assert Decimal("1000.00") not in {a.amount for a in result.amounts}
    assert result.requested_amount is None


def test_scenario_b_in_hindi():
    text = "कृपया रखरखाव के लिए ₹ 500 और बिजली बिल के लिए ₹ 500 जमा करें।"
    result = run(
        [
            amt("500", "requested", "रखरखाव के लिए ₹ 500"),
            amt("500", "requested", "बिजली बिल के लिए ₹ 500"),
        ],
        text,
        detected_language="hi",
    )
    assert len(result.amounts) == 2 and result.amount_ambiguity is True


def test_a_stated_total_is_kept_and_nothing_is_added_up_for_separate_obligations():
    text = "Pay INR 500 for rent and INR 500 for water. Total INR 1000."
    result = run(
        [
            amt("500", "requested", "INR 500 for rent"),
            amt("500", "requested", "INR 500 for water"),
            amt("1000", "total_due", "Total INR 1000"),
        ],
        text,
    )
    assert [str(a.amount) for a in result.amounts] == ["500.00", "500.00", "1000.00"]
    assert result.requested_amount is None and result.amount_ambiguity is True


def test_identical_short_quotes_that_fit_two_mentions_preserve_the_uncertainty():
    """ "INR 500" occurs twice, so two identical entries could be two obligations or one repeat."""
    text = "Please pay INR 500 towards maintenance and INR 500 towards water."
    result = run([amt("500", "requested", "INR 500"), amt("500", "requested", "INR 500")], text)
    assert len(result.amounts) == 2
    assert result.requested_amount is None and result.amount_ambiguity is True


def test_a_restated_amount_in_two_places_is_not_silently_merged_when_the_quotes_differ():
    text = "Please pay Rs. 860 today. Rs. 860 is due."
    result = run(
        [amt("860", "requested", "pay Rs. 860"), amt("860", "requested", "Rs. 860 is due")], text
    )
    assert len(result.amounts) == 2 and result.amount_ambiguity is True
    assert result.requested_amount is None


def test_extra_duplicates_beyond_the_number_of_mentions_are_dropped():
    text = "Pay Rs. 20 for rent and Rs. 20 for water."
    entries = [amt("20", "requested", "Rs. 20")] * 3
    result = run(entries, text)
    assert len(result.amounts) == 2  # the text mentions 20 only twice


def test_duplicate_amounts_in_an_image_cannot_be_counted_so_they_are_preserved():
    wire = ModelExtraction(
        sufficient_input=True,
        detected_language="en",
        financial_intent="payment_request",
        message_category="utility_bill",
        explanation="Explained.",
        amounts=[amt("500", "requested", "Rs. 500"), amt("500", "requested", "Rs. 500")],
    )
    result, _ = postprocess(
        wire, input_type=InputType.IMAGE, source_text=None, max_money_amount=MAX
    )
    assert len(result.amounts) == 2 and result.amount_ambiguity is True
    assert all(a.grounding == Grounding.NOT_CHECKABLE for a in result.amounts)


def test_words_only_duplicates_with_one_located_quote_collapse_but_two_mentions_do_not():
    once = "Please pay five hundred rupees today."
    entries = [amt("500", "requested", "five hundred rupees")] * 2
    assert len(run(entries, once).amounts) == 1
    twice = "Pay five hundred rupees for rent and five hundred rupees for water."
    result = run(entries, twice)
    assert len(result.amounts) == 2 and result.amount_ambiguity is True


def test_an_invented_amount_listed_twice_collapses_and_stays_ungrounded():
    result = run([amt("750", "requested", "pay Rs. 750")] * 2, "Please pay your pending bill.")
    assert len(result.amounts) == 1 and result.amounts[0].grounding == Grounding.NOT_GROUNDED
    assert result.requested_amount is None


def test_the_same_amount_under_different_roles_is_never_merged_by_deduplication():
    text = "Fee Rs. 860. Please pay Rs. 860."
    result = run(
        [amt("860", "total_due", "Fee Rs. 860"), amt("860", "requested", "pay Rs. 860")], text
    )
    assert len(result.amounts) == 2 and requested(result) == "860.00"


def test_different_requested_amounts_are_never_merged():
    text = "Pay Rs. 860 or Rs. 870"
    result = run([amt("860", "requested", "Rs. 860"), amt("870", "requested", "Rs. 870")], text)
    assert result.requested_amount is None and result.amount_ambiguity is True
    assert len(result.amounts) == 2


def test_same_amount_with_different_currencies_is_not_merged():
    text = "Pay 860 INR or 860 dollars"
    result = run(
        [
            amt("860", "requested", "860 INR"),
            amt("860", "requested", "860 dollars", currency="other"),
        ],
        text,
    )
    assert result.requested_amount is None and result.amount_ambiguity is True


def test_the_requested_amount_does_not_depend_on_position_size_or_frequency():
    text = "Fee Rs. 100. Fee Rs. 100. Fee Rs. 100. Pay Rs. 20 now."
    result = run(
        [
            amt("100", "total_due", "Fee Rs. 100"),
            amt("100", "total_due", "Fee Rs. 100"),
            amt("100", "total_due", "Fee Rs. 100"),
            amt("20", "requested", "Pay Rs. 20"),
        ],
        text,
    )
    assert requested(result) == "20.00"
    assert len(result.amounts) == 4  # three real mentions of 100, each kept; nothing is merged


# ---- no amounts at all ----


def test_a_response_with_no_amounts_gives_no_request_and_no_ambiguity():
    result = run([], "Please pay your bill.")
    assert result.requested_amount is None and result.amount_ambiguity is False
    assert result.amounts == []
    assert "The requested amount is not stated." in result.missing_information
