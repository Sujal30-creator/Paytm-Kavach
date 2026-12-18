"""Phase 3 API: protection plan, incidents, drafts and lifecycle (mock AI and memory storage)."""

import asyncio
import re
from uuid import uuid4

import pytest

from app.ai.errors import ProviderUnavailable
from app.ai.mock.provider import MockProvider
from app.repositories.base import RepositoryUnavailable
from app.repositories.memory import InMemoryRepository
from tests.conftest import SESSION_A, SESSION_B, session_headers
from tests.incident_api_helpers import (
    AI,
    INCIDENTS,
    PLAN,
    SENTINEL,
    TEMPLATE,
    Clock,
    CountingProvider,
    analysis_and_assessment,
    api,
    build_app,
    create_body,
    create_incident,
    draft_url,
    facts_body,
)

A = session_headers(SESSION_A)
B = session_headers(SESSION_B)
NOT_FOUND = {"incident_not_found"}


def codes(plan):
    return [a["code"] for a in plan["actions"]]


# ---- A. protection plans ------------------------------------------------------------------------


async def test_unpaid_discrepancy_plan_has_no_loss_and_no_fraud_class(make_settings):
    app = build_app(make_settings)
    async with api(app) as c:
        analysis_id, assessment_id = await analysis_and_assessment(c)
        r = await c.post(
            PLAN,
            json={
                "analysis_id": analysis_id,
                "assessment_id": assessment_id,
                "payment_status": "not_made",
                "sensitive_info_shared": "no",
            },
            headers=A,
        )
    plan = r.json()
    assert r.status_code == 200
    assert plan["situation"]["key"] == "not_made_with_proposal"
    assert "₹4,999" in plan["situation"]["summary"] and "₹499" in plan["situation"]["summary"]
    assert plan["classification"]["concerns"] == [] and plan["discrepancy"] is None
    assert "report_cyber_fraud" not in codes(plan)
    assert plan["meta"]["ai_used"] is False
    assert plan["context"]["assessment_available"] is True


@pytest.mark.parametrize(
    ("body", "primary", "expected_action"),
    [
        (
            {
                "payment_status": "made_by_customer",
                "sensitive_info_shared": "no",
                "reported_amount": "4999.00",
                "intended_amount": "499.00",
            },
            "incorrect_amount",
            "raise_provider_complaint",
        ),
        (
            {
                "payment_status": "not_made",
                "sensitive_info_shared": "yes",
                "shared_info_types": ["otp"],
            },
            "sensitive_information_shared",
            "reset_credentials_officially",
        ),
        (
            {
                "payment_status": "made_without_customer_authorisation",
                "sensitive_info_shared": "no",
                "reported_problems": ["unrecognised_transaction"],
            },
            "unauthorised_transaction",
            "report_cyber_fraud",
        ),
        (
            {
                "payment_status": "not_made",
                "sensitive_info_shared": "no",
                "reported_problems": ["suspicious_request"],
            },
            "suspicious_payment_request",
            "report_suspicious_message",
        ),
        (
            {
                "payment_status": "made_without_customer_authorisation",
                "sensitive_info_shared": "yes",
                "shared_info_types": ["upi_pin"],
                "reported_problems": ["unrecognised_transaction", "suspicious_request"],
            },
            "sensitive_information_shared",
            "do_not_send_more_money",
        ),
        ({}, "other", "provide_more_details"),
    ],
)
async def test_plans_for_each_customer_situation(make_settings, body, primary, expected_action):
    async with api(build_app(make_settings)) as c:
        r = await c.post(PLAN, json=body, headers=A)
    plan = r.json()
    assert r.status_code == 200 and plan["classification"]["primary_category"] == primary
    assert expected_action in codes(plan)


async def test_multiple_concerns_are_preserved_and_actions_are_not_repeated(make_settings):
    body = {
        "payment_status": "made_without_customer_authorisation",
        "sensitive_info_shared": "yes",
        "shared_info_types": ["otp"],
        "reported_problems": ["unrecognised_transaction", "suspicious_request"],
    }
    async with api(build_app(make_settings)) as c:
        plan = (await c.post(PLAN, json=body, headers=A)).json()
    extra = {x["category"] for x in plan["classification"]["additional_concerns"]}
    assert extra == {"unauthorised_transaction", "suspicious_payment_request"}
    assert len(codes(plan)) == len(set(codes(plan)))


async def test_insufficient_information_asks_first(make_settings):
    async with api(build_app(make_settings)) as c:
        plan = (await c.post(PLAN, json={}, headers=A)).json()
    assert plan["needs_more_information"] == ["payment_status", "sensitive_info_shared"]
    assert plan["classification"]["other_reason"] == "insufficient_information"


async def test_english_and_hindi_plans_have_the_same_structure_and_numbers(make_settings):
    async with api(build_app(make_settings)) as c:
        en = (await c.post(PLAN, json=facts_body(language="en"), headers=A)).json()
        hi = (await c.post(PLAN, json=facts_body(language="hi"), headers=A)).json()
    assert codes(en) == codes(hi) and en["situation"]["key"] == hi["situation"]["key"]
    assert re.findall(r"₹[\d,]+", en["situation"]["summary"]) == re.findall(
        r"₹[\d,]+", hi["situation"]["summary"]
    )
    assert re.search(r"[\u0900-\u097F]", hi["situation"]["headline"])
    assert hi["meta"]["translation_note"]


async def test_plan_stores_nothing_and_never_calls_ai(make_settings):
    provider = CountingProvider()
    app = build_app(make_settings, provider=provider)
    async with api(app) as c:
        await c.post(PLAN, json=facts_body(), headers=A)
    assert provider.draft_calls == 0 and provider.analysis_calls == 0
    assert len(app.state.container.incident_repository) == 0


# ---- B. creation and retrieval ------------------------------------------------------------------


async def test_a_standalone_incident_is_created_with_a_location_and_a_demo_reference(
    make_settings,
):
    async with api(build_app(make_settings)) as c:
        r = await c.post(INCIDENTS, json=create_body(), headers=A)
        created = r.json()
        fetched = await c.get(r.headers["Location"], headers=A)
    assert r.status_code == 201 and r.headers["Location"] == f"{INCIDENTS}/{created['incident_id']}"
    assert re.fullmatch(r"KVC-DEMO-[A-Z2-7]{8}", created["demo_reference"])
    assert fetched.status_code == 200 and fetched.json()["incident_id"] == created["incident_id"]
    assert created["status"] == "guidance_available" and created["revision"] == 1
    assert created["source"] == {
        "source_state": "not_linked",
        "source_available": False,
        "source_expires_at": None,
    }
    assert created["meta"]["complaint_submitted"] is False and created["meta"]["demo_only"] is True
    assert created["meta"]["payment_executed"] is False
    assert [e["code"] for e in created["timeline"]] == ["incident_created"]


async def test_the_reported_discrepancy_and_provenance(make_settings):
    async with api(build_app(make_settings)) as c:
        created = await create_incident(c)
    plan = created["plan"]
    assert plan["discrepancy"] == {
        "difference": "4500.00",
        "direction": "over",
        "basis": "customer_reported",
        "currency": "INR",
    }
    assert created["intended_amount_provenance"] == "customer_entered"
    assert created["facts"]["reported_amount"] == "4999.00"


async def test_a_linked_incident_takes_its_prefill_provenance_and_the_source_expiry(make_settings):
    clock = Clock()
    app = build_app(make_settings, clock=clock)
    async with api(app) as c:
        analysis_id, assessment_id = await analysis_and_assessment(c)
        clock.advance(hours=2)
        created = await create_incident(
            c, analysis_id=analysis_id, assessment_id=assessment_id, intended_amount="499.00"
        )
    assert created["intended_amount_provenance"] == "prefilled_from_assessment"
    assert created["source"]["source_state"] == "available"
    # expires with the source (T0 + 24h), not 24h after the incident (T0 + 26h)
    assert created["expires_at"] == created["source"]["source_expires_at"]
    assert created["expires_at"].startswith("2026-12-16T10:00:00")
    assert created["plan"]["context"]["proposed_amount"]["amount"] == "4999.00"
    assert created["facts"]["reported_amount"] == "4999.00"  # only because the customer said so


async def test_a_proposed_payment_never_becomes_a_reported_payment(make_settings):
    async with api(build_app(make_settings)) as c:
        analysis_id, assessment_id = await analysis_and_assessment(c)
        created = await create_incident(
            c,
            analysis_id=analysis_id,
            assessment_id=assessment_id,
            payment_status="not_made",
            reported_amount=None,
            reported_problems=["suspicious_request"],
            primary_category="suspicious_payment_request",
        )
    assert created["facts"]["reported_amount"] is None
    assert created["plan"]["discrepancy"] is None
    assert created["plan"]["situation"]["key"] == "not_made_with_proposal"


async def test_mismatched_missing_expired_and_foreign_sources_are_rejected(make_settings):
    clock = Clock()
    app = build_app(make_settings, clock=clock)
    async with api(app) as c:
        a1, s1 = await analysis_and_assessment(c)
        a2, _ = await analysis_and_assessment(c)
        mismatch = await c.post(
            INCIDENTS, json=create_body(analysis_id=a2, assessment_id=s1), headers=A
        )
        foreign = await c.post(INCIDENTS, json=create_body(analysis_id=a1), headers=B)
        unknown = await c.post(INCIDENTS, json=create_body(analysis_id=str(uuid4())), headers=A)
        orphan = await c.post(INCIDENTS, json=create_body(assessment_id=s1), headers=A)
        clock.advance(hours=25)
        expired = await c.post(INCIDENTS, json=create_body(analysis_id=a1), headers=A)
    assert mismatch.status_code == 422
    assert mismatch.json()["error"]["details"]["fields"][0]["reason"].startswith("assessment_does")
    assert foreign.status_code == unknown.status_code == expired.status_code == 404
    assert foreign.json()["error"]["code"] == "analysis_not_found"
    assert foreign.json()["error"]["message"] == unknown.json()["error"]["message"]
    assert orphan.status_code == 422  # an assessment needs its analysis


@pytest.mark.parametrize(
    "override",
    [
        {"customer_confirmed": False},
        {"customer_confirmed": None},
        {"payment_status": None},
        {"primary_category": None},
        {"sensitive_info_shared": None},
        {"reported_amount": 4999.0},
        {"reported_amount": "4999.001"},
        {"payment_status": "not_made"},  # an amount needs a made payment
        {"incident_date": "2999-01-01"},
        {"incident_date": "2020-01-01"},
        {"unknown_field": "x"},
        {"timeline": []},
        {"id": "00000000-0000-0000-0000-000000000000"},
    ],
)
async def test_invalid_incident_bodies_are_rejected_with_the_standard_envelope(
    make_settings, override
):
    async with api(build_app(make_settings)) as c:
        r = await c.post(INCIDENTS, json=create_body(**override), headers=A)
    assert r.status_code == 422 and r.json()["error"]["code"] == "validation_error"
    assert set(r.json()["error"]) == {"code", "message", "details", "request_id"}


async def test_the_demo_reference_is_not_a_credential(make_settings):
    async with api(build_app(make_settings)) as c:
        created = await create_incident(c)
        by_reference = await c.get(f"{INCIDENTS}/{created['demo_reference']}", headers=A)
    assert by_reference.status_code == 422  # not an incident id


async def test_the_description_is_redacted_before_storage_and_never_echoed_raw(
    make_settings, scan_log_text
):
    app = build_app(make_settings)
    description = f"{SENTINEL}: my OTP is 482913 and the card 4111 1111 1111 1111"
    async with api(app) as c:
        created = await create_incident(c, description=description)
    stored = created["facts"]["description"]
    assert "482913" not in stored and "4111" not in stored
    assert created["warnings"] == ["sensitive_value_removed"]
    repo = app.state.container.incident_repository
    record = next(iter(repo._records.values()))
    assert "482913" not in record.facts.model_dump_json()
    assert "482913" not in scan_log_text() and SENTINEL not in scan_log_text()


async def test_no_ai_is_called_by_create_get_or_patch(make_settings):
    provider = CountingProvider()
    async with api(build_app(make_settings, provider=provider)) as c:
        created = await create_incident(c)
        url = f"{INCIDENTS}/{created['incident_id']}"
        await c.get(url, headers=A)
        await c.patch(
            url,
            json={
                "action": "update_facts",
                "customer_confirmed": True,
                "facts": facts_body(payment_method="card"),
            },
            headers=A,
        )
        await c.patch(url, json={"action": "close"}, headers=A)
    assert provider.draft_calls == 0 and provider.analysis_calls == 0


# ---- C. complaint generation --------------------------------------------------------------------


async def test_template_draft_is_labelled_deterministic_and_needs_no_consent(make_settings):
    provider = CountingProvider()
    async with api(build_app(make_settings, provider=provider)) as c:
        created = await create_incident(c)
        r = await c.post(draft_url(created["incident_id"]), json=TEMPLATE, headers=A)
    body = r.json()
    assert r.status_code == 200 and body["draft_state"] == "current"
    generation = body["draft"]["generation"]
    assert (generation["mode"], generation["execution"], generation["ai_used"]) == (
        "template",
        "template",
        False,
    )
    assert provider.draft_calls == 0 and body["ai_drafts"] == {
        "used": 0,
        "limit": 3,
        "remaining": 3,
    }
    assert body["status"] == "draft_prepared"
    assert [e["code"] for e in body["timeline"]] == ["incident_created", "draft_generated"]
    assert body["timeline"][-1]["mode"] == "template"


async def test_mock_ai_draft_preserves_the_financial_facts_and_counts_one_allowance(
    make_settings,
):
    async with api(build_app(make_settings)) as c:
        created = await create_incident(c)
        template = (
            await c.post(draft_url(created["incident_id"]), json=TEMPLATE, headers=A)
        ).json()
        ai = (await c.post(draft_url(created["incident_id"]), json=AI, headers=A)).json()
    assert ai["draft"]["generation"]["execution"] == "mock"
    assert ai["draft"]["generation"]["provider"] == "mock"
    assert ai["ai_drafts"]["used"] == 1 and ai["ai_drafts"]["remaining"] == 2
    d = ai["draft"]["discrepancy"]
    assert (d["intended_amount"], d["reported_amount"], d["difference"]) == (
        "499.00",
        "4999.00",
        "4500.00",
    )
    assert ai["draft"]["facts_digest"] == template["draft"]["facts_digest"]
    assert "₹4,500" in ai["draft"]["copy_text"]
    assert [e["code"] for e in ai["timeline"]][-1] == "draft_generated"


async def test_hindi_ai_draft_with_consent_keeps_the_same_numbers(make_settings):
    async with api(build_app(make_settings)) as c:
        created = await create_incident(c)
        en = (await c.post(draft_url(created["incident_id"]), json=AI, headers=A)).json()
        hi = (
            await c.post(
                draft_url(created["incident_id"]), json={**AI, "language": "hi"}, headers=A
            )
        ).json()
    assert re.search(r"[\u0900-\u097F]", hi["draft"]["subject"])
    amounts = lambda text: re.findall(r"₹\d(?:[\d,]*\d)?", text)  # noqa: E731
    assert amounts(en["draft"]["copy_text"]) == amounts(hi["draft"]["copy_text"])
    assert hi["draft"]["language"] == "hi"


@pytest.mark.parametrize(
    "body",
    [
        {"mode": "ai", "language": "en"},
        {"mode": "ai", "language": "en", "consent_external_ai": False},
        {"mode": "ai", "language": "en", "consent_external_ai": "yes"},
        {"mode": "robot", "language": "en"},
        {"mode": "template", "language": "fr"},
        {"mode": "template", "language": "en", "description": "x"},
    ],
)
async def test_ai_drafts_need_explicit_consent_and_valid_options(make_settings, body):
    provider = CountingProvider()
    async with api(build_app(make_settings, provider=provider)) as c:
        created = await create_incident(c)
        r = await c.post(draft_url(created["incident_id"]), json=body, headers=A)
    assert r.status_code == 422 and r.json()["error"]["code"] == "validation_error"
    assert provider.draft_calls == 0


async def test_the_three_draft_cap_is_enforced_before_the_provider_and_templates_still_work(
    make_settings,
):
    provider = CountingProvider()
    async with api(build_app(make_settings, provider=provider)) as c:
        created = await create_incident(c)
        url = draft_url(created["incident_id"])
        statuses = [(await c.post(url, json=AI, headers=A)).status_code for _ in range(4)]
        blocked = await c.post(url, json=AI, headers=A)
        template = await c.post(url, json=TEMPLATE, headers=A)
        edit = await c.patch(
            f"{INCIDENTS}/{created['incident_id']}",
            json={
                "action": "update_facts",
                "customer_confirmed": True,
                "facts": facts_body(payment_method="card"),
            },
            headers=A,
        )
        after_edit = await c.post(url, json=AI, headers=A)
    assert statuses == [200, 200, 200, 409]
    assert blocked.json()["error"]["code"] == "draft_limit_reached"
    assert provider.draft_calls == 3
    assert template.status_code == 200 and template.json()["ai_drafts"]["used"] == 3
    assert edit.json()["ai_drafts"]["used"] == 3  # an edit never resets the allowance
    assert after_edit.status_code == 409 and provider.draft_calls == 3


async def test_concurrent_requests_cannot_spend_more_than_the_allowance(make_settings):
    provider = CountingProvider()
    async with api(build_app(make_settings, provider=provider)) as c:
        created = await create_incident(c)
        results = await asyncio.gather(
            *(c.post(draft_url(created["incident_id"]), json=AI, headers=A) for _ in range(8))
        )
        final = (await c.get(f"{INCIDENTS}/{created['incident_id']}", headers=A)).json()
    assert sorted(r.status_code for r in results) == [200] * 3 + [409] * 5
    assert provider.draft_calls == 3 and final["ai_drafts"]["used"] == 3


async def test_a_provider_failure_keeps_everything_and_never_falls_back(make_settings):
    provider = CountingProvider()
    app = build_app(make_settings, provider=provider)
    async with api(app) as c:
        created = await create_incident(c)
        url = draft_url(created["incident_id"])
        good = (await c.post(url, json=TEMPLATE, headers=A)).json()
        provider._fail_with = ProviderUnavailable
        failed = await c.post(url, json=AI, headers=A)
        after = (await c.get(f"{INCIDENTS}/{created['incident_id']}", headers=A)).json()
    assert failed.status_code == 503 and failed.json()["error"]["code"] == "ai_provider_unavailable"
    assert after["draft"] == good["draft"]  # the earlier draft is unchanged
    assert [e["code"] for e in after["timeline"]] == ["incident_created", "draft_generated"]
    assert after["plan"] == good["plan"] and after["status"] == "draft_prepared"
    assert after["draft"]["generation"]["mode"] == "template"  # no silent substitution


async def test_the_description_never_reaches_the_provider(make_settings):
    provider = CountingProvider()
    async with api(build_app(make_settings, provider=provider)) as c:
        created = await create_incident(c, description=f"{SENTINEL} paid to Mr Sharma 9876543210")
        r = await c.post(draft_url(created["incident_id"]), json=AI, headers=A)
    sent = repr(provider.draft_inputs)
    for leaked in (SENTINEL, "Sharma", "9876543210", "4999", "499", "2026"):
        assert leaked not in sent
    assert SENTINEL not in r.json()["draft"]["copy_text"]  # and not in the generated draft


# ---- D. lifecycle -------------------------------------------------------------------------------


async def test_changing_facts_makes_the_draft_stale_and_it_is_not_shown_as_current(make_settings):
    async with api(build_app(make_settings)) as c:
        created = await create_incident(c)
        url = f"{INCIDENTS}/{created['incident_id']}"
        await c.post(draft_url(created["incident_id"]), json=TEMPLATE, headers=A)
        updated = await c.patch(
            url,
            json={
                "action": "update_facts",
                "customer_confirmed": True,
                "facts": facts_body(reported_amount="5999.00"),
            },
            headers=A,
        )
        fetched = (await c.get(url, headers=A)).json()
        review = await c.patch(url, json={"action": "mark_reviewed"}, headers=A)
    body = updated.json()
    assert updated.status_code == 200 and body["draft_state"] == "stale" and body["draft"] is None
    assert body["stale_draft_notice"] and body["status"] == "guidance_available"
    assert body["plan"]["discrepancy"]["difference"] == "5500.00"
    assert fetched["draft_state"] == "stale" and fetched["draft"] is None
    assert review.status_code == 409 and review.json()["error"]["code"] == "invalid_transition"
    assert [e["code"] for e in body["timeline"]] == [
        "incident_created",
        "draft_generated",
        "facts_updated",
    ]


async def test_an_irrelevant_edit_keeps_the_draft_current(make_settings):
    async with api(build_app(make_settings)) as c:
        created = await create_incident(c)
        url = f"{INCIDENTS}/{created['incident_id']}"
        draft = (await c.post(draft_url(created["incident_id"]), json=TEMPLATE, headers=A)).json()
        edit = (
            await c.patch(
                url,
                json={
                    "action": "update_facts",
                    "customer_confirmed": True,
                    "facts": facts_body(description="a short note"),
                },
                headers=A,
            )
        ).json()
    assert edit["draft_state"] == "current" and edit["draft"] == draft["draft"]
    assert edit["status"] == "draft_prepared"


async def test_explicit_regeneration_replaces_a_stale_draft_with_one_for_the_new_facts(
    make_settings,
):
    async with api(build_app(make_settings)) as c:
        created = await create_incident(c)
        url = f"{INCIDENTS}/{created['incident_id']}"
        await c.post(draft_url(created["incident_id"]), json=TEMPLATE, headers=A)
        await c.patch(
            url,
            json={
                "action": "update_facts",
                "customer_confirmed": True,
                "facts": facts_body(reported_amount="5999.00"),
            },
            headers=A,
        )
        regenerated = (
            await c.post(draft_url(created["incident_id"]), json=TEMPLATE, headers=A)
        ).json()
    assert regenerated["draft_state"] == "current"
    assert regenerated["draft"]["discrepancy"]["difference"] == "5500.00"
    assert (
        "₹5,999" in regenerated["draft"]["copy_text"]
        and "₹4,999" not in regenerated["draft"]["copy_text"]
    )


async def test_review_external_submission_and_close_follow_the_lifecycle(make_settings):
    clock = Clock()
    async with api(build_app(make_settings, clock=clock)) as c:
        created = await create_incident(c)
        iid = created["incident_id"]
        url = f"{INCIDENTS}/{iid}"
        early = await c.patch(url, json={"action": "mark_reviewed"}, headers=A)  # no draft yet
        clock.advance(minutes=5)
        await c.post(draft_url(iid), json=TEMPLATE, headers=A)
        clock.advance(minutes=5)
        reviewed = (await c.patch(url, json={"action": "mark_reviewed"}, headers=A)).json()
        clock.advance(minutes=5)
        reported = (
            await c.patch(
                url, json={"action": "report_external_submission", "channel": "bank"}, headers=A
            )
        ).json()
        clock.advance(minutes=5)
        redraft = (await c.post(draft_url(iid), json=TEMPLATE, headers=A)).json()
        clock.advance(minutes=5)
        closed = (await c.patch(url, json={"action": "close"}, headers=A)).json()
        readable = await c.get(url, headers=A)
    assert early.status_code == 409 and early.json()["error"]["code"] == "invalid_transition"
    assert reviewed["status"] == "customer_reviewed"
    assert reported["status"] == "customer_reported_external_submission"
    assert reported["external_submission"]["verified"] is False
    assert reported["external_submission"]["reported_by"] == "customer"
    assert redraft["status"] == "customer_reported_external_submission"  # keeps its status
    assert closed["status"] == "closed_by_customer" and readable.status_code == 200
    stamps = [e["at"] for e in closed["timeline"]]
    assert stamps == sorted(stamps) and len(set(stamps)) == len(stamps)
    assert [e["code"] for e in closed["timeline"]] == [
        "incident_created",
        "draft_generated",
        "draft_reviewed",
        "external_submission_reported",
        "draft_generated",
        "incident_closed",
    ]
    assert closed["timeline"][0]["at"].startswith("2026-12-15T10:00:00")  # server clock


async def test_a_closed_incident_stays_readable_and_rejects_every_mutation(make_settings):
    provider = CountingProvider()
    async with api(build_app(make_settings, provider=provider)) as c:
        created = await create_incident(c)
        iid = created["incident_id"]
        url = f"{INCIDENTS}/{iid}"
        await c.patch(url, json={"action": "close"}, headers=A)
        attempts = [
            await c.patch(url, json={"action": "close"}, headers=A),
            await c.patch(url, json={"action": "mark_reviewed"}, headers=A),
            await c.patch(
                url, json={"action": "report_external_submission", "channel": "bank"}, headers=A
            ),
            await c.patch(
                url,
                json={"action": "update_facts", "customer_confirmed": True, "facts": facts_body()},
                headers=A,
            ),
            await c.post(draft_url(iid), json=TEMPLATE, headers=A),
            await c.post(draft_url(iid), json=AI, headers=A),
        ]
        readable = await c.get(url, headers=A)
    assert all(
        r.status_code == 409 and r.json()["error"]["code"] == "incident_closed" for r in attempts
    )
    assert readable.status_code == 200 and provider.draft_calls == 0


@pytest.mark.parametrize(
    "action",
    [
        {"action": "delete"},
        {"action": "update_facts", "facts": facts_body()},
        {"action": "update_facts", "customer_confirmed": False, "facts": facts_body()},
        {"action": "report_external_submission", "channel": "carrier_pigeon"},
        {"action": "close", "timeline": []},
        {"action": "mark_reviewed", "status": "customer_reviewed"},
    ],
)
async def test_invalid_patch_bodies_are_rejected(make_settings, action):
    async with api(build_app(make_settings)) as c:
        created = await create_incident(c)
        r = await c.patch(f"{INCIDENTS}/{created['incident_id']}", json=action, headers=A)
    assert r.status_code == 422 and r.json()["error"]["code"] == "validation_error"


async def test_the_revision_limit_bounds_edits_but_close_still_works(make_settings):
    async with api(build_app(make_settings)) as c:
        created = await create_incident(c)
        url = f"{INCIDENTS}/{created['incident_id']}"
        edit = {"action": "update_facts", "customer_confirmed": True, "facts": facts_body()}
        last = None
        for _ in range(60):
            last = await c.patch(url, json=edit, headers=A)
            if last.status_code != 200:
                break
        closed = await c.patch(url, json={"action": "close"}, headers=A)
    assert last.status_code == 409 and last.json()["error"]["code"] == "invalid_transition"
    assert last.json()["error"]["details"]["reason"] == "revision_limit_reached"
    assert closed.status_code == 200 and closed.json()["revision"] == 41


# ---- facts changing while a provider call is in flight -------------------------------------------


class GatedProvider(CountingProvider):
    """Holds the provider call open until the test lets it finish."""

    def __init__(self) -> None:
        super().__init__()
        self.started = asyncio.Event()
        self.release = asyncio.Event()

    async def draft_complaint(self, input, *, timeout_seconds):
        self.started.set()
        await self.release.wait()
        return await super().draft_complaint(input, timeout_seconds=timeout_seconds)


async def _in_flight(make_settings, interfere):
    provider = GatedProvider()
    clock = Clock()
    async with api(build_app(make_settings, provider=provider, clock=clock)) as c:
        created = await create_incident(c)
        iid = created["incident_id"]
        task = asyncio.create_task(c.post(draft_url(iid), json=AI, headers=A))
        await provider.started.wait()
        await interfere(c, iid, clock)
        provider.release.set()
        response = await task
        final = await c.get(f"{INCIDENTS}/{iid}", headers=A)
    return response, final, provider


async def test_a_draft_finished_after_the_facts_changed_is_discarded_not_attached(make_settings):
    async def edit(c, iid, clock):
        r = await c.patch(
            f"{INCIDENTS}/{iid}",
            json={
                "action": "update_facts",
                "customer_confirmed": True,
                "facts": facts_body(reported_amount="5999.00"),
            },
            headers=A,
        )
        assert r.status_code == 200

    response, final, provider = await _in_flight(make_settings, edit)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "invalid_transition"
    assert response.json()["error"]["details"]["reason"] == "facts_changed_during_generation"
    body = final.json()
    assert body["draft_state"] == "none" and body["draft"] is None
    assert provider.draft_calls == 1  # no second, automatic provider call
    assert body["ai_drafts"]["used"] == 1  # the admitted operation stays counted


async def test_a_draft_finished_after_closure_or_expiry_is_discarded(make_settings):
    async def close(c, iid, clock):
        await c.patch(f"{INCIDENTS}/{iid}", json={"action": "close"}, headers=A)

    closed_response, closed_final, _ = await _in_flight(make_settings, close)
    assert closed_response.status_code == 409
    assert closed_response.json()["error"]["code"] == "incident_closed"
    assert closed_final.json()["draft"] is None

    async def expire(c, iid, clock):
        clock.advance(hours=25)

    expired_response, expired_final, _ = await _in_flight(make_settings, expire)
    assert expired_response.status_code == 404
    assert expired_response.json()["error"]["code"] == "incident_not_found"
    assert expired_final.status_code == 404


async def test_a_concurrent_unrelated_change_does_not_lose_the_draft_or_call_ai_again(
    make_settings,
):
    async def review_nothing(c, iid, clock):
        await c.patch(
            f"{INCIDENTS}/{iid}",
            json={"action": "report_external_submission", "channel": "bank"},
            headers=A,
        )

    response, final, provider = await _in_flight(make_settings, review_nothing)
    assert response.status_code == 200 and provider.draft_calls == 1
    assert final.json()["draft_state"] == "current"
    assert final.json()["status"] == "customer_reported_external_submission"


# ---- E. security, limits and failures ------------------------------------------------------------


ENDPOINTS = [
    ("post", PLAN, {}),
    ("post", INCIDENTS, create_body()),
    ("get", f"{INCIDENTS}/{uuid4()}", None),
    ("post", f"{INCIDENTS}/{uuid4()}/draft", TEMPLATE),
    ("patch", f"{INCIDENTS}/{uuid4()}", {"action": "close"}),
]


@pytest.mark.parametrize(("method", "url", "body"), ENDPOINTS)
@pytest.mark.parametrize("header", [None, "", "not-a-uuid", "3f2b6c1e8f1a4d0e9a526a0c0d6f2b11"])
async def test_every_endpoint_requires_a_valid_session_header(
    make_settings, method, url, body, header
):
    headers = {} if header is None else {"X-Demo-Session-Id": header}
    async with api(build_app(make_settings)) as c:
        r = await getattr(c, method)(
            url, headers=headers, **({} if body is None else {"json": body})
        )
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_session"


async def test_another_session_gets_the_same_404_as_a_missing_incident(make_settings):
    async with api(build_app(make_settings)) as c:
        created = await create_incident(c)
        iid = created["incident_id"]
        missing = str(uuid4())
        responses = {
            "get": (
                await c.get(f"{INCIDENTS}/{iid}", headers=B),
                await c.get(f"{INCIDENTS}/{missing}", headers=B),
            ),
            "patch": (
                await c.patch(f"{INCIDENTS}/{iid}", json={"action": "close"}, headers=B),
                await c.patch(f"{INCIDENTS}/{missing}", json={"action": "close"}, headers=B),
            ),
            "draft": (
                await c.post(draft_url(iid), json=TEMPLATE, headers=B),
                await c.post(draft_url(missing), json=AI, headers=B),
            ),
        }
        still_open = await c.get(f"{INCIDENTS}/{iid}", headers=A)
    for foreign, absent in responses.values():
        assert foreign.status_code == absent.status_code == 404
        assert foreign.json()["error"]["code"] == "incident_not_found"
        assert foreign.json()["error"]["message"] == absent.json()["error"]["message"]
        assert foreign.json()["error"]["details"] == absent.json()["error"]["details"]
    assert still_open.json()["status"] == "guidance_available"


async def test_an_incident_expires_with_its_ttl_and_returns_incident_not_found(make_settings):
    clock = Clock()
    async with api(build_app(make_settings, clock=clock)) as c:
        created = await create_incident(c)
        iid = created["incident_id"]
        clock.advance(hours=23, minutes=59)
        alive = await c.get(f"{INCIDENTS}/{iid}", headers=A)
        clock.advance(minutes=2)
        gone = await c.get(f"{INCIDENTS}/{iid}", headers=A)
        gone_patch = await c.patch(f"{INCIDENTS}/{iid}", json={"action": "close"}, headers=A)
    assert alive.status_code == 200 and gone.status_code == gone_patch.status_code == 404
    assert gone.json()["error"]["code"] == "incident_not_found"


async def test_an_incident_ends_when_its_source_expires_and_exposes_nothing_of_it(make_settings):
    clock = Clock()
    async with api(build_app(make_settings, clock=clock)) as c:
        analysis_id, _ = await analysis_and_assessment(c)
        clock.advance(hours=20)
        created = await create_incident(c, analysis_id=analysis_id)
        iid = created["incident_id"]
        clock.advance(hours=4, minutes=1)  # past the source's expiry (T0 + 24h)
        gone = await c.get(f"{INCIDENTS}/{iid}", headers=A)
    assert created["expires_at"].startswith("2026-12-16T10:00:00")
    assert gone.status_code == 404 and gone.json()["error"]["code"] == "incident_not_found"
    assert "analysis_id" not in gone.text and "499" not in gone.text


async def test_a_source_removed_early_is_reported_and_the_incident_keeps_working(make_settings):
    app = build_app(make_settings, repository=InMemoryRepository(max_records=1))
    async with api(app) as c:
        analysis_id, _ = await analysis_and_assessment(c)
        created = await create_incident(c, analysis_id=analysis_id)
        await analysis_and_assessment(c)  # the full store evicts the first analysis
        url = f"{INCIDENTS}/{created['incident_id']}"
        fetched = (await c.get(url, headers=A)).json()
        edited = await c.patch(
            url,
            json={
                "action": "update_facts",
                "customer_confirmed": True,
                "facts": facts_body(analysis_id=analysis_id, payment_method="card"),
            },
            headers=A,
        )
        relinked = await c.patch(
            url,
            json={
                "action": "update_facts",
                "customer_confirmed": True,
                "facts": facts_body(analysis_id=str(uuid4())),
            },
            headers=A,
        )
    assert fetched["source"]["source_state"] == "removed_early"
    assert fetched["source"]["source_available"] is False
    assert edited.status_code == 200 and edited.json()["facts"]["payment_method"] == "card"
    assert relinked.status_code == 404  # a different reference is validated strictly


@pytest.mark.parametrize(
    ("method", "url", "body"),
    [
        ("post", PLAN, {"payment_status": "unknown", "pad": "x" * 17000}),
        ("post", INCIDENTS, {"pad": "x" * 17000}),
        ("post", f"{INCIDENTS}/{uuid4()}/draft", {"pad": "x" * 17000}),
        ("patch", f"{INCIDENTS}/{uuid4()}", {"action": "close", "pad": "x" * 17000}),
    ],
)
async def test_the_16_kib_body_limit_applies_to_the_four_json_routes(
    make_settings, method, url, body
):
    async with api(build_app(make_settings)) as c:
        r = await getattr(c, method)(url, json=body, headers=A)
    assert r.status_code == 413 and r.json()["error"]["code"] == "payload_too_large"


async def test_cors_allows_patch_and_the_session_header(make_settings):
    app = build_app(make_settings, settings={"cors_origins": ["http://localhost:3000"]})
    async with api(app) as c:
        r = await c.options(
            f"{INCIDENTS}/{uuid4()}",
            headers={
                "Origin": "http://localhost:3000",
                "Access-Control-Request-Method": "PATCH",
                "Access-Control-Request-Headers": "content-type,x-demo-session-id",
            },
        )
    assert r.status_code == 200
    methods = r.headers["access-control-allow-methods"]
    assert "PATCH" in methods and "DELETE" not in methods and "PUT" not in methods
    assert r.headers["access-control-allow-origin"] == "http://localhost:3000"


async def test_no_secret_or_description_appears_in_any_log_line(
    make_settings, raw_log_text, scan_log_text
):
    async with api(build_app(make_settings)) as c:
        created = await create_incident(c, description=f"{SENTINEL} OTP 482913 pin 4455")
        iid = created["incident_id"]
        await c.post(draft_url(iid), json=TEMPLATE, headers=A)
        await c.post(draft_url(iid), json=AI, headers=A)
        await c.get(f"{INCIDENTS}/{iid}", headers=A)
        await c.patch(f"{INCIDENTS}/{iid}", json={"action": "close"}, headers=A)
    logged = scan_log_text()  # well-formed timestamps, ids and durations cannot collide
    for leaked in (
        SENTINEL,
        "482913",
        "4455",
        "4999",
        "499.00",
        SESSION_A,
        created["demo_reference"],
    ):
        assert leaked not in logged, leaked
    assert "incident.created" in logged and iid in raw_log_text()


class FailingRepository:
    """An incident repository whose storage is down."""

    durability = "durable"

    def __getattr__(self, name):
        async def down(*args, **kwargs):
            raise RepositoryUnavailable()

        return down


async def test_storage_failures_become_database_unavailable(make_settings):
    app = build_app(make_settings, incident_repository=FailingRepository())
    iid = str(uuid4())
    async with api(app) as c:
        responses = [
            await c.post(INCIDENTS, json=create_body(), headers=A),
            await c.get(f"{INCIDENTS}/{iid}", headers=A),
            await c.patch(f"{INCIDENTS}/{iid}", json={"action": "close"}, headers=A),
            await c.post(draft_url(iid), json=TEMPLATE, headers=A),
            await c.post(draft_url(iid), json=AI, headers=A),
        ]
    assert all(r.status_code == 503 for r in responses)
    assert {r.json()["error"]["code"] for r in responses} == {"database_unavailable"}


async def test_a_failing_analysis_store_is_database_unavailable_for_plan_and_create(make_settings):
    class Down:
        durability = "durable"

        async def get(self, *a, **k):
            raise RepositoryUnavailable()

        async def ping(self):
            return False

    app = build_app(make_settings, repository=Down())
    async with api(app) as c:
        plan = await c.post(PLAN, json={"analysis_id": str(uuid4())}, headers=A)
        create = await c.post(INCIDENTS, json=create_body(analysis_id=str(uuid4())), headers=A)
    assert plan.status_code == create.status_code == 503


async def test_openapi_lists_the_five_phase3_endpoints_and_nineteen_in_total(make_settings):
    from tests.api.operations_contract import ALL_OPERATIONS

    app = build_app(make_settings)
    schema = app.openapi()
    operations = {
        (method.upper(), path) for path, item in schema["paths"].items() for method in item
    }
    prefix = "/api/v1"
    assert {
        ("POST", f"{prefix}/protection/plan"),
        ("POST", f"{prefix}/incidents"),
        ("GET", f"{prefix}/incidents/{{incident_id}}"),
        ("POST", f"{prefix}/incidents/{{incident_id}}/draft"),
        ("PATCH", f"{prefix}/incidents/{{incident_id}}"),
    } <= operations
    assert len(operations) == 19
    assert operations == ALL_OPERATIONS
    text = str(schema["paths"])
    assert "Demo only" in text and "nothing is submitted" in text.lower()
    assert "IncidentResponse" in schema["components"]["schemas"]


async def test_the_mock_provider_is_the_default_and_response_is_labelled_mock(make_settings):
    async with api(build_app(make_settings, provider=MockProvider())) as c:
        created = await create_incident(c)
        draft = (await c.post(draft_url(created["incident_id"]), json=AI, headers=A)).json()
    assert draft["draft"]["generation"]["execution"] == "mock"
    assert draft["meta"]["persistence"] == "ephemeral"
