"""Behavioural contract that every AnalysisRepository implementation must satisfy.

Subclass ``RepositoryContract`` in a test module and provide a ``repository`` fixture.
"""

import asyncio
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

from app.repositories.base import AnalysisRecord, session_key
from app.schemas.analysis import (
    AmountRole,
    AnalysisResult,
    AnalysisStatus,
    ExtractedAmount,
    Grounding,
    InputType,
    Money,
)

T0 = datetime(2026, 12, 13, 10, 0, tzinfo=UTC)
KEY_A = session_key("3f2b6c1e-8f1a-4d0e-9a52-6a0c0d6f2b11")
KEY_B = session_key("9c1d2e3f-0a1b-4c2d-8e3f-4a5b6c7d8e9f")


def make_record(
    *,
    key: str = KEY_A,
    created_at: datetime = T0,
    ttl_hours: int = 24,
    record_id: UUID | None = None,
) -> AnalysisRecord:
    result = AnalysisResult(
        detected_language="en",
        financial_intent="payment_request",
        message_category="utility_bill",
        requested_amount=Money(amount="499.00", currency="INR"),
        requested_amount_grounding=Grounding.GROUNDED,
        amounts=[
            ExtractedAmount(
                amount="499.00",
                currency="INR",
                role=AmountRole.REQUESTED,
                evidence_text="bill of Rs. 499",
                grounding=Grounding.GROUNDED,
            )
        ],
        explanation="Example.",
    )
    return AnalysisRecord(
        id=record_id or uuid4(),
        session_key=key,
        input_type=InputType.TEXT,
        status=AnalysisStatus.COMPLETED,
        provider="mock",
        execution_mode="mock",
        prompt_version="v1",
        result=result,
        created_at=created_at,
        expires_at=created_at + timedelta(hours=ttl_hours),
    )


class RepositoryContract:
    """Tests shared by the memory and PostgreSQL repositories."""

    async def test_round_trip_preserves_the_record_and_decimal_amounts(self, repository):
        record = make_record()
        await repository.add(record)
        loaded = await repository.get(record.id, KEY_A, now=T0)
        assert loaded == record
        assert isinstance(loaded.result.requested_amount.amount, Decimal)
        assert loaded.result.requested_amount.amount == Decimal("499.00")

    async def test_other_session_gets_none(self, repository):
        record = make_record()
        await repository.add(record)
        assert await repository.get(record.id, KEY_B, now=T0) is None

    async def test_missing_record_gets_none(self, repository):
        assert await repository.get(uuid4(), KEY_A, now=T0) is None

    async def test_expiry_boundary_is_logical_and_exclusive(self, repository):
        record = make_record(ttl_hours=24)
        await repository.add(record)
        just_before = record.expires_at - timedelta(microseconds=1)
        assert await repository.get(record.id, KEY_A, now=just_before) is not None
        assert await repository.get(record.id, KEY_A, now=record.expires_at) is None
        assert (
            await repository.get(record.id, KEY_A, now=record.expires_at + timedelta(hours=1))
            is None
        )

    async def test_delete_expired_removes_only_expired_records(self, repository):
        old = make_record(created_at=T0 - timedelta(hours=48))
        fresh = make_record(created_at=T0)
        # old is added last so that opportunistic cleanup on add cannot remove it first
        await repository.add(fresh)
        await repository.add(old)
        assert await repository.delete_expired(now=T0, limit=10) == 1
        assert await repository.get(fresh.id, KEY_A, now=T0) is not None
        assert await repository.delete_expired(now=T0, limit=10) == 0

    async def test_delete_expired_respects_the_limit(self, repository):
        for _ in range(5):
            await repository.add(make_record(created_at=T0 - timedelta(hours=48)))
        assert await repository.delete_expired(now=T0, limit=2) == 2
        assert await repository.delete_expired(now=T0, limit=10) == 3

    async def test_concurrent_adds_are_all_stored(self, repository):
        records = [make_record() for _ in range(30)]
        await asyncio.gather(*(repository.add(r) for r in records))
        loaded = await asyncio.gather(*(repository.get(r.id, KEY_A, now=T0) for r in records))
        assert all(item is not None for item in loaded)

    async def test_ping_and_durability(self, repository):
        assert await repository.ping() is True
        assert repository.durability in ("ephemeral", "durable")

    async def test_returned_records_cannot_change_stored_data(self, repository):
        record = make_record()
        await repository.add(record)
        loaded = await repository.get(record.id, KEY_A, now=T0)
        loaded.result.amounts.clear()
        again = await repository.get(record.id, KEY_A, now=T0)
        assert len(again.result.amounts) == 1
