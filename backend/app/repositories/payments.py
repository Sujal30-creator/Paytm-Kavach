"""Payment storage contract and the in-memory implementation.

Two kinds of record, both owned by one analysis and one session:

* ``ConfirmationRecord``: the customer's current confirmation. There is exactly one per analysis.
  A replacement keeps the analysis, gets a new ``confirmation_id`` and ``revision + 1``.
* ``AssessmentRecord``: an immutable snapshot of one assessment. It records which confirmation
  (id and revision) it used, but holds no foreign key to it, so replacing the confirmation never
  deletes, changes or invalidates an earlier assessment. The snapshot itself carries the expected
  amount and its provenance as they were when it was created.

Expiry is inherited: every record's ``expires_at`` is the analysis expiry, and a record is never
returned at or after it. A confirmation is written with compare-and-swap (``expected_current_id``),
so two concurrent requests can never create two current confirmations, repeat a revision or lose an
update. A losing writer gets ``ConfirmationConflict`` and the service re-reads and decides again.

Neither record stores a message, an image, a typed payee handle or the original session id.
"""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Literal, Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.repositories.base import RepositoryError
from app.schemas.payment import AssessmentDetail, AssessmentOutcome, ConfirmationState, Thresholds


class ParentRecordMissing(RepositoryError):
    """The analysis a record belongs to no longer exists (for example it was just purged)."""


class ConfirmationConflict(RepositoryError):
    """The stored confirmation is no longer the one the writer read. Re-read and decide again."""


@dataclass(frozen=True)
class ConfirmationRecord:
    confirmation_id: UUID
    analysis_id: UUID
    session_key: str
    kind: ConfirmationState  # CUSTOMER_CONFIRMED or CUSTOMER_CORRECTED
    amount: Decimal
    currency: str
    revision: int
    candidate_id: str | None  # set for a confirmed candidate
    extracted_amount: Decimal | None  # the original reading (a single candidate), if there was one
    differs_from_extracted: bool
    created_at: datetime
    updated_at: datetime
    expires_at: datetime  # always the analysis expiry


class AssessmentSnapshot(BaseModel):
    """Everything needed to show a historical assessment again without recomputing it."""

    model_config = ConfigDict(frozen=True)

    detail: AssessmentDetail
    thresholds: Thresholds
    directory_version: str
    schema_version: str


class AssessmentRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    assessment_id: UUID
    analysis_id: UUID
    session_key: str
    confirmation_id: UUID | None  # the confirmation this assessment used, if any (no foreign key)
    confirmation_revision: int | None
    outcome: AssessmentOutcome
    proposed_amount: Decimal
    snapshot: AssessmentSnapshot
    created_at: datetime
    expires_at: datetime


class PaymentRepository(Protocol):
    durability: Literal["ephemeral", "durable"]

    async def get_confirmation(
        self, analysis_id: UUID, session_key: str, *, now: datetime
    ) -> ConfirmationRecord | None:
        """The current confirmation, or ``None`` if there is none, it is another session's, or it
        has expired."""
        ...

    async def save_confirmation(
        self, record: ConfirmationRecord, *, expected_current_id: UUID | None
    ) -> ConfirmationRecord:
        """Create (``expected_current_id is None``) or replace the confirmation for the analysis.

        Raises ``ConfirmationConflict`` if the stored confirmation is not the expected one, and
        ``ParentRecordMissing`` if the analysis no longer exists."""
        ...

    async def add_assessment(self, record: AssessmentRecord) -> None: ...

    async def get_assessment(
        self, assessment_id: UUID, session_key: str, *, now: datetime
    ) -> AssessmentRecord | None: ...

    async def delete_expired(self, *, now: datetime, limit: int) -> int: ...

    async def aclose(self) -> None: ...


class InMemoryPaymentRepository:
    """Bounded, single event loop. No method awaits between a check and the update that depends on
    it, so concurrent requests cannot interleave inside an operation."""

    durability: Literal["ephemeral", "durable"] = "ephemeral"

    def __init__(self, max_records: int = 1000) -> None:
        self._max = max_records
        self._confirmations: dict[UUID, ConfirmationRecord] = {}  # analysis_id -> current
        self._assessments: dict[UUID, AssessmentRecord] = {}  # insertion ordered, oldest first

    def __len__(self) -> int:
        return len(self._confirmations) + len(self._assessments)

    async def get_confirmation(
        self, analysis_id: UUID, session_key: str, *, now: datetime
    ) -> ConfirmationRecord | None:
        record = self._confirmations.get(analysis_id)
        if record is None or record.session_key != session_key or record.expires_at <= now:
            return None
        return record  # frozen, so it can be shared

    async def save_confirmation(
        self, record: ConfirmationRecord, *, expected_current_id: UUID | None
    ) -> ConfirmationRecord:
        current = self._confirmations.get(record.analysis_id)
        current_id = current.confirmation_id if current is not None else None
        if current_id != expected_current_id:
            raise ConfirmationConflict("the confirmation changed")
        if current is None:
            while len(self._confirmations) >= self._max:
                self._confirmations.pop(next(iter(self._confirmations)))  # evict the oldest
        self._confirmations[record.analysis_id] = record
        return record

    async def add_assessment(self, record: AssessmentRecord) -> None:
        while len(self._assessments) >= self._max:
            self._assessments.pop(next(iter(self._assessments)))
        self._assessments[record.assessment_id] = record

    async def get_assessment(
        self, assessment_id: UUID, session_key: str, *, now: datetime
    ) -> AssessmentRecord | None:
        record = self._assessments.get(assessment_id)
        if record is None or record.session_key != session_key or record.expires_at <= now:
            return None
        return record.model_copy(deep=True)

    async def delete_expired(self, *, now: datetime, limit: int) -> int:
        removed = 0
        for analysis_id in [k for k, c in self._confirmations.items() if c.expires_at <= now]:
            if removed >= limit:
                return removed
            del self._confirmations[analysis_id]
            removed += 1
        for assessment_id in [k for k, a in self._assessments.items() if a.expires_at <= now]:
            if removed >= limit:
                return removed
            del self._assessments[assessment_id]
            removed += 1
        return removed

    async def aclose(self) -> None:
        self._confirmations.clear()
        self._assessments.clear()
