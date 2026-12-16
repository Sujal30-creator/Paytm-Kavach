# ruff: noqa: E501
"""Read-only verification around the hosted migration 0003 -> 0004 (developer-run).

From ``backend/``:

    uv run python -m scripts.verify_incident_migration                      # dry run (the default)
    uv run python -m scripts.verify_incident_migration --check-target  ...  # validate the target only
    uv run python -m scripts.verify_incident_migration --preflight  ...     # BEFORE the migration
    uv run python -m scripts.verify_incident_migration --postflight ...     # AFTER the migration

The agent has not run ``--preflight``, ``--postflight`` or ``--check-target`` against any real database.

What it is: a set of catalogue queries inside ONE explicitly read-only transaction. It never runs a
migration, never changes anything (a static guard rejects any statement that is not a SELECT or SHOW,
and the server must confirm ``transaction_read_only = on`` first) and reads no application rows. The
only application table it touches is one aggregate, ``select count(*) from public.incidents``,
after the migration. It uses the application's own settings loader and engine factory, so it
reads YOUR ``backend/.env`` and environment when you run a database mode (``--dry-run`` does not).

Target safety, checked BEFORE any connection: driver ``postgresql+asyncpg``, a Supabase Session
Pooler host (``*.pooler.supabase.com``), port 5432, database ``postgres``, ``DB_SSL_MODE=require``,
and the connection's login must belong to the project reference you pass with
``--expected-project-ref`` (or ``EXPECTED_PROJECT_REF``). A local test database is refused. The
project reference, the login, the password, the host and the URL are never printed or written.

TLS: ``DB_SSL_MODE=require`` encrypts the client-to-pooler connection. It does NOT verify the server
certificate. ``pg_stat_ssl`` describes the pooler-to-database connection, a different leg.

Exit status: 0 every required check passed, 1 a required check failed, 2 refused (bad target, missing
or existing file, bad arguments, unreachable database).
"""

import argparse
import asyncio
import hashlib
import json
import os
import re
import sys
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.core.config import ConfigurationError, Settings, load_settings  # noqa: E402
from app.db.engine import build_engine, database_url  # noqa: E402

RUNNER_VERSION = "1"
ARTIFACTS = BACKEND / "artifacts" / "evaluations"  # git-ignored
PREFLIGHT_NAME = "incident_migration_preflight.json"
POSTFLIGHT_NAME = "incident_migration_postflight.json"
EXIT_OK, EXIT_FAILED, EXIT_REFUSED = 0, 1, 2
EXPECTED_BEFORE, EXPECTED_AFTER = "0003", "0004"
POOLER_SUFFIX = ".pooler.supabase.com"
LOOPBACK = {"localhost", "127.0.0.1", "::1"}
EARLIER = ("analysis_records", "payment_confirmations", "payment_assessments")
ALL_TABLES = (*EARLIER, "incidents")
CLIENT_ROLES = ("anon", "authenticated")
CORE_PRIVILEGES = ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER")
MAINTAIN_MIN_VERSION = 170000
MIN_SERVER_VERSION = 140000
PROJECT_REF = re.compile(r"^[a-z0-9]{8,40}$")


class Refused(Exception):
    """The run must not start or continue. Nothing (more) is queried or written."""


# ---- the expected schema (cross-checked against the migration by tests) ----------------------

EXPECTED_COLUMNS = (
    ("id", "uuid", False),
    ("demo_reference", "character varying(24)", False),
    ("session_key", "character varying(64)", False),
    ("primary_category", "character varying(40)", False),
    ("status", "character varying(40)", False),
    ("language", "character varying(2)", False),
    ("analysis_id", "uuid", True),
    ("assessment_id", "uuid", True),
    ("source_expires_at", "timestamp with time zone", True),
    ("facts", "jsonb", False),
    ("plan", "jsonb", False),
    ("draft", "jsonb", True),
    ("draft_stale", "boolean", False),
    ("timeline", "jsonb", False),
    ("ai_draft_count", "smallint", False),
    ("revision", "smallint", False),
    ("created_at", "timestamp with time zone", False),
    ("updated_at", "timestamp with time zone", False),
    ("expires_at", "timestamp with time zone", False),
)
EXPECTED_CHECKS = (
    "session_key_length",
    "demo_reference_format",
    "primary_category",
    "status",
    "language",
    "source_pair",
    "expiry_within_source",
    "revision_range",
    "ai_draft_count",
    "expiry_after_creation",
    "updated_after_creation",
    "facts_object",
    "plan_object",
    "draft_object",
    "stale_needs_draft",
    "timeline_bounded",
)
EXPECTED_CONSTRAINTS = {
    "pk_incidents": "p",
    "uq_incidents_demo_reference": "u",
    **{f"ck_incidents_{name}": "c" for name in EXPECTED_CHECKS},
}
EXPECTED_INDEXES = {"pk_incidents", "uq_incidents_demo_reference", "ix_incidents_expires_at"}

# ---- the queries: catalogue reads only, fixed text, no parameters ----------------------------

_IN_TABLES = "(" + ", ".join(f"'{t}'" for t in ALL_TABLES) + ")"
_PRIVS = ", ".join(f"('{p}')" for p in CORE_PRIVILEGES)
_CLIENTS = "(" + ", ".join(f"'{r}'" for r in CLIENT_ROLES) + ")"
QUERIES: dict[str, str] = {
    "server": "select current_setting('server_version_num')::int as version_num, "
    "current_setting('server_version') as server_version",
    "revision": "select version_num from alembic_version",
    "tables": "select c.relname::text as name, c.relkind::text as kind, "
    "c.relrowsecurity as rls, c.relforcerowsecurity as force_rls, "
    "pg_get_userbyid(c.relowner)::text as owner, "
    "pg_has_role(current_user, c.relowner, 'USAGE') as owner_or_member "
    "from pg_class c where c.relnamespace = 'public'::regnamespace "
    f"and c.relname in {_IN_TABLES} and c.relkind in ('r', 'p') order by 1",
    "acl": "select c.relname::text as name, "
    "coalesce(nullif(a.grantee, 0)::regrole::text, 'PUBLIC') as grantee, "
    "a.grantor::regrole::text as grantor, a.privilege_type::text as privilege, "
    "a.is_grantable as grantable "
    "from pg_class c cross join lateral aclexplode(coalesce(c.relacl, acldefault('r', c.relowner))) a "
    f"where c.relnamespace = 'public'::regnamespace and c.relname in {_IN_TABLES} "
    "order by 1, 2, 3, 4, 5",
    "default_acl": "select d.defaclrole::regrole::text as role, "
    "case when d.defaclnamespace = 0 then '' else d.defaclnamespace::regnamespace::text end as ns, "
    "d.defaclobjtype::text as objtype, "
    "coalesce(nullif(a.grantee, 0)::regrole::text, 'PUBLIC') as grantee, a.privilege_type::text as privilege "
    "from pg_default_acl d cross join lateral aclexplode(d.defaclacl) a order by 1, 2, 3, 4, 5",
    "policies": "select tablename::text as name, policyname::text as policy from pg_policies "
    f"where schemaname = 'public' and tablename in {_IN_TABLES} order by 1, 2",
    "client_roles": f"select rolname::text as role from pg_roles where rolname in {_CLIENTS} order by 1",
    "client_privileges": "select r.rolname::text as role, c.relname::text as name, p.priv as privilege, "
    "has_table_privilege(r.rolname, c.oid, p.priv) as allowed "
    f"from pg_roles r cross join pg_class c cross join (values {_PRIVS}) as p(priv) "
    f"where r.rolname in {_CLIENTS} and c.relnamespace = 'public'::regnamespace "
    f"and c.relname in {_IN_TABLES} and c.relkind in ('r', 'p') order by 1, 2, 3",
    # PostgreSQL 17 and later only: older servers reject the privilege name, so it is run separately.
    "client_maintain": "select r.rolname::text as role, c.relname::text as name, 'MAINTAIN' as privilege, "
    "has_table_privilege(r.rolname, c.oid, 'MAINTAIN') as allowed "
    f"from pg_roles r cross join pg_class c where r.rolname in {_CLIENTS} "
    f"and c.relnamespace = 'public'::regnamespace and c.relname in {_IN_TABLES} "
    "and c.relkind in ('r', 'p') order by 1, 2",
    "backend_role": "select r.rolsuper as superuser, r.rolbypassrls as bypass_rls, "
    "has_schema_privilege(current_user, 'public', 'USAGE') as schema_usage, "
    "has_schema_privilege(current_user, 'public', 'CREATE') as schema_create "
    "from pg_roles r where r.rolname = current_user",
    "backend_privileges": "select c.relname::text as name, p.priv as privilege, "
    "has_table_privilege(current_user, c.oid, p.priv) as allowed "
    "from pg_class c cross join (values ('SELECT'), ('INSERT'), ('UPDATE'), ('DELETE')) as p(priv) "
    f"where c.relnamespace = 'public'::regnamespace and c.relname in {_IN_TABLES} "
    "and c.relkind in ('r', 'p') order by 1, 2",
    "ssl": "select ssl, version::text as version, cipher::text as cipher from pg_stat_ssl "
    "where pid = pg_backend_pid()",
    "columns": "select a.attname::text as name, format_type(a.atttypid, a.atttypmod) as type, "
    "not a.attnotnull as nullable from pg_attribute a where a.attrelid = 'public.incidents'::regclass "
    "and a.attnum > 0 and not a.attisdropped order by a.attnum",
    "constraints": "select conname::text as name, contype::text as kind, "
    "pg_get_constraintdef(oid) as definition from pg_constraint "
    "where conrelid = 'public.incidents'::regclass order by 2, 1",
    "indexes": "select indexname::text as name, indexdef as definition from pg_indexes "
    "where schemaname = 'public' and tablename = 'incidents' order by 1",
    "incident_count": "select count(*)::bigint as n from public.incidents",
}
SETUP = "SET TRANSACTION READ ONLY"
PREFLIGHT_QUERIES = (
    "server",
    "revision",
    "tables",
    "acl",
    "default_acl",
    "policies",
    "client_roles",
    "client_privileges",
    "backend_role",
    "backend_privileges",
    "ssl",
)
POSTFLIGHT_QUERIES = (
    *PREFLIGHT_QUERIES,
    "columns",
    "constraints",
    "indexes",
    "incident_count",
)

_FORBIDDEN_TOKENS = frozenset(
    "create alter drop update delete insert truncate grant revoke copy call do vacuum analyze "
    "reindex cluster refresh lock comment merge listen notify execute prepare discard reset set "
    "begin commit rollback savepoint import".split()
)


def assert_read_only(sql: str) -> None:
    """Reject anything that is not one plain SELECT or SHOW (or the read-only transaction setup)."""
    text = sql.strip().rstrip(";").strip()
    if text.lower() == SETUP.lower():
        return
    bare = re.sub(r"'(?:[^']|'')*'", "''", text)  # string literals (privilege names) are not code
    bare = re.sub(r"--[^\n]*|/\*.*?\*/", " ", bare, flags=re.S)
    if ";" in bare:
        raise Refused("a read-only statement must be a single statement")
    tokens = re.findall(r"[a-z_]+", bare.lower())
    if not tokens or tokens[0] not in ("select", "show"):
        raise Refused("only SELECT and SHOW statements are allowed")
    bad = _FORBIDDEN_TOKENS.intersection(tokens)
    if bad:
        raise Refused(f"a forbidden keyword is present: {sorted(bad)[0]}")


# ---- target validation (before any connection) ---------------------------------------------


@dataclass(frozen=True)
class Target:
    """A validated target. ``secrets`` is for sanitising only and is never printed or saved."""

    secrets: tuple[str, ...]
    safe_lines: tuple[str, ...]


def check_expected_ref(expected_ref: str | None) -> None:
    """Needs no settings, so it runs before anything is loaded."""
    if not expected_ref or not PROJECT_REF.fullmatch(expected_ref):
        raise Refused(
            "pass the expected project reference with --expected-project-ref (or EXPECTED_PROJECT_REF)"
        )


def validate_target(
    settings: Settings, expected_ref: str | None, *, suffix: str = POOLER_SUFFIX
) -> Target:
    check_expected_ref(expected_ref)
    try:
        url = database_url(settings)
    except ValueError:
        raise Refused("DATABASE_URL is not configured") from None
    host = (url.host or "").lower()
    if url.drivername != "postgresql+asyncpg":
        raise Refused("the driver is not postgresql+asyncpg")
    if host in LOOPBACK or url.database == "kavach_test":
        raise Refused("a local test database is refused in hosted verification mode")
    if not host.endswith(suffix) or host == suffix.lstrip("."):
        raise Refused(f"the host is not a Supabase Session Pooler host ({suffix})")
    if url.port != 5432:
        raise Refused("the port is not 5432 (the Session Pooler port)")
    if url.database != "postgres":
        raise Refused("the database name is not 'postgres'")
    if settings.db_ssl_mode != "require":
        raise Refused("DB_SSL_MODE is not 'require'")
    if url.username != f"postgres.{expected_ref}":
        raise Refused("the connection does not belong to the expected project reference")
    secrets = tuple(s for s in (url.password, url.username, expected_ref, host) if s)
    return Target(
        secrets=secrets,
        safe_lines=(
            "driver   : postgresql+asyncpg",
            "host     : a Supabase Session Pooler host (name not printed)",
            "port     : 5432",
            "database : postgres",
            "project  : the connection matches the reference you supplied (not printed)",
            "TLS      : DB_SSL_MODE=require. This encrypts the client-to-pooler connection. "
            "The server certificate is NOT verified",
        ),
    )


def sanitise(text: str, secrets: tuple[str, ...]) -> str:
    for secret in sorted(secrets, key=len, reverse=True):
        text = text.replace(secret, "***")
    return text


# ---- the read-only session -----------------------------------------------------------------

Run = Callable[[str], Awaitable[list[dict[str, Any]]]]


class ReadOnlySession:
    """Runs fixed catalogue queries inside a transaction the server confirms is read-only."""

    def __init__(self, run: Run) -> None:
        self._run = run
        self.statements: list[str] = []
        self.started = False

    async def start(self) -> None:
        self.statements.append(SETUP)
        await self._run(SETUP)  # must be the first statement of the transaction
        mode = await self._run("show transaction_read_only")
        self.statements.append("show transaction_read_only")
        if not mode or list(mode[0].values())[0] != "on":
            raise Refused("the read-only transaction could not be confirmed")
        self.started = True

    async def rows(self, name: str) -> list[dict[str, Any]]:
        if not self.started:
            raise Refused("the read-only transaction was not started")
        sql = QUERIES[name]
        assert_read_only(sql)
        self.statements.append(sql)
        return await self._run(sql)


async def collect(
    session: ReadOnlySession, names: tuple[str, ...]
) -> dict[str, list[dict[str, Any]]]:
    data: dict[str, list[dict[str, Any]]] = {}
    for name in names:
        data[name] = await session.rows(name)
    version = data["server"][0]["version_num"] if data.get("server") else 0
    if version >= MAINTAIN_MIN_VERSION:
        data["client_maintain"] = await session.rows("client_maintain")
    else:
        data["client_maintain"] = []
    return data


@asynccontextmanager
async def open_session(settings: Settings):
    """The real connection: one engine, one transaction, always rolled back and disposed."""
    from sqlalchemy import text

    engine = build_engine(settings, null_pool=True)
    try:
        async with engine.connect() as conn:

            async def run(sql: str) -> list[dict[str, Any]]:
                assert_read_only(sql)
                result = await conn.execute(text(sql))
                return [dict(row) for row in result.mappings().all()] if result.returns_rows else []

            session = ReadOnlySession(run)
            await session.start()
            try:
                yield session
            finally:
                await conn.rollback()
    finally:
        await engine.dispose()


# ---- checks --------------------------------------------------------------------------------


@dataclass
class Check:
    id: str
    label: str
    ok: bool
    required: bool = True
    detail: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "label": self.label,
            "result": "PASS" if self.ok else "FAIL",
            "required": self.required,
            "detail": self.detail,
        }


def fingerprint(rows: list[dict[str, Any]]) -> str:
    canonical = json.dumps(rows, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _by_table(rows: list[dict[str, Any]], key: str = "name") -> dict[str, list[dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        grouped.setdefault(row[key], []).append(row)
    return grouped


def table_state(c: dict[str, list[dict[str, Any]]]) -> dict[str, dict[str, Any]]:
    """Per-table facts, with ACL and policy fingerprints. Role names only, never raw ACL rows."""
    acl = _by_table(c["acl"])
    policies = _by_table(c["policies"])
    state: dict[str, dict[str, Any]] = {}
    for row in c["tables"]:
        name = row["name"]
        rows = acl.get(name, [])
        state[name] = {
            "kind": row["kind"],
            "owner": row["owner"],
            "rls": bool(row["rls"]),
            "force_rls": bool(row["force_rls"]),
            "owner_or_member": bool(row["owner_or_member"]),
            "acl_fingerprint": fingerprint(rows),
            "grantees": sorted({r["grantee"] for r in rows}),
            "public_grants": sum(1 for r in rows if r["grantee"] == "PUBLIC"),
            "policies": sorted(p["policy"] for p in policies.get(name, [])),
        }
    return state


def client_privilege_findings(
    c: dict[str, list[dict[str, Any]]], tables: tuple[str, ...]
) -> list[str]:
    rows = [*c["client_privileges"], *c.get("client_maintain", [])]
    return sorted(
        f"{r['role']} can {r['privilege']} on {r['name']}"
        for r in rows
        if r["allowed"] and r["name"] in tables
    )


def _server(c) -> int:
    return int(c["server"][0]["version_num"]) if c["server"] else 0


def _revision(c) -> str | None:
    return c["revision"][0]["version_num"] if len(c["revision"]) == 1 else None


def backend_access(c: dict[str, list[dict[str, Any]]], tables: tuple[str, ...]) -> tuple[bool, str]:
    role = c["backend_role"][0] if c["backend_role"] else {}
    state = table_state(c)
    missing = sorted(
        {r["name"] for r in c["backend_privileges"] if r["name"] in tables and not r["allowed"]}
    )
    rls_ok = all(
        state[t]["owner_or_member"] or role.get("bypass_rls") or role.get("superuser")
        for t in tables
        if t in state
    )
    ok = (
        not missing
        and rls_ok
        and bool(role.get("schema_usage"))
        and bool(role.get("schema_create"))
        and all(t in state for t in tables)
    )
    detail = (
        f"missing CRUD on: {missing or 'none'}; rls_applies_to_backend={not rls_ok}; "
        f"schema_usage={role.get('schema_usage')}; schema_create={role.get('schema_create')}"
    )
    return ok, detail


def analyse_preflight(
    c: dict[str, list[dict[str, Any]]], heads: list[str]
) -> tuple[list[Check], dict[str, Any]]:
    state = table_state(c)
    version = _server(c)
    checks: list[Check] = []
    add = lambda *a, **k: checks.append(Check(*a, **k))  # noqa: E731
    revision = _revision(c)
    add(
        "P01",
        f"current Alembic revision is exactly {EXPECTED_BEFORE}",
        revision == EXPECTED_BEFORE,
        detail=f"found {revision!r}",
    )
    add(
        "P02",
        f"repository migration head is exactly {EXPECTED_AFTER}",
        heads == [EXPECTED_AFTER],
        detail=f"found {heads}",
    )
    add("P03", "incidents does not exist yet", "incidents" not in state)
    for number, table in zip(("P04", "P05", "P06"), EARLIER, strict=True):
        add(number, f"{table} exists", table in state)
    add(
        "P07",
        "RLS is enabled on the three application tables",
        all(state.get(t, {}).get("rls") for t in EARLIER),
        detail=str({t: state.get(t, {}).get("rls") for t in EARLIER}),
    )
    add(
        "P08",
        "FORCE RLS state recorded",
        True,
        required=False,
        detail=str({t: state.get(t, {}).get("force_rls") for t in EARLIER}),
    )
    findings = client_privilege_findings(c, EARLIER)
    roles = [r["role"] for r in c["client_roles"]]
    add(
        "P09",
        "anon and authenticated hold no effective privilege on the three tables",
        not findings,
        detail=("; ".join(findings) or f"roles present: {roles or 'none'}"),
    )
    public = {t: state.get(t, {}).get("public_grants", 0) for t in EARLIER}
    add("P10", "no PUBLIC grants on the three tables", not any(public.values()), detail=str(public))
    add(
        "P11",
        "policies recorded",
        True,
        required=False,
        detail=str({t: state.get(t, {}).get("policies", []) for t in EARLIER}),
    )
    add(
        "P12",
        "table ownership recorded",
        True,
        required=False,
        detail=str({t: state.get(t, {}).get("owner") for t in EARLIER}),
    )
    add(
        "P13",
        "table ACL fingerprints recorded",
        True,
        required=False,
        detail=str({t: state.get(t, {}).get("acl_fingerprint", "")[:12] for t in EARLIER}),
    )
    default_fp = fingerprint(c["default_acl"])
    add(
        "P14",
        "default privilege fingerprint recorded",
        True,
        required=False,
        detail=f"{default_fp[:12]} ({len(c['default_acl'])} entries)",
    )
    ok, detail = backend_access(c, EARLIER)
    add(
        "P15",
        "the backend role has the required access (CRUD, schema CREATE, usable under RLS)",
        ok,
        detail=detail,
    )
    role = c["backend_role"][0] if c["backend_role"] else {}
    add(
        "P16",
        "backend RLS bypass status recorded",
        True,
        required=False,
        detail=f"bypass_rls={role.get('bypass_rls')} superuser={role.get('superuser')}",
    )
    add(
        "P17",
        "PostgreSQL server version is supported",
        version >= MIN_SERVER_VERSION,
        detail=f"{c['server'][0]['server_version'] if c['server'] else 'unknown'}"
        f" (MAINTAIN checked: {version >= MAINTAIN_MIN_VERSION})",
    )
    ssl = c["ssl"][0] if c["ssl"] else None
    add(
        "P18",
        "pg_stat_ssl inspected (the pooler-to-database leg only)",
        True,
        required=False,
        detail=(
            "not available"
            if ssl is None
            else f"ssl={ssl['ssl']} {ssl['version'] or ''} on the "
            "pooler-to-database connection. The client-to-pooler leg is only encrypted "
            "(DB_SSL_MODE=require), not certificate-verified"
        ),
    )
    snapshot = {
        "runner_version": RUNNER_VERSION,
        "kind": "preflight",
        "server": {
            "version_num": version,
            "server_version": c["server"][0]["server_version"] if c["server"] else None,
        },
        "revision": revision,
        "repository_heads": heads,
        "tables": {t: state[t] for t in EARLIER if t in state},
        "default_acl": {"fingerprint": default_fp, "entries": len(c["default_acl"])},
        "backend": {
            k: role.get(k) for k in ("superuser", "bypass_rls", "schema_usage", "schema_create")
        },
        "client_roles_present": roles,
        "ssl": ssl,
    }
    return checks, snapshot


def analyse_postflight(
    c: dict[str, list[dict[str, Any]]], heads: list[str], pre: dict[str, Any]
) -> list[Check]:
    state = table_state(c)
    inc = state.get("incidents", {})
    version = _server(c)
    checks: list[Check] = []
    add = lambda *a, **k: checks.append(Check(*a, **k))  # noqa: E731
    revision = _revision(c)
    add(
        "Q01",
        f"current Alembic revision is {EXPECTED_AFTER}",
        revision == EXPECTED_AFTER,
        detail=f"found {revision!r}",
    )
    add(
        "Q02",
        f"repository migration head is {EXPECTED_AFTER}",
        heads == [EXPECTED_AFTER],
        detail=f"found {heads}",
    )
    add("Q03", "incidents exists as an ordinary table in schema public", inc.get("kind") == "r")
    pre_owners = {v["owner"] for v in pre["tables"].values()}
    add(
        "Q04",
        "incidents is owned by the same role as the earlier tables",
        bool(inc) and {inc["owner"]} == pre_owners,
        detail=f"earlier owners: {len(pre_owners)} distinct",
    )
    add("Q05", "RLS is enabled on incidents", bool(inc.get("rls")))
    add(
        "Q06",
        "FORCE RLS is off on incidents (the migration does not use it)",
        inc.get("force_rls") is False,
    )
    add(
        "Q07",
        "incidents has no policies",
        inc.get("policies") == [],
        detail=str(inc.get("policies")),
    )
    add("Q08", "no PUBLIC grants on incidents", inc.get("public_grants") == 0)
    findings = client_privilege_findings(c, ("incidents",))
    note = (
        ""
        if version >= MAINTAIN_MIN_VERSION
        else " (MAINTAIN not applicable: server older than 17)"
    )
    add(
        "Q09",
        "anon and authenticated hold none of the 8 privileges on incidents",
        not findings,
        detail=("; ".join(findings) or "none") + note,
    )
    earlier_grantees = {g for v in pre["tables"].values() for g in v["grantees"]}
    extra = sorted(set(inc.get("grantees", [])) - earlier_grantees)
    add(
        "Q10",
        "incidents grants go only to roles the earlier tables already grant to",
        not extra and bool(inc),
        detail=f"unexpected grantees: {extra or 'none'}",
    )
    ok, detail = backend_access(c, ("incidents",))
    add("Q11", "the backend role has CRUD on incidents and can use it under RLS", ok, detail=detail)
    columns = tuple((r["name"], r["type"], bool(r["nullable"])) for r in c["columns"])
    add(
        "Q12",
        "the 19 columns, types and nullability are exactly as migrated",
        columns == EXPECTED_COLUMNS,
        detail=_diff(EXPECTED_COLUMNS, columns),
    )
    found = {r["name"]: r["kind"] for r in c["constraints"]}
    add(
        "Q13",
        "constraints: 1 primary key, 1 unique, 16 checks, no foreign key",
        found == EXPECTED_CONSTRAINTS,
        detail=_diff(EXPECTED_CONSTRAINTS.items(), found.items()),
    )
    indexes = {r["name"]: r["definition"] for r in c["indexes"]}
    expiry = indexes.get("ix_incidents_expires_at", "")
    add(
        "Q14",
        "indexes: primary key, unique reference and the expiry index (btree on expires_at)",
        set(indexes) == EXPECTED_INDEXES and "USING btree (expires_at)" in expiry,
        detail=_diff(sorted(EXPECTED_INDEXES), sorted(indexes)),
    )
    count = c["incident_count"][0]["n"] if c["incident_count"] else None
    add(
        "Q15",
        "incidents is empty (run this before any hosted demonstration)",
        count == 0,
        detail=f"row count: {count}",
    )
    for name in EARLIER:
        before, after = pre["tables"][name], state.get(name, {})
        add(
            f"Q16-{name}",
            f"{name}: owner, RLS, FORCE RLS, ACL, policies and grantees unchanged",
            bool(after)
            and all(
                after.get(k) == before[k]
                for k in ("owner", "rls", "force_rls", "acl_fingerprint", "policies", "grantees")
            ),
            detail=_diff(
                before, after, keys=("owner", "rls", "force_rls", "acl_fingerprint", "policies")
            ),
        )
    earlier_findings = client_privilege_findings(c, EARLIER)
    add(
        "Q17",
        "anon and authenticated still hold no privilege on the earlier tables",
        not earlier_findings and not any(state.get(t, {}).get("public_grants") for t in EARLIER),
        detail="; ".join(earlier_findings) or "none",
    )
    default_fp = fingerprint(c["default_acl"])
    add(
        "Q18",
        "database default privileges are unchanged",
        default_fp == pre["default_acl"]["fingerprint"],
        detail=f"before {pre['default_acl']['fingerprint'][:12]}, after {default_fp[:12]}",
    )
    add(
        "Q19", "the PostgreSQL server version is unchanged", version == pre["server"]["version_num"]
    )
    return checks


def _diff(expected, found, keys=None) -> str:
    if keys is not None:
        changed = {
            k: (expected.get(k), found.get(k)) for k in keys if expected.get(k) != found.get(k)
        }
        return str(changed) if changed else "same"
    left, right = set(expected), set(found)
    return f"missing {sorted(map(str, left - right))[:4]}, unexpected {sorted(map(str, right - left))[:4]}"


# ---- files ---------------------------------------------------------------------------------


def ensure_artifacts_dir(path: Path) -> Path:
    resolved = path.resolve()
    if resolved != ARTIFACTS.resolve() and ARTIFACTS.resolve() not in resolved.parents:
        raise Refused("output files must live under backend/artifacts/evaluations/")
    return resolved


def write_new_json(path: Path, data: dict[str, Any], *, secrets: tuple[str, ...]) -> None:
    """Create ``path`` exclusively with mode 0600. Never overwrites. Refuses a leaking payload."""
    text = json.dumps(data, indent=2, ensure_ascii=False, default=str) + "\n"
    banned = [s for s in (*secrets, "postgresql+asyncpg://", "AIza") if s]
    for item in banned:
        if item in text:
            raise RuntimeError("refusing to write a file that contains a forbidden value")
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        raise Refused(
            f"{path.name} already exists. It is never overwritten: move or rename it"
        ) from None
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write(text)
    os.chmod(path, 0o600)


# ---- modes ---------------------------------------------------------------------------------


def repository_heads() -> list[str]:
    """The migration heads in the repository (reads the migration files only, no database)."""
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    return sorted(ScriptDirectory.from_config(Config(str(BACKEND / "alembic.ini"))).get_heads())


def dry_run(output_dir: Path) -> int:
    print("Incident migration verification: DRY RUN")
    print("  no network connection is made, settings and .env are not read, nothing is written\n")
    print(
        f"  preflight  expects: current revision {EXPECTED_BEFORE}, repository head {EXPECTED_AFTER}"
    )
    print(f"  postflight expects: current revision {EXPECTED_AFTER} (head), same repository head\n")
    print("  planned preflight checks:")
    for check in (
        "P01 revision 0003",
        "P02 repository head 0004",
        "P03 incidents absent",
        "P04-P06 the three tables exist",
        "P07 RLS on",
        "P08 FORCE RLS recorded",
        "P09 anon/authenticated effective privileges",
        "P10 PUBLIC grants",
        "P11 policies recorded",
        "P12 ownership recorded",
        "P13 ACL fingerprints",
        "P14 default privilege fingerprint",
        "P15 backend role access",
        "P16 RLS bypass status",
        "P17 server version",
        "P18 pg_stat_ssl (pooler leg)",
    ):
        print(f"    - {check}")
    print("  planned postflight checks (Q01-Q19):")
    for check in (
        "revision and head 0004",
        "incidents exists, owner, RLS, FORCE RLS, no policies",
        "no PUBLIC grant, no anon/authenticated privilege (all 8, MAINTAIN on 17+)",
        "backend CRUD",
        "19 columns, types, nullability",
        "18 constraints (no foreign key)",
        "expiry index",
        "incidents is empty",
        "earlier tables unchanged vs the snapshot",
        "default privileges unchanged",
        "server version unchanged",
    ):
        print(f"    - {check}")
    print(
        f"\n  preflight snapshot : {output_dir / PREFLIGHT_NAME}  (written only if every required check passes)"
    )
    print(f"  postflight report  : {output_dir / POSTFLIGHT_NAME}")
    print("  files are created with mode 0600 and never overwritten")
    print(
        "  statements allowed : SELECT and SHOW inside SET TRANSACTION READ ONLY. Never DDL, DML or Alembic"
    )
    print("\n  next: --check-target, then --preflight (see docs/database-setup.md)")
    return EXIT_OK


def print_checks(checks: list[Check], out: Callable[[str], None]) -> None:
    for check in checks:
        marker = "PASS" if check.ok else ("FAIL" if check.required else "NOTE")
        suffix = f"  [{check.detail}]" if check.detail else ""
        out(f"  [{marker}] {check.id} {check.label}{suffix}")


def _settings(loader: Callable[[], Settings]) -> Settings:
    try:
        return loader()
    except ConfigurationError as exc:
        raise Refused(f"the settings are invalid: {exc}") from None


async def run_database_mode(
    mode: str,
    *,
    settings: Settings,
    target: Target,
    output_dir: Path,
    connect: Callable[[Settings], Any],
    heads: list[str],
    now: datetime,
    out: Callable[[str], None],
) -> int:
    pre_path, post_path = output_dir / PREFLIGHT_NAME, output_dir / POSTFLIGHT_NAME
    pre: dict[str, Any] | None = None
    if mode == "preflight" and pre_path.exists():
        raise Refused(
            f"{PREFLIGHT_NAME} already exists. It is never overwritten: move or rename it"
        )
    if mode == "postflight":
        if post_path.exists():
            raise Refused(
                f"{POSTFLIGHT_NAME} already exists. It is never overwritten: move or rename it"
            )
        try:
            pre = json.loads(pre_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise Refused(
                "the preflight snapshot is missing or unreadable. Run --preflight first"
            ) from None
        if pre.get("kind") != "preflight" or pre.get("status") != "pass":
            raise Refused("the preflight snapshot is not a passing preflight")
    try:
        async with connect(settings) as session:
            data = await collect(
                session, PREFLIGHT_QUERIES if mode == "preflight" else POSTFLIGHT_QUERIES
            )
            statements = list(session.statements)
    except Refused:
        raise
    except Exception as exc:  # the driver message can hold the user name: print the class only
        raise Refused(f"could not query the database ({type(exc).__name__})") from None
    if mode == "preflight":
        checks, snapshot = analyse_preflight(data, heads)
    else:
        assert pre is not None
        checks = analyse_postflight(data, heads, pre)
        snapshot = {}
    print_checks(checks, out)
    required_failed = [c for c in checks if c.required and not c.ok]
    status = "pass" if not required_failed else "fail"
    record = {
        "runner_version": RUNNER_VERSION,
        "kind": mode,
        "date": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "status": status,
        "statements_executed": len(statements),
        "read_only_confirmed": statements[:2] == [SETUP, "show transaction_read_only"],
        "tls_note": "DB_SSL_MODE=require encrypts the client-to-pooler connection and does not "
        "verify the server certificate",
        **snapshot,
        "checks": [c.as_dict() for c in checks],
    }
    if mode == "preflight" and status == "pass":
        write_new_json(pre_path, record, secrets=target.secrets)
        out(f"snapshot written: {pre_path}")
    elif mode == "postflight":
        write_new_json(post_path, record, secrets=target.secrets)
        out(f"report written: {post_path}")
    elif mode == "preflight":
        out(
            "a preflight with a failed required check writes no snapshot. Fix the cause, then run again"
        )
    out(
        f"\n{mode.upper()}: {'PASS' if status == 'pass' else 'FAIL'} "
        f"({len(required_failed)} required check(s) failed)"
    )
    if mode == "preflight" and status == "pass":
        out("next: take the backup (scripts/backup_kavach_database.py), then alembic upgrade 0004")
    return EXIT_OK if status == "pass" else EXIT_FAILED


def main(
    argv: list[str] | None = None,
    *,
    settings_loader: Callable[[], Settings] = load_settings,
    connect: Callable[[Settings], Any] = open_session,
    heads_provider: Callable[[], list[str]] = repository_heads,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    out: Callable[[str], None] = print,
) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="print the plan only (default)")
    mode.add_argument(
        "--check-target", action="store_true", help="validate the target, no connection"
    )
    mode.add_argument("--preflight", action="store_true", help="read-only checks before 0004")
    mode.add_argument("--postflight", action="store_true", help="read-only checks after 0004")
    parser.add_argument("--expected-project-ref", default=os.environ.get("EXPECTED_PROJECT_REF"))
    parser.add_argument("--output-dir", type=Path, default=ARTIFACTS)
    args = parser.parse_args(argv)
    try:
        output_dir = ensure_artifacts_dir(args.output_dir)
        if not (args.check_target or args.preflight or args.postflight):
            return dry_run(output_dir)
        check_expected_ref(args.expected_project_ref)
        settings = _settings(settings_loader)
        target = validate_target(settings, args.expected_project_ref)
        out("target (validated before any connection):")
        for line in target.safe_lines:
            out(f"  {line}")
        if args.check_target:
            out("\nTARGET OK. No connection was made.")
            return EXIT_OK
        name = "preflight" if args.preflight else "postflight"
        return asyncio.run(
            run_database_mode(
                name,
                settings=settings,
                target=target,
                output_dir=output_dir,
                connect=connect,
                heads=heads_provider(),
                now=clock(),
                out=out,
            )
        )
    except Refused as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return EXIT_REFUSED


if __name__ == "__main__":
    sys.exit(main())
