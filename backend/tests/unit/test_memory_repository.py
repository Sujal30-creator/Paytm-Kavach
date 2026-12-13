"""In-memory repository: the shared contract plus memory-specific behaviour."""

from datetime import timedelta

import pytest

from app.repositories.base import AnalysisRecord, session_key
from app.repositories.memory import InMemoryRepository
from tests.repository_contract import KEY_A, T0, RepositoryContract, make_record


@pytest.fixture
def repository() -> InMemoryRepository:
    return InMemoryRepository(max_records=1000, cleanup_batch_size=100)


class TestInMemoryRepository(RepositoryContract):
    async def test_durability_is_ephemeral(self, repository):
        assert repository.durability == "ephemeral"


async def test_oldest_records_are_evicted_at_capacity():
    repo = InMemoryRepository(max_records=3, cleanup_batch_size=10)
    records = [make_record() for _ in range(5)]
    for record in records:
        await repo.add(record)
    assert len(repo) == 3
    assert await repo.get(records[0].id, KEY_A, now=T0) is None
    assert await repo.get(records[1].id, KEY_A, now=T0) is None
    assert await repo.get(records[4].id, KEY_A, now=T0) is not None


async def test_expired_records_are_purged_on_add_in_bounded_batches():
    repo = InMemoryRepository(max_records=100, cleanup_batch_size=2)
    for _ in range(5):
        await repo.add(make_record(created_at=T0 - timedelta(hours=48)))
    assert len(repo) == 5
    await repo.add(make_record(created_at=T0))  # purges at most 2 expired records
    assert len(repo) == 4
    await repo.add(make_record(created_at=T0))
    assert len(repo) == 3


async def test_purge_stops_at_the_first_unexpired_record():
    repo = InMemoryRepository(max_records=100, cleanup_batch_size=100)
    live = make_record(created_at=T0)
    await repo.add(live)
    await repo.add(make_record(created_at=T0 + timedelta(hours=1)))
    assert len(repo) == 2  # nothing expired yet


async def test_expired_record_is_not_returned_even_before_it_is_physically_removed():
    repo = InMemoryRepository()
    record = make_record(created_at=T0 - timedelta(hours=48))
    await repo.add(record)
    assert len(repo) == 1
    assert await repo.get(record.id, KEY_A, now=T0) is None
    assert len(repo) == 1  # logical expiry only: physical removal happens on later writes


def test_record_has_no_field_for_original_input():
    names = set(AnalysisRecord.model_fields)
    assert not names & {"text", "raw_text", "message", "input", "image", "image_bytes", "content"}
    assert "session_key" in names and "session_id" not in names


def test_session_key_is_a_stable_sha256_hex_of_the_uuid():
    sid = "3f2b6c1e-8f1a-4d0e-9a52-6a0c0d6f2b11"
    key = session_key(sid)
    assert len(key) == 64 and all(c in "0123456789abcdef" for c in key)
    assert key == session_key(sid.upper()) == session_key(sid)
    assert sid not in key and sid.replace("-", "") not in key
    assert key != session_key("9c1d2e3f-0a1b-4c2d-8e3f-4a5b6c7d8e9f")


async def test_aclose_empties_the_store():
    repo = InMemoryRepository()
    await repo.add(make_record())
    await repo.aclose()
    assert len(repo) == 0
