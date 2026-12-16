"""PostgresIncidentRepository against the disposable local test database (shared contract)."""

import asyncio

import pytest
from sqlalchemy import text

from app.repositories.base import RepositoryError
from app.repositories.incidents import RevisionConflict
from app.schemas.incident import IncidentStatus
from tests.incident_repository_contract import (
    IncidentRepositoryContract,
    make_incident,
    next_revision,
)
from tests.repository_contract import KEY_A, T0

pytestmark = pytest.mark.db


class TestPostgresIncidentRepository(IncidentRepositoryContract):
    @pytest.fixture
    def repository(self, incident_repository):
        return incident_repository


async def test_stored_documents_hold_decimal_strings_never_floats(incident_repository, migrated):
    record = make_incident()
    await incident_repository.add(record)
    async with migrated.connect() as connection:
        reported = (
            await connection.execute(
                text(
                    "select facts->>'reported_amount', "
                    "plan->'discrepancy'->>'difference' from incidents"
                )
            )
        ).one()
        kind = (
            await connection.execute(
                text("select jsonb_typeof(facts->'reported_amount') from incidents")
            )
        ).scalar_one()
    assert tuple(reported) == ("4999.00", "4500.00") and kind == "string"


async def test_a_corrupt_stored_document_is_an_error_not_partly_trusted_data(
    incident_repository, migrated
):
    record = make_incident()
    await incident_repository.add(record)
    async with migrated.begin() as connection:
        await connection.execute(text("update incidents set plan = '{\"actions\": 1}'::jsonb"))
    with pytest.raises(RepositoryError):
        await incident_repository.get(record.id, KEY_A, now=T0)


async def test_replace_failure_rolls_back_every_change(incident_repository, migrated):
    record = make_incident()
    await incident_repository.add(record)
    with pytest.raises(RevisionConflict):
        await incident_repository.replace(
            next_revision(record, status=IncidentStatus.CLOSED_BY_CUSTOMER),
            expected_revision=7,
            now=T0,
        )
    assert (await incident_repository.get(record.id, KEY_A, now=T0)).status is (
        IncidentStatus.GUIDANCE_AVAILABLE
    )


async def test_two_repositories_on_one_database_agree_on_the_allowance(
    incident_repository, migrated
):
    from app.repositories.postgres_incidents import PostgresIncidentRepository

    other = PostgresIncidentRepository(migrated)
    record = make_incident()
    await incident_repository.add(record)
    results = await asyncio.gather(
        *(
            repo.reserve_ai_draft(record.id, KEY_A, now=T0, limit=3)
            for repo in (incident_repository, other) * 4
        )
    )
    assert sum(r.value == "reserved" for r in results) == 3


async def test_no_transaction_stays_open_between_operations(incident_repository, migrated):
    await incident_repository.add(make_incident())
    async with migrated.connect() as connection:
        idle = (
            await connection.execute(
                text(
                    "select count(*) from pg_stat_activity where datname = current_database() "
                    "and state = 'idle in transaction'"
                )
            )
        ).scalar_one()
    assert idle == 0
