"""Migration 0002 against the disposable local test database."""

from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import inspect, text

from app.db.models import PaymentAssessmentRow, PaymentConfirmationRow
from tests.db.conftest import assert_disposable, run_alembic
from tests.db.test_migration import INSERT, valid_row

pytestmark = pytest.mark.db

PAYMENT_TABLES = {"payment_confirmations", "payment_assessments"}


async def tables(engine):
    async with engine.connect() as connection:
        return await connection.run_sync(lambda c: set(inspect(c).get_table_names()))


async def version(engine):
    async with engine.connect() as connection:
        return (await connection.execute(text("SELECT version_num FROM alembic_version"))).scalar()


async def test_0001_to_0002_and_back_keeps_phase_1_data(engine, test_database_url):
    await assert_disposable(engine)
    await run_alembic(test_database_url, "downgrade", "base")
    await run_alembic(test_database_url, "upgrade", "0001")
    assert not PAYMENT_TABLES & await tables(engine)
    row = valid_row()
    async with engine.begin() as connection:
        await connection.execute(INSERT, row)
    await run_alembic(test_database_url, "upgrade", "0002")
    assert PAYMENT_TABLES <= await tables(engine)
    assert await version(engine) == "0002"
    await run_alembic(test_database_url, "downgrade", "0001")
    assert not PAYMENT_TABLES & await tables(engine)
    async with engine.connect() as connection:
        kept = (await connection.execute(text("SELECT count(*) FROM analysis_records"))).scalar()
    assert kept == 1  # Phase 1 data survives the round trip
    await run_alembic(test_database_url, "upgrade", "head")
    assert PAYMENT_TABLES <= await tables(engine)
    async with engine.begin() as connection:
        await connection.execute(text("TRUNCATE TABLE analysis_records CASCADE"))


async def test_a_repeated_upgrade_is_a_no_op(migrated, test_database_url):
    before = await version(migrated)
    await run_alembic(test_database_url, "upgrade", "head")
    assert await version(migrated) == before == "0004"  # head moved to 0004 (Milestone 3.4)
    assert PAYMENT_TABLES <= await tables(migrated)


async def test_row_level_security_is_enabled_with_no_policies(migrated):
    async with migrated.connect() as connection:
        flags = dict(
            (
                await connection.execute(
                    text(
                        "SELECT relname, relrowsecurity FROM pg_class "
                        "WHERE relname IN ('payment_confirmations', 'payment_assessments')"
                    )
                )
            ).all()
        )
        policies = (
            await connection.execute(
                text("SELECT count(*) FROM pg_policies WHERE tablename LIKE 'payment_%'")
            )
        ).scalar()
    assert flags == {"payment_confirmations": True, "payment_assessments": True}
    assert policies == 0


async def test_the_schema_matches_the_design(migrated):
    async with migrated.connect() as connection:

        def read(sync_connection):
            inspector = inspect(sync_connection)
            out = {}
            for table in PAYMENT_TABLES:
                out[table] = {
                    "columns": {c["name"]: c for c in inspector.get_columns(table)},
                    "checks": {c["name"] for c in inspector.get_check_constraints(table)},
                    "indexes": {i["name"] for i in inspector.get_indexes(table)},
                    "uniques": {
                        u["name"]: u["column_names"]
                        for u in inspector.get_unique_constraints(table)
                    },
                    "fks": inspector.get_foreign_keys(table),
                }
            return out

        found = await connection.run_sync(read)
    confirmations, assessments = found["payment_confirmations"], found["payment_assessments"]
    assert {n: str(c["type"]) for n, c in confirmations["columns"].items()} == {
        "id": "UUID",
        "analysis_id": "UUID",
        "session_key": "VARCHAR(64)",
        "kind": "VARCHAR(24)",
        "candidate_id": "VARCHAR(8)",
        "amount": "NUMERIC(12, 2)",
        "currency": "VARCHAR(3)",
        "extracted_amount": "NUMERIC(12, 2)",
        "differs_from_extracted": "BOOLEAN",
        "revision": "SMALLINT",
        "created_at": "TIMESTAMP",
        "updated_at": "TIMESTAMP",
        "expires_at": "TIMESTAMP",
    }
    assert {n: str(c["type"]) for n, c in assessments["columns"].items()} == {
        "id": "UUID",
        "analysis_id": "UUID",
        "session_key": "VARCHAR(64)",
        "confirmation_id": "UUID",
        "confirmation_revision": "SMALLINT",
        "outcome": "VARCHAR(32)",
        "proposed_amount": "NUMERIC(12, 2)",
        "result": "JSONB",
        "created_at": "TIMESTAMP",
        "expires_at": "TIMESTAMP",
    }
    assert confirmations["uniques"] == {"uq_payment_confirmations_analysis_id": ["analysis_id"]}
    assert "ix_payment_confirmations_expires_at" in confirmations["indexes"]
    assert {"ix_payment_assessments_analysis_id", "ix_payment_assessments_expires_at"} <= (
        assessments["indexes"]
    )
    for table in (confirmations, assessments):
        assert len(table["fks"]) == 1
        assert table["fks"][0]["referred_table"] == "analysis_records"
        assert table["fks"][0]["options"]["ondelete"] == "CASCADE"
    assert "ck_payment_confirmations_amount_positive" in confirmations["checks"]
    assert "ck_payment_assessments_outcome" in assessments["checks"]
    # the model and the migration agree
    assert {c.name for c in PaymentConfirmationRow.__table__.columns} == set(
        confirmations["columns"]
    )
    assert {c.name for c in PaymentAssessmentRow.__table__.columns} == set(assessments["columns"])


CONFIRMATION = text(
    "INSERT INTO payment_confirmations (id, analysis_id, session_key, kind, candidate_id, amount, "
    "currency, extracted_amount, differs_from_extracted, revision, created_at, updated_at, "
    "expires_at) VALUES (:id, :analysis_id, :session_key, :kind, :candidate_id, :amount, "
    ":currency, :extracted_amount, :differs, :revision, :now, :now, :expires)"
)


def confirmation_row(analysis_id, **overrides):
    from datetime import UTC, datetime
    from decimal import Decimal

    now = datetime(2026, 12, 14, tzinfo=UTC)
    row = {
        "id": uuid4(),
        "analysis_id": analysis_id,
        "session_key": "a" * 64,
        "kind": "customer_confirmed",
        "candidate_id": "c1",
        "amount": Decimal("499.00"),
        "currency": "INR",
        "extracted_amount": Decimal("499.00"),
        "differs": False,
        "revision": 1,
        "now": now,
        "expires": now + timedelta(hours=1),
    }
    row.update(overrides)
    return row


@pytest.mark.parametrize(
    "bad",
    [
        {"kind": "verified"},
        {"amount": "0"},
        {"amount": "-5"},
        {"extracted_amount": "0"},
        {"currency": "USD"},
        {"revision": 0},
        {"session_key": "short"},
    ],
    ids=["kind", "amount_zero", "amount_negative", "extracted_zero", "currency", "revision", "key"],
)
async def test_constraints_reject_invalid_confirmations(migrated, bad):
    from sqlalchemy.exc import IntegrityError

    parent = valid_row()
    async with migrated.begin() as connection:
        await connection.execute(INSERT, parent)
    with pytest.raises(IntegrityError):
        async with migrated.begin() as connection:
            await connection.execute(CONFIRMATION, confirmation_row(parent["id"], **bad))


async def test_a_second_confirmation_for_one_analysis_is_rejected(migrated):
    from sqlalchemy.exc import IntegrityError

    parent = valid_row()
    async with migrated.begin() as connection:
        await connection.execute(INSERT, parent)
        await connection.execute(CONFIRMATION, confirmation_row(parent["id"]))
    with pytest.raises(IntegrityError):
        async with migrated.begin() as connection:
            await connection.execute(CONFIRMATION, confirmation_row(parent["id"]))


async def test_an_unknown_outcome_is_rejected(migrated):
    from sqlalchemy.exc import IntegrityError

    parent = valid_row()
    async with migrated.begin() as connection:
        await connection.execute(INSERT, parent)
    with pytest.raises(IntegrityError):
        async with migrated.begin() as connection:
            await connection.execute(
                text(
                    "INSERT INTO payment_assessments (id, analysis_id, session_key, outcome, "
                    "proposed_amount, result, created_at, expires_at) VALUES (:id, :a, :k, "
                    "'safe', 10, CAST('{}' AS jsonb), now(), now())"
                ),
                {"id": uuid4(), "a": parent["id"], "k": "a" * 64},
            )
