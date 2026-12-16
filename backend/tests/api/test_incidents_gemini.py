"""Complaint drafting in Gemini mode with a fake SDK client (no network, no live call)."""

import asyncio

from google.genai import errors as genai_errors

from tests.conftest import SESSION_A, session_headers
from tests.incident_api_helpers import (
    AI,
    INCIDENTS,
    SENTINEL,
    TEMPLATE,
    api,
    create_incident,
    draft_url,
    gemini_app,
    narrative,
)

A = session_headers(SESSION_A)


def server_error(code=503, status="UNAVAILABLE"):
    cls = genai_errors.ServerError if code >= 500 else genai_errors.ClientError
    return cls(code, {"error": {"code": code, "status": status, "message": "m"}})


async def fetch(c, iid):
    return (await c.get(f"{INCIDENTS}/{iid}", headers=A)).json()


async def test_a_live_draft_is_labelled_live_and_the_prompt_holds_no_customer_data(
    make_settings, monkeypatch
):
    app, client = gemini_app(make_settings, monkeypatch, narrative())
    async with api(app) as c:
        created = await create_incident(
            c, description=f"{SENTINEL} Mr Sharma 9876543210", incident_date="2026-12-14"
        )
        r = await c.post(draft_url(created["incident_id"]), json=AI, headers=A)
    body = r.json()
    generation = body["draft"]["generation"]
    assert r.status_code == 200 and generation["execution"] == "live"
    assert generation["provider"] == "gemini" and generation["consent_external_ai"] is True
    assert generation["model"] == "synthetic-model" and generation["prompt_version"] == "v1"
    assert body["draft"]["discrepancy"]["difference"] == "4500.00"
    assert "Gemini" in body["draft"]["generation_notice"]
    prompt = " ".join(client.calls[0]["contents"])
    for leaked in (SENTINEL, "Sharma", "9876543210", "4999", "499", "2026-12-14", "upi", "₹"):
        assert leaked not in prompt, leaked
    assert len(client.calls) == 1  # one request: the retry budget was wrapped once


async def test_an_invalid_provider_response_is_never_stored_and_uses_one_retry(
    make_settings, monkeypatch
):
    bad = narrative(summary="I have already contacted my bank and they refused assistance.")
    app, client = gemini_app(make_settings, monkeypatch, bad, bad)
    async with api(app) as c:
        created = await create_incident(c)
        iid = created["incident_id"]
        r = await c.post(draft_url(iid), json=AI, headers=A)
        after = await fetch(c, iid)
        template = await c.post(draft_url(iid), json=TEMPLATE, headers=A)  # explicit choice
    assert r.status_code == 502 and r.json()["error"]["code"] == "ai_output_invalid"
    assert len(client.calls) == 2  # the first try and the single invalid-output retry
    assert after["draft"] is None and after["draft_state"] == "none"
    assert [e["code"] for e in after["timeline"]] == ["incident_created"]
    assert after["plan"]["actions"]  # guidance stays available
    assert after["ai_drafts"]["used"] == 1
    assert (
        template.status_code == 200 and template.json()["draft"]["generation"]["mode"] == "template"
    )


async def test_one_invalid_response_then_a_valid_one_is_accepted(make_settings, monkeypatch):
    bad = narrative(summary="Please pay Rs. 5000 now.")
    app, client = gemini_app(make_settings, monkeypatch, bad, narrative())
    async with api(app) as c:
        created = await create_incident(c)
        r = await c.post(draft_url(created["incident_id"]), json=AI, headers=A)
    assert r.status_code == 200 and len(client.calls) == 2
    assert r.json()["ai_drafts"]["used"] == 1  # one admitted operation, not one per attempt


async def test_provider_outages_return_the_typed_error_and_keep_the_incident(
    make_settings, monkeypatch
):
    app, client = gemini_app(
        make_settings, monkeypatch, server_error(), server_error(), server_error(), server_error()
    )
    async with api(app) as c:
        created = await create_incident(c)
        iid = created["incident_id"]
        first = await c.post(draft_url(iid), json=AI, headers=A)
        after = await fetch(c, iid)
    assert first.status_code == 503 and first.json()["error"]["code"] == "ai_provider_unavailable"
    assert after["draft"] is None and after["status"] == "guidance_available"
    assert after["plan"] == created["plan"]
    assert [e["code"] for e in after["timeline"]] == ["incident_created"]


async def test_a_misconfigured_provider_does_not_use_up_the_allowance(make_settings, monkeypatch):
    app, _ = gemini_app(make_settings, monkeypatch, server_error(403, "PERMISSION_DENIED"))
    async with api(app) as c:
        created = await create_incident(c)
        r = await c.post(draft_url(created["incident_id"]), json=AI, headers=A)
        after = await fetch(c, created["incident_id"])
    assert r.status_code == 503 and r.json()["error"]["code"] == "ai_provider_misconfigured"
    assert after["ai_drafts"]["used"] == 0


async def test_concurrent_live_requests_never_call_gemini_past_the_allowance(
    make_settings, monkeypatch
):
    app, client = gemini_app(make_settings, monkeypatch, narrative(), narrative(), narrative())
    app.state.container.settings = app.state.container.settings.model_copy(
        update={"ai_max_concurrency": 16}
    )
    from app.core.limits import ConcurrencyGuard, LiveAdmission, SlidingWindowRateLimiter

    app.state.container.admission = LiveAdmission(SlidingWindowRateLimiter(0), ConcurrencyGuard(16))
    async with api(app) as c:
        created = await create_incident(c)
        results = await asyncio.gather(
            *(c.post(draft_url(created["incident_id"]), json=AI, headers=A) for _ in range(7))
        )
    assert sorted(r.status_code for r in results) == [200] * 3 + [409] * 4
    assert len(client.calls) == 3


async def test_admission_rejections_do_not_use_the_incident_allowance(make_settings, monkeypatch):
    gate = asyncio.Event()
    started = asyncio.Event()

    async def hold():
        started.set()
        await gate.wait()
        return narrative()

    app, client = gemini_app(make_settings, monkeypatch, hold)
    from app.core.limits import ConcurrencyGuard, LiveAdmission, SlidingWindowRateLimiter

    app.state.container.admission = LiveAdmission(SlidingWindowRateLimiter(0), ConcurrencyGuard(1))
    async with api(app) as c:
        created = await create_incident(c)
        iid = created["incident_id"]
        first = asyncio.create_task(c.post(draft_url(iid), json=AI, headers=A))
        await started.wait()
        busy = await c.post(draft_url(iid), json=AI, headers=A)
        gate.set()
        done = await first
        final = await fetch(c, iid)
    assert busy.status_code == 503 and busy.json()["error"]["code"] == "service_busy"
    assert done.status_code == 200 and final["ai_drafts"]["used"] == 1
    assert len(client.calls) == 1


async def test_the_rate_limit_applies_before_the_allowance_is_taken(make_settings, monkeypatch):
    app, client = gemini_app(make_settings, monkeypatch, narrative(), narrative())
    from app.core.limits import ConcurrencyGuard, LiveAdmission, SlidingWindowRateLimiter

    app.state.container.admission = LiveAdmission(SlidingWindowRateLimiter(1), ConcurrencyGuard(4))
    async with api(app) as c:
        created = await create_incident(c)
        iid = created["incident_id"]
        first = await c.post(draft_url(iid), json=AI, headers=A)
        limited = await c.post(draft_url(iid), json=AI, headers=A)
        final = await fetch(c, iid)
    assert first.status_code == 200
    assert limited.status_code == 429 and limited.json()["error"]["code"] == "rate_limit_exceeded"
    assert final["ai_drafts"]["used"] == 1 and len(client.calls) == 1


async def test_protection_guidance_and_template_drafts_work_while_ai_is_down(
    make_settings, monkeypatch
):
    app, client = gemini_app(make_settings, monkeypatch, *[server_error()] * 4)
    async with api(app) as c:
        created = await create_incident(c)
        iid = created["incident_id"]
        await c.post(draft_url(iid), json=AI, headers=A)
        plan = await c.post(
            "/api/v1/protection/plan", json={"payment_status": "not_made"}, headers=A
        )
        template = await c.post(draft_url(iid), json=TEMPLATE, headers=A)
        final = await fetch(c, iid)
    assert plan.status_code == 200 and plan.json()["actions"]
    assert template.status_code == 200 and final["draft_state"] == "current"
    assert final["draft"]["generation"]["execution"] == "template"
    assert final["ai_drafts"]["used"] == 1 and len(client.calls) == 2
