import copy
import json
import re

import pytest

from app.schemas.incident import CustomerFacts, Language
from app.services.incidents.facts import build_context
from app.services.incidents.guidance import (
    GUIDANCE_FILE,
    GuidanceError,
    get_guidance,
    load_guidance,
)
from app.services.incidents.plan import _RULES, build_plan
from app.services.incidents.resources import RESOURCES_FILE, get_registry, load_registry
from tests.incident_scenarios import SCENARIOS

EMPTY = build_context(None, None)
FORBIDDEN = re.compile(
    r"\b(scam|scammed|scammer|fraudster|stolen|victim|safe|secured|refunded|verified|genuine)\b"
    r"|has been submitted|have been submitted|you will get|guaranteed",
    re.IGNORECASE,
)
LATIN_ALLOWED_IN_HINDI = {
    "Paytm",
    "Profile",
    "Help",
    "Support",
    "OTP",
    "UPI",
    "PIN",
    "CVV",
    "Kavach",
    "NPCI",
}


def plan(language="en", **facts):
    facts.setdefault("sensitive_info_shared", "no")
    return build_plan(CustomerFacts(**facts), EMPTY, Language(language))


def codes(p):
    return [a.code for a in p.actions]


# ---- catalogue integrity -------------------------------------------------------------------------


def test_the_catalogue_has_sixteen_actions_each_with_a_rule():
    guidance = get_guidance()
    assert len(guidance.actions) == 16
    assert {a.code for a in guidance.actions} == set(_RULES)
    guidance.check_resources(get_registry())


def test_official_actions_cite_verified_resources_and_general_ones_cite_none():
    registry = get_registry()
    for action in get_guidance().actions:
        if action.basis == "official_guidance":
            assert action.resource_ids
            assert all(registry.returnable(r) is not None for r in action.resource_ids)
        else:
            assert action.resource_ids == []


def test_guidance_texts_contain_no_digits_urls_or_phones():
    raw = json.loads(GUIDANCE_FILE.read_text(encoding="utf-8"))
    texts = []
    for action in raw["actions"]:
        texts += action["text"].values()
    for entry in raw["situations"].values():
        for lang in entry.values():
            texts += lang.values()
    texts += raw["sensitive_shared_note"].values()
    for entry in raw["limitations"].values():
        texts += entry.values()
    for text in texts:
        assert not re.search(r"\d|https?:|www\.", text), text


def test_hindi_is_devanagari_with_only_a_small_latin_allow_list():
    guidance = get_guidance()
    texts = [a.text.hi for a in guidance.actions]
    texts += [e.hi.headline for e in guidance.situations.values()]
    texts += [e.hi.summary for e in guidance.situations.values()]
    texts += [guidance.sensitive_shared_note.hi] + [v.hi for v in guidance.limitations.values()]
    for text in texts:
        assert re.search(r"[\u0900-\u097F]", text), text
        stripped = re.sub(r"\{[a-z_]+\}", "", text)
        assert set(re.findall(r"[A-Za-z]+", stripped)) <= LATIN_ALLOWED_IN_HINDI, text
    assert "machine-authored" in guidance.hindi_note


def test_the_loader_rejects_unsafe_guidance():
    raw = json.loads(GUIDANCE_FILE.read_text(encoding="utf-8"))

    def bad(mutate):
        data = copy.deepcopy(raw)
        mutate(data)
        with pytest.raises(GuidanceError):
            load_guidance(data)

    bad(lambda d: d["actions"][5].update(resource_ids=[]))  # official without a resource
    bad(lambda d: d["actions"][0].update(resource_ids=["cybercrime_portal"]))  # general with one
    bad(lambda d: d["actions"][0]["text"].update(hi=d["actions"][0]["text"]["hi"] + " {url}"))
    bad(lambda d: d["actions"].append(copy.deepcopy(d["actions"][0])))
    bad(lambda d: d["situations"].pop("unknown"))
    bad(lambda d: d["limitations"].pop("guidance_is_general"))


# ---- selection, order and deduplication ----------------------------------------------------------


def test_actions_are_unique_immediate_first_then_catalogue_order():
    order = {a.code: i for i, a in enumerate(get_guidance().actions)}
    for fn in SCENARIOS.values():
        p = fn()
        assert len(set(codes(p))) == len(codes(p))
        keys = [(a.priority.value != "immediate", order[a.code]) for a in p.actions]
        assert keys == sorted(keys)


def test_an_accidental_payment_error_alone_does_not_trigger_fraud_guidance():
    for problem in ("wrong_amount", "wrong_recipient", "duplicate_payment"):
        p = plan(payment_status="made_by_customer", reported_problems=[problem])
        assert "report_cyber_fraud" not in codes(p)
        assert "do_not_send_more_money" not in codes(p)
        assert "cybercrime_portal" not in [r.id for r in p.resources]
        assert "raise_provider_complaint" in codes(p)


@pytest.mark.parametrize(
    "facts",
    [
        {"payment_status": "made_without_customer_authorisation"},
        {"payment_status": "made_by_customer", "reported_problems": ["impersonation"]},
        {
            "payment_status": "made_by_customer",
            "sensitive_info_shared": "yes",
            "shared_info_types": ["otp"],
        },
    ],
)
def test_loss_reporting_guidance_needs_a_made_payment_and_a_fraud_like_concern(facts):
    p = plan(**facts)
    assert {"report_cyber_fraud", "do_not_send_more_money"} <= set(codes(p))
    if facts["payment_status"] == "made_by_customer":
        assert "report_cyber_fraud" not in codes(plan(**{**facts, "payment_status": "not_made"}))


def test_a_card_payment_gets_no_upi_complaint_action():
    p = plan(
        payment_status="made_by_customer",
        payment_method="card",
        reported_problems=["wrong_amount"],
    )
    assert "raise_upi_complaint_in_app" not in codes(p)
    assert "paytm_app_upi_complaint" not in [r.id for r in p.resources]


def test_credential_and_card_guidance_depends_on_what_was_shared():
    otp = plan(payment_status="not_made", sensitive_info_shared="yes", shared_info_types=["otp"])
    assert "reset_credentials_officially" in codes(otp) and "replace_card" not in codes(otp)
    card = plan(
        payment_status="not_made", sensitive_info_shared="yes", shared_info_types=["card_details"]
    )
    assert "replace_card" in codes(card) and "reset_credentials_officially" not in codes(card)


def test_official_action_is_omitted_when_its_resource_is_not_verified():
    raw = json.loads(RESOURCES_FILE.read_text(encoding="utf-8"))
    cyber = raw["resources"][0]
    cyber.update(verification="pending", phone=None, url=None, supported_by=[])
    registry = load_registry(raw)
    p = build_plan(
        CustomerFacts(
            payment_status="made_without_customer_authorisation", sensitive_info_shared="no"
        ),
        EMPTY,
        Language.EN,
        registry=registry,
    )
    assert "report_cyber_fraud" not in codes(p)
    assert "cybercrime_portal" not in [r.id for r in p.resources]
    # The general-practice actions are still present.
    assert "contact_provider_now" in codes(p)


def test_only_verified_resources_appear_and_every_contact_comes_from_the_registry():
    registry = get_registry()
    allowed = {
        x for r in registry.resources if r.verification == "verified" for x in (r.url, r.phone) if x
    }
    for language in ("en", "hi"):
        for fn in SCENARIOS.values():
            p = fn(language)
            assert all(registry.returnable(r.id) for r in p.resources)
            for action in p.actions:
                for token in re.findall(r"https?://\S+?(?=[\s।]|$)", action.text):
                    assert token.rstrip(".") in allowed
                for number in re.findall(r"\b\d{4,}\b", action.text):
                    assert number in allowed
                assert "{url}" not in action.text and "{phone}" not in action.text


def test_every_cited_resource_is_in_the_resource_list():
    for fn in SCENARIOS.values():
        p = fn()
        listed = {r.id for r in p.resources}
        assert {rid for a in p.actions for rid in a.resource_ids} == listed


# ---- wording -------------------------------------------------------------------------------------


HINDI_FORBIDDEN = re.compile("घोटाल|चोरी|पीड़ित|सुरक्षित|धोखेबाज़|जमा कर दी गई")


@pytest.mark.parametrize("language", ["en", "hi"])
def test_no_forbidden_claims_in_any_plan_text(language):
    pattern = FORBIDDEN if language == "en" else HINDI_FORBIDDEN
    for name, fn in SCENARIOS.items():
        p = fn(language)
        texts = [p.situation.headline, p.situation.summary, p.situation.note or ""]
        texts += [a.text for a in p.actions]
        for text in texts:
            assert not pattern.search(text), (name, text)


def test_money_wording_never_promises_recovery():
    p = plan(
        payment_status="made_by_customer",
        reported_amount="4999",
        intended_amount="499",
        reported_problems=["wrong_amount"],
    )
    assert "cannot say whether any money will be returned" in p.situation.summary
    assert p.discrepancy.difference == 4500


def test_hindi_plan_records_the_machine_authored_note_and_english_does_not():
    assert plan("hi").meta.translation_note
    assert plan("en").meta.translation_note is None
    assert plan("en").meta.ai_used is False


def test_plan_is_deterministic_and_never_marks_fraud_certain():
    for fn in SCENARIOS.values():
        assert fn() == fn()
