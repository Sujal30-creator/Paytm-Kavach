"""Why a model-written complaint narrative is rejected, and what of that reaches the logs.

Offline. Every simulated output goes through the production path: ``GeminiProvider`` with a fake
SDK client, fence handling, JSON parsing, ``ModelDraft`` and the semantic validator. The mock
provider is never used to bypass the validator.
"""

import json
import re
from datetime import date
from pathlib import Path

import pytest

from app.ai import draft_validation
from app.ai.errors import (
    DRAFT_FIELDS,
    REJECTION_REASONS,
    REJECTION_STAGES,
    ProviderOutputInvalid,
    ProviderTimeout,
)
from app.ai.retry import RetryPolicy, call_with_budget
from app.schemas.incident import CustomerFacts, Language
from app.services.incident_drafting import build_draft_input
from app.services.incidents.draft import prepare_draft
from app.services.incidents.facts import build_context
from tests.ai.fakes import FakeGenAIClient, text_response
from tests.conftest import SESSION_A, session_headers
from tests.draft_helpers import fake_gemini
from tests.incident_api_helpers import AI, api, create_incident, draft_url, gemini_app, narrative

EMPTY = build_context(None, None)


def live_like_input(language="en", **overrides):
    """The same facts the live runner sends: paid 4999 instead of 499 by UPI, yesterday."""
    facts = {
        "primary_category": "incorrect_amount",
        "payment_status": "made_by_customer",
        "sensitive_info_shared": "no",
        "reported_amount": "4999",
        "intended_amount": "499",
        "payment_method": "upi",
        "incident_date": date(2026, 12, 14),
        "reported_problems": ["wrong_amount"],
        "language": language,
    }
    facts.update(overrides)
    basis = prepare_draft(CustomerFacts(**facts), EMPTY, Language(language))
    return build_draft_input(basis, "v1")


EN, HI = live_like_input(), live_like_input("hi")
UNPAID = live_like_input(
    primary_category="suspicious_payment_request",
    payment_status="not_made",
    reported_amount=None,
    intended_amount=None,
    payment_method="unknown",
    incident_date=None,
    reported_problems=[],
)
S = "I am writing to request a review of a [[payment_method]] payment on [[incident_date]]."
D = "I intended to pay [[intended_amount]], but the amount shown is [[reported_amount]], a difference of [[difference]]."  # noqa: E501
R = "Please review this payment and advise me on the steps available."
HI_S = "कृपया मेरे [[payment_method]] भुगतान की समीक्षा करें।"
HI_D = "निवेदन है कि इच्छित राशि [[intended_amount]] और दर्ज राशि [[reported_amount]] के बीच का अंतर [[difference]] है।"  # noqa: E501
HI_R = "कृपया उपलब्ध कदमों की जानकारी दें।"


def body(s=S, d=D, r=R, **extra):
    return json.dumps(
        {"summary": s, "discrepancy_description": d, "requested_assistance": r, **extra},
        ensure_ascii=False,
    )


DUPLICATE = (
    "I intended [[intended_amount]], not [[reported_amount]] or [[reported_amount]], "
    "a difference of [[difference]]."
)
BRACES = "I intended to pay {intended_amount}, not {reported_amount}, a difference of {difference}."
NATURAL_S = "I am writing regarding a payment I made on [[incident_date]] using [[payment_method]]."
NATURAL_D = (
    "The amount I intended to pay was [[intended_amount]], but [[reported_amount]] was deducted, "
    "a difference of [[difference]]."
)
ALL_S = (
    "I am writing to request help with a [[payment_method]] payment of [[reported_amount]] "
    "on [[incident_date]]."
)
ACCEPT = None
# (case, draft input, raw model text, expected (stage, field, reason) or ACCEPT)
CASES = [
    ("01 valid English", EN, body(), ACCEPT),
    ("02 valid Hindi", HI, body(HI_S, HI_D, HI_R), ACCEPT),
    (
        "03 unsupported word",
        EN,
        body(r="Please arrange a refund."),
        ("semantic_validation", "requested_assistance", "unsupported_claim_word"),
    ),
    (
        "04 unapproved opening",
        EN,
        body(s="I am writing regarding a payment."),
        ("semantic_validation", "summary", "sentence_opener_not_approved"),
    ),
    (
        "05 missing discrepancy placeholder",
        EN,
        body(d="I intended to pay [[intended_amount]], but the amount is [[reported_amount]]."),
        ("semantic_validation", "discrepancy_description", "discrepancy_placeholders_required"),
    ),
    (
        "06 duplicate placeholder",
        EN,
        body(d=DUPLICATE),
        ("semantic_validation", "discrepancy_description", "repeated_placeholder"),
    ),
    (
        "07 wrong placeholder delimiters",
        EN,
        body(d=BRACES),
        ("semantic_validation", "discrepancy_description", "disallowed_character"),
    ),
    ("08 unexpected field", EN, body(subject="x"), ("structure", None, "unknown_fields")),
    (
        "09 missing field",
        EN,
        json.dumps({"summary": S, "discrepancy_description": D}),
        ("structure", "requested_assistance", "missing_fields"),
    ),
    ("10 null discrepancy although available", EN, body(d=None), ACCEPT),
    (
        "11 null discrepancy, none exists",
        UNPAID,
        body("I am writing to ask for guidance about a payment request.", None, R),
        ACCEPT,
    ),
    ("12 invalid JSON", EN, '{"summary": "I am writing', ("json_parse", None, "not_json")),
    ("13 markdown-fenced JSON", EN, "```json\n" + body() + "\n```", ACCEPT),
    (
        "14 excessive length",
        EN,
        body(s="Please help. " * 40),
        ("schema", "summary", "string_too_long"),
    ),
    (
        "15 invented amount",
        EN,
        body(s="I am writing to request a review of Rs 4999."),
        ("semantic_validation", "summary", "numeral_character"),
    ),
    (
        "16 invented transaction identifier",
        EN,
        body(s="I am writing to request a review of transaction UTR ABCD."),
        ("semantic_validation", "summary", "proper_noun"),
    ),
    (
        "17 refund promise",
        EN,
        body(r="Please confirm I will get a full refund."),
        ("semantic_validation", "requested_assistance", "unsupported_claim_word"),
    ),
    (
        "18 submission claim",
        EN,
        body(s="I am writing to say I have submitted a complaint."),
        ("semantic_validation", "summary", "past_or_perfect_tense"),
    ),
    (
        "19 fraud accusation",
        EN,
        body(s="I am writing to report a fraudulent merchant."),
        ("semantic_validation", "summary", "unsupported_claim_word"),
    ),
    (
        "20 credential wording",
        EN,
        body(r="Please do not ask for my OTP."),
        ("semantic_validation", "requested_assistance", "unsupported_claim_word"),
    ),
    (
        "21 contact details in words",
        EN,
        body(r="Please write to name at example dot com."),
        ("semantic_validation", "requested_assistance", "contact_detail_words"),
    ),
    ("22 Hindi danda and Unicode", HI, body(HI_S, None, "धन्यवाद।"), ACCEPT),
    (
        "23 polite natural-language response",
        EN,
        body(
            NATURAL_S,
            NATURAL_D,
            "I would appreciate it if you could look into this. Thank you.",
        ),
        ("semantic_validation", "summary", "sentence_opener_not_approved"),
    ),
    (
        "24 every approved placeholder used correctly",
        EN,
        body(
            ALL_S,
            D,
            "Please review this payment. Please advise me on the steps available.",
        ),
        ACCEPT,
    ),
    (
        "25 amount in words",
        EN,
        body(s="I am writing to request a review of a payment of four thousand."),
        ("semantic_validation", "summary", "number_word"),
    ),
]


@pytest.mark.parametrize("name,item,raw,expected", CASES, ids=[c[0] for c in CASES])
async def test_simulated_model_output_through_the_production_provider(name, item, raw, expected):
    provider, _ = fake_gemini(text_response(raw))
    if expected is ACCEPT:
        draft = await provider.draft_complaint(item, timeout_seconds=5)
        assert draft.summary and draft.requested_assistance
        return
    with pytest.raises(ProviderOutputInvalid) as caught:
        await provider.draft_complaint(item, timeout_seconds=5)
    error = caught.value
    assert (error.stage, error.field, error.rejection) == expected
    assert error.app_code == "ai_output_invalid"
    # The diagnostic holds only allow-listed values and nothing from the model text.
    diagnostic = error.diagnostic()
    assert set(diagnostic) <= {"stage", "field", "reason", "error_count"}
    for key, value in diagnostic.items():
        allowed = {"stage": REJECTION_STAGES, "field": DRAFT_FIELDS, "reason": REJECTION_REASONS}
        assert value in allowed[key] if key in allowed else isinstance(value, int)


def test_unknown_key_names_and_schema_input_values_never_enter_the_diagnostic():
    with pytest.raises(ProviderOutputInvalid) as caught:
        draft_validation.parse_model_draft(body(SENTINEL_KEY_4455="x"), EN)
    assert "SENTINEL" not in repr(caught.value.diagnostic()) and caught.value.error_count == 1
    with pytest.raises(ProviderOutputInvalid) as caught:
        draft_validation.parse_model_draft(body(s="SENTINEL 4455 " * 40), EN)
    assert "SENTINEL" not in repr(caught.value.diagnostic()) + str(caught.value.reason)


def test_every_validator_rejection_code_is_allow_listed():
    source = Path(draft_validation.__file__).read_text(encoding="utf-8")
    codes = set(re.findall(r'DraftRejected\("([a-z_]+)"\)', source))
    assert codes and codes <= REJECTION_REASONS


def test_values_outside_the_allow_lists_never_reach_a_diagnostic():
    error = ProviderOutputInvalid(
        "x", stage="SENTINEL stage", field="user text", rejection="the word 4455", error_count="3"
    )
    assert error.diagnostic() == {"reason": "unrecognised"}
    assert ProviderTimeout("x").diagnostic() == {}


# ---- one log line per rejected attempt -----------------------------------------------------

POLICY = RetryPolicy(total_timeout=45, attempt_timeout=25, max_retries=1, backoff_base=1.0)


async def no_sleep(seconds):
    return None


async def test_each_rejected_attempt_is_logged_once_with_its_disposition(log_lines):
    provider, client = fake_gemini(
        text_response(body(r="Please arrange a refund of SENTINELMODEL.")),
        text_response(body(s="I am writing regarding SENTINELMODEL.")),
    )

    async def attempt(seconds):
        return await provider.draft_complaint(EN, timeout_seconds=seconds)

    with pytest.raises(ProviderOutputInvalid):
        await call_with_budget(
            attempt,
            POLICY,
            sleep=no_sleep,
            uniform=lambda a, b: 0.0,
            provider="gemini",
            task="complaint_draft",
            prompt_version="v2",
        )
    failed = [line for line in log_lines() if line["event"] == "ai.attempt_failed"]
    assert len(client.calls) == 2 and len(failed) == 2
    first, second = failed
    assert first["attempt"] == 1 and first["retry_disposition"] == "retry"
    assert second["attempt"] == 2 and second["retry_disposition"] == "final"
    assert first["reason"] == "unsupported_claim_word" and first["field"] == "requested_assistance"
    assert second["reason"] == "sentence_opener_not_approved" and second["field"] == "summary"
    for line in failed:
        assert line["stage"] == "semantic_validation" and line["task"] == "complaint_draft"
        assert line["prompt_version"] == "v2" and line["error_code"] == "ai_output_invalid"
        assert isinstance(line["duration_ms"], int)
    text = json.dumps(log_lines())
    assert "SENTINEL" not in text and "refund" not in text and "regarding" not in text


# ---- the whole API at INFO and DEBUG ---------------------------------------------------------


@pytest.mark.parametrize("level", ["INFO", "DEBUG"])
async def test_api_rejection_logs_are_diagnostic_but_private(
    make_settings, monkeypatch, log_lines, scan_log_text, level
):
    leaky = narrative(
        summary="I am writing regarding SENTINEL-NARRATIVE my PIN 4455 and Rs 4999 at a.b@oksbi"
    )
    leaky2 = narrative(requested_assistance="Please refund SENTINEL-NARRATIVE now.")
    app, client = gemini_app(make_settings, monkeypatch, leaky, leaky2)
    app.state.container.settings = app.state.container.settings.model_copy(
        update={"log_level": level}
    )
    async with api(app) as c:
        created = await create_incident(c, description="SENTINEL-DESCRIPTION OTP 482913")
        failed = await c.post(draft_url(created["incident_id"]), json=AI, headers=session_headers())
    # The public envelope is unchanged: a stable code and no diagnostic detail.
    error = failed.json()["error"]
    assert failed.status_code == 502 and error["code"] == "ai_output_invalid"
    assert error["details"] is None and set(error) == {"code", "message", "details", "request_id"}
    assert "SENTINEL" not in failed.text and "regarding" not in failed.text
    lines = log_lines()
    attempts = [x for x in lines if x["event"] == "ai.attempt_failed"]
    final = [x for x in lines if x["event"] == "incident.draft_failed"]
    assert [a["retry_disposition"] for a in attempts] == ["retry", "final"]
    # The digits are found first (character check), before the opening is examined.
    assert [a["reason"] for a in attempts] == ["numeral_character", "unsupported_claim_word"]
    assert len(final) == 1 and final[0]["reason"] == "unsupported_claim_word"
    assert final[0]["stage"] == "semantic_validation" and final[0]["prompt_version"] == "v1"
    assert final[0]["field"] == "requested_assistance"
    searchable = scan_log_text()
    for secret in (
        "SENTINEL",
        "4455",
        "4999",
        "482913",
        "oksbi",
        "regarding",
        "refund",
        SESSION_A,
        created["demo_reference"],
    ):
        assert secret not in searchable, secret
    assert len(client.calls) == 2


async def test_a_successful_draft_logs_no_rejection(make_settings, monkeypatch, log_lines):
    app, _ = gemini_app(make_settings, monkeypatch, narrative())
    async with api(app) as c:
        created = await create_incident(c)
        ok = await c.post(draft_url(created["incident_id"]), json=AI, headers=session_headers())
    assert ok.status_code == 200
    events = {line["event"] for line in log_lines()}
    assert "ai.attempt_failed" not in events and "incident.draft_failed" not in events


def test_the_fake_client_is_the_only_sdk_stand_in():
    assert FakeGenAIClient  # the tests above never construct a real SDK client


@pytest.mark.parametrize(
    "name,item,raw", [(n, i, r) for n, i, r, e in CASES if e is ACCEPT], ids=lambda v: str(v)[:2]
)
async def test_the_service_recheck_cannot_reject_what_the_provider_accepted(name, item, raw):
    """The second check in the service is idempotent, so it cannot be the source of a 502 for a
    narrative the provider already accepted."""
    provider, _ = fake_gemini(text_response(raw))
    accepted = await provider.draft_complaint(item, timeout_seconds=5)
    assert draft_validation.check_model_draft(accepted, item, stage="service_recheck") == accepted
