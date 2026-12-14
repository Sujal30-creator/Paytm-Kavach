"""PostgresPaymentRepository against the disposable local test database."""

from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import text

from app.db.engine import build_engine
from app.repositories.base import RepositoryError, RepositoryUnavailable
from app.repositories.payments import ParentRecordMissing
from app.repositories.postgres import PostgresRepository
from app.repositories.postgres_payments import PostgresPaymentRepository
from tests.db.conftest import make_db_settings
from tests.payment_repository_contract import (
    EXPIRES,
    KEY_A,
    KEY_B,
    T0,
    PaymentRepositoryContract,
    make_assessment,
    make_confirmation,
)
from tests.repository_contract import make_record

pytestmark = pytest.mark.db


@pytest.fixture
def repository(payment_repository) -> PostgresPaymentRepository:
    return payment_repository


@pytest.fixture
def make_parent(migrated):
    """Insert the parent analysis row that the payment tables reference."""
    parents = PostgresRepository(migrated)

    async def _make(analysis_id, expires_at):
        record = make_record(record_id=analysis_id, created_at=expires_at - timedelta(hours=24))
        await parents.add(record)

    return _make


class TestPostgresMeetsTheSharedPaymentContract(PaymentRepositoryContract):
    """The same behavioural suite that the in-memory payment repository passes."""

    async def test_durability_is_durable(self, repository):
        assert repository.durability == "durable"


async def scalar(engine, sql, **params):
    async with engine.connect() as connection:
        return (await connection.execute(text(sql), params)).scalar_one()


async def test_concurrent_writers_leave_exactly_one_row_and_one_revision(
    repository, make_parent, migrated
):
    import asyncio

    analysis = uuid4()
    await make_parent(analysis, EXPIRES)
    first = make_confirmation(analysis)
    await repository.save_confirmation(first, expected_current_id=None)
    contenders = [
        make_confirmation(analysis, amount=f"{300 + i}.00", revision=2, candidate_id=None)
        for i in range(10)
    ]
    await asyncio.gather(
        *(
            repository.save_confirmation(c, expected_current_id=first.confirmation_id)
            for c in contenders
        ),
        return_exceptions=True,
    )
    assert (
        await scalar(
            migrated,
            "SELECT count(*) FROM payment_confirmations WHERE analysis_id = :a",
            a=analysis,
        )
        == 1
    )
    assert (
        await scalar(
            migrated,
            "SELECT revision FROM payment_confirmations WHERE analysis_id = :a",
            a=analysis,
        )
        == 2
    )


async def test_amounts_are_stored_as_exact_numeric_not_float(repository, make_parent, migrated):
    analysis = uuid4()
    await make_parent(analysis, EXPIRES)
    await repository.save_confirmation(
        make_confirmation(analysis, amount="0.10", extracted="0.30"), expected_current_id=None
    )
    assert await scalar(
        migrated, "SELECT amount FROM payment_confirmations WHERE analysis_id = :a", a=analysis
    ) == Decimal("0.10")
    assert (
        await scalar(
            migrated,
            "SELECT data_type FROM information_schema.columns "
            "WHERE table_name = 'payment_confirmations' AND column_name = 'amount'",
        )
        == "numeric"
    )


async def test_a_missing_parent_analysis_is_a_typed_error(repository):
    analysis = uuid4()
    with pytest.raises(ParentRecordMissing):
        await repository.save_confirmation(make_confirmation(analysis), expected_current_id=None)
    with pytest.raises(ParentRecordMissing):
        await repository.add_assessment(make_assessment(analysis))


async def test_deleting_the_analysis_removes_its_payment_records(repository, make_parent, migrated):
    analysis = uuid4()
    await make_parent(analysis, EXPIRES)
    confirmation = make_confirmation(analysis)
    await repository.save_confirmation(confirmation, expected_current_id=None)
    await repository.add_assessment(make_assessment(analysis, confirmation=confirmation))
    async with migrated.begin() as connection:
        await connection.execute(
            text("DELETE FROM analysis_records WHERE id = :a"), {"a": analysis}
        )
    assert await scalar(migrated, "SELECT count(*) FROM payment_confirmations") == 0
    assert await scalar(migrated, "SELECT count(*) FROM payment_assessments") == 0


async def test_the_analysis_purge_cascades_to_payment_records(repository, make_parent, migrated):
    analysis = uuid4()
    past = T0 - timedelta(hours=1)
    await make_parent(analysis, past)
    await repository.save_confirmation(
        make_confirmation(analysis, expires_at=past), expected_current_id=None
    )
    await repository.add_assessment(make_assessment(analysis, expires_at=past))
    assert await PostgresRepository(migrated).delete_expired(now=T0, limit=10) == 1
    assert await scalar(migrated, "SELECT count(*) FROM payment_confirmations") == 0
    assert await scalar(migrated, "SELECT count(*) FROM payment_assessments") == 0


async def test_assessments_survive_replacement_and_have_no_confirmation_foreign_key(
    repository, make_parent, migrated
):
    analysis = uuid4()
    await make_parent(analysis, EXPIRES)
    first = make_confirmation(analysis)
    await repository.save_confirmation(first, expected_current_id=None)
    historical = make_assessment(analysis, confirmation=first)
    await repository.add_assessment(historical)
    second = make_confirmation(analysis, amount="1250.00", revision=2, candidate_id=None)
    await repository.save_confirmation(second, expected_current_id=first.confirmation_id)
    stored = await repository.get_assessment(historical.assessment_id, KEY_A, now=T0)
    assert stored.confirmation_id == first.confirmation_id and stored.confirmation_revision == 1
    foreign_keys = await scalar(
        migrated,
        "SELECT count(*) FROM information_schema.table_constraints "
        "WHERE table_name = 'payment_assessments' AND constraint_type = 'FOREIGN KEY'",
    )
    assert foreign_keys == 1  # only the analysis; never the confirmation


async def test_no_raw_input_or_identity_is_stored(repository, make_parent, migrated):
    analysis = uuid4()
    await make_parent(analysis, EXPIRES)
    confirmation = make_confirmation(analysis)
    await repository.save_confirmation(confirmation, expected_current_id=None)
    await repository.add_assessment(make_assessment(analysis, confirmation=confirmation))
    async with migrated.connect() as connection:
        dumped = " ".join(
            (await connection.execute(text("SELECT t::text FROM payment_confirmations t")))
            .scalars()
            .all()
            + (await connection.execute(text("SELECT t::text FROM payment_assessments t")))
            .scalars()
            .all()
        )
    assert "3f2b6c1e" not in dumped and "kavachdemo" not in dumped
    assert KEY_A in dumped and KEY_B not in dumped  # only the hashed key


async def test_database_constraints_reject_invalid_payment_rows(repository, make_parent):
    analysis = uuid4()
    await make_parent(analysis, EXPIRES)
    bad = make_confirmation(analysis, amount="0.00")
    with pytest.raises(RepositoryError) as caught:
        await repository.save_confirmation(bad, expected_current_id=None)
    assert not isinstance(caught.value, ParentRecordMissing)
    assert "0.00" not in str(caught.value)


async def test_an_unreachable_database_is_reported_as_unavailable():
    settings = make_db_settings(
        "postgresql+asyncpg://nobody@127.0.0.1:1/kavach_test", db_connect_timeout_seconds=1
    )
    repository = PostgresPaymentRepository(build_engine(settings))
    try:
        with pytest.raises(RepositoryUnavailable):
            await repository.get_confirmation(uuid4(), KEY_A, now=T0)
        with pytest.raises(RepositoryUnavailable):
            await repository.save_confirmation(make_confirmation(uuid4()), expected_current_id=None)
        with pytest.raises(RepositoryUnavailable):
            await repository.get_assessment(uuid4(), KEY_A, now=T0)
        with pytest.raises(RepositoryUnavailable):
            await repository.delete_expired(now=T0, limit=1)
    finally:
        await repository.aclose()
