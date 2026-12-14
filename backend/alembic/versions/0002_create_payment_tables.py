"""create payment_confirmations and payment_assessments

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-14
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_OUTCOMES = (
    "outcome IN ('no_detected_mismatch', 'review_required', 'strong_warning', "
    "'confirmation_required', 'insufficient_information')"
)


def upgrade() -> None:
    op.create_table(
        "payment_confirmations",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("analysis_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("session_key", sa.String(length=64), nullable=False),
        sa.Column("kind", sa.String(length=24), nullable=False),
        sa.Column("candidate_id", sa.String(length=8), nullable=True),
        sa.Column("amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("extracted_amount", sa.Numeric(precision=12, scale=2), nullable=True),
        sa.Column("differs_from_extracted", sa.Boolean(), nullable=False),
        sa.Column("revision", sa.SmallInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "char_length(session_key) = 64",
            name=op.f("ck_payment_confirmations_session_key_length"),
        ),
        sa.CheckConstraint(
            "kind IN ('customer_confirmed', 'customer_corrected')",
            name=op.f("ck_payment_confirmations_kind"),
        ),
        sa.CheckConstraint("amount > 0", name=op.f("ck_payment_confirmations_amount_positive")),
        sa.CheckConstraint(
            "extracted_amount IS NULL OR extracted_amount > 0",
            name=op.f("ck_payment_confirmations_extracted_positive"),
        ),
        sa.CheckConstraint("currency = 'INR'", name=op.f("ck_payment_confirmations_currency")),
        sa.CheckConstraint(
            "revision >= 1", name=op.f("ck_payment_confirmations_revision_positive")
        ),
        sa.ForeignKeyConstraint(
            ["analysis_id"],
            ["analysis_records.id"],
            name=op.f("fk_payment_confirmations_analysis_id_analysis_records"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_payment_confirmations")),
        sa.UniqueConstraint("analysis_id", name=op.f("uq_payment_confirmations_analysis_id")),
    )
    op.create_index(
        op.f("ix_payment_confirmations_expires_at"), "payment_confirmations", ["expires_at"]
    )
    op.create_table(
        "payment_assessments",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("analysis_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("session_key", sa.String(length=64), nullable=False),
        sa.Column("confirmation_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("confirmation_revision", sa.SmallInteger(), nullable=True),
        sa.Column("outcome", sa.String(length=32), nullable=False),
        sa.Column("proposed_amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("result", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "char_length(session_key) = 64",
            name=op.f("ck_payment_assessments_session_key_length"),
        ),
        sa.CheckConstraint(_OUTCOMES, name=op.f("ck_payment_assessments_outcome")),
        sa.CheckConstraint(
            "proposed_amount > 0", name=op.f("ck_payment_assessments_proposed_positive")
        ),
        sa.ForeignKeyConstraint(
            ["analysis_id"],
            ["analysis_records.id"],
            name=op.f("fk_payment_assessments_analysis_id_analysis_records"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_payment_assessments")),
    )
    op.create_index(
        op.f("ix_payment_assessments_analysis_id"), "payment_assessments", ["analysis_id"]
    )
    op.create_index(
        op.f("ix_payment_assessments_expires_at"), "payment_assessments", ["expires_at"]
    )
    # Row level security on, with no policies: the Supabase API roles (anon, authenticated) get no
    # access. The backend connects as the table owner, which bypasses RLS.
    op.execute("ALTER TABLE payment_confirmations ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE payment_assessments ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_index(op.f("ix_payment_assessments_expires_at"), table_name="payment_assessments")
    op.drop_index(op.f("ix_payment_assessments_analysis_id"), table_name="payment_assessments")
    op.drop_table("payment_assessments")
    op.drop_index(op.f("ix_payment_confirmations_expires_at"), table_name="payment_confirmations")
    op.drop_table("payment_confirmations")
