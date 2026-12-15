import logging
import re
from decimal import Decimal

import pytest

from app.ai.draft_validation import validate_model_draft
from app.ai.errors import ProviderOutputInvalid, ProviderUnavailable
from app.ai.mock.provider import MockProvider
from app.ai.provider import DraftInput
from app.ai.wire import ModelDraft
from app.schemas.incident import (
    CustomerFacts,
    DraftExecution,
    DraftKind,
    DraftMode,
    Language,
    NeedsInfo,
)
from app.services.incident_drafting import build_draft_input, generate_ai_draft
from app.services.incidents import draft_templates as t
from app.services.incidents.draft import (
    DraftAssemblyError,
    facts_digest,
    is_stale,
    prepare_draft,
    render_narrative_text,
)
from app.services.incidents.facts import build_context
from app.services.incidents.plan import build_plan
from tests.draft_helpers import (
    EMPTY,
    NOW,
    POLICY,
    FastRuntime,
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
from tests.payment_repository_contract import make_assessment
from tests.repository_contract import make_record

EXAMPLES = [
    incorrect_amount(),
    wrong_recipient(),
    suspicious_unpaid(),
    unrecognised(),
    sensitive_shared(),
    sparse(),
    CustomerFacts(),
]


def amounts_in(text):
    return re.findall(r"₹\d(?:[\d,]*\d)?(?:\.\d\d)?", text)


# ---- the template catalogue obeys the same contract as model output ----------------------------


@pytest.mark.parametrize("language", ["en", "hi"])
def test_every_template_narrative_passes_the_model_validator(language):
    for facts in EXAMPLES:
        basis = prepare_draft(facts, EMPTY, Language(language))
        narrative = t.template_narrative(
            basis.kind, basis.classification.primary_category, basis.language, basis.has_discrepancy
        )
        item = build_draft_input(basis, "v1")
        validate_model_draft(ModelDraft(**narrative._asdict()), item)


# ---- Python controls the facts ----------------------------------------------------------------


def test_amounts_discrepancy_and_provenance_equal_the_confirmed_facts():
    draft = template_draft(incorrect_amount())
    assert draft.draft_kind is DraftKind.PAYMENT_COMPLAINT
    rows = {r.code: r for r in draft.confirmed_details}
    assert (
        rows["reported_amount"].amount == Decimal("4999.00")
        and rows["reported_amount"].value == "₹4,999"
    )
    assert (
        rows["intended_amount"].amount == Decimal("499.00")
        and rows["intended_amount"].currency == "INR"
    )
    assert rows["intended_amount"].provenance == "customer_entered"
    assert rows["incident_date"].value == "2026-12-14" and rows["payment_method"].value == "UPI"
    d = draft.discrepancy
    assert (d.difference, d.direction, d.currency, d.basis) == (
        Decimal("4500.00"),
        "over",
        "INR",
        "customer_reported",
    )
    assert "₹4,500" in d.text and "higher" in d.direction_text
    assert amounts_in(draft.copy_text).count("₹4,999") >= 2
    assert "[[" not in draft.copy_text


def test_an_under_payment_and_equal_amounts():
    under = template_draft(incorrect_amount(reported_amount="499", intended_amount="4999"))
    assert under.discrepancy.direction == "under" and "lower" in under.discrepancy.direction_text
    equal = template_draft(incorrect_amount(reported_amount="499", intended_amount="499"))
    assert equal.discrepancy is None and "difference" not in equal.copy_text.lower()


def test_money_precision_is_exact():
    draft = template_draft(incorrect_amount(reported_amount="1250.50", intended_amount="1000"))
    assert draft.discrepancy.difference == Decimal("250.50")
    assert "₹1,250.50" in draft.copy_text and "₹250.50" in draft.copy_text


def test_english_and_hindi_carry_identical_facts():
    en, hi = template_draft(incorrect_amount(), "en"), template_draft(incorrect_amount(), "hi")
    assert amounts_in(en.copy_text) == amounts_in(hi.copy_text)
    assert [(r.code, r.amount, r.provenance) for r in en.confirmed_details] == [
        (r.code, r.amount, r.provenance) for r in hi.confirmed_details
    ]
    assert en.discrepancy.difference == hi.discrepancy.difference
    assert en.facts_digest != hi.facts_digest  # language is part of what a draft depends on
    assert re.search(r"[\u0900-\u097F]", hi.subject) and not re.search(
        r"[\u0900-\u097F]", en.subject
    )
    assert [x.code for x in en.limitations] == [x.code for x in hi.limitations]


def test_a_proposed_payment_is_never_treated_as_a_payment_or_a_loss():
    analysis = make_record()  # a bill of INR 499
    context = build_context(analysis, make_assessment(analysis.id))  # proposed INR 4999
    draft = template_draft(suspicious_unpaid(), "en", context)
    assert draft.draft_kind is DraftKind.REQUEST_ENQUIRY
    assert "4,999" not in draft.copy_text and "₹" not in draft.copy_text
    assert draft.discrepancy is None
    assert not {r.code for r in draft.confirmed_details} & {"reported_amount", "intended_amount"}


def test_prefilled_amount_is_never_called_verified():
    analysis = make_record()
    context = build_context(analysis, make_assessment(analysis.id))
    draft = template_draft(incorrect_amount(intended_amount="499"), "en", context)
    row = next(r for r in draft.confirmed_details if r.code == "intended_amount")
    assert row.provenance == "prefilled_from_assessment"
    assert "not independently verified" in row.provenance_note
    assert "verified by" not in draft.copy_text.lower()


def test_wrong_recipient_invents_no_identity_and_omits_missing_values():
    draft = template_draft(wrong_recipient())
    codes = [r.code for r in draft.confirmed_details]
    assert "intended_amount" not in codes and draft.discrepancy is None
    assert NeedsInfo.INCIDENT_DATE in draft.missing_information
    assert "The date" in draft.missing_information_text
    assert not re.search(r"@|https?:|\b\d{6,}\b", draft.copy_text)


def test_unrecognised_transaction_never_says_the_customer_initiated_it():
    draft = template_draft(unrecognised())
    status = next(r for r in draft.confirmed_details if r.code == "payment_status")
    assert "without my authorisation" in status.value
    text = draft.copy_text.lower()
    assert "i initiated" not in text and "i made" not in text and "i authorised" not in text
    assert "do not recognise" in draft.summary


def test_no_payment_means_no_loss_wording():
    for language in ("en", "hi"):
        draft = template_draft(suspicious_unpaid(), language)
        assert draft.draft_kind is DraftKind.REQUEST_ENQUIRY
        text = draft.copy_text.lower()
        for word in ("lost", "loss", "deducted", "refund", "paid"):
            assert word not in text
    unknown = template_draft(CustomerFacts())
    assert unknown.draft_kind is DraftKind.INCIDENT_SUMMARY
    assert "do not yet know whether a payment was made" in unknown.copy_text
    assert {NeedsInfo.PAYMENT_STATUS, NeedsInfo.SENSITIVE_INFO_SHARED} <= set(
        unknown.missing_information
    )


def test_shared_information_lists_types_only():
    draft = template_draft(sensitive_shared(description="my OTP was 482913 and PIN 1234"))
    row = next(r for r in draft.confirmed_details if r.code == "shared_information")
    assert row.value == "an OTP, card details"
    assert "482913" not in draft.copy_text and "1234" not in draft.copy_text
    assert any("Do not write the secret itself" in x for x in draft.evidence_checklist)


def test_the_customer_description_is_omitted_and_no_reference_is_invented():
    facts = incorrect_amount(
        description="Ref TXN99887766 paid to SENTINEL-NAME <b>x</b> [link](http://x)"
    )
    draft = template_draft(facts)
    dump = draft.model_dump_json()
    for leaked in ("TXN99887766", "SENTINEL-NAME", "<b>", "http://x"):
        assert leaked not in dump
    assert "complaint number" in draft.limitations[2].text.lower()
    assert not re.search(r"\b[A-Z]{2,}\d{4,}\b", draft.copy_text)
    assert "<" not in draft.copy_text and "](" not in draft.copy_text


def test_limitations_and_notice_never_claim_submission():
    draft = template_draft(incorrect_amount())
    assert {x.code for x in draft.limitations} == {
        "draft_for_your_review",
        "not_submitted",
        "no_complaint_number",
        "not_legal_or_financial_advice",
    }
    assert "has not been sent to anyone" in draft.review_notice
    assert "not an official acknowledgement" in draft.review_notice


def test_rendering_is_plain_substitution_only():
    from app.schemas.incident import Placeholder

    values = {Placeholder.REPORTED_AMOUNT: "₹10"}
    assert render_narrative_text("Please use [[reported_amount]].", values) == "Please use ₹10."
    for bad in ("[[incident_date]]", "[[reported_amount.real]]", "[[x]]", "[[ reported_amount ]]"):
        with pytest.raises(DraftAssemblyError):
            render_narrative_text(bad, values)
    with pytest.raises(DraftAssemblyError):
        render_narrative_text("]] stray", values)


# ---- digest and staleness ---------------------------------------------------------------------


def digest(facts, language="en", context=EMPTY):
    return facts_digest(prepare_draft(facts, context, Language(language)))


def test_equivalent_facts_give_the_same_digest():
    a = incorrect_amount(reported_amount="4999", intended_amount="499")
    b = incorrect_amount(reported_amount="4999.00", intended_amount="499.000")
    assert digest(a) == digest(b) and len(digest(a)) == 64


def test_relevant_changes_change_the_digest_and_irrelevant_ones_do_not():
    base = incorrect_amount()
    assert digest(base) != digest(incorrect_amount(reported_amount="5000"))
    assert digest(base) != digest(incorrect_amount(intended_amount="500"))
    assert digest(base) != digest(incorrect_amount(incident_date="2026-12-13"))
    assert digest(base) != digest(incorrect_amount(payment_method="card"))
    assert digest(base) != digest(incorrect_amount(sensitive_info_shared="yes"))
    assert digest(base) != digest(
        incorrect_amount(
            payment_status="made_without_customer_authorisation",
            reported_problems=[],
            intended_amount=None,
        )
    )
    assert digest(base) != digest(incorrect_amount(primary_category="duplicate_payment"))
    assert digest(base, "en") != digest(base, "hi")
    # irrelevant: the free-text description, language preference of the request, ids
    assert digest(base) == digest(incorrect_amount(description="anything at all"))
    assert digest(base) == digest(incorrect_amount(language="hi"))


def test_the_digest_does_not_contain_raw_text():
    draft = template_draft(incorrect_amount(description="SENTINEL-DESCRIPTION"))
    assert "SENTINEL" not in draft.facts_digest and re.fullmatch(
        r"[0-9a-f]{64}", draft.facts_digest
    )


def test_a_stored_draft_is_detected_as_stale_after_a_relevant_change():
    facts = incorrect_amount()
    draft = template_draft(facts)
    assert not is_stale(draft, facts, EMPTY)
    assert not is_stale(draft, incorrect_amount(description="new note"), EMPTY)
    assert is_stale(draft, incorrect_amount(reported_amount="5000"), EMPTY)
    assert is_stale(
        draft,
        incorrect_amount(
            payment_status="made_without_customer_authorisation",
            reported_problems=[],
            intended_amount=None,
        ),
        EMPTY,
    )


# ---- modes, labels, consent and no silent fallback -----------------------------------------------


def test_template_mode_is_labelled_truthfully_and_needs_nothing():
    generation = template_draft(incorrect_amount()).generation
    assert (generation.mode, generation.execution, generation.ai_used) == (
        DraftMode.TEMPLATE,
        DraftExecution.TEMPLATE,
        False,
    )
    assert generation.provider is None and generation.model is None
    assert generation.template_version == t.TEMPLATE_VERSION
    assert "No AI was used" in template_draft(incorrect_amount()).generation_notice


async def test_mock_ai_mode_is_labelled_mock_and_keeps_the_same_facts():
    ai = await mock_ai_draft(incorrect_amount())
    tpl = template_draft(incorrect_amount())
    assert (ai.generation.mode, ai.generation.execution, ai.generation.provider) == (
        DraftMode.AI,
        DraftExecution.MOCK,
        "mock",
    )
    assert ai.generation.ai_used and "mock generator" in ai.generation_notice
    assert ai.confirmed_details == tpl.confirmed_details and ai.discrepancy.difference == Decimal(
        "4500.00"
    )
    assert ai.facts_digest == tpl.facts_digest
    assert ai.summary != tpl.summary


async def test_fake_gemini_mode_is_labelled_live_with_consent_and_keeps_the_facts():
    draft, client = await gemini_ai_draft(incorrect_amount())
    assert draft.generation.execution is DraftExecution.LIVE
    assert draft.generation.provider == "gemini" and draft.generation.consent_external_ai
    assert draft.generation.model == "synthetic-model" and draft.generation.prompt_version == "v1"
    assert "Gemini" in draft.generation_notice and "none of your details" in draft.generation_notice
    assert "₹4,500" in draft.discrepancy.text and len(client.calls) == 1


async def test_a_live_provider_without_consent_is_refused_before_any_call():
    from tests.draft_helpers import fake_gemini

    provider, client = fake_gemini()
    with pytest.raises(ValueError, match="consent"):
        await generate_ai_draft(
            incorrect_amount(),
            EMPTY,
            Language.EN,
            NOW,
            provider=provider,
            prompt_version="v1",
            consent_external_ai=False,
            policy=POLICY,
            runtime=FastRuntime(),
        )
    assert client.calls == []


async def test_the_provider_receives_only_the_allow_listed_input():
    seen: list[DraftInput] = []

    class Spy(MockProvider):
        async def draft_complaint(self, input, *, timeout_seconds):
            seen.append(input)
            return await super().draft_complaint(input, timeout_seconds=timeout_seconds)

    facts = incorrect_amount(description="SENTINEL-DESCRIPTION 482913 user@upi")
    await generate_ai_draft(
        facts,
        EMPTY,
        Language.EN,
        NOW,
        provider=Spy(),
        prompt_version="v1",
        consent_external_ai=False,
        policy=POLICY,
        runtime=FastRuntime(),
    )
    assert len(seen) == 1
    blob = repr(seen[0])
    for leaked in ("4999", "499", "2026", "SENTINEL", "482913", "upi", "₹"):
        assert leaked not in blob.replace("placeholders_available", "")
    assert [p.value for p in seen[0].placeholders_available] == [
        "reported_amount",
        "intended_amount",
        "difference",
        "incident_date",
        "payment_method",
    ]


async def test_an_invalid_model_narrative_is_rejected_not_repaired():
    class Bad(MockProvider):
        async def draft_complaint(self, input, *, timeout_seconds):
            return ModelDraft(
                summary="I am writing about 4999.",
                requested_assistance="Please advise.",
            )

    with pytest.raises(ProviderOutputInvalid):
        await generate_ai_draft(
            incorrect_amount(),
            EMPTY,
            Language.EN,
            NOW,
            provider=Bad(),
            prompt_version="v1",
            consent_external_ai=False,
            policy=POLICY,
            runtime=FastRuntime(),
        )


async def test_provider_failure_raises_and_never_falls_back_to_a_template():
    with pytest.raises(ProviderUnavailable):
        await generate_ai_draft(
            incorrect_amount(),
            EMPTY,
            Language.EN,
            NOW,
            provider=MockProvider(fail_with=ProviderUnavailable),
            prompt_version="v1",
            consent_external_ai=False,
            policy=type(POLICY)(45, 25, 0, 1.0),
            runtime=FastRuntime(),
        )
    # The template stays available as an explicit, separate call.
    assert template_draft(incorrect_amount()).generation.mode is DraftMode.TEMPLATE


def test_protection_guidance_never_depends_on_drafting():
    plan_with = build_plan(incorrect_amount(), EMPTY, Language.EN)
    assert plan_with.meta.ai_used is False
    import ast
    from pathlib import Path

    root = Path(__file__).resolve().parents[2] / "app" / "services" / "incidents"
    for name in ("plan", "classify", "facts", "guidance", "resources"):
        tree = ast.parse((root / f"{name}.py").read_text("utf-8"))
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            for imported in names:
                assert not imported.startswith(("app.ai", "app.services.incident_drafting")), (
                    name,
                    imported,
                )
                assert not imported.endswith(("draft", "draft_templates")), (name, imported)


async def test_template_and_mock_drafting_log_nothing_sensitive(caplog):
    caplog.set_level(logging.DEBUG)
    facts = incorrect_amount(description="SENTINEL-DESCRIPTION 482913")
    template_draft(facts)
    await mock_ai_draft(facts)
    assert (
        "SENTINEL" not in caplog.text and "482913" not in caplog.text and "4999" not in caplog.text
    )


def test_the_assembled_draft_is_plain_text_without_markup():
    for facts in EXAMPLES:
        for language in ("en", "hi"):
            text = template_draft(facts, language).copy_text
            assert not re.search(r"[<>`*#]|\]\(|\[\[", text)
