"""PostgreSQL incident repository.

Same rules as the other PostgreSQL repositories: one short session per operation, writes inside
``session.begin()`` (commit on success, rollback on any error), reads enforce the identifier, the
session key and logical expiry (``expires_at > now``) in SQL, and driver text is never carried
forward. No session or transaction is held across an AI call: each method here is one short
statement or two.

* ``add``: ``INSERT``. SQLSTATE 23505 (unique violation, the demo reference) is
  ``ReferenceCollision``.
* ``replace``: ``UPDATE ... WHERE id AND session_key AND revision = expected AND
  expires_at > now``.
  Zero rows is ``RevisionConflict``. It never writes ``ai_draft_count``, ``created_at``, the
  reference or the owner, so an ordinary edit can neither reset nor race the AI allowance.
* ``reserve_ai_draft``: one atomic ``UPDATE ... SET ai_draft_count = ai_draft_count + 1 WHERE
  ... AND ai_draft_count < limit AND status <> 'closed_by_customer'``. Concurrent callers are
  serialised by the row lock for the length of that single statement only, so exactly ``limit``
  of them can win.
Stored JSON documents are validated by Pydantic whenever they are read. A document that no longer
validates is ``RepositoryError`` ("corrupt"), never partly trusted data.
"""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import delete, select, text, update
from sqlalchemy import exc as sa_exc
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.logging import get_logger, log_event
from app.db.engine import build_sessionmaker
from app.db.models import IncidentRow
from app.repositories.base import RepositoryError
from app.repositories.incidents import (
    IncidentRecord,
    ReferenceCollision,
    ReserveResult,
    RevisionConflict,
)
from app.repositories.postgres import PostgresRepository
from app.repositories.postgres_payments import _UNIQUE_VIOLATION, _sqlstate
from app.schemas.incident import (
    CustomerFacts,
    DraftView,
    IncidentStatus,
    ProtectionPlan,
    TimelineEvent,
)

logger = get_logger("postgres_incidents")

_CLOSED = IncidentStatus.CLOSED_BY_CUSTOMER.value


class PostgresIncidentRepository:
    durability: Literal["ephemeral", "durable"] = "durable"

    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine
        self._sessions = build_sessionmaker(engine)

    @staticmethod
    def _documents(record: IncidentRecord) -> dict:
        """Everything a write stores. Money is a decimal string (``mode="json"``)."""
        return {
            "primary_category": record.primary_category.value,
            "status": record.status.value,
            "language": record.language.value,
            "analysis_id": record.analysis_id,
            "assessment_id": record.assessment_id,
            "source_expires_at": record.source_expires_at,
            "facts": record.facts.model_dump(mode="json"),
            "plan": record.plan.model_dump(mode="json"),
            "draft": None if record.draft is None else record.draft.model_dump(mode="json"),
            "draft_stale": record.draft_stale,
            "timeline": [event.model_dump(mode="json") for event in record.timeline],
            "revision": record.revision,
            "updated_at": record.updated_at,
            "expires_at": record.expires_at,
        }

    async def add(self, record: IncidentRecord) -> None:
        row = IncidentRow(
            id=record.id,
            demo_reference=record.demo_reference,
            session_key=record.session_key,
            ai_draft_count=record.ai_draft_count,
            created_at=record.created_at,
            **self._documents(record),
        )
        try:
            async with self._sessions() as session, session.begin():
                session.add(row)
        except sa_exc.IntegrityError as exc:
            if _sqlstate(exc) == _UNIQUE_VIOLATION:
                raise ReferenceCollision("the demo reference is already in use") from None
            raise PostgresRepository._translate("add_incident", exc) from None
        except (TimeoutError, sa_exc.SQLAlchemyError, OSError) as exc:
            raise PostgresRepository._translate("add_incident", exc) from None

    async def get(
        self, incident_id: UUID, session_key: str, *, now: datetime
    ) -> IncidentRecord | None:
        statement = select(IncidentRow).where(
            IncidentRow.id == incident_id,
            IncidentRow.session_key == session_key,
            IncidentRow.expires_at > now,
        )
        try:
            async with self._sessions() as session:
                row = (await session.execute(statement)).scalar_one_or_none()
                return None if row is None else self._to_record(row)
        except RepositoryError:
            raise
        except (TimeoutError, sa_exc.SQLAlchemyError, OSError) as exc:
            raise PostgresRepository._translate("get_incident", exc) from None

    @staticmethod
    def _to_record(row: IncidentRow) -> IncidentRecord:
        try:
            return IncidentRecord(
                id=row.id,
                demo_reference=row.demo_reference,
                session_key=row.session_key,
                primary_category=row.primary_category,  # type: ignore[arg-type]
                status=row.status,  # type: ignore[arg-type]
                language=row.language,  # type: ignore[arg-type]
                analysis_id=row.analysis_id,
                assessment_id=row.assessment_id,
                source_expires_at=row.source_expires_at,
                facts=CustomerFacts.model_validate(row.facts),
                plan=ProtectionPlan.model_validate(row.plan),
                draft=None if row.draft is None else DraftView.model_validate(row.draft),
                draft_stale=row.draft_stale,
                timeline=[TimelineEvent.model_validate(item) for item in row.timeline],
                ai_draft_count=row.ai_draft_count,
                revision=row.revision,
                created_at=row.created_at,
                updated_at=row.updated_at,
                expires_at=row.expires_at,
            )
        except (ValueError, ValidationError):
            log_event(logger, "db.corrupt_record", level=40, table="incidents")
            raise RepositoryError("stored incident is invalid") from None

    async def replace(
        self, record: IncidentRecord, *, expected_revision: int, now: datetime
    ) -> None:
        statement = (
            update(IncidentRow)
            .where(
                IncidentRow.id == record.id,
                IncidentRow.session_key == record.session_key,
                IncidentRow.revision == expected_revision,
                IncidentRow.expires_at > now,
            )
            .values(**self._documents(record))
        )
        try:
            async with self._sessions() as session, session.begin():
                result = await session.execute(statement)
                if result.rowcount != 1:
                    raise RevisionConflict("the incident changed")
        except RepositoryError:
            raise
        except (TimeoutError, sa_exc.SQLAlchemyError, OSError) as exc:
            raise PostgresRepository._translate("replace_incident", exc) from None

    async def reserve_ai_draft(
        self, incident_id: UUID, session_key: str, *, now: datetime, limit: int
    ) -> ReserveResult:
        reserve = (
            update(IncidentRow)
            .where(
                IncidentRow.id == incident_id,
                IncidentRow.session_key == session_key,
                IncidentRow.expires_at > now,
                IncidentRow.status != _CLOSED,
                IncidentRow.ai_draft_count < limit,
            )
            .values(ai_draft_count=IncidentRow.ai_draft_count + 1)
        )
        try:
            async with self._sessions() as session, session.begin():
                if (await session.execute(reserve)).rowcount == 1:
                    return ReserveResult.RESERVED
                row = (
                    await session.execute(
                        select(IncidentRow.status, IncidentRow.ai_draft_count).where(
                            IncidentRow.id == incident_id,
                            IncidentRow.session_key == session_key,
                            IncidentRow.expires_at > now,
                        )
                    )
                ).one_or_none()
            if row is None or row.status == _CLOSED:
                return ReserveResult.UNAVAILABLE
            return ReserveResult.LIMIT_REACHED
        except (TimeoutError, sa_exc.SQLAlchemyError, OSError) as exc:
            raise PostgresRepository._translate("reserve_ai_draft", exc) from None

    async def release_ai_draft(self, incident_id: UUID, session_key: str) -> None:
        statement = (
            update(IncidentRow)
            .where(
                IncidentRow.id == incident_id,
                IncidentRow.session_key == session_key,
                IncidentRow.ai_draft_count > 0,
            )
            .values(ai_draft_count=IncidentRow.ai_draft_count - 1)
        )
        try:
            async with self._sessions() as session, session.begin():
                await session.execute(statement)
        except (TimeoutError, sa_exc.SQLAlchemyError, OSError) as exc:
            raise PostgresRepository._translate("release_ai_draft", exc) from None

    async def delete_expired(self, *, now: datetime, limit: int) -> int:
        """Delete at most ``limit`` expired rows, oldest first. Returns the number deleted."""
        expired = (
            select(IncidentRow.id)
            .where(IncidentRow.expires_at <= now)
            .order_by(IncidentRow.expires_at)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        try:
            async with self._sessions() as session, session.begin():
                result = await session.execute(
                    delete(IncidentRow).where(IncidentRow.id.in_(expired))
                )
                return result.rowcount or 0
        except (TimeoutError, sa_exc.SQLAlchemyError, OSError) as exc:
            raise PostgresRepository._translate("delete_expired_incidents", exc) from None

    async def ping(self) -> bool:
        try:
            async with self._sessions() as session:
                await session.execute(text("SELECT 1"))
            return True
        except (TimeoutError, sa_exc.SQLAlchemyError, OSError):
            return False

    async def aclose(self) -> None:
        await self._engine.dispose()
