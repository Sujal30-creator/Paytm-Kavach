"""Migration 0001 against the disposable local test database."""

import pytest
from sqlalchemy import inspect, text

from app.db.models import AnalysisRecordRow
from tests.db.conftest import assert_disposable, run_alembic

pytestmark = pytest.mark.db


async def schema(engine):
    async with engine.connect() as connection:

        def read(sync_connection):
            inspector = inspect(sync_connection)
            if not inspector.has_table("analysis_records"):
                return None
            return {
                "columns": {c["name"]: c for c in inspector.get_columns("analysis_records")},
                "pk": inspector.get_pk_constraint("analysis_records"),
                "checks": {
                    c["name"]: c["sqltext"]
                    for c in inspector.get_check_constraints("analysis_records")
                },
                "indexes": {i["name"]: i for i in inspector.get_indexes("analysis_records")},
                "tables": set(inspector.get_table_names()),
            }

        return await connection.run_sync(read)


async def test_upgrade_downgrade_and_reupgrade(engine, test_database_url):
    await assert_disposable(engine)
    await run_alembic(test_database_url, "downgrade", "base")
    assert await schema(engine) is None

    await run_alembic(test_database_url, "upgrade", "head")
    found = await schema(engine)
    assert found is not None and found["tables"] <= {
        "analysis_records",
        "payment_confirmations",
        "payment_assessments",
        "incidents",
        "alembic_version",
    }

    await run_alembic(test_database_url, "downgrade", "base")
    assert await schema(engine) is None  # the downgrade removes the table and its index

    await run_alembic(test_database_url, "upgrade", "head")
    assert await schema(engine) is not None


async def test_the_real_schema_matches_the_design(migrated):
    found = await schema(migrated)
    columns = found["columns"]
    expected = {
        "id": ("UUID", False),
        "session_key": ("VARCHAR(64)", False),
        "input_type": ("VARCHAR(16)", False),
        "status": ("VARCHAR(32)", False),
        "provider": ("VARCHAR(32)", False),
        "execution_mode": ("VARCHAR(16)", False),
        "model": ("VARCHAR(128)", True),
        "prompt_version": ("VARCHAR(32)", False),
        "schema_version": ("SMALLINT", False),
        "result": ("JSONB", False),
        "created_at": ("TIMESTAMP", False),
        "expires_at": ("TIMESTAMP", False),
    }
    assert set(columns) == set(expected)
    for name, (type_name, nullable) in expected.items():
        assert str(columns[name]["type"]) == type_name, name
        assert columns[name]["nullable"] is nullable, name
    assert columns["created_at"]["type"].timezone and columns["expires_at"]["type"].timezone
    async with migrated.connect() as connection:
        kinds = (
            await connection.execute(
                text(
                    "SELECT column_name, data_type FROM information_schema.columns "
                    "WHERE table_name = 'analysis_records' AND column_name IN "
                    "('created_at', 'expires_at', 'result')"
                )
            )
        ).all()
    assert dict(kinds) == {
        "created_at": "timestamp with time zone",
        "expires_at": "timestamp with time zone",
        "result": "jsonb",
    }
    assert found["pk"]["constrained_columns"] == ["id"]
    assert found["indexes"]["ix_analysis_records_expires_at"]["column_names"] == ["expires_at"]
    assert set(found["checks"]) == {
        "ck_analysis_records_session_key_length",
        "ck_analysis_records_input_type",
        "ck_analysis_records_status",
        "ck_analysis_records_execution_mode",
        "ck_analysis_records_expiry_after_creation",
    }


async def test_the_model_and_the_migration_agree(migrated):
    model_columns = {c.name for c in AnalysisRecordRow.__table__.columns}
    assert model_columns == set((await schema(migrated))["columns"])


INSERT = text(
    "INSERT INTO analysis_records (id, session_key, input_type, status, provider, "
    "execution_mode, model, prompt_version, schema_version, result, created_at, expires_at) "
    "VALUES (:id, :session_key, :input_type, :status, :provider, :execution_mode, :model, "
    ":prompt_version, :schema_version, CAST(:result AS jsonb), :created_at, :expires_at)"
)


def valid_row(**overrides):
    from datetime import UTC, datetime, timedelta
    from uuid import uuid4

    now = datetime(2026, 12, 14, tzinfo=UTC)
    row = {
        "id": uuid4(),
        "session_key": "a" * 64,
        "input_type": "text",
        "status": "completed",
        "provider": "mock",
        "execution_mode": "mock",
        "model": None,
        "prompt_version": "v1",
        "schema_version": 1,
        "result": "{}",
        "created_at": now,
        "expires_at": now + timedelta(hours=1),
    }
    row.update(overrides)
    return row


async def test_a_valid_row_is_accepted(migrated):
    async with migrated.begin() as connection:
        await connection.execute(INSERT, valid_row())


@pytest.mark.parametrize(
    "bad",
    [
        {"input_type": "audio"},
        {"status": "failed"},
        {"execution_mode": "hybrid"},
        {"session_key": "short"},
        {
            "expires_at": __import__("datetime").datetime(
                2026, 12, 14, tzinfo=__import__("datetime").UTC
            )
        },
    ],
    ids=["input_type", "status", "execution_mode", "session_key", "expiry_not_after_creation"],
)
async def test_database_constraints_reject_invalid_rows(migrated, bad):
    from sqlalchemy.exc import IntegrityError

    with pytest.raises(IntegrityError):
        async with migrated.begin() as connection:
            await connection.execute(INSERT, valid_row(**bad))


async def test_async_connection_and_engine_disposal(db_settings):
    from app.db.engine import build_engine

    engine = build_engine(db_settings)
    async with engine.connect() as connection:
        assert (await connection.execute(text("SELECT 1"))).scalar_one() == 1
    await engine.dispose()
    assert engine.pool.checkedout() == 0
