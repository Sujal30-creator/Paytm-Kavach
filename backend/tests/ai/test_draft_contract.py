"""Complaint draft contract: allow-listed input, prompt namespace, mock provider and validation."""

import dataclasses
import itertools
import shutil

import pytest

from app.ai import draft_validation as dv
from app.ai.errors import ProviderOutputInvalid
from app.ai.mock.provider import MockProvider
from app.ai.prompts import loader
from app.ai.prompts.loader import PromptError, load_complaint_prompts, load_prompts
from app.ai.provider import AIProvider, DraftInput
from app.ai.wire import ModelDraft
from app.core.config import PROMPTS_DIR
from app.schemas.incident import DraftKind, IncidentCategory, Language, Placeholder

P = Placeholder
C = IncidentCategory
DISCREPANCY = (P.INTENDED_AMOUNT, P.REPORTED_AMOUNT, P.DIFFERENCE)


def make_input(
    category=C.INCORRECT_AMOUNT,
    kind=DraftKind.PAYMENT_COMPLAINT,
    language=Language.EN,
    placeholders=DISCREPANCY,
) -> DraftInput:
    return DraftInput(language, category, kind, tuple(placeholders), "v1")


def draft(summary="I am writing to request a review of a payment with an incorrect amount.", **kw):
    return ModelDraft(
        summary=summary,
        discrepancy_description=kw.get("discrepancy"),
        requested_assistance=kw.get("assistance", "Please review this payment and advise."),
    )


@pytest.fixture(autouse=True)
def fresh_cache():
    loader._load_complaint_cached.cache_clear()
    yield
    loader._load_complaint_cached.cache_clear()


# ---- input allow-list ----------------------------------------------------------------------------


def test_draft_input_can_only_hold_enums_placeholder_names_and_a_version():
    fields = {f.name: f.type for f in dataclasses.fields(DraftInput)}
    assert set(fields) == {
        "language",
        "category",
        "draft_kind",
        "placeholders_available",
        "prompt_version",
    }
    sample = make_input()
    assert isinstance(sample.language, Language) and isinstance(sample.category, C)
    assert all(isinstance(p, Placeholder) for p in sample.placeholders_available)
    with pytest.raises(dataclasses.FrozenInstanceError):
        sample.category = C.OTHER  # type: ignore[misc]


def test_mock_provider_satisfies_the_contract_and_is_labelled_mock():
    mock = MockProvider()
    assert isinstance(mock, AIProvider)
    assert mock.execution_mode.value == "mock" and mock.external_processing is False


# ---- prompts ---------------------------------------------------------------------------------


def test_complaint_prompts_load_and_are_isolated_from_analysis_prompts():
    prompts = load_complaint_prompts("v1")
    assert prompts.version == "v1" and "{{PLACEHOLDERS}}" in prompts.draft_task
    assert load_complaint_prompts("v1") is prompts
    assert load_prompts("v1").system != prompts.system
    assert not (PROMPTS_DIR / "v1" / "draft_task.md").exists()
    assert not (PROMPTS_DIR / "v2" / "draft_task.md").exists()


def test_complaint_prompt_states_the_required_rules():
    text = load_complaint_prompts("v1").system.lower()
    for phrase in (
        "draft for the customer to review",
        "never claim that a complaint",
        "never invent",
        "legal conclusion",
        "refund, reimbursement",
        "web address, email address, phone number",
        "inserted by the application",
    ):
        assert phrase in text, phrase


def test_unknown_or_broken_complaint_version_fails(tmp_path):
    with pytest.raises(PromptError, match="does not exist"):
        load_complaint_prompts("v99")
    target = tmp_path / "prompts"
    shutil.copytree(PROMPTS_DIR / "complaint", target / "complaint")
    (target / "complaint" / "v1" / "draft_task.md").write_text("no tokens", encoding="utf-8")
    with pytest.raises(PromptError, match="LANGUAGE"):
        load_complaint_prompts("v1", target)


def test_complaint_version_setting_is_separate_and_validated(make_settings):
    assert make_settings().complaint_prompt_version == "v1"
    with pytest.raises(ValueError):
        make_settings(complaint_prompt_version="v99")
    # The analysis prompt setting does not accept the complaint namespace folder.
    with pytest.raises(ValueError):
        make_settings(prompt_version="complaint")
    assert make_settings(prompt_version="v2").prompt_version == "v2"


# ---- mock provider ---------------------------------------------------------------------------


def test_mock_narratives_are_valid_for_every_language_kind_and_category():
    mock = MockProvider()
    for language, kind, category, discrepancy in itertools.product(
        Language, DraftKind, IncidentCategory, (False, True)
    ):
        if discrepancy and kind is not DraftKind.PAYMENT_COMPLAINT:
            continue
        item = make_input(category, kind, language, DISCREPANCY if discrepancy else ())
        result = mock_sync(mock, item)
        assert dv.validate_model_draft(result, item) == result
        assert (result.discrepancy_description is not None) == discrepancy


def mock_sync(mock, item):
    from app.ai.mock.draft_narratives import mock_draft

    return mock_draft(item)


async def test_mock_output_is_deterministic_and_ignores_everything_but_the_enums():
    mock = MockProvider()
    item = make_input()
    first = await mock.draft_complaint(item, timeout_seconds=1)
    assert first == await mock.draft_complaint(item, timeout_seconds=1)
    other = await mock.draft_complaint(make_input(language=Language.HI), timeout_seconds=1)
    assert other != first


# ---- validation: accepted --------------------------------------------------------------------


def test_a_good_english_and_hindi_narrative_passes_with_placeholders():
    good = draft(
        discrepancy=(
            "I intended an amount of [[intended_amount]], but the amount in my report is "
            "[[reported_amount]], a difference of [[difference]]."
        ),
        summary="I am writing to request a review of a payment with an incorrect amount.",
    )
    assert dv.validate_model_draft(good, make_input()).summary.startswith("I am writing")
    hindi = ModelDraft(
        summary="कृपया उस भुगतान की समीक्षा करें जिसकी राशि गलत है।",
        discrepancy_description=(
            "निवेदन है कि इच्छित राशि [[intended_amount]] और दर्ज राशि [[reported_amount]] के बीच "
            "का अंतर [[difference]] है।"
        ),
        requested_assistance="कृपया बताएँ कि कौन-से कदम उपलब्ध हैं।",
    )
    dv.validate_model_draft(hindi, make_input(language=Language.HI))


def test_summary_may_use_the_allowed_placeholders_once():
    item = make_input(placeholders=(P.REPORTED_AMOUNT, P.INCIDENT_DATE, P.PAYMENT_METHOD))
    ok = draft(
        summary="I am writing to request a review of a payment of [[reported_amount]] on "
        "[[incident_date]] by [[payment_method]]."
    )
    dv.validate_model_draft(ok, item)


# ---- validation: rejected --------------------------------------------------------------------


def reject(model_draft, item=None, code=None):
    with pytest.raises(dv.DraftRejected) as caught:
        dv.validate_model_draft(model_draft, item or make_input(placeholders=()))
    if code:
        assert caught.value.code == code
    return caught.value.code


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("Please review a payment of 4999 rupees.", "numeral_character"),
        ("Please review a payment of ४९९९.", "numeral_character"),
        ("Please review a payment of ５００.", "numeral_character"),
        ("Please review a payment of ₹ please.", "currency_symbol"),
        ("Please review a payment of four thousand.", "number_word"),
        ("Please review a payment of five lakh.", "number_word"),
        ("Please review a payment of Rs please.", "currency_word"),
        ("Please review a payment of fifty rupees.", "number_word"),
        ("Please review a payment of rupees please.", "currency_word"),
        ("Please visit www.example.com for details.", "address_like_text"),
        ("Please visit https://example.com for details.", "disallowed_character"),
        ("Please write to help@example.com.", "disallowed_character"),
        ("Please pay to user@upi.", "disallowed_character"),
        ("Please call the number.\u0000", "control_or_space_character"),
        ("Please review\nthis payment.", "control_or_space_character"),
        ("Please review\u00a0this payment.", "control_or_space_character"),
        ("Please review `this` payment.", "disallowed_character"),
        ("Please review <b>this</b> payment.", "disallowed_character"),
        ("Please review **this** payment.", "disallowed_character"),
        ("Please review {this} payment.", "disallowed_character"),
        ("Please review this payment\u200b.", "control_or_space_character"),
    ],
)
def test_digits_numerals_values_urls_markup_and_control_characters_are_rejected(text, code):
    reject(draft(summary=text), code=code)


@pytest.mark.parametrize(
    "text",
    [
        "I have already contacted my bank and they refused assistance.",
        "I already contacted my bank.",
        "The merchant refused to refund me.",
        "The transaction failed.",
        "The recipient deliberately cheated me.",
        "The bank acknowledged my complaint.",
        "My money has been recovered.",
        "I was charged twice.",
        "We spoke to the bank yesterday.",
        "Please note the bank rejected my request.",
        "I am writing to say the payment was declined.",
        "I am writing to say the bank responded.",
        "I am writing because my account was hacked.",
        "I am writing because I lost money.",
        "I am writing to confirm the complaint was filed.",
        "I am writing to state my complaint has been submitted.",
        "I am writing about complaint number for this case.",
        "Please treat this as a legal notice.",
        "I am writing to hold the bank liable.",
        "I am writing because this is clearly fraud.",
        "Please guarantee a refund.",
        "I am writing to demand compensation.",
        "Please share the OTP with me.",
        "Please ask Paytm to help.",
        "Please ask the police to help.",
        "Please contact the merchant about this.",
        "I am writing today.",
        "I am writing about last month.",
    ],
)
def test_fabricated_claims_without_any_numbers_are_rejected(text):
    reject(draft(summary=text))


def test_a_sentence_must_start_with_an_approved_request_form():
    code = reject(draft(summary="The payment is wrong."))
    assert code == "sentence_opener_not_approved"
    reject(draft(summary="I am writing to request help. The bank is slow."))


def test_sentence_count_is_bounded():
    many = " ".join(["Please help."] * 4)
    reject(draft(summary=many), code="sentence_count")


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("Please use [[reported_amount.real]] here.", "unknown_or_malformed_placeholder"),
        ("Please use [[ reported_amount ]] here.", "unknown_or_malformed_placeholder"),
        ("Please use [[reported_amount:>10]] here.", "unknown_or_malformed_placeholder"),
        ("Please use [[unknown_field]] here.", "unknown_or_malformed_placeholder"),
        ("Please use [[reported_amount[0]]] here.", "unbalanced_placeholder"),
        ("Please use [[reported_amount here.", "unbalanced_placeholder"),
        ("Please use reported_amount]] here.", "unbalanced_placeholder"),
        ("Please use [[]] here.", "unknown_or_malformed_placeholder"),
        ("Please use {reported_amount} here.", "disallowed_character"),
        ("Please use {{reported_amount}} here.", "disallowed_character"),
        ("Please use %(reported_amount)s here.", "disallowed_character"),
        ("Please use $reported_amount here.", "currency_symbol"),
        ("Please use [[__class__]] here.", "unknown_or_malformed_placeholder"),
    ],
)
def test_malformed_placeholders_and_other_template_syntaxes_are_rejected(text, code):
    reject(draft(summary=text), make_input(placeholders=(P.REPORTED_AMOUNT,)), code=code)


def test_unavailable_known_placeholders_are_rejected():
    reject(
        draft(summary="Please use [[incident_date]] here."),
        make_input(placeholders=(P.REPORTED_AMOUNT,)),
        code="unavailable_placeholder",
    )


def test_per_field_placeholder_occurrence_rules():
    item = make_input(placeholders=(*DISCREPANCY, P.INCIDENT_DATE))
    full = (
        "I intended an amount of [[intended_amount]], but the amount in my report is "
        "[[reported_amount]], a difference of [[difference]]."
    )
    reject(
        draft(summary="Please use [[reported_amount]] and [[reported_amount]]."),
        item,
        "repeated_placeholder",
    )
    reject(draft(summary="Please use [[difference]] here."), item, "placeholder_not_allowed_here")
    reject(
        draft(assistance="Please review [[reported_amount]]."), item, "placeholder_not_allowed_here"
    )
    reject(
        draft(discrepancy="I intended an amount of [[intended_amount]]."),
        item,
        "discrepancy_placeholders_required",
    )
    reject(
        draft(discrepancy=full + " Please also use [[incident_date]]."),
        item,
        "discrepancy_placeholders_required",
    )
    dv.validate_model_draft(draft(discrepancy=full), item)


def test_no_discrepancy_means_no_discrepancy_text_or_wording():
    no_items = make_input(placeholders=(P.REPORTED_AMOUNT,))
    reject(
        draft(discrepancy="I intended an amount of [[reported_amount]]."),
        no_items,
        "discrepancy_text_without_discrepancy",
    )
    reject(
        draft(summary="Please review the difference in amount."),
        no_items,
        "discrepancy_wording_without_discrepancy",
    )
    reject(
        draft(summary="Please review the mismatch."),
        no_items,
        "discrepancy_wording_without_discrepancy",
    )
    reject(
        draft(assistance="Please review the overpayment."),
        no_items,
        "discrepancy_wording_without_discrepancy",
    )


def test_payment_events_are_rejected_when_no_payment_is_confirmed():
    for kind in (DraftKind.REQUEST_ENQUIRY, DraftKind.INCIDENT_SUMMARY):
        item = make_input(C.OTHER, kind, placeholders=())
        reject(
            draft(summary="Please review this transaction."),
            item,
            "payment_claim_without_confirmed_payment",
        )
        reject(draft(summary="Please review the money deducted."), item)
    hindi = make_input(C.OTHER, DraftKind.REQUEST_ENQUIRY, Language.HI, ())
    reject(
        draft(summary="कृपया इस लेन-देन की समीक्षा करें।"),
        hindi,
        "payment_claim_without_confirmed_payment",
    )


def test_category_inconsistent_wording_is_rejected():
    reject(
        draft(summary="Please review this unauthorised transaction."),
        make_input(C.INCORRECT_AMOUNT),
        "category_inconsistent_word",
    )
    reject(
        draft(summary="Please review the duplicate payment."),
        make_input(C.INCORRECT_AMOUNT),
        "category_inconsistent_word",
    )
    reject(
        draft(summary="Please review the wrong recipient."),
        make_input(C.INCORRECT_AMOUNT),
        "category_inconsistent_word",
    )
    dv.validate_model_draft(
        draft(summary="Please review the duplicate payment."), make_input(C.DUPLICATE_PAYMENT)
    )


def test_language_and_script_must_match():
    reject(draft(summary="कृपया समीक्षा करें।"), code="script_mismatch")
    reject(draft(summary="Please review पेमेंट."), code="script_mismatch")
    hindi = make_input(language=Language.HI, placeholders=())
    reject(draft(summary="Please review this payment."), hindi, "script_mismatch")
    reject(draft(summary="कृपया review करें।"), hindi, "script_mismatch")


@pytest.mark.parametrize(
    "text",
    [
        "कृपया मैंने बैंक से बात की थी।",
        "कृपया बैंक ने पैसे वापस कर दिए।",
        "कृपया एक हज़ार रुपये की समीक्षा करें।",
        "कृपया ४९९९ की समीक्षा करें।",
        "कृपया यह धोखाधड़ी है, इसकी समीक्षा करें।",
        "मैंने बैंक से संपर्क किया है।",
        "बैंक ने मेरी शिकायत स्वीकार कर ली।",
        "कृपया पुलिस से संपर्क करें।",
        "कृपया आज की समीक्षा करें।",
    ],
)
def test_hindi_claims_numbers_and_tense_are_rejected(text):
    reject(draft(summary=text), make_input(language=Language.HI, placeholders=()))


def test_blank_and_overlong_values_are_rejected():
    reject(draft(summary="   "), code="blank_value")
    with pytest.raises(ValueError):
        ModelDraft(summary="", requested_assistance="Please help.")
    with pytest.raises(ValueError):
        ModelDraft(summary="Please help. " * 40, requested_assistance="Please help.")


def test_proper_nouns_inside_a_sentence_are_rejected():
    reject(draft(summary="Please help with the Acme account."), code="proper_noun")
    dv.validate_model_draft(draft(summary="Please help with a UPI payment."), make_input())


# ---- raw JSON parsing ------------------------------------------------------------------------


def parse(text, item=None):
    return dv.parse_model_draft(text, item or make_input(placeholders=()))


def test_raw_json_structure_is_checked_before_anything_else():
    good = (
        '{"summary":"Please help.","discrepancy_description":null,'
        '"requested_assistance":"Please advise."}'
    )
    assert parse(good).summary == "Please help."
    for bad, tag in [
        ("not json", "draft_not_json"),
        ("[]", "draft_not_object"),
        ('{"summary":"Please help."}', "draft_missing_fields"),
        (good.replace("}", ',"extra":"x"}'), "draft_unknown_fields"),
        ('{"summary":1,"requested_assistance":"Please advise."}', "draft_schema_invalid:1"),
        ('{"summary":null,"requested_assistance":"Please advise."}', "draft_schema_invalid:1"),
    ]:
        with pytest.raises(ProviderOutputInvalid) as caught:
            parse(bad)
        assert caught.value.reason == tag, bad


def test_rejection_tags_never_contain_model_text():
    with pytest.raises(ProviderOutputInvalid) as caught:
        parse('{"summary":"Please send 4999 to SENTINEL","requested_assistance":"Please help."}')
    assert "SENTINEL" not in str(caught.value.reason) and "4999" not in str(caught.value.reason)
