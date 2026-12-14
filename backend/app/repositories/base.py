"""Repository contract for analysis records, plus the session-key function."""

import hashlib
from datetime import datetime
from typing import Literal, Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.schemas.analysis import AnalysisResult, AnalysisStatus, InputType


def session_key(session_id: UUID | str) -> str:
    """SHA-256 hex digest of the canonical demo-session UUID.

    This is the only form of the session identifier that is stored or compared. The original
    value is never persisted or logged.
    """
    canonical = str(UUID(str(session_id)))
    return hashlib.sha256(canonical.encode("ascii")).hexdigest()


class RepositoryUnavailable(Exception):
    """The storage backend cannot be used right now. Never carries driver text."""


class RepositoryError(Exception):
    """A storage failure that is not an availability problem (for example corrupt stored data).

    Never carries driver text. The application reports it as ``internal_error``.
    """


class AnalysisRecord(BaseModel):
    """The persisted analysis. It holds the minimised result only, never the original input."""

    model_config = ConfigDict(frozen=True)

    id: UUID
    session_key: str
    input_type: InputType
    status: AnalysisStatus
    provider: str
    execution_mode: str
    model: str | None = None
    prompt_version: str
    schema_version: int = 1
    result: AnalysisResult
    created_at: datetime
    expires_at: datetime


class AnalysisRepository(Protocol):
    durability: Literal["ephemeral", "durable"]

    async def add(self, record: AnalysisRecord) -> None: ...

    async def get(
        self, analysis_id: UUID, session_key: str, *, now: datetime
    ) -> AnalysisRecord | None:
        """Return the record, or ``None`` if missing, expired or owned by another session."""
        ...

    async def delete_expired(self, *, now: datetime, limit: int) -> int: ...

    async def ping(self) -> bool: ...
