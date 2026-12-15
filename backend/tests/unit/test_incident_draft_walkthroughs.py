"""The twelve offline drafting walkthroughs of Milestone 3.3: template, mock and fake Gemini."""

import json
import re

import pytest
from google.genai import errors as genai_errors

from app.ai import errors
from app.schemas.incident import DraftExecution, DraftKind, Language
from app.services.incidents.draft import is_stale
from app.services.incidents.plan import build_plan
from tests.ai.fakes import text_response
from tests.draft_helpers import (
    EMPTY,
    gemini_ai_draft,
    incorrect_amount,
    mock_ai_draft,
    sensitive_shared,
    sparse,
    suspicious_unpaid,
    template_draft,
    unrecognised,
    wrong_recipient,
)

HINDI = re.compile(r"[\u0900-\u097F]")


async def all_modes(facts, language="en"):
    gemini, _ = await gemini_ai_draft(facts, language=language)
    return {
        "template": template_draft(facts, language),
        "mock": await mock_ai_draft(facts, language),
        "gemini_fake": gemini,
    }


def modes_labelled(drafts):
    assert drafts["template"].generation.execution is DraftExecution.TEMPLATE
    assert drafts["mock"].generation.execution is DraftExecution.MOCK
    assert drafts["gemini_fake"].generation.execution is DraftExecution.LIVE
    assert [d.generation.ai_used for d in drafts.values()] == [False, True, True]


async def test_a_incorrect_payment_amount_in_english():
    drafts = await all_modes(incorrect_amount())
    modes_labelled(drafts)
    for draft in drafts.values():
        d = draft.discrepancy
        assert (str(d.intended_amount), str(d.reported_amount), str(d.difference)) == (
            "499.00",
            "4999.00",
            "4500.00",
        )
        assert (
            "₹499" in draft.copy_text
            and "₹4,999" in draft.copy_text
            and "₹4,500" in draft.copy_text
        )
        assert draft.draft_kind is DraftKind.PAYMENT_COMPLAINT
        assert not HINDI.search(draft.copy_text)


async def test_b_hindi_incorrect_payment_amount_matches_the_english_facts():
    en, hi = await all_modes(incorrect_amount(), "en"), await all_modes(incorrect_amount(), "hi")
    modes_labelled(hi)
    for mode in en:
        assert re.findall(r"₹\d(?:[\d,]*\d)?", en[mode].copy_text) == re.findall(
            r"₹\d(?:[\d,]*\d)?", hi[mode].copy_text
        )
        assert en[mode].discrepancy.difference == hi[mode].discrepancy.difference
        assert HINDI.search(hi[mode].summary) and HINDI.search(hi[mode].requested_assistance)
        assert hi[mode].discrepancy.direction == en[mode].discrepancy.direction == "over"


async def test_c_incorrect_recipient_invents_no_merchant_or_recipient():
    for draft in (await all_modes(wrong_recipient())).values():
        assert draft.discrepancy is None
        assert "unintended recipient" in draft.summary
        text = draft.copy_text
        assert not re.search(r"@|https?:|[A-Z]{3,}\d|merchant|shop", text, re.I)
        assert "₹2,500" in text


async def test_d_suspicious_message_with_no_payment_has_no_loss_wording():
    drafts = await all_modes(suspicious_unpaid())
    for draft in drafts.values():
        assert draft.draft_kind is DraftKind.REQUEST_ENQUIRY and draft.discrepancy is None
        assert "₹" not in draft.copy_text
        for word in ("lost", "loss", "deducted", "refund", "paid", "debited"):
            assert word not in draft.copy_text.lower(), (draft.generation.execution, word)


async def test_e_unrecognised_transaction_preserves_the_lack_of_authorisation():
    for draft in (await all_modes(unrecognised())).values():
        status = next(r for r in draft.confirmed_details if r.code == "payment_status")
        assert "without my authorisation" in status.value
        assert "do not recognise" in draft.summary
        assert "₹1,200" in draft.copy_text
        assert not re.search(r"\bI (initiated|made|authorised)\b", draft.copy_text)


async def test_f_sensitive_information_lists_types_and_never_the_value():
    facts = sensitive_shared(description="OTP 482913 PIN 4455 sent to 9876543210")
    for draft in (await all_modes(facts)).values():
        row = next(r for r in draft.confirmed_details if r.code == "shared_information")
        assert row.value == "an OTP, card details"
        for secret in ("482913", "4455", "9876543210", "SENTINEL"):
            assert secret not in draft.model_dump_json()


async def test_g_missing_information_omits_values_and_is_listed():
    for draft in (await all_modes(sparse())).values():
        codes = {r.code for r in draft.confirmed_details}
        assert not codes & {"reported_amount", "intended_amount", "incident_date", "payment_method"}
        assert {"reported_amount", "incident_date", "payment_method"} <= {
            m.value for m in draft.missing_information
        }
        assert "The amount paid" in draft.copy_text and "₹" not in draft.copy_text
        assert draft.discrepancy is None


def two(reply_text):
    return text_response(json.dumps(reply_text))


GOOD_FIELDS = {
    "summary": "I am writing to request a review of a payment with an incorrect amount.",
    "discrepancy_description": None,
    "requested_assistance": "Please review this payment and advise.",
}


@pytest.mark.parametrize(
    ("override", "tag"),
    [
        # H: invented financial amounts, as digits, a symbol or number words
        ({"summary": "Please refund Rs. 5000 to me."}, "numeral_character"),
        ({"summary": "I am writing about a payment of ₹ please."}, "currency_symbol"),
        (
            {"summary": "I am writing to request a review of a payment of five thousand."},
            "number_word",
        ),
        # I: a fabricated narrative with no numbers at all
        (
            {"summary": "I have already contacted my bank and they refused assistance."},
            "sentence_opener_not_approved",
        ),
        (
            {"summary": "I am writing to request help because the bank refused assistance."},
            "past_tense_or_participle",
        ),
        # J: unavailable, unknown or malformed placeholders
        ({"summary": "Please use [[incident_date]] here."}, "unavailable_placeholder"),
        ({"summary": "Please use [[reported_amount.real]] here."}, "unknown_or_malformed"),
        ({"summary": "Please use [[reported_amount here."}, "unbalanced_placeholder"),
    ],
)
async def test_h_i_j_invalid_model_narratives_are_rejected_and_never_assembled(override, tag):
    facts = incorrect_amount(incident_date=None)
    bad = two({**GOOD_FIELDS, **override})
    with pytest.raises(errors.ProviderOutputInvalid) as caught:
        await gemini_ai_draft(facts, bad, bad)
    assert tag in caught.value.reason
    assert caught.value.to_app_error().code == "ai_output_invalid"


async def test_a_valid_second_attempt_is_accepted_after_one_invalid_output():
    facts = incorrect_amount(incident_date=None)
    from tests.draft_helpers import valid_reply

    bad = two({**GOOD_FIELDS, "summary": "Please refund Rs. 5000 to me."})
    draft, client = await gemini_ai_draft(facts, bad, valid_reply(facts))
    assert len(client.calls) == 2 and draft.generation.execution is DraftExecution.LIVE


def test_k_a_changed_confirmed_fact_makes_the_stored_draft_stale():
    facts = incorrect_amount()
    stored = template_draft(facts)
    assert not is_stale(stored, facts, EMPTY)
    assert is_stale(stored, incorrect_amount(reported_amount="5999"), EMPTY)
    assert is_stale(stored, incorrect_amount(payment_method="card"), EMPTY)
    assert is_stale(stored, incorrect_amount(sensitive_info_shared="yes"), EMPTY)


async def test_l_ai_unavailable_leaves_the_plan_and_an_explicit_template_draft_available():
    facts = incorrect_amount()
    outage = genai_errors.ServerError(503, {"error": {"code": 503, "status": "UNAVAILABLE"}})
    with pytest.raises(errors.ProviderUnavailable):
        await gemini_ai_draft(facts, outage, outage)
    plan = build_plan(facts, EMPTY, Language.EN)  # guidance does not need any provider
    assert plan.actions and plan.meta.ai_used is False
    template = template_draft(facts)  # an explicit customer choice, never an automatic fallback
    assert template.generation.execution is DraftExecution.TEMPLATE
    assert template.discrepancy.difference == 4500
