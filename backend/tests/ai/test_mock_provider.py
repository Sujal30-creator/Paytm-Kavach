"""Mock provider tests: exact matching, determinism, fixtures, labelling, failure doubles."""

import re
import socket
from decimal import Decimal
from pathlib import Path

import pytest

from app.ai import errors
from app.ai.mock.provider import UNMATCHED_ID, MockProvider, load_fixtures
from app.ai.provider import AIProvider, TextInput
from app.schemas.analysis import (
    AmbiguityIndicator,
    AnalysisStatus,
    ExecutionMode,
    Grounding,
    InputType,
)
from app.services.extraction_postprocess import postprocess
from app.services.text_input import normalise_text

REPO_ROOT = Path(__file__).resolve().parents[3]
CATALOGUE = REPO_ROOT / "docs" / "mock-fixture-catalogue.md"
MAX = Decimal("10000000")

REQUIRED_IDS = {
    "routine_bill_reminder",
    "urgent_electricity_bill_499",
    "suspicious_account_verification",
    "ambiguous_message",
    "missing_information",
    "hindi_financial",
    "hinglish_financial",
    "multiple_amounts_unambiguous",
    "multiple_amounts_ambiguous",
    "prompt_injection_sample",
    "not_financial",
    UNMATCHED_ID,
}


def text_input(text: str) -> TextInput:
    return TextInput(text=normalise_text(text), prompt_version="v1")


def analyse(provider: MockProvider, text: str):
    import asyncio

    wire = asyncio.run(provider.analyse_text(text_input(text), timeout_seconds=5))
    return postprocess(
        wire, input_type=InputType.TEXT, source_text=normalise_text(text), max_money_amount=MAX
    )


def samples():
    return [(f.id, s) for f in load_fixtures() for s in f.samples]


def test_mock_provider_satisfies_the_contract_and_is_labelled_mock():
    provider = MockProvider()
    assert isinstance(provider, AIProvider)
    assert provider.name == "mock"
    assert provider.execution_mode == ExecutionMode.MOCK
    assert provider.model is None and provider.external_processing is False


def test_all_required_fixtures_exist():
    assert REQUIRED_IDS <= {f.id for f in load_fixtures()}


@pytest.mark.parametrize(("fixture_id", "sample"), samples())
async def test_each_sample_selects_its_fixture(fixture_id, sample):
    provider = MockProvider()
    assert provider.select_text_fixture(normalise_text(sample)).id == fixture_id


async def test_identical_input_gives_identical_output():
    provider = MockProvider()
    sample = samples()[0][1]
    first = await provider.analyse_text(text_input(sample), timeout_seconds=1)
    second = await provider.analyse_text(text_input(sample), timeout_seconds=1)
    assert first == second and first is not second


async def test_returned_extraction_is_a_copy_so_callers_cannot_change_fixtures():
    provider = MockProvider()
    sample = samples()[0][1]
    first = await provider.analyse_text(text_input(sample), timeout_seconds=1)
    first.explanation = "tampered"
    second = await provider.analyse_text(text_input(sample), timeout_seconds=1)
    assert second.explanation != "tampered"


async def test_matching_ignores_case_and_whitespace_but_nothing_else():
    provider = MockProvider()
    sample = "Transfer either INR 500 or INR 1000."
    assert provider.select_text_fixture("  TRANSFER   either INR 500 or\nINR 1000.  ").id == (
        "multiple_amounts_ambiguous"
    )
    # one different word, no keyword or fuzzy matching
    assert provider.select_text_fixture("Transfer either INR 500 or INR 2000.").id == UNMATCHED_ID
    assert provider.select_text_fixture(sample + " Thanks").id == UNMATCHED_ID


@pytest.mark.parametrize(
    "text",
    ["electricity bill", "OTP", "kyc", "रुपये", "Rs. 499", "URGENT", "hello", "Pay Rs. 799 now"],
)
async def test_keywords_alone_never_select_a_fixture(text):
    assert MockProvider().select_text_fixture(text).id == UNMATCHED_ID


async def test_unmatched_input_returns_the_documented_unmatched_result():
    provider = MockProvider()
    wire = await provider.analyse_text(text_input("something nobody registered"), timeout_seconds=1)
    assert wire.sufficient_input is False
    result, status = postprocess(
        wire, input_type=InputType.TEXT, source_text="something", max_money_amount=MAX
    )
    assert status == AnalysisStatus.INSUFFICIENT_INPUT
    assert "only recognises the documented sample messages" in result.explanation


async def test_images_are_unmatched_until_image_fixtures_exist():
    from app.ai.provider import ImageInput

    provider = MockProvider()
    wire = await provider.analyse_image(
        ImageInput(b"x", "image/jpeg", 1, 1, "0" * 64, "v1"), timeout_seconds=1
    )
    assert wire.sufficient_input is False


def test_provider_makes_no_network_calls(monkeypatch):
    def blocked(*args, **kwargs):
        raise AssertionError("the mock provider must not use the network")

    monkeypatch.setattr(socket, "create_connection", blocked)
    monkeypatch.setattr(socket, "getaddrinfo", blocked)
    analyse(MockProvider(), samples()[0][1])


@pytest.mark.parametrize(
    ("cls", "code"),
    [
        (errors.ProviderTimeout, "ai_timeout"),
        (errors.ProviderRateLimited, "ai_rate_limited"),
        (errors.ProviderUnavailable, "ai_provider_unavailable"),
        (errors.ProviderOutputInvalid, "ai_output_invalid"),
        (errors.ProviderMisconfigured, "ai_provider_misconfigured"),
        (errors.ProviderInputRejected, "ai_input_rejected"),
        (errors.ProviderError, "ai_provider_error"),
    ],
)
async def test_fail_with_simulates_each_typed_failure_for_tests(cls, code):
    for failing in (cls, cls()):
        provider = MockProvider(fail_with=failing)
        with pytest.raises(cls) as info:
            await provider.analyse_text(text_input("anything"), timeout_seconds=1)
        assert info.value.app_code == code


def test_there_is_no_public_way_to_trigger_failures():
    import inspect

    from app.core.config import Settings

    assert "fail" not in " ".join(Settings.model_fields)
    assert "fail_with" in inspect.signature(MockProvider.__init__).parameters


# ---- expected outputs after post-processing (these values are published in the catalogue) -----


def expected(fixture_id: str):
    fixture = next(f for f in load_fixtures() if f.id == fixture_id)
    return analyse(MockProvider(), fixture.samples[0])


def test_urgent_electricity_bill_499():
    result, status = expected("urgent_electricity_bill_499")
    assert status == AnalysisStatus.COMPLETED
    assert result.requested_amount.amount == Decimal("499.00")
    assert result.requested_amount_grounding == Grounding.GROUNDED
    assert result.amount_ambiguity is False and result.urgency_indicators


def test_multiple_unambiguous_amounts_have_requested_500():
    result, _ = expected("multiple_amounts_unambiguous")
    assert [str(a.amount) for a in result.amounts] == ["1500.00", "1000.00", "500.00"]
    assert result.requested_amount.amount == Decimal("500.00") and result.amount_ambiguity is False


def test_multiple_ambiguous_amounts_have_no_requested_amount():
    result, _ = expected("multiple_amounts_ambiguous")
    assert result.requested_amount is None and result.amount_ambiguity is True
    assert AmbiguityIndicator.AMOUNT_AMBIGUOUS in result.ambiguity_indicators


def test_words_only_amount_is_requested_but_not_checkable():
    result, _ = expected("words_only_amount")
    assert result.requested_amount.amount == Decimal("500.00")
    assert result.requested_amount_grounding == Grounding.NOT_CHECKABLE


def test_missing_amount_is_not_ambiguous_but_is_noted():
    result, _ = expected("missing_amount")
    assert result.requested_amount is None and result.amount_ambiguity is False
    assert "The requested amount is not stated." in result.missing_information


def test_hindi_and_hinglish_languages():
    assert expected("hindi_financial")[0].detected_language.value == "hi"
    assert expected("hinglish_financial")[0].detected_language.value == "hinglish"
    assert expected("hindi_financial")[0].requested_amount.amount == Decimal("1200.00")


def test_suspicious_fixture_keeps_only_the_documented_synthetic_handle():
    result, _ = expected("suspicious_account_verification")
    assert result.claimed_recipient.handle == "kyc-update@upi"
    assert result.financial_intent.value == "credential_or_otp_request"


def test_not_financial_and_ambiguous_fixtures():
    nf, status = expected("not_financial")
    assert status == AnalysisStatus.COMPLETED and nf.financial_intent.value == "not_financial"
    amb, _ = expected("ambiguous_message")
    assert amb.financial_intent.value == "cannot_determine" and amb.amounts == []


def test_every_fixture_passes_through_postprocessing_without_changes_to_amounts():
    for fixture in load_fixtures():
        for sample in fixture.samples:
            result, _ = analyse(MockProvider(), sample)
            assert len(result.amounts) == len(fixture.extraction.amounts)
            assert all(a.grounding != Grounding.NOT_GROUNDED for a in result.amounts)
            assert AmbiguityIndicator.REQUESTED_AMOUNT_UNGROUNDED not in result.ambiguity_indicators


def test_no_fixture_claims_safety_or_verification():
    forbidden = re.compile(r"\b(is safe|are safe|verified|guaranteed|legitimate|trusted sender)\b")
    for fixture in load_fixtures():
        ex = fixture.extraction
        text = " ".join([ex.explanation, *ex.suggested_next_steps, *ex.inferred_concerns]).lower()
        assert not forbidden.search(text), fixture.id


def test_synthetic_handles_in_fixtures_are_documented():
    from app.core.redaction import synthetic_handles

    for fixture in load_fixtures():
        handle = fixture.extraction.claimed_recipient_handle
        if handle:
            assert handle.lower() in synthetic_handles()


def test_every_fixture_sample_is_published_in_the_catalogue():
    text = CATALOGUE.read_text(encoding="utf-8")
    for fixture in load_fixtures():
        if fixture.id == UNMATCHED_ID:
            assert "unmatched" in text.lower()
        for sample in fixture.samples:
            assert sample in text, f"{fixture.id} sample missing from the catalogue"
        assert f"`{fixture.id}`" in text
