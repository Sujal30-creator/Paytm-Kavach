"""The whole application on a real local PostgreSQL (mock AI), and with an unreachable one."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text

from app.main import create_app
from tests.conftest import SESSION_A, SESSION_B, make_client, session_headers
from tests.db.conftest import make_db_settings
from tests.image_helpers import fixture_bytes

pytestmark = pytest.mark.db

TEXT = "/api/v1/analysis/text"
IMAGE = "/api/v1/analysis/image"
SAMPLE = (
    "URGENT: Your electricity bill of Rs. 499 is overdue. "
    "Pay today or your power will be disconnected."
)


async def test_text_and_image_analyses_are_durable_across_an_application_restart(
    migrated, db_settings
):
    first = create_app(db_settings)
    async with make_client(first) as client:
        text_resp = await client.post(TEXT, json={"text": SAMPLE}, headers=session_headers())
        image_resp = await client.post(
            IMAGE,
            files={"file": ("a.png", fixture_bytes("en_electricity_499.png"), "image/png")},
            headers=session_headers(),
        )
    assert text_resp.status_code == image_resp.status_code == 201
    assert text_resp.json()["meta"]["persistence"] == "durable"
    async with first.router.lifespan_context(first):
        pass  # shutdown disposes the engine

    second = create_app(db_settings)  # a "restarted" application, same database
    async with make_client(second) as client:
        for created in (text_resp, image_resp):
            fetched = await client.get(created.headers["Location"], headers=session_headers())
            assert fetched.status_code == 200
            assert fetched.json()["result"] == created.json()["result"]
            assert fetched.json()["result"]["requested_amount"]["amount"] == "499.00"
            other = await client.get(
                created.headers["Location"], headers=session_headers(SESSION_B)
            )
            assert other.status_code == 404
            assert other.json()["error"]["code"] == "analysis_not_found"
        ready = await client.get("/api/v1/health/ready")
    assert ready.status_code == 200
    assert ready.json()["dependencies"]["database"]["status"] == "operational"
    await second.state.container.aclose()


async def test_the_session_uuid_is_never_stored(migrated, db_settings):
    app = create_app(db_settings)
    async with make_client(app) as client:
        await client.post(TEXT, json={"text": SAMPLE}, headers=session_headers(SESSION_A))
    async with migrated.connect() as connection:
        rows = (
            (await connection.execute(text("SELECT t::text FROM analysis_records t")))
            .scalars()
            .all()
        )
    assert len(rows) == 1 and SESSION_A not in rows[0] and SAMPLE not in rows[0]
    await app.state.container.aclose()


async def test_an_expired_analysis_is_hidden_from_the_api(migrated, db_settings):
    now = [datetime(2026, 12, 14, 9, tzinfo=UTC)]
    app = create_app(db_settings, clock=lambda: now[0])
    async with make_client(app) as client:
        created = await client.post(TEXT, json={"text": SAMPLE}, headers=session_headers())
        now[0] += timedelta(hours=25)
        gone = await client.get(created.headers["Location"], headers=session_headers())
    assert gone.status_code == 404
    await app.state.container.aclose()


async def test_an_unreachable_database_keeps_the_application_up_and_reports_503():
    settings = make_db_settings(
        "postgresql+asyncpg://nobody@127.0.0.1:1/kavach_test", db_connect_timeout_seconds=1
    )
    app = create_app(settings)  # valid configuration, nothing listening: startup still works
    async with make_client(app) as client:
        assert (await client.get("/health")).status_code == 200
        ready = await client.get("/api/v1/health/ready")
        created = await client.post(TEXT, json={"text": SAMPLE}, headers=session_headers())
        fetched = await client.get(
            "/api/v1/analysis/3f2b6c1e-8f1a-4d0e-9a52-6a0c0d6f2b11", headers=session_headers()
        )
    assert (
        ready.status_code == 503
        and ready.json()["dependencies"]["database"]["status"] == "unavailable"
    )
    assert created.status_code == fetched.status_code == 503
    assert created.json()["error"]["code"] == "database_unavailable"
    assert "analysis_id" not in created.text
    await app.state.container.aclose()
