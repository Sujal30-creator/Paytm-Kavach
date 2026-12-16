"""Task 12: the twelve financial-correctness and customer-confirmation regressions, end to end.

Each test is one numbered scenario of the Milestone 3.5 brief. Synthetic data only, mock AI.
"""

import asyncio
import re
from decimal import Decimal

from app.ai.errors import ProviderUnavailable
from tests.conftest import SESSION_A, SESSION_B, session_headers
from tests.image_helpers import fixture_bytes
from tests.incident_api_helpers import (
    AI,
    INCIDENTS,
    PLAN,
    TEMPLATE,
    Clock,
    CountingProvider,
    analysis_and_assessment,
    api,
    build_app,
    create_incident,
    draft_url,
    facts_body,
)

A, B = session_headers(SESSION_A), session_headers(SESSION_B)
CLAIMS = re.compile(
    r"\b(lost|loss|stolen|transferred|deducted|debited|refund(ed)?|reimburs\w*|recovered|"
    r"scam(med)?|fraudster|submitted to|investigation)\b",
    re.IGNORECASE,
)


def visible_text(plan: dict) -> str:
    parts = [
        plan["situation"]["headline"],
        plan["situation"]["summary"],
        plan["situation"]["note"] or "",
    ]
    parts += [a["text"] for a in plan["actions"]]
    return " ".join(parts)


async def test_01_unpaid_499_vs_4999_implies_no_transfer_loss_or_refund(make_settings):
    async with api(build_app(make_settings)) as c:
        analysis_id, assessment_id = await analysis_and_assessment(c)
        body = {
            "analysis_id": analysis_id,
            "assessment_id": assessment_id,
            "payment_status": "not_made",
            "sensitive_info_shared": "no",
        }
        plan = (await c.post(PLAN, json=body, headers=A)).json()
        hindi = (await c.post(PLAN, json={**body, "language": "hi"}, headers=A)).json()
    assert plan["situation"]["key"] == "not_made_with_proposal"
    assert plan["discrepancy"] is None and plan["classification"]["concerns"] == []
    assert not CLAIMS.search(visible_text(plan))
    assert "You have not paid yet" in plan["situation"]["headline"]
    assert "report_cyber_fraud" not in [a["code"] for a in plan["actions"]]
    assert "raise_provider_complaint" not in [a["code"] for a in plan["actions"]]
    # the 4500 gap exists only as an observation about the proposed payment, not a loss figure
    assert "₹4,500" not in visible_text(plan)
    assert plan["classification"]["observations"][0]["applies_to"] == "proposed_payment_only"
    assert hindi["discrepancy"] is None and re.search(r"[\u0900-\u097F]", visible_text(hindi))


async def test_02_unknown_payment_status_never_infers_a_completed_payment(make_settings):
    async with api(build_app(make_settings)) as c:
        analysis_id, assessment_id = await analysis_and_assessment(c)
        plan = (
            await c.post(
                PLAN,
                json={
                    "analysis_id": analysis_id,
                    "assessment_id": assessment_id,
                    "payment_status": "unknown",
                },
                headers=A,
            )
        ).json()
    assert plan["situation"]["key"] == "unknown"
    assert plan["discrepancy"] is None and plan["context"]["proposed_amount"]["amount"] == "4999.00"
    assert "payment_status" in plan["needs_more_information"]
    assert "prepare_complaint_draft" not in plan["next_steps"]
    text = visible_text(plan)
    assert "₹4,999" not in text and not CLAIMS.search(text)
    codes = [a["code"] for a in plan["actions"]]
    assert not {"report_cyber_fraud", "do_not_send_more_money", "raise_provider_complaint"} & set(
        codes
    )


async def test_03_customer_reported_4999_instead_of_499_is_exactly_4500_in_decimal(make_settings):
    async with api(build_app(make_settings)) as c:
        created = await create_incident(c, reported_amount="4999", intended_amount="499.00")
        draft = (await c.post(draft_url(created["incident_id"]), json=TEMPLATE, headers=A)).json()
    discrepancy = created["plan"]["discrepancy"]
    assert Decimal(discrepancy["difference"]) == Decimal("4500.00")
    assert discrepancy["difference"] == "4500.00" and discrepancy["basis"] == "customer_reported"
    assert Decimal(created["facts"]["reported_amount"]) - Decimal(
        created["facts"]["intended_amount"]
    ) == Decimal("4500")
    assert draft["draft"]["discrepancy"]["difference"] == "4500.00"
    assert isinstance(created["facts"]["reported_amount"], str)  # a string at the API boundary
    assert "₹4,500" in draft["draft"]["copy_text"]


async def test_04_a_screenshot_derived_amount_is_not_a_confirmed_fact(make_settings):
    async with api(build_app(make_settings)) as c:
        upload = await c.post(
            "/api/v1/analysis/image",
            files={"file": ("a.png", fixture_bytes("hi_electricity_1200.png"), "image/png")},
            headers=A,
        )
        analysis_id = upload.json()["analysis_id"]
        plan = (
            await c.post(
                PLAN,
                json={
                    "analysis_id": analysis_id,
                    "payment_status": "made_by_customer",
                    "sensitive_info_shared": "no",
                    "reported_problems": ["wrong_amount"],
                    "reported_amount": "12000.00",
                },
                headers=A,
            )
        ).json()
        created = await create_incident(
            c, analysis_id=analysis_id, reported_amount="12000.00", intended_amount=None
        )
        accepted = await create_incident(
            c, analysis_id=analysis_id, reported_amount="12000.00", intended_amount="1200.00"
        )
        draft = (await c.post(draft_url(accepted["incident_id"]), json=TEMPLATE, headers=A)).json()
    prefill = plan["context"]["prefilled_intended_amount"]
    assert prefill["provenance"] == "prefilled_from_analysis" and prefill["amount"] == "1200.00"
    assert plan["discrepancy"] is None  # a suggestion alone produces no discrepancy
    assert created["facts"]["intended_amount"] is None
    assert created["intended_amount_provenance"] is None
    assert created["plan"]["discrepancy"] is None
    assert "intended_amount" in created["plan"]["needs_more_information"]
    # once the customer submits it, it stays labelled as an unverified reading of the screenshot
    assert accepted["intended_amount_provenance"] == "prefilled_from_analysis"
    row = next(r for r in draft["draft"]["confirmed_details"] if r["code"] == "intended_amount")
    assert "not independently verified" in row["provenance_note"]


async def test_05_changing_the_reported_amount_after_drafting_makes_the_draft_stale(make_settings):
    async with api(build_app(make_settings)) as c:
        iid = (await create_incident(c))["incident_id"]
        await c.post(draft_url(iid), json=TEMPLATE, headers=A)
        edit = (
            await c.patch(
                f"{INCIDENTS}/{iid}",
                json={
                    "action": "update_facts",
                    "customer_confirmed": True,
                    "facts": facts_body(reported_amount="5999.00"),
                },
                headers=A,
            )
        ).json()
        review = await c.patch(f"{INCIDENTS}/{iid}", json={"action": "mark_reviewed"}, headers=A)
    assert edit["draft_state"] == "stale" and edit["draft"] is None
    assert edit["plan"]["discrepancy"]["difference"] == "5500.00"
    assert review.status_code == 409 and review.json()["error"]["code"] == "invalid_transition"


async def test_06_a_description_only_edit_keeps_the_current_draft(make_settings):
    async with api(build_app(make_settings)) as c:
        iid = (await create_incident(c))["incident_id"]
        draft = (await c.post(draft_url(iid), json=TEMPLATE, headers=A)).json()["draft"]
        edit = (
            await c.patch(
                f"{INCIDENTS}/{iid}",
                json={
                    "action": "update_facts",
                    "customer_confirmed": True,
                    "facts": facts_body(description="SENTINEL-NOTE only a note changed"),
                },
                headers=A,
            )
        ).json()
        review = (
            await c.patch(f"{INCIDENTS}/{iid}", json={"action": "mark_reviewed"}, headers=A)
        ).json()
    assert edit["draft_state"] == "current" and edit["draft"] == draft
    assert "SENTINEL-NOTE" not in edit["draft"]["copy_text"]  # excluded from generated copy
    assert review["status"] == "customer_reviewed"


async def test_07_an_external_submission_stays_customer_reported_and_unverified(make_settings):
    async with api(build_app(make_settings)) as c:
        iid = (await create_incident(c))["incident_id"]
        body = (
            await c.patch(
                f"{INCIDENTS}/{iid}",
                json={"action": "report_external_submission", "channel": "bank"},
                headers=A,
            )
        ).json()
    external = body["external_submission"]
    assert external["reported_by"] == "customer" and external["verified"] is False
    assert body["meta"]["complaint_submitted"] is False
    assert "has not verified" in external["note"]
    assert "official complaint number" not in str(body).lower()
    assert body["demo_reference"].startswith("KVC-DEMO-")


async def test_08_a_closed_incident_is_readable_but_immutable(make_settings):
    async with api(build_app(make_settings)) as c:
        iid = (await create_incident(c))["incident_id"]
        await c.patch(f"{INCIDENTS}/{iid}", json={"action": "close"}, headers=A)
        read = await c.get(f"{INCIDENTS}/{iid}", headers=A)
        edits = [
            await c.patch(
                f"{INCIDENTS}/{iid}",
                json={"action": "update_facts", "customer_confirmed": True, "facts": facts_body()},
                headers=A,
            ),
            await c.post(draft_url(iid), json=TEMPLATE, headers=A),
        ]
    assert read.status_code == 200 and read.json()["status"] == "closed_by_customer"
    assert [e.json()["error"]["code"] for e in edits] == ["incident_closed", "incident_closed"]


async def test_09_a_failing_provider_invents_no_complaint_and_never_falls_back(make_settings):
    provider = CountingProvider(fail_with=ProviderUnavailable)
    async with api(build_app(make_settings, provider=provider)) as c:
        iid = (await create_incident(c))["incident_id"]
        failed = await c.post(draft_url(iid), json=AI, headers=A)
        state = (await c.get(f"{INCIDENTS}/{iid}", headers=A)).json()
        explicit = await c.post(draft_url(iid), json=TEMPLATE, headers=A)
    assert failed.status_code == 503 and failed.json()["error"]["code"] == "ai_provider_unavailable"
    assert state["draft"] is None and state["draft_state"] == "none"
    assert [e["code"] for e in state["timeline"]] == ["incident_created"]
    assert state["plan"]["actions"]  # guidance is unaffected
    assert explicit.status_code == 200
    assert explicit.json()["draft"]["generation"]["execution"] == "template"


async def test_10_an_exhausted_allowance_still_allows_template_drafts(make_settings):
    async with api(build_app(make_settings)) as c:
        iid = (await create_incident(c))["incident_id"]
        for _ in range(3):
            assert (await c.post(draft_url(iid), json=AI, headers=A)).status_code == 200
        blocked = await c.post(draft_url(iid), json=AI, headers=A)
        template = await c.post(draft_url(iid), json={**TEMPLATE, "language": "hi"}, headers=A)
    assert blocked.status_code == 409 and blocked.json()["error"]["code"] == "draft_limit_reached"
    assert template.status_code == 200 and template.json()["ai_drafts"]["remaining"] == 0


async def test_11_a_second_session_cannot_read_edit_close_or_draft(make_settings):
    provider = CountingProvider()
    async with api(build_app(make_settings, provider=provider)) as c:
        iid = (await create_incident(c))["incident_id"]
        attempts = [
            await c.get(f"{INCIDENTS}/{iid}", headers=B),
            await c.patch(
                f"{INCIDENTS}/{iid}",
                json={
                    "action": "update_facts",
                    "customer_confirmed": True,
                    "facts": facts_body(reported_amount="1.00"),
                },
                headers=B,
            ),
            await c.patch(f"{INCIDENTS}/{iid}", json={"action": "close"}, headers=B),
            await c.post(draft_url(iid), json=TEMPLATE, headers=B),
            await c.post(draft_url(iid), json=AI, headers=B),
        ]
        intact = (await c.get(f"{INCIDENTS}/{iid}", headers=A)).json()
    assert all(r.status_code == 404 for r in attempts)
    assert {r.json()["error"]["code"] for r in attempts} == {"incident_not_found"}
    assert intact["revision"] == 1 and intact["status"] == "guidance_available"
    assert intact["draft"] is None and provider.draft_calls == 0


class Gated(CountingProvider):
    def __init__(self) -> None:
        super().__init__()
        self.started, self.release = asyncio.Event(), asyncio.Event()

    async def draft_complaint(self, input, *, timeout_seconds):
        self.started.set()
        await self.release.wait()
        return await super().draft_complaint(input, timeout_seconds=timeout_seconds)


async def test_12_a_draft_finished_after_the_facts_changed_does_not_replace_current_data(
    make_settings,
):
    provider = Gated()
    async with api(build_app(make_settings, provider=provider, clock=Clock())) as c:
        iid = (await create_incident(c))["incident_id"]
        pending = asyncio.create_task(c.post(draft_url(iid), json=AI, headers=A))
        await provider.started.wait()
        await c.patch(
            f"{INCIDENTS}/{iid}",
            json={
                "action": "update_facts",
                "customer_confirmed": True,
                "facts": facts_body(reported_amount="5999.00"),
            },
            headers=A,
        )
        provider.release.set()
        late = await pending
        final = (await c.get(f"{INCIDENTS}/{iid}", headers=A)).json()
    assert late.status_code == 409 and late.json()["error"]["code"] == "invalid_transition"
    assert final["draft"] is None and final["facts"]["reported_amount"] == "5999.00"
    assert final["plan"]["discrepancy"]["difference"] == "5500.00"
    assert provider.draft_calls == 1
