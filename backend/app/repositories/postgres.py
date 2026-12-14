"""PostgreSQL repository (durable storage for analysis records).

One short session per operation. Writes run inside ``session.begin()``: commit on success and
rollback on any error. No session is held by a request or across an AI call, so no transaction
is open while a provider is working. Reads enforce the identifier, the session key and logical
expiry (``expires_at > now``) in SQL, so a missing record, another session's record and an expired
record are indistinguishable.

Driver exceptions are translated to ``RepositoryUnavailable`` (the database cannot be reached) or
``RepositoryError`` (anything else). Driver text, statements and values are never carried
forward or logged.
"""

import asyncio
from datetime import datetime
from typing import Literal
from uuid import UUID

from sqlalchemy import delete, select, text
from sqlalchemy import exc as sa_exc
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.logging import get_logger, log_event
from app.db.engine import build_sessionmaker
from app.db.models import AnalysisRecordRow
from app.repositories.base import AnalysisRecord, RepositoryError, RepositoryUnavailable
from app.schemas.analysis import AnalysisResult

logger = get_logger("postgres")

# Failures that mean "the database cannot be used right now".
_UNAVAILABLE = (
    sa_exc.OperationalError,
    sa_exc.InterfaceError,
    sa_exc.TimeoutError,  # connection pool timeout
    sa_exc.InternalError,
    OSError,
    asyncio.TimeoutError,
)


class PostgresRepository:
    durability: Literal["ephemeral", "durable"] = "durable"

    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine
        self._sessions = build_sessionmaker(engine)

    @property
    def engine(self) -> AsyncEngine:
        """The shared engine (the payment repository reuses its pool)."""
        return self._engine

    @staticmethod
    def _translate(operation: str, exc: BaseException) -> Exception:
        """Map a driver failure to a typed, text-free exception, and log only its type."""
        if isinstance(exc, _UNAVAILABLE) or (
            isinstance(exc, sa_exc.DBAPIError) and exc.connection_invalidated
        ):
            log_event(
                logger,
                "db.unavailable",
                level=40,
                operation=operation,
                error_type=type(exc).__name__,
            )
            return RepositoryUnavailable()
        log_event(logger, "db.error", level=40, operation=operation, error_type=type(exc).__name__)
        return RepositoryError(f"{operation} failed")

    async def add(self, record: AnalysisRecord) -> None:
        # Money stays a decimal string: the Pydantic JSON dump never produces a float.
        row = AnalysisRecordRow(
            id=record.id,
            session_key=record.session_key,
            input_type=record.input_type.value,
            status=record.status.value,
            provider=record.provider,
            execution_mode=record.execution_mode,
            model=record.model,
            prompt_version=record.prompt_version,
            schema_version=record.schema_version,
            result=record.result.model_dump(mode="json"),
            created_at=record.created_at,
            expires_at=record.expires_at,
        )
        try:
            async with self._sessions() as session, session.begin():
                session.add(row)
        except (TimeoutError, sa_exc.SQLAlchemyError, OSError) as exc:
            raise self._translate("add", exc) from None

    async def get(
        self, analysis_id: UUID, session_key: str, *, now: datetime
    ) -> AnalysisRecord | None:
        statement = select(AnalysisRecordRow).where(
            AnalysisRecordRow.id == analysis_id,
            AnalysisRecordRow.session_key == session_key,
            AnalysisRecordRow.expires_at > now,
        )
        try:
            async with self._sessions() as session:
                row = (await session.execute(statement)).scalar_one_or_none()
                if row is None:
                    return None
                return self._to_record(row)
        except RepositoryError:
            raise
        except (TimeoutError, sa_exc.SQLAlchemyError, OSError) as exc:
            raise self._translate("get", exc) from None

    @staticmethod
    def _to_record(row: AnalysisRecordRow) -> AnalysisRecord:
        try:
            return AnalysisRecord(
                id=row.id,
                session_key=row.session_key,
                input_type=row.input_type,  # type: ignore[arg-type]
                status=row.status,  # type: ignore[arg-type]
                provider=row.provider,
                execution_mode=row.execution_mode,
                model=row.model,
                prompt_version=row.prompt_version,
                schema_version=row.schema_version,
                result=AnalysisResult.model_validate(row.result),  # rebuilt and validated
                created_at=row.created_at,
                expires_at=row.expires_at,
            )
        except ValueError:
            log_event(logger, "db.corrupt_record", level=40)
            raise RepositoryError("stored record is invalid") from None

    async def delete_expired(self, *, now: datetime, limit: int) -> int:
        """Delete at most ``limit`` expired rows, oldest first. Returns the number deleted."""
        expired = (
            select(AnalysisRecordRow.id)
            .where(AnalysisRecordRow.expires_at <= now)
            .order_by(AnalysisRecordRow.expires_at)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        try:
            async with self._sessions() as session, session.begin():
                result = await session.execute(
                    delete(AnalysisRecordRow).where(AnalysisRecordRow.id.in_(expired))
                )
                return result.rowcount or 0
        except (TimeoutError, sa_exc.SQLAlchemyError, OSError) as exc:
            raise self._translate("delete_expired", exc) from None

    async def ping(self) -> bool:
        """``SELECT 1``. Returns ``False`` when the database cannot be reached."""
        try:
            async with self._sessions() as session:
                await session.execute(text("SELECT 1"))
            return True
        except (TimeoutError, sa_exc.SQLAlchemyError, OSError):
            return False

    async def aclose(self) -> None:
        """Dispose the engine and its pooled connections."""
        await self._engine.dispose()
