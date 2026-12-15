from datetime import timedelta

import pytest

from app.repositories.incidents import InMemoryIncidentRepository
from tests.incident_repository_contract import IncidentRepositoryContract, make_incident
from tests.repository_contract import KEY_A, T0


class TestInMemoryIncidentRepository(IncidentRepositoryContract):
    @pytest.fixture
    def repository(self):
        return InMemoryIncidentRepository(max_records=100)


async def test_the_store_is_bounded_and_evicts_the_oldest():
    repo = InMemoryIncidentRepository(max_records=3)
    records = [make_incident() for _ in range(5)]
    for record in records:
        await repo.add(record)
    assert len(repo) == 3
    assert await repo.get(records[0].id, KEY_A, now=T0) is None
    assert await repo.get(records[4].id, KEY_A, now=T0) is not None
    # an evicted incident frees its reference
    await repo.add(make_incident(reference=records[0].demo_reference))


async def test_get_returns_an_independent_copy():
    repo = InMemoryIncidentRepository()
    record = make_incident()
    await repo.add(record)
    first = await repo.get(record.id, KEY_A, now=T0)
    assert first is not record
    assert first == await repo.get(record.id, KEY_A, now=T0 + timedelta(minutes=1))


async def test_aclose_empties_the_store():
    repo = InMemoryIncidentRepository()
    await repo.add(make_incident())
    await repo.aclose()
    assert len(repo) == 0
