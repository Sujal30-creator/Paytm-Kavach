"""Bounded in-memory repository (ephemeral).

Data is lost on restart and is not shared between processes: run a single worker in memory mode.
Methods contain no ``await`` between a check and the update that depends on it, so they are
safe under concurrent requests on the event loop.
"""

from datetime import datetime
from typing import Literal
from uuid import UUID

from app.repositories.base import AnalysisRecord


class InMemoryRepository:
    durability: Literal["ephemeral", "durable"] = "ephemeral"

    def __init__(self, max_records: int = 1000, cleanup_batch_size: int = 100) -> None:
        self._max_records = max_records
        self._cleanup_batch_size = cleanup_batch_size
        self._records: dict[UUID, AnalysisRecord] = {}  # insertion ordered, oldest first

    def __len__(self) -> int:
        return len(self._records)

    def _purge_expired(self, now: datetime, limit: int) -> int:
        removed = 0
        for record_id in list(self._records):
            if removed >= limit:
                break
            if self._records[record_id].expires_at <= now:
                del self._records[record_id]
                removed += 1
            else:
                # Retention is constant, so the oldest records expire first.
                break
        return removed

    async def add(self, record: AnalysisRecord) -> None:
        self._purge_expired(record.created_at, self._cleanup_batch_size)
        while len(self._records) >= self._max_records:
            self._records.pop(next(iter(self._records)))  # evict the oldest
        self._records[record.id] = record

    async def get(
        self, analysis_id: UUID, session_key: str, *, now: datetime
    ) -> AnalysisRecord | None:
        record = self._records.get(analysis_id)
        if record is None or record.session_key != session_key or record.expires_at <= now:
            return None
        return record.model_copy(deep=True)

    async def delete_expired(self, *, now: datetime, limit: int) -> int:
        expired = [rid for rid, rec in self._records.items() if rec.expires_at <= now][:limit]
        for record_id in expired:
            del self._records[record_id]
        return len(expired)

    async def ping(self) -> bool:
        return True

    async def aclose(self) -> None:
        self._records.clear()
