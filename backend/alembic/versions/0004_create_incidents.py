"""create the incidents table (Phase 3: Protect and Resolve)

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-15

What it does
------------
Creates exactly one table, ``public.incidents``, and secures it in the same transaction with the
approach of migration 0003. No other table, role, policy, default privilege or row is touched, and
migrations 0001 to 0003 are unchanged.

Design notes
* ``id`` is the primary key. ``demo_reference`` is a unique, internal, display-only label
  (``KVC-DEMO-XXXXXXXX``). It is never a credential: every read is keyed by the incident id and the
  hashed session key.
* ``session_key`` is the SHA-256 hex digest of the demo session id, as in the earlier tables.
* ``analysis_id`` and ``assessment_id`` are plain identifiers with NO foreign key, so an incident
  never extends, blocks or is deleted by its source. ``expires_at`` is never later than
  ``source_expires_at`` (a check constraint enforces it).
* ``facts``, ``plan``, ``draft`` and ``timeline`` are JSONB documents written from validated
  Pydantic models. Money inside them is a decimal string, never a float, and the application
  validates every document again when it is read. No raw message, screenshot or unredacted
  description is stored, and there is no column for any secret.
* ``ai_draft_count`` counts admitted AI drafting operations. ``revision`` is the optimistic
  concurrency counter.
* One index, on ``expires_at``, for the purge command. Reads use the primary key.

Security (same as 0003, for ``incidents`` only)
1. ``ALTER TABLE ... ENABLE ROW LEVEL SECURITY``. No policy is created, so no client role gets row
   access. ``FORCE`` is not used, so the owner and BYPASSRLS roles that the backend uses keep
   working.
2. ``REVOKE ALL PRIVILEGES ... FROM PUBLIC``, and from ``anon`` and ``authenticated`` only if
   those roles exist (a plain local PostgreSQL has neither).
3. Fail-closed verification: the migration raises, and the whole transaction rolls back, if Row
   Level Security is off or if PUBLIC or a client role still holds any privilege (by ACL or by
   effective privilege, including ``MAINTAIN`` on PostgreSQL 17 and later).

Downgrade: drops ONLY ``public.incidents``. This removes every stored Phase 3 incident. It does not
touch ``analysis_records``, ``payment_confirmations``, ``payment_assessments`` or any other data.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("incidents",)
CLIENT_ROLES = ("anon", "authenticated")
CHECKED_PRIVILEGES = ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER")

_STATUSES = (
    "'guidance_available', 'draft_prepared', 'customer_reviewed', "
    "'customer_reported_external_submission', 'closed_by_customer'"
)
_CATEGORIES = (
    "'sensitive_information_shared', 'unauthorised_transaction', 'incorrect_recipient', "
    "'duplicate_payment', 'incorrect_amount', 'impersonation', 'suspicious_payment_request', "
    "'other'"
)


def _array(values: Sequence[str]) -> str:
    return "ARRAY[" + ", ".join("'" + value.replace("'", "''") + "'" for value in values) + "]"


def build_restrict_sql(
    tables: Sequence[str] = TABLES, client_roles: Sequence[str] = CLIENT_ROLES
) -> str:
    """The security block as one anonymous block (self-contained, nothing imported from 0003).
    ``client_roles`` is a parameter so a test can exercise the role loop with a predefined role."""
    return f"""
DO $kavach_0004$
DECLARE
  tbl text;
  client_role text;
  priv text;
  direct_grants integer;
  roles text[] := {_array(client_roles)};
  checked text[] := {_array(CHECKED_PRIVILEGES)};
BEGIN
  IF current_setting('server_version_num')::int >= 170000 THEN
    checked := array_append(checked, 'MAINTAIN');
  END IF;
  FOREACH tbl IN ARRAY {_array(tables)} LOOP
    EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', tbl);
    EXECUTE format('REVOKE ALL PRIVILEGES ON TABLE public.%I FROM PUBLIC', tbl);
    FOR client_role IN SELECT rolname FROM pg_roles WHERE rolname = ANY (roles) LOOP
      EXECUTE format('REVOKE ALL PRIVILEGES ON TABLE public.%I FROM %I', tbl, client_role);
    END LOOP;
  END LOOP;
  -- Verify. Any failure raises and rolls back the surrounding transaction.
  FOREACH tbl IN ARRAY {_array(tables)} LOOP
    IF NOT (SELECT relrowsecurity FROM pg_class WHERE oid = format('public.%I', tbl)::regclass) THEN
      RAISE EXCEPTION 'migration 0004: row level security is not enabled on %', tbl;
    END IF;
    SELECT count(*) INTO direct_grants
    FROM pg_class c
    CROSS JOIN LATERAL aclexplode(COALESCE(c.relacl, acldefault('r', c.relowner))) AS a
    WHERE c.oid = format('public.%I', tbl)::regclass
      AND (a.grantee = 0 OR a.grantee IN (SELECT oid FROM pg_roles WHERE rolname = ANY (roles)));
    IF direct_grants > 0 THEN
      RAISE EXCEPTION 'migration 0004: PUBLIC or a client role still holds privileges on %', tbl;
    END IF;
    FOR client_role IN SELECT rolname FROM pg_roles WHERE rolname = ANY (roles) LOOP
      FOREACH priv IN ARRAY checked LOOP
        IF has_table_privilege(client_role, format('public.%I', tbl), priv) THEN
          RAISE EXCEPTION 'migration 0004: role % can still % on % (inherited or other grantor)',
            client_role, priv, tbl;
        END IF;
      END LOOP;
    END LOOP;
  END LOOP;
END
$kavach_0004$;
"""


def upgrade() -> None:
    op.create_table(
        "incidents",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("demo_reference", sa.String(length=24), nullable=False),
        sa.Column("session_key", sa.String(length=64), nullable=False),
        sa.Column("primary_category", sa.String(length=40), nullable=False),
        sa.Column("status", sa.String(length=40), nullable=False),
        sa.Column("language", sa.String(length=2), nullable=False),
        sa.Column("analysis_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("assessment_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("source_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("facts", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("plan", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("draft", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("draft_stale", sa.Boolean(), nullable=False),
        sa.Column("timeline", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("ai_draft_count", sa.SmallInteger(), nullable=False),
        sa.Column("revision", sa.SmallInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "char_length(session_key) = 64", name=op.f("ck_incidents_session_key_length")
        ),
        sa.CheckConstraint(
            "demo_reference ~ '^KVC-DEMO-[A-Z2-7]{8}$'",
            name=op.f("ck_incidents_demo_reference_format"),
        ),
        sa.CheckConstraint(
            f"primary_category IN ({_CATEGORIES})", name=op.f("ck_incidents_primary_category")
        ),
        sa.CheckConstraint(f"status IN ({_STATUSES})", name=op.f("ck_incidents_status")),
        sa.CheckConstraint("language IN ('en', 'hi')", name=op.f("ck_incidents_language")),
        sa.CheckConstraint(
            "assessment_id IS NULL OR analysis_id IS NOT NULL",
            name=op.f("ck_incidents_source_pair"),
        ),
        sa.CheckConstraint(
            "source_expires_at IS NULL OR expires_at <= source_expires_at",
            name=op.f("ck_incidents_expiry_within_source"),
        ),
        sa.CheckConstraint(
            "revision >= 1 AND revision <= 100", name=op.f("ck_incidents_revision_range")
        ),
        sa.CheckConstraint(
            "ai_draft_count >= 0 AND ai_draft_count <= 10", name=op.f("ck_incidents_ai_draft_count")
        ),
        sa.CheckConstraint(
            "expires_at > created_at", name=op.f("ck_incidents_expiry_after_creation")
        ),
        sa.CheckConstraint(
            "updated_at >= created_at", name=op.f("ck_incidents_updated_after_creation")
        ),
        sa.CheckConstraint(
            "jsonb_typeof(facts) = 'object'", name=op.f("ck_incidents_facts_object")
        ),
        sa.CheckConstraint("jsonb_typeof(plan) = 'object'", name=op.f("ck_incidents_plan_object")),
        sa.CheckConstraint(
            "draft IS NULL OR jsonb_typeof(draft) = 'object'",
            name=op.f("ck_incidents_draft_object"),
        ),
        sa.CheckConstraint(
            "draft IS NOT NULL OR NOT draft_stale", name=op.f("ck_incidents_stale_needs_draft")
        ),
        sa.CheckConstraint(
            "jsonb_typeof(timeline) = 'array' AND jsonb_array_length(timeline) <= 60",
            name=op.f("ck_incidents_timeline_bounded"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_incidents")),
        sa.UniqueConstraint("demo_reference", name=op.f("uq_incidents_demo_reference")),
    )
    op.create_index(op.f("ix_incidents_expires_at"), "incidents", ["expires_at"])
    op.execute(build_restrict_sql())


def downgrade() -> None:
    # Drops ONLY the incidents table (its index and constraints go with it). This deletes every
    # stored Phase 3 incident. Earlier tables and their data are untouched.
    op.drop_table("incidents")
