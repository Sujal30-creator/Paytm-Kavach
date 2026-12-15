"""restrict client-facing privileges on the application tables

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-15

Why: Supabase (and any database that uses default privileges) can grant every table privilege to
the Data API roles ``anon`` and ``authenticated`` on each new table in ``public``. Migration 0002
enables Row Level Security on the payment tables but does not remove those grants. This migration
removes direct client-facing privileges from exactly three tables and makes sure Row Level Security
is on:

* ``public.analysis_records``
* ``public.payment_confirmations``
* ``public.payment_assessments``

What it does, per table:

1. ``ALTER TABLE ... ENABLE ROW LEVEL SECURITY`` (idempotent). No policy is created, so no client
   role gets any row access. ``FORCE`` is not used, so the owner and ``BYPASSRLS`` roles, which the
   backend connects as, keep working;
2. ``REVOKE ALL PRIVILEGES ... FROM PUBLIC``;
3. ``REVOKE ALL PRIVILEGES ... FROM anon`` and ``FROM authenticated``, but only if those roles
   exist. A plain local PostgreSQL has neither role, so the loop is empty there. ``ALL PRIVILEGES``
   lets the server expand the list it supports (``MAINTAIN`` exists only in PostgreSQL 17), so no
   privilege name is hardcoded.

Then it verifies the result and **raises, which rolls back the whole transaction,** if any table
still has Row Level Security off, or still grants (directly or through role membership) anything
to PUBLIC, ``anon`` or ``authenticated``.

What it deliberately does not do: change ``service_role`` or ``postgres``, ownership, default
privileges, other tables or schemas, policies, sequences, roles or any row. It does not touch
``alembic_version``.

Transaction: Alembic's ``env.py`` runs a whole ``upgrade`` in one transaction and PostgreSQL DDL is
transactional, so ``upgrade 0001 -> 0003`` either applies 0002 and 0003 together or neither. This
migration issues no COMMIT.

Downgrade: intentionally a security-preserving no-op (see ``downgrade``).
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("analysis_records", "payment_confirmations", "payment_assessments")
CLIENT_ROLES = ("anon", "authenticated")
# Privileges that exist in every supported PostgreSQL version, for the effective-privilege check.
# (MAINTAIN, new in PostgreSQL 17, is covered by REVOKE ALL and by the ACL check below.)
CHECKED_PRIVILEGES = ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER")


def _array(values: Sequence[str]) -> str:
    return "ARRAY[" + ", ".join("'" + value.replace("'", "''") + "'" for value in values) + "]"


def build_restrict_sql(
    tables: Sequence[str] = TABLES, client_roles: Sequence[str] = CLIENT_ROLES
) -> str:
    """The migration body as one anonymous block. ``client_roles`` is a parameter so a test can
    exercise the role loop with an existing predefined role instead of creating roles."""
    return f"""
DO $kavach_0003$
DECLARE
  tbl text;
  client_role text;
  priv text;
  direct_grants integer;
  roles text[] := {_array(client_roles)};
BEGIN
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
      RAISE EXCEPTION 'migration 0003: row level security is not enabled on %', tbl;
    END IF;
    SELECT count(*) INTO direct_grants
    FROM pg_class c
    CROSS JOIN LATERAL aclexplode(COALESCE(c.relacl, acldefault('r', c.relowner))) AS a
    WHERE c.oid = format('public.%I', tbl)::regclass
      AND (a.grantee = 0 OR a.grantee IN (SELECT oid FROM pg_roles WHERE rolname = ANY (roles)));
    IF direct_grants > 0 THEN
      RAISE EXCEPTION 'migration 0003: PUBLIC or a client role still holds privileges on %', tbl;
    END IF;
    FOR client_role IN SELECT rolname FROM pg_roles WHERE rolname = ANY (roles) LOOP
      FOREACH priv IN ARRAY {_array(CHECKED_PRIVILEGES)} LOOP
        IF has_table_privilege(client_role, format('public.%I', tbl), priv) THEN
          RAISE EXCEPTION 'migration 0003: role % can still % on % (inherited or other grantor)',
            client_role, priv, tbl;
        END IF;
      END LOOP;
    END LOOP;
  END LOOP;
END
$kavach_0003$;
"""


def upgrade() -> None:
    op.execute(build_restrict_sql())


def downgrade() -> None:
    # Intentionally a no-op that KEEPS the restrictions.
    #
    # The privileges this migration removed were whatever the platform's default privileges had
    # granted, and they differ between installations. Re-granting them would re-open access to
    # unknown roles, and disabling Row Level Security would remove a protection that 0002 (for the
    # payment tables) relied on. A rollback must never widen access, so:
    #
    #   * revoked privileges are NOT restored;
    #   * Row Level Security stays enabled on analysis_records (migration 0001 did not enable it,
    #     so downgrading to 0001 does not restore the original security configuration);
    #   * nothing else changes.
    #
    # To undo this by hand on a specific database, grant the exact privileges you want to the
    # exact roles you want, after reviewing why.
    pass
