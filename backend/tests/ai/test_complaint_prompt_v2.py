"""Complaint prompt v2: every worked example passes the REAL validator, and the prompt's rules agree
with what the validator actually accepts and rejects. Offline only."""

import hashlib
import json
import re

import pytest

from app.ai.draft_validation import parse_model_draft
from app.ai.errors import ProviderOutputInvalid
from app.ai.prompts.loader import PROMPTS_DIR, load_complaint_prompts, render_draft_task
from app.ai.provider import DraftInput
from app.schemas.incident import DraftKind, IncidentCategory, Language, Placeholder
from tests.ai.fakes import SYNTHETIC_KEY, FakeGenAIClient, text_response

V2 = load_complaint_prompts("v2")
EXAMPLE = re.compile(
    r"^Example ([A-Z]) \(language (en|hi), incident_category ([a-z_]+), draft_kind ([a-z_]+), "
    r"placeholders ([a-z_, ]+)\):\n(\{.*\})$",
    re.M,
)
ALL = tuple(Placeholder)
EN_INCORRECT = DraftInput(
    Language.EN, IncidentCategory.INCORRECT_AMOUNT, DraftKind.PAYMENT_COMPLAINT, ALL, "v2"
)
HI_INCORRECT = DraftInput(
    Language.HI, IncidentCategory.INCORRECT_AMOUNT, DraftKind.PAYMENT_COMPLAINT, ALL, "v2"
)
EN_SENTENCE = (
    "I intended to pay [[intended_amount]], but the amount in my report is [[reported_amount]], "
    "a difference of [[difference]]."
)
HI_SENTENCE = (
    "निवेदन है कि इच्छित राशि [[intended_amount]] और दर्ज राशि [[reported_amount]] के बीच का अंतर "
    "[[difference]] है।"
)


def examples():
    for letter, lang, category, kind, placeholders, body in EXAMPLE.findall(V2.system):
        names = () if placeholders.strip() == "none" else placeholders.split(",")
        item = DraftInput(
            Language(lang),
            IncidentCategory(category),
            DraftKind(kind),
            tuple(Placeholder(n.strip()) for n in names),
            "v2",
        )
        yield letter, item, body


def accepted(item: DraftInput, **fields) -> bool:
    body = {
        "summary": "I am writing to request a review of a payment.",
        "discrepancy_description": None,
        "requested_assistance": "Please advise what steps are available.",
    }
    body.update(fields)
    try:
        parse_model_draft(json.dumps(body, ensure_ascii=False), item)
        return True
    except ProviderOutputInvalid:
        return False


# ---- the files -----------------------------------------------------------------------------


def test_v1_complaint_and_both_analysis_prompts_are_unchanged():
    expected = {
        "complaint/v1/draft_task.md": "ef0c95ba0d0dbed66f25528c61f18cb41ba6bdd55bc7201ecc7c31ef7ade525a",  # noqa: E501
        "complaint/v1/system.md": "e0b7b36acad1a360ebde9ccaec4defa51b98d7efbbe819e5b6ba5a7d8e873fec",  # noqa: E501
        "v1/system.md": "c38d014fa70f3f93aab3f5fae4943d98ea9bcbabcaf0a73dea39dbbbdc846d8b",
        "v2/system.md": "1cb840fe372ae39082e386d9f931eb50bc4db96f12ea057cd1537c876fda3be5",
        "v1/text_task.md": "b542a419526fd0797c6851b397416d09d2ac4bdea524648f44671925e03c9521",
        "v2/text_task.md": "b542a419526fd0797c6851b397416d09d2ac4bdea524648f44671925e03c9521",
    }
    for name, digest in expected.items():
        raw = (PROMPTS_DIR / name).read_bytes().replace(b"\r\n", b"\n")
        assert hashlib.sha256(raw).hexdigest() == digest, name


def test_v2_loads_and_holds_no_digit_amount_or_live_scenario_value():
    assert V2.version == "v2"
    text = V2.system + V2.draft_task
    assert not re.search(r"\d", text)
    for value in ("₹", "INR", "Rs", "@", "http", "SENTINEL"):
        assert value not in text


def test_the_v2_task_sends_exactly_the_same_four_labels_as_v1():
    rendered = render_draft_task(
        V2,
        language="en",
        category="incorrect_amount",
        draft_kind="payment_complaint",
        placeholders="[[reported_amount]], [[incident_date]]",
    )
    labelled = dict(re.findall(r"^([a-z_]+): (.+)$", rendered, flags=re.M))
    assert set(labelled) == {
        "language",
        "incident_category",
        "draft_kind",
        "available_placeholders",
    }
    assert "{{" not in rendered


# ---- the worked examples -------------------------------------------------------------------


def test_the_prompt_has_english_and_hindi_examples_across_categories_and_kinds():
    found = list(examples())
    assert len(found) >= 8
    assert {i.language for _, i, _ in found} == {Language.EN, Language.HI}
    assert len({i.category for _, i, _ in found}) >= 5
    assert {i.draft_kind for _, i, _ in found} == set(DraftKind)
    with_discrepancy = [
        b for _, i, b in found if Placeholder.DIFFERENCE in i.placeholders_available
    ]
    without = [b for _, i, b in found if Placeholder.DIFFERENCE not in i.placeholders_available]
    assert with_discrepancy and all(
        '"discrepancy_description": null' not in b for b in with_discrepancy
    )
    assert without and all('"discrepancy_description": null' in b for b in without)


@pytest.mark.parametrize("letter,item,body", list(examples()), ids=lambda v: str(v)[:1])
def test_every_worked_example_passes_the_real_schema_and_validator(letter, item, body):
    draft = parse_model_draft(body, item)
    assert set(json.loads(body)) == {"summary", "discrepancy_description", "requested_assistance"}
    assert draft.summary


def test_the_fixed_discrepancy_sentences_in_the_rules_are_valid_and_match_the_examples():
    assert EN_SENTENCE in V2.system and HI_SENTENCE in V2.system
    assert accepted(EN_INCORRECT, discrepancy_description=EN_SENTENCE)
    assert accepted(
        HI_INCORRECT,
        summary="कृपया मेरे भुगतान की समीक्षा करें।",
        discrepancy_description=HI_SENTENCE,
        requested_assistance="कृपया उपलब्ध कदम बताएँ।",
    )


# ---- the stated rules agree with the validator ---------------------------------------------


@pytest.mark.parametrize(
    "opening",
    ["I am writing to", "I would like to", "I request", "I kindly request", "Please", "Kindly"],
)
def test_every_listed_english_opening_is_accepted(opening):
    assert f"`{opening}`" in V2.system
    assert accepted(EN_INCORRECT, requested_assistance=f"{opening} advise on the available steps.")


@pytest.mark.parametrize("opening", ["कृपया", "निवेदन है कि", "अनुरोध है कि"])
def test_every_listed_hindi_opening_is_accepted(opening):
    assert f"`{opening}`" in V2.system
    assert accepted(
        HI_INCORRECT,
        summary=f"{opening} मेरे भुगतान की समीक्षा करें।",
        requested_assistance="धन्यवाद।",
    )


@pytest.mark.parametrize(
    "sentence",
    [
        "I am writing regarding a payment.",
        "I am writing about a payment.",
        "I would appreciate your help.",
        "Could you review this payment?",
        "The amount needs a review.",
        "This payment needs a review.",
    ],
)
def test_every_opening_the_prompt_forbids_is_rejected(sentence):
    assert not accepted(EN_INCORRECT, summary=sentence)


def test_the_forbidden_hindi_opening_is_rejected():
    assert not accepted(HI_INCORRECT, summary="मैं भुगतान की समीक्षा चाहता हूँ।")


@pytest.mark.parametrize(
    "word",
    [
        "was",
        "were",
        "has",
        "have",
        "had",
        "did",
        "made",
        "paid",
        "sent",
        "got",
        "told",
        "processed",
    ],
)
def test_the_past_tense_words_the_prompt_forbids_are_rejected(word):
    assert f"`{word}`" in V2.system or word == "processed"
    assert not accepted(EN_INCORRECT, summary=f"Please review what {word} happen.")


@pytest.mark.parametrize("word", ["intended", "unintended", "related", "concerned", "involved"])
def test_the_ed_words_the_prompt_allows_are_accepted(word):
    assert accepted(EN_INCORRECT, summary=f"Please review the {word} payment.")


@pytest.mark.parametrize(
    "word",
    [
        "refund", "recover", "compensation", "guarantee", "promise", "must", "demand", "fraud",
        "scam", "cheat", "theft", "police", "legal", "liability", "blame", "fault", "ticket",
        "reference", "submit", "register", "acknowledge", "loss", "deduct", "debit", "charge",
        "withdraw", "OTP", "PIN", "CVV", "password", "card", "share", "phone", "email", "website",
        "link", "merchant", "shop", "store",
    ],
)  # fmt: skip
def test_every_word_the_prompt_forbids_is_rejected_by_the_validator(word):
    assert word in V2.system
    assert not accepted(EN_INCORRECT, requested_assistance=f"Please advise about the {word}.")


@pytest.mark.parametrize("word", ["वापस", "रिफंड", "धोखा", "पुलिस", "कानून", "दर्ज करें", "जमा करें",
                                  "नुकसान", "कटौती", "साझा", "फोन", "ईमेल", "लिंक", "था", "गया",
                                  "किया", "हुआ", "पहले", "कल", "आज"])  # fmt: skip
def test_every_hindi_word_the_prompt_forbids_is_rejected_by_the_validator(word):
    assert word in V2.system
    assert not accepted(
        HI_INCORRECT, summary=f"कृपया {word} की समीक्षा करें।", requested_assistance="धन्यवाद।"
    )


@pytest.mark.parametrize("character", [":", "—", "/", '"', "&"])
def test_the_punctuation_the_prompt_forbids_is_rejected(character):
    assert not accepted(EN_INCORRECT, summary=f"Please review this payment {character} thanks.")


@pytest.mark.parametrize(
    "category,word",
    [
        (IncidentCategory.OTHER, "incorrect"),
        (IncidentCategory.INCORRECT_AMOUNT, "recipient"),
        (IncidentCategory.INCORRECT_AMOUNT, "duplicate"),
        (IncidentCategory.INCORRECT_AMOUNT, "unauthorised"),
    ],
)
def test_category_words_outside_their_category_are_rejected_as_the_prompt_says(category, word):
    item = DraftInput(Language.EN, category, DraftKind.PAYMENT_COMPLAINT, (), "v2")
    assert not accepted(item, summary=f"Please review the {word} payment.")


def test_summary_placeholders_follow_the_stated_rule():
    assert accepted(EN_INCORRECT, summary="Please review my [[payment_method]] payment.")
    for name in ("intended_amount", "difference"):
        assert not accepted(EN_INCORRECT, summary=f"Please review [[{name}]].")
    assert not accepted(EN_INCORRECT, requested_assistance="Please review [[payment_method]].")


def test_discrepancy_null_when_available_is_accepted_and_text_when_unavailable_is_rejected():
    assert accepted(EN_INCORRECT, discrepancy_description=None)
    none = DraftInput(Language.EN, IncidentCategory.OTHER, DraftKind.INCIDENT_SUMMARY, (), "v2")
    assert not accepted(none, discrepancy_description=EN_SENTENCE)


# ---- configuration reaches the provider ----------------------------------------------------


@pytest.mark.parametrize("version", ["v1", "v2"])
async def test_the_configured_complaint_prompt_version_reaches_the_gemini_provider(
    make_settings, monkeypatch, version
):
    from app.ai.gemini import build_gemini_provider

    body = {
        "summary": "I am writing to request a review of a payment with an incorrect amount.",
        "discrepancy_description": EN_SENTENCE,
        "requested_assistance": "Please review this payment and advise what steps are available.",
    }
    client = FakeGenAIClient(text_response(json.dumps(body)))
    monkeypatch.setattr("app.ai.gemini.build_gemini_client", lambda *a, **k: client)
    settings = make_settings(
        ai_provider="gemini",
        gemini_api_key=SYNTHETIC_KEY,
        gemini_model="synthetic-model",
        prompt_version="v2",
        complaint_prompt_version=version,
    )
    provider = build_gemini_provider(settings)
    await provider.draft_complaint(EN_INCORRECT, timeout_seconds=5)
    config = client.calls[0]["config"]
    assert config.system_instruction == load_complaint_prompts(version).system
    assert provider._prompts.version == "v2"  # the analysis prompt stays independent


def test_the_default_complaint_prompt_stays_v1(make_settings):
    assert make_settings().complaint_prompt_version == "v1"
    assert make_settings(complaint_prompt_version="v2").complaint_prompt_version == "v2"
