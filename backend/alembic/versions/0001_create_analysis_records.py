"""create analysis_records

Revision ID: 0001
Revises:
Create Date: 2026-12-14
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "analysis_records",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("session_key", sa.String(length=64), nullable=False),
        sa.Column("input_type", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("execution_mode", sa.String(length=16), nullable=False),
        sa.Column("model", sa.String(length=128), nullable=True),
        sa.Column("prompt_version", sa.String(length=32), nullable=False),
        sa.Column("schema_version", sa.SmallInteger(), nullable=False),
        sa.Column("result", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "char_length(session_key) = 64", name=op.f("ck_analysis_records_session_key_length")
        ),
        sa.CheckConstraint(
            "input_type IN ('text', 'image')", name=op.f("ck_analysis_records_input_type")
        ),
        sa.CheckConstraint(
            "status IN ('completed', 'insufficient_input')", name=op.f("ck_analysis_records_status")
        ),
        sa.CheckConstraint(
            "execution_mode IN ('mock', 'live')", name=op.f("ck_analysis_records_execution_mode")
        ),
        sa.CheckConstraint(
            "expires_at > created_at", name=op.f("ck_analysis_records_expiry_after_creation")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_analysis_records")),
    )
    op.create_index(op.f("ix_analysis_records_expires_at"), "analysis_records", ["expires_at"])


def downgrade() -> None:
    op.drop_index(op.f("ix_analysis_records_expires_at"), table_name="analysis_records")
    op.drop_table("analysis_records")
