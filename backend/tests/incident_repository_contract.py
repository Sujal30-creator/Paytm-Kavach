"""Behavioural contract every IncidentRepository implementation must satisfy.

Subclass ``IncidentRepositoryContract`` and provide a ``repository`` fixture. The memory and the
PostgreSQL implementations run the same tests.
"""

import asyncio
from datetime import datetime, timedelta
from uuid import UUID, uuid4

import pytest

from app.repositories.incidents import (
    IncidentRecord,
    ReferenceCollision,
    ReserveResult,
    RevisionConflict,
)
from app.schemas.incident import CustomerFacts, IncidentStatus, Language, TimelineCode
from app.services.incident_service import new_demo_reference
from app.services.incidents import lifecycle
from app.services.incidents.facts import build_context
from app.services.incidents.plan import build_plan
from tests.repository_contract import KEY_A, KEY_B, T0

FACTS = CustomerFacts(
    primary_category="incorrect_amount",
    payment_status="made_by_customer",
    sensitive_info_shared="no",
    reported_amount="4999",
    intended_amount="499",
    payment_method="upi",
    incident_date="2026-12-13",
    reported_problems=["wrong_amount"],
)


def make_incident(
    *,
    key: str = KEY_A,
    created_at: datetime = T0,
    ttl_hours: int = 24,
    record_id: UUID | None = None,
    reference: str | None = None,
    facts: CustomerFacts = FACTS,
    source_expires_at: datetime | None = None,
    analysis_id: UUID | None = None,
    **changes,
) -> IncidentRecord:
    plan = build_plan(facts, build_context(None, None), Language.EN)
    values = dict(
        id=record_id or uuid4(),
        demo_reference=reference or new_demo_reference(),
        session_key=key,
        primary_category=plan.classification.primary_category,
        status=IncidentStatus.GUIDANCE_AVAILABLE,
        language=Language.EN,
        analysis_id=analysis_id,
        source_expires_at=source_expires_at,
        facts=facts,
        plan=plan,
        timeline=[lifecycle.event(TimelineCode.INCIDENT_CREATED, created_at, "customer")],
        created_at=created_at,
        updated_at=created_at,
        expires_at=created_at + timedelta(hours=ttl_hours),
    )
    values.update(changes)
    return IncidentRecord(**values)


def next_revision(record: IncidentRecord, **changes) -> IncidentRecord:
    return record.model_copy(
        update={"revision": record.revision + 1, "updated_at": record.updated_at, **changes}
    )


class IncidentRepositoryContract:
    """Fixtures: ``repository`` (an empty repository)."""

    async def test_add_then_get_round_trips_every_field(self, repository):
        record = make_incident()
        await repository.add(record)
        assert await repository.get(record.id, KEY_A, now=T0) == record

    async def test_money_stays_exact_in_the_stored_facts_and_plan(self, repository):
        record = make_incident()
        await repository.add(record)
        loaded = await repository.get(record.id, KEY_A, now=T0)
        assert str(loaded.facts.reported_amount) == "4999.00"
        assert str(loaded.plan.discrepancy.difference) == "4500.00"

    async def test_missing_other_session_and_expired_are_indistinguishable(self, repository):
        record = make_incident()
        await repository.add(record)
        assert await repository.get(uuid4(), KEY_A, now=T0) is None
        assert await repository.get(record.id, KEY_B, now=T0) is None
        assert await repository.get(record.id, KEY_A, now=record.expires_at) is None
        assert await repository.get(record.id, KEY_A, now=record.expires_at - timedelta(seconds=1))

    async def test_the_demo_reference_is_not_a_credential(self, repository):
        record = make_incident(reference="KVC-DEMO-ABCDEFGH")
        await repository.add(record)
        # Reads need the id and the owner. Neither the reference nor another session grants access.
        assert await repository.get(record.id, KEY_B, now=T0) is None
        assert not hasattr(repository, "get_by_reference")  # the label cannot be looked up

    async def test_a_duplicate_reference_is_a_collision_and_stores_nothing(self, repository):
        first = make_incident(reference="KVC-DEMO-AAAAAAAA")
        await repository.add(first)
        second = make_incident(reference="KVC-DEMO-AAAAAAAA")
        with pytest.raises(ReferenceCollision):
            await repository.add(second)
        assert await repository.get(second.id, KEY_A, now=T0) is None

    async def test_replace_is_compare_and_swap_on_the_revision(self, repository):
        record = make_incident()
        await repository.add(record)
        updated = next_revision(record, status=IncidentStatus.CUSTOMER_REVIEWED)
        await repository.replace(updated, expected_revision=1, now=T0)
        assert (await repository.get(record.id, KEY_A, now=T0)).revision == 2
        with pytest.raises(RevisionConflict):
            await repository.replace(next_revision(record), expected_revision=1, now=T0)
        assert (await repository.get(record.id, KEY_A, now=T0)).status is (
            IncidentStatus.CUSTOMER_REVIEWED
        )

    async def test_replace_of_a_missing_expired_or_foreign_incident_is_a_conflict(self, repository):
        record = make_incident()
        await repository.add(record)
        with pytest.raises(RevisionConflict):
            await repository.replace(next_revision(make_incident()), expected_revision=1, now=T0)
        with pytest.raises(RevisionConflict):
            await repository.replace(
                next_revision(record), expected_revision=1, now=record.expires_at
            )
        with pytest.raises(RevisionConflict):
            await repository.replace(
                next_revision(record.model_copy(update={"session_key": KEY_B})),
                expected_revision=1,
                now=T0,
            )

    async def test_concurrent_replaces_cannot_both_win(self, repository):
        record = make_incident()
        await repository.add(record)

        async def attempt(label: str) -> str:
            try:
                await repository.replace(
                    next_revision(record, primary_category=record.primary_category),
                    expected_revision=1,
                    now=T0,
                )
                return "won"
            except RevisionConflict:
                return "lost"

        results = await asyncio.gather(*(attempt(str(i)) for i in range(6)))
        assert results.count("won") == 1
        assert (await repository.get(record.id, KEY_A, now=T0)).revision == 2

    async def test_replace_never_changes_the_allowance_creation_time_or_reference(self, repository):
        record = make_incident()
        await repository.add(record)
        await repository.reserve_ai_draft(record.id, KEY_A, now=T0, limit=3)
        forged = next_revision(
            record,
            ai_draft_count=0,
            demo_reference="KVC-DEMO-ZZZZZZZZ",
            created_at=T0 - timedelta(days=1),
        )
        await repository.replace(forged, expected_revision=1, now=T0)
        loaded = await repository.get(record.id, KEY_A, now=T0)
        assert loaded.ai_draft_count == 1
        assert loaded.demo_reference == record.demo_reference
        assert loaded.created_at == record.created_at

    async def test_the_ai_allowance_is_a_hard_cap(self, repository):
        record = make_incident()
        await repository.add(record)
        results = [
            await repository.reserve_ai_draft(record.id, KEY_A, now=T0, limit=3) for _ in range(5)
        ]
        assert results == [ReserveResult.RESERVED] * 3 + [ReserveResult.LIMIT_REACHED] * 2
        assert (await repository.get(record.id, KEY_A, now=T0)).ai_draft_count == 3

    async def test_concurrent_reservations_cannot_exceed_the_cap(self, repository):
        record = make_incident()
        await repository.add(record)
        results = await asyncio.gather(
            *(repository.reserve_ai_draft(record.id, KEY_A, now=T0, limit=3) for _ in range(10))
        )
        assert results.count(ReserveResult.RESERVED) == 3
        assert results.count(ReserveResult.LIMIT_REACHED) == 7

    async def test_reservation_is_unavailable_for_closed_foreign_missing_or_expired(
        self, repository
    ):
        record = make_incident()
        await repository.add(record)
        assert await repository.reserve_ai_draft(uuid4(), KEY_A, now=T0, limit=3) is (
            ReserveResult.UNAVAILABLE
        )
        assert await repository.reserve_ai_draft(record.id, KEY_B, now=T0, limit=3) is (
            ReserveResult.UNAVAILABLE
        )
        assert await repository.reserve_ai_draft(
            record.id, KEY_A, now=record.expires_at, limit=3
        ) is (ReserveResult.UNAVAILABLE)
        await repository.replace(
            next_revision(record, status=IncidentStatus.CLOSED_BY_CUSTOMER),
            expected_revision=1,
            now=T0,
        )
        assert await repository.reserve_ai_draft(record.id, KEY_A, now=T0, limit=3) is (
            ReserveResult.UNAVAILABLE
        )

    async def test_release_gives_back_one_and_never_goes_below_zero(self, repository):
        record = make_incident()
        await repository.add(record)
        await repository.release_ai_draft(record.id, KEY_A)
        await repository.reserve_ai_draft(record.id, KEY_A, now=T0, limit=3)
        await repository.release_ai_draft(record.id, KEY_B)  # another session: ignored
        assert (await repository.get(record.id, KEY_A, now=T0)).ai_draft_count == 1
        await repository.release_ai_draft(record.id, KEY_A)
        assert (await repository.get(record.id, KEY_A, now=T0)).ai_draft_count == 0

    async def test_delete_expired_is_bounded_and_keeps_live_records(self, repository):
        old = [make_incident(created_at=T0 - timedelta(hours=48)) for _ in range(5)]
        live = make_incident()
        for record in [*old, live]:
            await repository.add(record)
        assert await repository.delete_expired(now=T0, limit=3) == 3
        assert await repository.delete_expired(now=T0, limit=10) == 2
        assert await repository.delete_expired(now=T0, limit=10) == 0
        assert await repository.get(live.id, KEY_A, now=T0) is not None

    async def test_a_linked_incident_may_not_outlive_its_source(self, repository):
        record = make_incident(
            analysis_id=uuid4(), source_expires_at=T0 + timedelta(hours=2), ttl_hours=2
        )
        await repository.add(record)
        assert await repository.get(record.id, KEY_A, now=T0 + timedelta(hours=2)) is None
