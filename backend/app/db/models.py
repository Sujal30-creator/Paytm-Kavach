"""SQLAlchemy table definitions: ``analysis_records`` (Phase 1) and the two Phase 2 payment tables.

The structured result is stored as JSONB with money as decimal strings, so an amount never
passes through a float. Pydantic schemas stay separate from these classes.
"""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    MetaData,
    Numeric,
    SmallInteger,
    String,
)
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


class PaymentConfirmationRow(Base):
    """The customer's current confirmation. One row per analysis; a replacement updates it."""

    __tablename__ = "payment_confirmations"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)  # confirmation_id
    analysis_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("analysis_records.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    session_key: Mapped[str] = mapped_column(String(64), nullable=False)
    kind: Mapped[str] = mapped_column(String(24), nullable=False)
    candidate_id: Mapped[str | None] = mapped_column(String(8), nullable=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    extracted_amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    differs_from_extracted: Mapped[bool] = mapped_column(Boolean, nullable=False)
    revision: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        CheckConstraint("char_length(session_key) = 64", name="session_key_length"),
        CheckConstraint("kind IN ('customer_confirmed', 'customer_corrected')", name="kind"),
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint(
            "extracted_amount IS NULL OR extracted_amount > 0", name="extracted_positive"
        ),
        CheckConstraint("currency = 'INR'", name="currency"),
        CheckConstraint("revision >= 1", name="revision_positive"),
        Index("ix_payment_confirmations_expires_at", "expires_at"),
    )


class PaymentAssessmentRow(Base):
    """An immutable snapshot of one assessment. ``confirmation_id`` is deliberately not a foreign
    key: replacing the confirmation must never alter or delete an earlier assessment."""

    __tablename__ = "payment_assessments"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)  # assessment_id
    analysis_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("analysis_records.id", ondelete="CASCADE"),
        nullable=False,
    )
    session_key: Mapped[str] = mapped_column(String(64), nullable=False)
    confirmation_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    confirmation_revision: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    outcome: Mapped[str] = mapped_column(String(32), nullable=False)
    proposed_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    result: Mapped[dict] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        CheckConstraint("char_length(session_key) = 64", name="session_key_length"),
        CheckConstraint(
            "outcome IN ('no_detected_mismatch', 'review_required', 'strong_warning', "
            "'confirmation_required', 'insufficient_information')",
            name="outcome",
        ),
        CheckConstraint("proposed_amount > 0", name="proposed_positive"),
        Index("ix_payment_assessments_analysis_id", "analysis_id"),
        Index("ix_payment_assessments_expires_at", "expires_at"),
    )
