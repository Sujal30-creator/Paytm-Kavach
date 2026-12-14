"""The purge-expired command against the disposable local test database."""

import asyncio
from datetime import timedelta

import pytest
from sqlalchemy import text

from app import maintenance
from tests.repository_contract import KEY_A, T0, make_record

pytestmark = pytest.mark.db


async def count(engine) -> int:
    async with engine.connect() as connection:
        return (
            await connection.execute(text("SELECT count(*) FROM analysis_records"))
        ).scalar_one()


async def purge(settings) -> int:
    # The command starts its own event loop, so it runs in a worker thread.
    return await asyncio.to_thread(
        maintenance.main, ["purge-expired"], settings=settings, clock=lambda: T0
    )


async def test_the_command_removes_only_expired_rows_in_batches(
    repository, migrated, db_settings, capsys
):
    expired = [make_record(created_at=T0 - timedelta(hours=48)) for _ in range(23)]
    active = [make_record(created_at=T0) for _ in range(4)]
    await asyncio.gather(*(repository.add(r) for r in expired + active))
    settings = db_settings.model_copy(update={"cleanup_batch_size": 10})
    code = await purge(settings)
    out, err = capsys.readouterr()
    assert code == 0 and out.strip() == "Deleted 23 expired analysis record(s)." and err == ""
    assert await count(migrated) == 4
    assert all([await repository.get(r.id, KEY_A, now=T0) for r in active])
    assert "kavach_test" not in out + err and "127.0.0.1" not in out + err


async def test_a_second_run_finds_nothing(repository, migrated, db_settings, capsys):
    await repository.add(make_record(created_at=T0 - timedelta(hours=48)))
    assert await purge(db_settings) == 0
    assert await purge(db_settings) == 0
    assert capsys.readouterr().out.splitlines()[-1] == "Deleted 0 expired analysis record(s)."
    assert await count(migrated) == 0
