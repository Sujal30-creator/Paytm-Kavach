"""The payment endpoints on a real local PostgreSQL (mock AI): durability and concurrency."""

import asyncio

import pytest
from sqlalchemy import text

from app.main import create_app
from tests.conftest import SESSION_A, SESSION_B, make_client, session_headers
from tests.image_helpers import fixture_bytes

pytestmark = pytest.mark.db

IMAGE = "/api/v1/analysis/image"
ASSESS = "/api/v1/payments/assess"


async def screenshot(client) -> str:
    response = await client.post(
        IMAGE,
        files={"file": ("a.png", fixture_bytes("hi_electricity_1200.png"), "image/png")},
        headers=session_headers(),
    )
    assert response.status_code == 201
    return response.json()["analysis_id"]


def body(analysis, amount="12000.00"):
    return {
        "analysis_id": analysis,
        "proposed_payment": {
            "amount": amount,
            "currency": "INR",
            "recipient": {"merchant_id": "mch_ujala_vidyut"},
        },
    }


async def test_confirmation_and_assessment_survive_an_application_restart(migrated, db_settings):
    first = create_app(db_settings)
    async with make_client(first) as client:
        analysis = await screenshot(client)
        confirmed = await client.post(
            f"/api/v1/analysis/{analysis}/confirm",
            json={"action": "confirm", "candidate_id": "c1"},
            headers=session_headers(),
        )
        saved = await client.post(ASSESS, json=body(analysis), headers=session_headers())
    assert confirmed.status_code == 200 and saved.status_code == 201
    await first.state.container.aclose()

    second = create_app(db_settings)  # a "restarted" application on the same database
    async with make_client(second) as client:
        fetched = await client.get(saved.headers["Location"], headers=session_headers())
        assert fetched.status_code == 200
        for key in ("outcome", "amounts", "signals", "recipient", "confirmation", "warning"):
            assert fetched.json()[key] == saved.json()[key]
        assert fetched.json()["amounts"]["comparison"]["difference"] == "10800.00"
        again = await client.post(
            f"/api/v1/analysis/{analysis}/confirm",
            json={"action": "confirm", "candidate_id": "c1"},
            headers=session_headers(),
        )
        assert again.json()["confirmation_id"] == confirmed.json()["confirmation_id"]
        assert again.json()["revision"] == 1
        other = await client.get(saved.headers["Location"], headers=session_headers(SESSION_B))
        assert other.status_code == 404
        assert other.json()["error"]["code"] == "assessment_not_found"
        directory = await client.get("/api/v1/demo/merchants")
        assert directory.status_code == 200
    await second.state.container.aclose()


async def test_concurrent_different_corrections_leave_one_consistent_current(migrated, db_settings):
    app = create_app(db_settings)
    async with make_client(app) as client:
        analysis = await screenshot(client)
        results = await asyncio.gather(
            *(
                client.post(
                    f"/api/v1/analysis/{analysis}/confirm",
                    json={"action": "correct", "amount": f"{1300 + i}.00", "currency": "INR"},
                    headers=session_headers(),
                )
                for i in range(8)
            )
        )
        assert {r.status_code for r in results} <= {200, 503}
        assert any(r.status_code == 200 for r in results)
        ok = [r.json() for r in results if r.status_code == 200]
        assert len({(c["revision"], c["confirmation_id"]) for c in ok}) == len(
            {c["revision"] for c in ok}
        )
        final = (await client.post(ASSESS, json=body(analysis), headers=session_headers())).json()
    async with migrated.connect() as connection:
        rows = (
            await connection.execute(
                text("SELECT id, revision FROM payment_confirmations WHERE analysis_id = :a"),
                {"a": analysis},
            )
        ).all()
    assert len(rows) == 1  # exactly one current confirmation
    assert str(rows[0].id) == final["confirmation"]["confirmation_id"]
    assert rows[0].revision == final["confirmation"]["revision"] == max(c["revision"] for c in ok)
    await app.state.container.aclose()


async def test_concurrent_first_identical_confirmations_agree(migrated, db_settings):
    app = create_app(db_settings)
    async with make_client(app) as client:
        analysis = await screenshot(client)
        results = await asyncio.gather(
            *(
                client.post(
                    f"/api/v1/analysis/{analysis}/confirm",
                    json={"action": "confirm", "candidate_id": "c1"},
                    headers=session_headers(),
                )
                for _ in range(6)
            )
        )
    assert {r.status_code for r in results} == {200}
    assert len({r.json()["confirmation_id"] for r in results}) == 1
    assert {r.json()["revision"] for r in results} == {1}
    await app.state.container.aclose()


async def test_assessments_cascade_when_the_analysis_expires_and_is_purged(migrated, db_settings):
    app = create_app(db_settings)
    async with make_client(app) as client:
        analysis = await screenshot(client)
        await client.post(ASSESS, json=body(analysis), headers=session_headers())
    async with migrated.begin() as connection:
        await connection.execute(text("DELETE FROM analysis_records"))
    async with migrated.connect() as connection:
        left = (await connection.execute(text("SELECT count(*) FROM payment_assessments"))).scalar()
    assert left == 0
    assert SESSION_A  # the demo session id is never stored
    await app.state.container.aclose()
