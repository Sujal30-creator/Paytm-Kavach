"""Behavioural contract that every PaymentRepository implementation must satisfy.

Subclass ``PaymentRepositoryContract`` and provide two fixtures:

* ``repository``: the implementation under test;
* ``make_parent``: an async callable ``(analysis_id, expires_at) -> None`` that makes the parent
  analysis exist (a no-op for memory, an ``analysis_records`` insert for PostgreSQL).
"""

import asyncio
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest

from app.repositories.base import session_key
from app.repositories.payments import (
    AssessmentRecord,
    AssessmentSnapshot,
    ConfirmationConflict,
    ConfirmationRecord,
)
from app.schemas.analysis import AnalysisStatus, InputType
from app.schemas.payment import AssessmentOutcome, ConfirmationState, Thresholds
from app.services.payments.assess import assess_payment
from app.services.payments.context import build_context
from app.services.payments.recipient import compare_recipient
from tests.payment_helpers import make_result

T0 = datetime(2026, 12, 13, 10, 0, tzinfo=UTC)
EXPIRES = T0 + timedelta(hours=24)
KEY_A = session_key("3f2b6c1e-8f1a-4d0e-9a52-6a0c0d6f2b11")
KEY_B = session_key("9c1d2e3f-0a1b-4c2d-8e3f-4a5b6c7d8e9f")


def make_confirmation(
    analysis_id: UUID,
    *,
    key: str = KEY_A,
    amount: str = "1200.00",
    revision: int = 1,
    confirmation_id: UUID | None = None,
    kind: ConfirmationState = ConfirmationState.CUSTOMER_CONFIRMED,
    candidate_id: str | None = "c1",
    extracted: str | None = "1200.00",
    differs: bool = False,
    expires_at: datetime = EXPIRES,
) -> ConfirmationRecord:
    return ConfirmationRecord(
        confirmation_id=confirmation_id or uuid4(),
        analysis_id=analysis_id,
        session_key=key,
        kind=kind,
        amount=Decimal(amount),
        currency="INR",
        revision=revision,
        candidate_id=candidate_id,
        extracted_amount=None if extracted is None else Decimal(extracted),
        differs_from_extracted=differs,
        created_at=T0,
        updated_at=T0,
        expires_at=expires_at,
    )


def make_assessment(
    analysis_id: UUID,
    *,
    key: str = KEY_A,
    confirmation: ConfirmationRecord | None = None,
    proposed: str = "4999.00",
    expires_at: datetime = EXPIRES,
) -> AssessmentRecord:
    result = make_result(
        amounts=[
            {"amount": "499.00", "currency": "INR", "role": "requested", "grounding": "grounded"}
        ],
        requested="499.00",
        grounding="grounded",
    )
    context = build_context(result, input_type=InputType.TEXT, status=AnalysisStatus.COMPLETED)
    detail = assess_payment(
        context,
        proposed_amount=Decimal(proposed),
        proposed_currency="INR",
        recipient=compare_recipient(result, None),
    )
    return AssessmentRecord(
        assessment_id=uuid4(),
        analysis_id=analysis_id,
        session_key=key,
        confirmation_id=None if confirmation is None else confirmation.confirmation_id,
        confirmation_revision=None if confirmation is None else confirmation.revision,
        outcome=detail.outcome,
        proposed_amount=Decimal(proposed),
        snapshot=AssessmentSnapshot(
            detail=detail,
            thresholds=Thresholds(
                significant_percent=Decimal("10"), significant_min_amount=Decimal("10.00")
            ),
            directory_version="1",
            schema_version="1",
        ),
        created_at=T0,
        expires_at=expires_at,
    )


class PaymentRepositoryContract:
    """Tests shared by the memory and PostgreSQL payment repositories."""

    # ---- confirmations -------------------------------------------------------------------
    async def test_a_confirmation_round_trips_with_exact_decimals(
        self, repository, make_parent, analysis_id
    ):
        await make_parent(analysis_id, EXPIRES)
        record = make_confirmation(analysis_id, amount="1250.05", differs=True, extracted="1200.00")
        saved = await repository.save_confirmation(record, expected_current_id=None)
        loaded = await repository.get_confirmation(analysis_id, KEY_A, now=T0)
        assert saved == record
        assert loaded == record
        assert isinstance(loaded.amount, Decimal) and loaded.amount == Decimal("1250.05")
        assert loaded.extracted_amount == Decimal("1200.00")

    async def test_no_confirmation_gives_none(self, repository, make_parent, analysis_id):
        await make_parent(analysis_id, EXPIRES)
        assert await repository.get_confirmation(analysis_id, KEY_A, now=T0) is None

    async def test_another_session_gets_none(self, repository, make_parent, analysis_id):
        await make_parent(analysis_id, EXPIRES)
        await repository.save_confirmation(make_confirmation(analysis_id), expected_current_id=None)
        assert await repository.get_confirmation(analysis_id, KEY_B, now=T0) is None

    async def test_a_confirmation_is_not_returned_at_or_after_its_expiry(
        self, repository, make_parent, analysis_id
    ):
        await make_parent(analysis_id, EXPIRES)
        await repository.save_confirmation(make_confirmation(analysis_id), expected_current_id=None)
        before = await repository.get_confirmation(
            analysis_id, KEY_A, now=EXPIRES - timedelta(microseconds=1)
        )
        assert before is not None
        assert await repository.get_confirmation(analysis_id, KEY_A, now=EXPIRES) is None
        assert (
            await repository.get_confirmation(analysis_id, KEY_A, now=EXPIRES + timedelta(hours=1))
            is None
        )

    async def test_replacing_keeps_one_current_confirmation_and_the_new_revision(
        self, repository, make_parent, analysis_id
    ):
        await make_parent(analysis_id, EXPIRES)
        first = make_confirmation(analysis_id)
        await repository.save_confirmation(first, expected_current_id=None)
        second = make_confirmation(
            analysis_id,
            amount="1250.00",
            revision=2,
            kind=ConfirmationState.CUSTOMER_CORRECTED,
            candidate_id=None,
            differs=True,
        )
        await repository.save_confirmation(second, expected_current_id=first.confirmation_id)
        loaded = await repository.get_confirmation(analysis_id, KEY_A, now=T0)
        assert loaded == second
        assert loaded.confirmation_id != first.confirmation_id
        assert loaded.revision == 2

    async def test_a_stale_expected_id_is_a_conflict_and_changes_nothing(
        self, repository, make_parent, analysis_id
    ):
        await make_parent(analysis_id, EXPIRES)
        first = make_confirmation(analysis_id)
        await repository.save_confirmation(first, expected_current_id=None)
        newer = make_confirmation(analysis_id, amount="1250.00", revision=2, candidate_id=None)
        await repository.save_confirmation(newer, expected_current_id=first.confirmation_id)
        loser = make_confirmation(analysis_id, amount="999.00", revision=2, candidate_id=None)
        with pytest.raises(ConfirmationConflict):
            await repository.save_confirmation(loser, expected_current_id=first.confirmation_id)
        assert await repository.get_confirmation(analysis_id, KEY_A, now=T0) == newer

    async def test_creating_when_one_exists_is_a_conflict(
        self, repository, make_parent, analysis_id
    ):
        await make_parent(analysis_id, EXPIRES)
        first = make_confirmation(analysis_id)
        await repository.save_confirmation(first, expected_current_id=None)
        with pytest.raises(ConfirmationConflict):
            await repository.save_confirmation(
                make_confirmation(analysis_id, amount="999.00"), expected_current_id=None
            )
        assert await repository.get_confirmation(analysis_id, KEY_A, now=T0) == first

    async def test_replacing_when_none_exists_is_a_conflict(
        self, repository, make_parent, analysis_id
    ):
        await make_parent(analysis_id, EXPIRES)
        with pytest.raises(ConfirmationConflict):
            await repository.save_confirmation(
                make_confirmation(analysis_id, revision=2), expected_current_id=uuid4()
            )
        assert await repository.get_confirmation(analysis_id, KEY_A, now=T0) is None

    async def test_concurrent_first_confirmations_produce_exactly_one_winner(
        self, repository, make_parent, analysis_id
    ):
        await make_parent(analysis_id, EXPIRES)
        records = [make_confirmation(analysis_id, amount=f"{100 + i}.00") for i in range(8)]
        results = await asyncio.gather(
            *(repository.save_confirmation(r, expected_current_id=None) for r in records),
            return_exceptions=True,
        )
        winners = [r for r in results if not isinstance(r, BaseException)]
        losers = [r for r in results if isinstance(r, ConfirmationConflict)]
        assert len(winners) == 1
        assert len(losers) == 7
        assert await repository.get_confirmation(analysis_id, KEY_A, now=T0) == winners[0]

    async def test_concurrent_replacements_never_repeat_a_revision_or_lose_the_chain(
        self, repository, make_parent, analysis_id
    ):
        await make_parent(analysis_id, EXPIRES)
        first = make_confirmation(analysis_id)
        await repository.save_confirmation(first, expected_current_id=None)
        records = [
            make_confirmation(analysis_id, amount=f"{200 + i}.00", revision=2, candidate_id=None)
            for i in range(6)
        ]
        results = await asyncio.gather(
            *(
                repository.save_confirmation(r, expected_current_id=first.confirmation_id)
                for r in records
            ),
            return_exceptions=True,
        )
        assert sum(1 for r in results if not isinstance(r, BaseException)) == 1
        assert sum(1 for r in results if isinstance(r, ConfirmationConflict)) == 5
        loaded = await repository.get_confirmation(analysis_id, KEY_A, now=T0)
        assert loaded.revision == 2 and loaded.confirmation_id in {
            r.confirmation_id for r in records
        }

    async def test_confirmations_of_different_analyses_are_independent(
        self, repository, make_parent
    ):
        a, b = uuid4(), uuid4()
        await make_parent(a, EXPIRES)
        await make_parent(b, EXPIRES)
        await repository.save_confirmation(make_confirmation(a), expected_current_id=None)
        await repository.save_confirmation(
            make_confirmation(b, amount="75.00"), expected_current_id=None
        )
        assert (await repository.get_confirmation(a, KEY_A, now=T0)).amount == Decimal("1200.00")
        assert (await repository.get_confirmation(b, KEY_A, now=T0)).amount == Decimal("75.00")

    # ---- assessments ---------------------------------------------------------------------
    async def test_an_assessment_round_trips_with_its_snapshot(
        self, repository, make_parent, analysis_id
    ):
        await make_parent(analysis_id, EXPIRES)
        record = make_assessment(analysis_id)
        await repository.add_assessment(record)
        loaded = await repository.get_assessment(record.assessment_id, KEY_A, now=T0)
        assert loaded == record
        assert loaded.proposed_amount == Decimal("4999.00")
        assert loaded.outcome in set(AssessmentOutcome)
        assert loaded.snapshot.detail.amounts.proposed.amount == Decimal("4999.00")

    async def test_an_assessment_is_hidden_from_another_session_and_after_expiry(
        self, repository, make_parent, analysis_id
    ):
        await make_parent(analysis_id, EXPIRES)
        record = make_assessment(analysis_id)
        await repository.add_assessment(record)
        assert await repository.get_assessment(record.assessment_id, KEY_B, now=T0) is None
        assert await repository.get_assessment(uuid4(), KEY_A, now=T0) is None
        assert await repository.get_assessment(record.assessment_id, KEY_A, now=EXPIRES) is None
        assert (
            await repository.get_assessment(
                record.assessment_id, KEY_A, now=EXPIRES - timedelta(seconds=1)
            )
            is not None
        )

    async def test_replacing_a_confirmation_leaves_an_earlier_assessment_untouched(
        self, repository, make_parent, analysis_id
    ):
        await make_parent(analysis_id, EXPIRES)
        first = make_confirmation(analysis_id)
        await repository.save_confirmation(first, expected_current_id=None)
        historical = make_assessment(analysis_id, confirmation=first)
        await repository.add_assessment(historical)
        second = make_confirmation(analysis_id, amount="1250.00", revision=2, candidate_id=None)
        await repository.save_confirmation(second, expected_current_id=first.confirmation_id)
        loaded = await repository.get_assessment(historical.assessment_id, KEY_A, now=T0)
        assert loaded == historical
        assert loaded.confirmation_id == first.confirmation_id
        assert loaded.confirmation_revision == 1

    async def test_a_returned_assessment_cannot_change_the_stored_one(
        self, repository, make_parent, analysis_id
    ):
        await make_parent(analysis_id, EXPIRES)
        record = make_assessment(analysis_id)
        await repository.add_assessment(record)
        loaded = await repository.get_assessment(record.assessment_id, KEY_A, now=T0)
        loaded.snapshot.detail.limitations.append("tampered")
        again = await repository.get_assessment(record.assessment_id, KEY_A, now=T0)
        assert again == record

    # ---- expiry cleanup ------------------------------------------------------------------
    async def test_delete_expired_removes_only_expired_records_and_respects_the_limit(
        self, repository, make_parent
    ):
        old_ids = [uuid4() for _ in range(3)]
        live = uuid4()
        past = T0 - timedelta(hours=1)
        for analysis in old_ids:
            await make_parent(analysis, past)
            await repository.save_confirmation(
                make_confirmation(analysis, expires_at=past), expected_current_id=None
            )
        await make_parent(live, EXPIRES)
        await repository.save_confirmation(make_confirmation(live), expected_current_id=None)
        removed = await repository.delete_expired(now=T0, limit=2)
        assert removed == 2
        removed_more = await repository.delete_expired(now=T0, limit=10)
        assert removed_more == 1
        assert await repository.delete_expired(now=T0, limit=10) == 0
        assert await repository.get_confirmation(live, KEY_A, now=T0) is not None

    async def test_delete_expired_also_removes_expired_assessments(self, repository, make_parent):
        analysis = uuid4()
        past = T0 - timedelta(hours=1)
        await make_parent(analysis, past)
        record = make_assessment(analysis, expires_at=past)
        await repository.add_assessment(record)
        assert await repository.delete_expired(now=T0, limit=10) >= 1
        assert await repository.get_assessment(record.assessment_id, KEY_A, now=past) is None
