"""Incident storage contract and the bounded in-memory implementation.

One record per incident, owned by one session (stored only as the SHA-256 ``session_key``). The
record holds the customer-confirmed facts (description already redacted), the protection plan
snapshot, the current complaint draft (if any), the timeline and counters. It never holds a
message, an image, a raw session id or a raw description.

Rules shared by every implementation (a contract suite checks both):

* Reads return ``None`` for a missing, expired or other-session incident. They are
  indistinguishable. The demo reference is not a credential and cannot be used to read.
* ``replace`` is compare-and-swap on ``revision``. A losing writer gets ``RevisionConflict`` and
  must re-read. ``replace`` never changes ``ai_draft_count`` or ``created_at`` or the reference.
* ``reserve_ai_draft`` is an atomic counter increment guarded by the cap and the lifecycle. It is
  independent of ``revision`` (an ordinary edit neither resets nor races it). It counts *admitted AI
  drafting operations*, not provider attempts and not successful drafts, and it is taken before any
  provider call so concurrent requests cannot all spend the last allowance.
* No method holds a lock or a transaction while an AI provider runs: each is a short operation.
"""

from datetime import datetime
from enum import StrEnum
from typing import Literal, Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.repositories.base import RepositoryError
from app.schemas.incident import (
    CustomerFacts,
    DraftView,
    IncidentCategory,
    IncidentStatus,
    Language,
    ProtectionPlan,
    TimelineEvent,
)

MAX_REVISION = 41  # 40 customer-visible revisions plus the final close
MAX_TIMELINE_EVENTS = 60


class RevisionConflict(RepositoryError):
    """The stored revision is not the one the writer read, or the incident is gone."""


class ReferenceCollision(RepositoryError):
    """The generated demo reference is already in use. Generate another and retry."""


class ReserveResult(StrEnum):
    RESERVED = "reserved"
    LIMIT_REACHED = "limit_reached"
    UNAVAILABLE = "unavailable"  # missing, expired, other session or closed (indistinguishable)


class IncidentRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: UUID
    demo_reference: str
    session_key: str
    primary_category: IncidentCategory
    status: IncidentStatus
    language: Language
    analysis_id: UUID | None = None
    assessment_id: UUID | None = None
    source_expires_at: datetime | None = None
    facts: CustomerFacts
    plan: ProtectionPlan
    draft: DraftView | None = None
    draft_stale: bool = False
    timeline: list[TimelineEvent] = Field(default_factory=list)
    ai_draft_count: int = 0
    revision: int = 1
    created_at: datetime
    updated_at: datetime
    expires_at: datetime


class IncidentRepository(Protocol):
    durability: Literal["ephemeral", "durable"]

    async def add(self, record: IncidentRecord) -> None:
        """Store a new incident. Raises ``ReferenceCollision`` for a duplicate demo reference."""
        ...

    async def get(
        self, incident_id: UUID, session_key: str, *, now: datetime
    ) -> IncidentRecord | None: ...

    async def replace(
        self, record: IncidentRecord, *, expected_revision: int, now: datetime
    ) -> None:
        """Replace the mutable parts when the stored revision equals ``expected_revision``.

        ``record.revision`` is the new revision. ``ai_draft_count``, ``created_at``, the reference
        and the owner are never overwritten. Raises ``RevisionConflict`` if the revision differs or
        the incident is missing, expired or another session's.
        """
        ...

    async def reserve_ai_draft(
        self, incident_id: UUID, session_key: str, *, now: datetime, limit: int
    ) -> ReserveResult: ...

    async def release_ai_draft(self, incident_id: UUID, session_key: str) -> None: ...

    async def delete_expired(self, *, now: datetime, limit: int) -> int: ...

    async def ping(self) -> bool: ...

    async def aclose(self) -> None: ...


class InMemoryIncidentRepository:
    """Bounded, single event loop. No method awaits between a check and the update that depends
    on it, so concurrent requests cannot interleave inside an operation."""

    durability: Literal["ephemeral", "durable"] = "ephemeral"

    def __init__(self, max_records: int = 1000) -> None:
        self._max = max_records
        self._records: dict[UUID, IncidentRecord] = {}  # insertion ordered, oldest first
        self._references: dict[str, UUID] = {}

    def __len__(self) -> int:
        return len(self._records)

    def _drop(self, incident_id: UUID) -> None:
        record = self._records.pop(incident_id, None)
        if record is not None:
            self._references.pop(record.demo_reference, None)

    def _live(self, incident_id: UUID, session_key: str, now: datetime) -> IncidentRecord | None:
        record = self._records.get(incident_id)
        if record is None or record.session_key != session_key or record.expires_at <= now:
            return None
        return record

    async def add(self, record: IncidentRecord) -> None:
        if record.demo_reference in self._references or record.id in self._records:
            raise ReferenceCollision("the demo reference is already in use")
        while len(self._records) >= self._max:
            self._drop(next(iter(self._records)))  # evict the oldest
        self._records[record.id] = record
        self._references[record.demo_reference] = record.id

    async def get(
        self, incident_id: UUID, session_key: str, *, now: datetime
    ) -> IncidentRecord | None:
        record = self._live(incident_id, session_key, now)
        return None if record is None else record.model_copy(deep=True)

    async def replace(
        self, record: IncidentRecord, *, expected_revision: int, now: datetime
    ) -> None:
        current = self._live(record.id, record.session_key, now)
        if current is None or current.revision != expected_revision:
            raise RevisionConflict("the incident changed")
        self._records[record.id] = record.model_copy(
            update={
                "ai_draft_count": current.ai_draft_count,
                "created_at": current.created_at,
                "demo_reference": current.demo_reference,
            },
            deep=True,
        )

    async def reserve_ai_draft(
        self, incident_id: UUID, session_key: str, *, now: datetime, limit: int
    ) -> ReserveResult:
        current = self._live(incident_id, session_key, now)
        if current is None or current.status is IncidentStatus.CLOSED_BY_CUSTOMER:
            return ReserveResult.UNAVAILABLE
        if current.ai_draft_count >= limit:
            return ReserveResult.LIMIT_REACHED
        self._records[incident_id] = current.model_copy(
            update={"ai_draft_count": current.ai_draft_count + 1}
        )
        return ReserveResult.RESERVED

    async def release_ai_draft(self, incident_id: UUID, session_key: str) -> None:
        current = self._records.get(incident_id)
        if current is not None and current.session_key == session_key and current.ai_draft_count:
            self._records[incident_id] = current.model_copy(
                update={"ai_draft_count": current.ai_draft_count - 1}
            )

    async def delete_expired(self, *, now: datetime, limit: int) -> int:
        expired = [i for i, r in self._records.items() if r.expires_at <= now][:limit]
        for incident_id in expired:
            self._drop(incident_id)
        return len(expired)

    async def ping(self) -> bool:
        return True

    async def aclose(self) -> None:
        self._records.clear()
        self._references.clear()
