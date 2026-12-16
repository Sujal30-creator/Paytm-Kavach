"""The Phase 3 endpoints on a real local PostgreSQL (mock AI): durability, restart, purge, load."""

import asyncio
from datetime import timedelta

import pytest
from sqlalchemy import text

from app import maintenance
from app.main import create_app
from tests.conftest import SESSION_A, SESSION_B, make_client, session_headers
from tests.incident_api_helpers import (
    AI,
    INCIDENTS,
    TEMPLATE,
    Clock,
    CountingProvider,
    create_incident,
    draft_url,
    facts_body,
)
from tests.incident_journey import run_incident_journey
from tests.incident_repository_contract import make_incident
from tests.repository_contract import T0

pytestmark = pytest.mark.db
A = session_headers(SESSION_A)


def pg_app(db_settings, **kwargs):
    return create_app(db_settings, provider=kwargs.pop("provider", CountingProvider()), **kwargs)


async def test_an_incident_its_draft_and_timeline_survive_an_application_restart(
    migrated, db_settings
):
    first = pg_app(db_settings, clock=Clock())
    async with make_client(first) as c:
        created = await create_incident(c)
        iid = created["incident_id"]
        await c.post(draft_url(iid), json=TEMPLATE, headers=A)
        before = (await c.post(draft_url(iid), json={**AI, "language": "hi"}, headers=A)).json()
        assert before["meta"]["persistence"] == "durable"
    await first.state.container.aclose()
    second = pg_app(db_settings, clock=Clock())  # a "restarted" application on the same database
    async with make_client(second) as c:
        after = (await c.get(f"{INCIDENTS}/{iid}", headers=A)).json()
        other = await c.get(f"{INCIDENTS}/{iid}", headers=session_headers(SESSION_B))
    await second.state.container.aclose()
    for key in (
        "status",
        "revision",
        "facts",
        "plan",
        "draft",
        "timeline",
        "ai_drafts",
        "demo_reference",
    ):
        assert after[key] == before[key], key
    assert after["draft"]["generation"]["execution"] == "mock"
    assert after["draft"]["generation"]["mode"] == "ai"
    assert after["draft"]["discrepancy"]["difference"] == "4500.00"
    assert other.status_code == 404


async def test_the_journey_is_identical_on_memory_and_postgres(
    migrated, db_settings, make_settings
):
    memory_clock, pg_clock = Clock(), Clock()
    memory_app = create_app(make_settings(), provider=CountingProvider(), clock=memory_clock)
    async with make_client(memory_app) as c:
        memory_steps = await run_incident_journey(c, memory_clock)
    pg = pg_app(db_settings, clock=pg_clock)
    async with make_client(pg) as c:
        pg_steps = await run_incident_journey(c, pg_clock)
    await pg.state.container.aclose()
    assert [s[:2] for s in memory_steps] == [s[:2] for s in pg_steps]
    for (label, _, left), (_, _, right) in zip(memory_steps, pg_steps, strict=True):
        if isinstance(left, dict) and "meta" in left and "persistence" in left["meta"]:
            left["meta"].pop("persistence")
            right["meta"].pop("persistence")
        assert left == right, label


async def test_stored_rows_hold_no_raw_description_or_session_id(migrated, db_settings):
    app = pg_app(db_settings, clock=Clock())
    async with make_client(app) as c:
        created = await create_incident(c, description="OTP 482913 SENTINEL-RAW sent to bank")
    await app.state.container.aclose()
    async with migrated.connect() as connection:
        dump = (await connection.execute(text("select t::text from incidents t"))).scalar_one()
    assert "482913" not in dump and SESSION_A not in dump
    assert "482913" not in created["facts"]["description"]


async def test_the_three_draft_cap_holds_under_concurrency_on_postgres(migrated, db_settings):
    provider = CountingProvider()
    app = pg_app(db_settings, provider=provider, clock=Clock())
    async with make_client(app) as c:
        created = await create_incident(c)
        results = await asyncio.gather(
            *(c.post(draft_url(created["incident_id"]), json=AI, headers=A) for _ in range(9))
        )
        final = (await c.get(f"{INCIDENTS}/{created['incident_id']}", headers=A)).json()
    await app.state.container.aclose()
    assert sorted(r.status_code for r in results) == [200] * 3 + [409] * 6
    assert provider.draft_calls == 3 and final["ai_drafts"]["used"] == 3


async def test_concurrent_edits_never_lose_a_change_or_repeat_a_revision(migrated, db_settings):
    app = pg_app(db_settings, clock=Clock())
    async with make_client(app) as c:
        created = await create_incident(c)
        url = f"{INCIDENTS}/{created['incident_id']}"
        edits = [
            c.patch(
                url,
                json={
                    "action": "update_facts",
                    "customer_confirmed": True,
                    "facts": facts_body(payment_method=m),
                },
                headers=A,
            )
            for m in ("upi", "card", "wallet", "net_banking")
        ]
        results = await asyncio.gather(*edits)
        final = (await c.get(url, headers=A)).json()
    await app.state.container.aclose()
    ok = [r for r in results if r.status_code == 200]
    revisions = sorted(r.json()["revision"] for r in ok)
    assert len(ok) >= 1 and revisions == sorted(set(revisions))  # no repeated revision
    assert final["revision"] == 1 + len(ok)
    assert len(final["timeline"]) == 1 + len(ok)  # every accepted edit is recorded exactly once
    assert all(r.status_code in (200, 503) for r in results)


async def test_expiry_during_generation_and_old_rows_return_incident_not_found(
    migrated, db_settings
):
    clock = Clock()
    app = pg_app(db_settings, clock=clock)
    async with make_client(app) as c:
        created = await create_incident(c)
        clock.advance(hours=25)
        gone = await c.get(f"{INCIDENTS}/{created['incident_id']}", headers=A)
        draft = await c.post(draft_url(created["incident_id"]), json=AI, headers=A)
    await app.state.container.aclose()
    assert gone.status_code == draft.status_code == 404
    assert gone.json()["error"]["code"] == "incident_not_found"


async def purge(settings) -> int:
    return await asyncio.to_thread(
        maintenance.main, ["purge-expired"], settings=settings, clock=lambda: T0
    )


async def test_purge_expired_removes_expired_incidents_in_batches_and_keeps_the_rest(
    migrated, incident_repository, db_settings, capsys
):
    old = [make_incident(created_at=T0 - timedelta(hours=48)) for _ in range(7)]
    live = [make_incident(created_at=T0) for _ in range(2)]
    for record in [*old, *live]:
        await incident_repository.add(record)
    settings = db_settings.model_copy(update={"cleanup_batch_size": 3})
    assert await purge(settings) == 0
    out = capsys.readouterr().out.splitlines()
    assert out == ["Deleted 7 expired incident(s).", "Deleted 0 expired analysis record(s)."]
    async with migrated.connect() as connection:
        left = (await connection.execute(text("select count(*) from incidents"))).scalar_one()
    assert left == 2
    assert await purge(settings) == 0
    assert capsys.readouterr().out.splitlines() == ["Deleted 0 expired analysis record(s)."]
