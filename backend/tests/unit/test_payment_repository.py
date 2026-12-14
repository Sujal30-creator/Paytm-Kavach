"""In-memory payment repository: the shared contract plus memory-specific behaviour."""

from datetime import timedelta
from uuid import uuid4

import pytest

from app.repositories.payments import InMemoryPaymentRepository
from tests.payment_repository_contract import (
    EXPIRES,
    KEY_A,
    T0,
    PaymentRepositoryContract,
    make_assessment,
    make_confirmation,
)


@pytest.fixture
def repository() -> InMemoryPaymentRepository:
    return InMemoryPaymentRepository(max_records=1000)


@pytest.fixture
def make_parent():
    async def _make(analysis_id, expires_at):  # memory has no parent row
        return None

    return _make


class TestInMemoryPaymentRepository(PaymentRepositoryContract):
    async def test_durability_is_ephemeral(self, repository):
        assert repository.durability == "ephemeral"


async def test_oldest_confirmations_and_assessments_are_evicted_at_capacity():
    repo = InMemoryPaymentRepository(max_records=3)
    ids = [uuid4() for _ in range(5)]
    for analysis in ids:
        await repo.save_confirmation(make_confirmation(analysis), expected_current_id=None)
    assert await repo.get_confirmation(ids[0], KEY_A, now=T0) is None
    assert await repo.get_confirmation(ids[4], KEY_A, now=T0) is not None
    records = [make_assessment(ids[0]) for _ in range(5)]
    for record in records:
        await repo.add_assessment(record)
    assert await repo.get_assessment(records[0].assessment_id, KEY_A, now=T0) is None
    assert await repo.get_assessment(records[4].assessment_id, KEY_A, now=T0) is not None


async def test_aclose_empties_the_store():
    repo = InMemoryPaymentRepository()
    analysis = uuid4()
    await repo.save_confirmation(make_confirmation(analysis), expected_current_id=None)
    await repo.aclose()
    assert len(repo) == 0
    assert EXPIRES - T0 == timedelta(hours=24)
