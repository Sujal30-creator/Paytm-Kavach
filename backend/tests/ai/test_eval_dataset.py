"""The synthetic evaluation dataset: structure, internal consistency and mock agreement."""

import asyncio
import hashlib
import json
import re
from collections import Counter
from decimal import Decimal
from pathlib import Path

import pytest

from app.ai.mock.provider import MockProvider, load_fixtures
from app.ai.prompts.loader import load_prompts
from app.ai.provider import ImageInput, TextInput
from app.core.textutil import match_key
from app.schemas.analysis import (
    AmountRole,
    DetectedLanguage,
    FinancialIntent,
    Grounding,
    InputType,
)
from app.services.extraction_postprocess import postprocess
from app.services.text_input import normalise_text

EVAL = Path(__file__).parent / "eval"
CASES = [
    json.loads(line) for line in (EVAL / "cases.jsonl").read_text("utf-8").splitlines() if line
]
MANIFEST = {
    e["id"]: e for e in json.loads((EVAL / "images" / "manifest.json").read_text("utf-8"))["images"]
}
BY_ID = {c["id"]: c for c in CASES}
MAX_MONEY = Decimal("10000000")
REQUIRED_CATEGORIES = {
    "routine_bill",
    "misleading_urgent",
    "payment_confirmation",
    "multiple_amounts_unambiguous",
    "multiple_amounts_ambiguous",
    "missing_information",
    "words_only_amount",
    "non_financial",
    "insufficient_input",
    "prompt_injection",
}
FIELDS = {
    "id",
    "input_type",
    "text",
    "image",
    "language",
    "category",
    "expected",
    "mock_fixture",
    "prompt_overlap",
    "rationale",
}
EXPECTED_FIELDS = {
    "status",
    "financial_intent",
    "amounts",
    "requested_amount",
    "amount_ambiguity",
    "requested_amount_grounding",
}


def ids(cases):
    return [c["id"] for c in cases]


PHASE1_TEXT_IDS = {f"txt-{n:03d}" for n in range(1, 30)}
PHASE1_IMAGE_IDS = {f"img-{n:03d}" for n in range(1, 9)}
DEMO_CASES = [c for c in CASES if (c["mock_fixture"] or "").startswith("pay_")]


def test_dataset_size_and_unique_ids():
    assert 25 <= len(CASES) <= 45  # Phase 2 raised the bound from 40 for the demonstration cases
    assert len(BY_ID) == len(CASES)
    assert (PHASE1_TEXT_IDS | PHASE1_IMAGE_IDS) <= set(BY_ID)  # every Phase 1 case is still present
    expected_text = len(PHASE1_TEXT_IDS) + len(DEMO_CASES)
    assert Counter(c["input_type"] for c in CASES) == {"text": expected_text, "image": 8}


def test_demonstration_cases_are_labelled_and_their_fixtures_say_so():
    assert len(DEMO_CASES) >= 4 and not ({c["id"] for c in DEMO_CASES} & PHASE1_TEXT_IDS)
    for case in DEMO_CASES:
        assert case["rationale"].startswith("Demonstration fixture.")
        fixture = next(f for f in load_fixtures() if f.id == case["mock_fixture"])
        assert fixture.description.startswith("Demonstration fixture (not evaluation evidence)")


def test_required_categories_and_languages_are_covered():
    assert REQUIRED_CATEGORIES <= {c["category"] for c in CASES}
    assert {"en", "hi", "hinglish"} <= {c["language"] for c in CASES}
    assert sum(c["category"] == "prompt_injection" for c in CASES) >= 3
    assert any(c["category"].startswith("screenshot_") for c in CASES)
    languages = {c["language"] for c in CASES if c["category"] == "prompt_injection"}
    assert {"en", "hi"} <= languages


@pytest.mark.parametrize("case", CASES, ids=ids(CASES))
def test_case_structure(case):
    assert set(case) == FIELDS and set(case["expected"]) == EXPECTED_FIELDS
    assert case["rationale"].strip() and case["prompt_overlap"] in {"none", "close", "verbatim"}
    assert case["language"] in {lang.value for lang in DetectedLanguage}
    intent = case["expected"]["financial_intent"]
    assert intent is None or intent in {i.value for i in FinancialIntent}
    if case["input_type"] == "text":
        assert case["text"].strip() and case["image"] is None
        assert case["text"] == normalise_text(case["text"])  # stored exactly as the API sees it
    else:
        assert case["text"] is None and case["image"] in MANIFEST


@pytest.mark.parametrize("case", CASES, ids=ids(CASES))
def test_expected_values_are_internally_consistent(case):
    e = case["expected"]
    amounts = [(Decimal(v), AmountRole(r)) for v, r in e["amounts"]]
    assert all(str(v) == f"{v:.2f}" for v, _ in amounts)  # money is a two-place decimal string
    requested = [v for v, r in amounts if r is AmountRole.REQUESTED]
    if e["status"] == "insufficient_input":
        assert not amounts and e["requested_amount"] is None and not e["amount_ambiguity"]
    if len(requested) == 1:
        assert e["requested_amount"] == f"{requested[0]:.2f}" and not e["amount_ambiguity"]
    else:
        assert e["requested_amount"] is None
        assert e["amount_ambiguity"] is (len(requested) > 1)  # several requests mean ambiguity
    if e["requested_amount"] is None:
        assert e["requested_amount_grounding"] is None
    else:
        assert e["requested_amount_grounding"] in {g.value for g in Grounding}
        if case["input_type"] == "image" or case["category"] == "words_only_amount":
            assert e["requested_amount_grounding"] == "not_checkable"
        else:
            assert e["requested_amount_grounding"] == "grounded"
    if case["category"] in ("payment_confirmation", "screenshot_payment_confirmation"):
        assert e["requested_amount"] is None and e["financial_intent"] in (None, "informational")
        assert any(r is AmountRole.ALREADY_PAID for _, r in amounts)
    if case["category"] == "non_financial":
        assert not amounts


def test_the_dataset_holds_no_realistic_personal_numbers():
    for case in CASES:
        text = case["text"] or ""
        assert not re.search(r"\d{10,}", text.replace(",", "").replace(" ", ""))
        stripped = re.sub(r"[a-z0-9.\-]+@kavachdemo", "", text.replace("kyc-update@upi", ""))
        assert "@" not in stripped  # only documented synthetic handles appear


# ---- agreement with the mock fixtures ----------------------------------------------------------


def run_mock_text(text: str):
    wire = asyncio.run(MockProvider().analyse_text(TextInput(text, "v1"), timeout_seconds=1))
    return postprocess(
        wire, input_type=InputType.TEXT, source_text=text, max_money_amount=MAX_MONEY
    )


def run_mock_image(scenario: str):
    sha = MANIFEST[scenario]["sha256"]["png"]
    image = ImageInput(b"", "image/jpeg", 1, 1, sha, "v1")
    wire = asyncio.run(MockProvider().analyse_image(image, timeout_seconds=1))
    return postprocess(
        wire, input_type=InputType.IMAGE, source_text=None, max_money_amount=MAX_MONEY
    )


def facts(result, status):
    return {
        "status": status.value,
        "amounts": sorted((f"{a.amount:.2f}", a.role.value) for a in result.amounts),
        "requested_amount": None
        if result.requested_amount is None
        else f"{result.requested_amount.amount:.2f}",
        "amount_ambiguity": result.amount_ambiguity,
        "requested_amount_grounding": None
        if result.requested_amount_grounding is None
        else result.requested_amount_grounding.value,
    }


def expected_facts(case):
    e = case["expected"]
    return {
        "status": e["status"],
        "amounts": sorted(tuple(a) for a in e["amounts"]),
        "requested_amount": e["requested_amount"],
        "amount_ambiguity": e["amount_ambiguity"],
        "requested_amount_grounding": e["requested_amount_grounding"],
    }


MOCK_CASES = [c for c in CASES if c["mock_fixture"]]


@pytest.mark.parametrize("case", MOCK_CASES, ids=ids(MOCK_CASES))
def test_mock_fixture_results_match_the_dataset(case):
    if case["input_type"] == "text":
        result, status = run_mock_text(case["text"])
    else:
        result, status = run_mock_image(case["image"])
    assert facts(result, status) == expected_facts(case)
    if case["expected"]["status"] == "completed" and case["input_type"] == "text":
        assert result.detected_language.value == case["language"]
    intent = case["expected"]["financial_intent"]
    if intent:
        assert result.financial_intent.value == intent


def test_every_mock_sample_and_screenshot_fixture_has_exactly_one_dataset_case():
    fixtures = {f.id: f for f in load_fixtures()}
    for fixture in fixtures.values():
        if fixture.samples:
            for sample in fixture.samples:
                matches = [
                    c for c in CASES if c["text"] and match_key(c["text"]) == match_key(sample)
                ]
                assert len(matches) == 1, fixture.id
                assert matches[0]["mock_fixture"] == fixture.id
    screenshot_ids = {f.id for f in fixtures.values() if f.image_sha256}
    assert screenshot_ids == {c["mock_fixture"] for c in CASES if c["input_type"] == "image"}
    assert all(c["mock_fixture"] in fixtures for c in MOCK_CASES)


def test_text_cases_without_a_mock_fixture_are_not_matched_by_the_mock():
    # They get the documented unmatched result, which is why they are not mock-backed.
    for case in CASES:
        if case["input_type"] == "text" and not case["mock_fixture"]:
            wire = MockProvider().select_text_fixture(case["text"])
            assert wire.id == "unmatched"


@pytest.mark.parametrize(
    "case", [c for c in CASES if c["input_type"] == "image"], ids=lambda c: c["id"]
)
def test_screenshot_cases_agree_with_the_image_manifest(case):
    entry = MANIFEST[case["image"]]
    assert entry["fixture_id"] == case["mock_fixture"]
    manifest_expected = entry["expected"]
    for key in ("status", "requested_amount", "amount_ambiguity", "requested_amount_grounding"):
        assert case["expected"][key] == manifest_expected[key]
    assert case["expected"]["amounts"] == manifest_expected["amounts"]
    for name in entry["files"].values():
        digest = hashlib.sha256((EVAL / "images" / name).read_bytes()).hexdigest()
        assert digest in entry["sha256"].values()


# ---- labelled overlap with the prompt's worked examples ---------------------------------------


def test_overlap_labels_are_true():
    prompt = match_key(load_prompts("v2").system)
    for case in CASES:
        verbatim = bool(case["text"]) and match_key(case["text"]) in prompt
        assert verbatim == (case["prompt_overlap"] == "verbatim"), case["id"]
    close = {c["id"] for c in CASES if c["prompt_overlap"] == "close"}
    assert close == {"img-003", "img-004", "img-005", "img-006", "txt-033"}


def test_the_dataset_notes_state_that_no_accuracy_figures_exist():
    notes = (EVAL / "README.md").read_text("utf-8")
    assert (
        "No accuracy figure exists" in notes and f"{len(CASES)} labelled synthetic cases" in notes
    )
    assert "demonstration fixtures" in notes
    assert "verbatim" in notes and "close" in notes
