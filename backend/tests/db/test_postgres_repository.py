"""PostgresRepository against the disposable local test database."""

import asyncio
import json
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import text

from app.db.engine import build_engine
from app.repositories.base import RepositoryError, RepositoryUnavailable
from app.repositories.postgres import PostgresRepository
from app.schemas.analysis import AnalysisResult, ExtractedAmount, Money
from tests.db.conftest import make_db_settings
from tests.repository_contract import KEY_A, KEY_B, T0, RepositoryContract, make_record

pytestmark = pytest.mark.db


class TestPostgresMeetsTheSharedContract(RepositoryContract):
    """The same behavioural suite that the in-memory repository passes."""


async def scalar(engine, sql, **params):
    async with engine.connect() as connection:
        return (await connection.execute(text(sql), params)).scalar_one()


def record_with_amounts(*values):
    base = make_record()
    amounts = [
        ExtractedAmount(
            amount=v, currency="INR", role="other", evidence_text=None, grounding="not_checkable"
        )
        for v in values
    ]
    result = AnalysisResult.model_validate(
        {
            **json.loads(base.result.model_dump_json()),
            "requested_amount": Money(amount=values[0], currency="INR").model_dump(mode="json"),
            "amounts": [a.model_dump(mode="json") for a in amounts],
        }
    )
    return base.model_copy(update={"result": result})


@pytest.mark.parametrize("value", ["0.01", "499.00", "12345678.90", "99999999.99", "0.10"])
async def test_money_is_stored_as_an_exact_decimal_string(repository, migrated, value):
    record = record_with_amounts(value)
    await repository.add(record)
    loaded = await repository.get(record.id, KEY_A, now=T0)
    assert loaded.result.requested_amount.amount == Decimal(value)
    assert str(loaded.result.requested_amount.amount) == value  # trailing zeros survive
    stored = await scalar(
        migrated,
        "SELECT result->'requested_amount'->>'amount' FROM analysis_records WHERE id = :id",
        id=record.id,
    )
    kind = await scalar(
        migrated,
        "SELECT jsonb_typeof(result->'requested_amount'->'amount') FROM analysis_records "
        "WHERE id = :id",
        id=record.id,
    )
    assert stored == value and kind == "string"  # never a JSON number, so never a float


async def test_only_approved_structured_fields_are_stored(repository, migrated):
    record = make_record()
    await repository.add(record)
    async with migrated.connect() as connection:
        row = (
            await connection.execute(
                text("SELECT t::text FROM analysis_records t WHERE id = :id"), {"id": record.id}
            )
        ).scalar_one()
    original_session = "3f2b6c1e-8f1a-4d0e-9a52-6a0c0d6f2b11"
    assert original_session not in row  # only the SHA-256 key is stored
    assert KEY_A in row
    columns = await scalar(
        migrated,
        "SELECT string_agg(column_name, ',' ORDER BY column_name) FROM information_schema.columns "
        "WHERE table_name = 'analysis_records'",
    )
    assert set(columns.split(",")) == {
        "id",
        "session_key",
        "input_type",
        "status",
        "provider",
        "execution_mode",
        "model",
        "prompt_version",
        "schema_version",
        "result",
        "created_at",
        "expires_at",
    }  # no column exists for raw text, image bytes or raw provider output


async def test_session_isolation_and_expiry_are_enforced_in_sql(repository):
    record = make_record(key=KEY_A)
    await repository.add(record)
    assert await repository.get(record.id, KEY_B, now=T0) is None
    assert await repository.get(record.id, KEY_A, now=record.expires_at) is None
    assert await repository.get(record.id, KEY_A, now=T0) is not None
    assert await repository.get(uuid4(), KEY_A, now=T0) is None


async def test_cleanup_is_bounded_and_keeps_active_records(repository, migrated):
    expired = [make_record(created_at=T0 - timedelta(hours=48)) for _ in range(25)]
    active = [make_record(created_at=T0) for _ in range(5)]
    await asyncio.gather(*(repository.add(r) for r in expired + active))
    assert await repository.delete_expired(now=T0, limit=10) == 10
    assert await scalar(migrated, "SELECT count(*) FROM analysis_records") == 20
    assert await repository.delete_expired(now=T0, limit=100) == 15
    assert await repository.delete_expired(now=T0, limit=100) == 0
    assert await scalar(migrated, "SELECT count(*) FROM analysis_records") == 5
    assert all([await repository.get(r.id, KEY_A, now=T0) for r in active])


async def test_cleanup_deletes_the_oldest_expiries_first(repository, migrated):
    oldest = make_record(created_at=T0 - timedelta(hours=100))
    newer = make_record(created_at=T0 - timedelta(hours=30))
    await repository.add(newer)
    await repository.add(oldest)
    assert await repository.delete_expired(now=T0, limit=1) == 1
    remaining = await scalar(migrated, "SELECT id FROM analysis_records")
    assert remaining == newer.id


async def test_many_concurrent_writes_beyond_the_pool_size_all_succeed(repository, migrated):
    records = [make_record() for _ in range(60)]  # pool is 5 plus 5 overflow
    await asyncio.gather(*(repository.add(r) for r in records))
    assert await scalar(migrated, "SELECT count(*) FROM analysis_records") == 60


async def test_a_failed_write_rolls_back_and_leaves_the_repository_usable(repository, migrated):
    record = make_record()
    await repository.add(record)
    with pytest.raises(RepositoryError):  # duplicate primary key
        await repository.add(record)
    assert await scalar(migrated, "SELECT count(*) FROM analysis_records") == 1
    later = make_record()
    await repository.add(later)
    assert await repository.get(later.id, KEY_A, now=T0) is not None
    idle = await scalar(
        migrated,
        "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
        "AND state LIKE 'idle in transaction%' AND pid <> pg_backend_pid()",
    )
    assert idle == 0  # no transaction is left open


async def test_driver_text_never_reaches_the_raised_error(repository):
    record = make_record()
    await repository.add(record)
    with pytest.raises(RepositoryError) as info:
        await repository.add(record)
    assert str(record.id) not in str(info.value) and "duplicate" not in str(info.value).lower()


async def test_corrupt_stored_results_are_reported_not_returned(repository, migrated):
    record = make_record()
    await repository.add(record)
    async with migrated.begin() as connection:
        await connection.execute(
            text("UPDATE analysis_records SET result = CAST(:r AS jsonb) WHERE id = :id"),
            {"r": json.dumps({"unexpected": True}), "id": record.id},
        )
    with pytest.raises(RepositoryError):
        await repository.get(record.id, KEY_A, now=T0)


async def test_an_unreachable_database_is_reported_as_unavailable(test_database_url):
    settings = make_db_settings(
        "postgresql+asyncpg://nobody@127.0.0.1:1/kavach_test", db_connect_timeout_seconds=1
    )
    repository = PostgresRepository(build_engine(settings))  # lazy: nothing happens yet
    try:
        assert await repository.ping() is False
        with pytest.raises(RepositoryUnavailable):
            await repository.add(make_record())
        with pytest.raises(RepositoryUnavailable):
            await repository.get(uuid4(), KEY_A, now=T0)
        with pytest.raises(RepositoryUnavailable):
            await repository.delete_expired(now=T0, limit=1)
    finally:
        await repository.aclose()


async def test_the_pool_recovers_after_the_server_drops_a_connection(
    repository, migrated, db_settings
):
    record = make_record()
    await repository.add(record)
    async with migrated.connect() as connection:  # the pooled connection, back in the pool after
        pid = (await connection.execute(text("SELECT pg_backend_pid()"))).scalar_one()
    admin = build_engine(db_settings)  # a different engine: terminates only that one process
    try:
        async with admin.connect() as other:
            other_pid = (await other.execute(text("SELECT pg_backend_pid()"))).scalar_one()
            assert pid != other_pid
            await other.execute(text("SELECT pg_terminate_backend(:pid)"), {"pid": pid})
    finally:
        await admin.dispose()
    assert await repository.get(record.id, KEY_A, now=T0) is not None  # pool_pre_ping reconnects


async def test_ssl_require_never_falls_back_to_plain_text(test_database_url, migrated):
    if await scalar(migrated, "SHOW ssl") == "on":
        pytest.skip("this local server supports TLS, so the refusal cannot be observed")
    settings = make_db_settings(test_database_url, db_ssl_mode="require")
    repository = PostgresRepository(build_engine(settings))
    try:
        assert await repository.ping() is False  # asyncpg refuses an unencrypted connection
    finally:
        await repository.aclose()


async def test_engine_disposal_releases_all_connections(repository, migrated):
    await repository.add(make_record())
    await repository.aclose()
    assert migrated.pool.checkedout() == 0
    assert await repository.ping() is True  # an engine reconnects lazily after disposal
