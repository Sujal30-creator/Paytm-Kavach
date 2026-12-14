"""SQLAlchemy table definitions. Phase 1 has exactly one table (design section 10.3).

The structured result is stored as JSONB with money as decimal strings, so an amount never
passes through a float. Pydantic schemas stay separate from these classes.
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, Index, MetaData, SmallInteger, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class AnalysisRecordRow(Base):
    __tablename__ = "analysis_records"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    session_key: Mapped[str] = mapped_column(String(64), nullable=False)  # SHA-256 hex
    input_type: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    execution_mode: Mapped[str] = mapped_column(String(16), nullable=False)
    model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    prompt_version: Mapped[str] = mapped_column(String(32), nullable=False)
    schema_version: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    result: Mapped[dict] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        CheckConstraint("char_length(session_key) = 64", name="session_key_length"),
        CheckConstraint("input_type IN ('text', 'image')", name="input_type"),
        CheckConstraint("status IN ('completed', 'insufficient_input')", name="status"),
        CheckConstraint("execution_mode IN ('mock', 'live')", name="execution_mode"),
        CheckConstraint("expires_at > created_at", name="expiry_after_creation"),
        Index("ix_analysis_records_expires_at", "expires_at"),
    )
