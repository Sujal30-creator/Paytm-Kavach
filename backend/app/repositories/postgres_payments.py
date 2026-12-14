"""PostgreSQL payment repository (confirmations and assessment snapshots).

Same rules as the analysis repository: one short session per operation, writes inside
``session.begin()``, reads enforce the session key and logical expiry in SQL, and driver text is
never carried forward.

Confirmation writes are compare-and-swap in SQL, so concurrent requests can never leave two current
confirmations or repeat a revision:

* create: ``INSERT``. The unique constraint on ``analysis_id`` makes a second creator fail
  (SQLSTATE 23505), which becomes ``ConfirmationConflict``;
* replace: ``UPDATE ... WHERE id = <expected> AND session_key = <key>``. If another writer got
  there first the row no longer has that id, zero rows match, and the loser gets
  ``ConfirmationConflict``.

A missing parent analysis (foreign key violation, SQLSTATE 23503) becomes ``ParentRecordMissing``.
Assessments hold no foreign key to a confirmation, so replacing one never touches them.
"""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import delete, select, update
from sqlalchemy import exc as sa_exc
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.logging import get_logger, log_event
from app.db.engine import build_sessionmaker
from app.db.models import PaymentAssessmentRow, PaymentConfirmationRow
from app.repositories.base import RepositoryError
from app.repositories.payments import (
    AssessmentRecord,
    AssessmentSnapshot,
    ConfirmationConflict,
    ConfirmationRecord,
    ParentRecordMissing,
)
from app.repositories.postgres import PostgresRepository
from app.schemas.payment import ConfirmationState

logger = get_logger("postgres_payments")

_UNIQUE_VIOLATION = "23505"
_FOREIGN_KEY_VIOLATION = "23503"


def _sqlstate(exc: BaseException) -> str | None:
    """The SQLSTATE of a driver error, wherever the driver exposes it."""
    seen: set[int] = set()
    current: BaseException | None = getattr(exc, "orig", exc)
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        for name in ("sqlstate", "pgcode"):
            value = getattr(current, name, None)
            if isinstance(value, str):
                return value
        current = current.__cause__ or current.__context__
    return None


class PostgresPaymentRepository:
    durability: Literal["ephemeral", "durable"] = "durable"

    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine
        self._sessions = build_sessionmaker(engine)

    # ---- confirmations -------------------------------------------------------------------
    async def get_confirmation(
        self, analysis_id: UUID, session_key: str, *, now: datetime
    ) -> ConfirmationRecord | None:
        statement = select(PaymentConfirmationRow).where(
            PaymentConfirmationRow.analysis_id == analysis_id,
            PaymentConfirmationRow.session_key == session_key,
            PaymentConfirmationRow.expires_at > now,
        )
        try:
            async with self._sessions() as session:
                row = (await session.execute(statement)).scalar_one_or_none()
                return None if row is None else self._to_confirmation(row)
        except RepositoryError:
            raise
        except (TimeoutError, sa_exc.SQLAlchemyError, OSError) as exc:
            raise PostgresRepository._translate("get_confirmation", exc) from None

    async def save_confirmation(
        self, record: ConfirmationRecord, *, expected_current_id: UUID | None
    ) -> ConfirmationRecord:
        try:
            async with self._sessions() as session, session.begin():
                if expected_current_id is None:
                    session.add(
                        PaymentConfirmationRow(
                            id=record.confirmation_id,
                            analysis_id=record.analysis_id,
                            session_key=record.session_key,
                            kind=record.kind.value,
                            candidate_id=record.candidate_id,
                            amount=record.amount,
                            currency=record.currency,
                            extracted_amount=record.extracted_amount,
                            differs_from_extracted=record.differs_from_extracted,
                            revision=record.revision,
                            created_at=record.created_at,
                            updated_at=record.updated_at,
                            expires_at=record.expires_at,
                        )
                    )
                    await session.flush()
                else:
                    result = await session.execute(
                        update(PaymentConfirmationRow)
                        .where(
                            PaymentConfirmationRow.id == expected_current_id,
                            PaymentConfirmationRow.analysis_id == record.analysis_id,
                            PaymentConfirmationRow.session_key == record.session_key,
                        )
                        .values(
                            id=record.confirmation_id,
                            kind=record.kind.value,
                            candidate_id=record.candidate_id,
                            amount=record.amount,
                            currency=record.currency,
                            extracted_amount=record.extracted_amount,
                            differs_from_extracted=record.differs_from_extracted,
                            revision=record.revision,
                            updated_at=record.updated_at,
                            expires_at=record.expires_at,
                        )
                    )
                    if result.rowcount != 1:
                        raise ConfirmationConflict("the confirmation changed")
            return record
        except RepositoryError:
            raise
        except sa_exc.IntegrityError as exc:
            state = _sqlstate(exc)
            if state == _UNIQUE_VIOLATION:
                raise ConfirmationConflict("the confirmation changed") from None
            if state == _FOREIGN_KEY_VIOLATION:
                raise ParentRecordMissing("the analysis no longer exists") from None
            raise PostgresRepository._translate("save_confirmation", exc) from None
        except (TimeoutError, sa_exc.SQLAlchemyError, OSError) as exc:
            raise PostgresRepository._translate("save_confirmation", exc) from None

    @staticmethod
    def _to_confirmation(row: PaymentConfirmationRow) -> ConfirmationRecord:
        try:
            return ConfirmationRecord(
                confirmation_id=row.id,
                analysis_id=row.analysis_id,
                session_key=row.session_key,
                kind=ConfirmationState(row.kind),
                amount=row.amount,
                currency=row.currency,
                revision=row.revision,
                candidate_id=row.candidate_id,
                extracted_amount=row.extracted_amount,
                differs_from_extracted=row.differs_from_extracted,
                created_at=row.created_at,
                updated_at=row.updated_at,
                expires_at=row.expires_at,
            )
        except ValueError:
            log_event(logger, "db.corrupt_record", level=40, table="payment_confirmations")
            raise RepositoryError("stored confirmation is invalid") from None

    # ---- assessments ---------------------------------------------------------------------
    async def add_assessment(self, record: AssessmentRecord) -> None:
        row = PaymentAssessmentRow(
            id=record.assessment_id,
            analysis_id=record.analysis_id,
            session_key=record.session_key,
            confirmation_id=record.confirmation_id,
            confirmation_revision=record.confirmation_revision,
            outcome=record.outcome.value,
            proposed_amount=record.proposed_amount,
            result=record.snapshot.model_dump(mode="json"),  # money stays a decimal string
            created_at=record.created_at,
            expires_at=record.expires_at,
        )
        try:
            async with self._sessions() as session, session.begin():
                session.add(row)
        except sa_exc.IntegrityError as exc:
            if _sqlstate(exc) == _FOREIGN_KEY_VIOLATION:
                raise ParentRecordMissing("the analysis no longer exists") from None
            raise PostgresRepository._translate("add_assessment", exc) from None
        except (TimeoutError, sa_exc.SQLAlchemyError, OSError) as exc:
            raise PostgresRepository._translate("add_assessment", exc) from None

    async def get_assessment(
        self, assessment_id: UUID, session_key: str, *, now: datetime
    ) -> AssessmentRecord | None:
        statement = select(PaymentAssessmentRow).where(
            PaymentAssessmentRow.id == assessment_id,
            PaymentAssessmentRow.session_key == session_key,
            PaymentAssessmentRow.expires_at > now,
        )
        try:
            async with self._sessions() as session:
                row = (await session.execute(statement)).scalar_one_or_none()
                return None if row is None else self._to_assessment(row)
        except RepositoryError:
            raise
        except (TimeoutError, sa_exc.SQLAlchemyError, OSError) as exc:
            raise PostgresRepository._translate("get_assessment", exc) from None

    @staticmethod
    def _to_assessment(row: PaymentAssessmentRow) -> AssessmentRecord:
        try:
            return AssessmentRecord(
                assessment_id=row.id,
                analysis_id=row.analysis_id,
                session_key=row.session_key,
                confirmation_id=row.confirmation_id,
                confirmation_revision=row.confirmation_revision,
                outcome=row.outcome,  # type: ignore[arg-type]
                proposed_amount=row.proposed_amount,
                snapshot=AssessmentSnapshot.model_validate(row.result),
                created_at=row.created_at,
                expires_at=row.expires_at,
            )
        except (ValueError, ValidationError):
            log_event(logger, "db.corrupt_record", level=40, table="payment_assessments")
            raise RepositoryError("stored assessment is invalid") from None

    # ---- housekeeping --------------------------------------------------------------------
    async def delete_expired(self, *, now: datetime, limit: int) -> int:
        """Delete at most ``limit`` expired rows across both tables. Returns the number deleted."""
        removed = 0
        try:
            for table in (PaymentConfirmationRow, PaymentAssessmentRow):
                if removed >= limit:
                    break
                expired = (
                    select(table.id)
                    .where(table.expires_at <= now)
                    .order_by(table.expires_at)
                    .limit(limit - removed)
                    .with_for_update(skip_locked=True)
                )
                async with self._sessions() as session, session.begin():
                    result = await session.execute(delete(table).where(table.id.in_(expired)))
                    removed += result.rowcount or 0
            return removed
        except (TimeoutError, sa_exc.SQLAlchemyError, OSError) as exc:
            raise PostgresRepository._translate("delete_expired_payments", exc) from None

    async def aclose(self) -> None:
        await self._engine.dispose()
