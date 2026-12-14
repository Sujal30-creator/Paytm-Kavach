"""The memory and PostgreSQL backends give identical API behaviour for a whole journey."""

from datetime import UTC, datetime

import pytest

from app.main import create_app
from tests.conftest import make_client
from tests.payment_journey import run_journey

pytestmark = pytest.mark.db

T0 = datetime(2026, 12, 14, 10, 0, tzinfo=UTC)


async def test_memory_and_postgres_give_identical_bodies(migrated, db_settings, make_settings):
    memory_app = create_app(make_settings(), clock=lambda: T0)
    async with make_client(memory_app) as api:
        memory = await run_journey(api)
    postgres_app = create_app(db_settings, clock=lambda: T0)
    async with make_client(postgres_app) as api:
        postgres = await run_journey(api)
    await postgres_app.state.container.aclose()
    assert len(memory) == len(postgres) > 15
    for expected, actual in zip(memory, postgres, strict=True):
        assert actual == expected, expected[0]
