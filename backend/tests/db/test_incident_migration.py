"""Migration 0004 (the incidents table) on the disposable local test database only."""

import importlib.util
from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.services.incident_service import new_demo_reference
from tests.db.conftest import BACKEND, assert_disposable, run_alembic
from tests.db.test_migration import INSERT, valid_row
from tests.incident_repository_contract import make_incident
from tests.repository_contract import T0

pytestmark = pytest.mark.db

MIGRATION = BACKEND / "alembic" / "versions" / "0004_create_incidents.py"
OTHER_TABLES = ("analysis_records", "payment_confirmations", "payment_assessments")


def load_migration():
    spec = importlib.util.spec_from_file_location("migration_0004", MIGRATION)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


async def scalar(engine, sql, **params):
    async with engine.connect() as connection:
        return (await connection.execute(text(sql), params)).scalar()


async def rows(engine, sql, **params):
    async with engine.connect() as connection:
        return [tuple(r) for r in (await connection.execute(text(sql), params)).all()]


@pytest.fixture
async def restore_head(engine, test_database_url):
    yield
    await run_alembic(test_database_url, "upgrade", "head")
    async with engine.begin() as connection:
        await connection.execute(text("TRUNCATE TABLE analysis_records CASCADE"))
        await connection.execute(text("TRUNCATE TABLE incidents"))


# ---- upgrade, downgrade, repeat ----------------------------------------------------------------


async def test_0003_to_0004_downgrade_and_reupgrade_keep_earlier_data(
    engine, test_database_url, restore_head
):
    await assert_disposable(engine)
    await run_alembic(test_database_url, "downgrade", "base")
    await run_alembic(test_database_url, "upgrade", "0003")
    assert await scalar(engine, "select to_regclass('public.incidents')") is None
    async with engine.begin() as connection:
        await connection.execute(INSERT, valid_row())
    before = await rows(engine, "select t::text from analysis_records t")

    await run_alembic(test_database_url, "upgrade", "0004")
    assert await scalar(engine, "select version_num from alembic_version") == "0004"
    assert await scalar(engine, "select to_regclass('public.incidents')") is not None
    assert await rows(engine, "select t::text from analysis_records t") == before

    await run_alembic(test_database_url, "downgrade", "0003")  # drops ONLY incidents
    assert await scalar(engine, "select to_regclass('public.incidents')") is None
    assert await scalar(engine, "select version_num from alembic_version") == "0003"
    for table in OTHER_TABLES:
        assert await scalar(engine, "select to_regclass(:t)", t=f"public.{table}") is not None
    assert await rows(engine, "select t::text from analysis_records t") == before

    await run_alembic(test_database_url, "upgrade", "head")
    await run_alembic(test_database_url, "upgrade", "head")  # repeated: a no-op
    assert await scalar(engine, "select version_num from alembic_version") == "0004"
    assert await rows(engine, "select t::text from analysis_records t") == before


async def test_the_downgrade_only_drops_the_incidents_table(
    engine, test_database_url, restore_head
):
    await run_alembic(test_database_url, "upgrade", "head")
    tables_before = await rows(
        engine, "select tablename from pg_tables where schemaname = 'public' order by 1"
    )
    await run_alembic(test_database_url, "downgrade", "0003")
    tables_after = await rows(
        engine, "select tablename from pg_tables where schemaname = 'public' order by 1"
    )
    assert set(tables_before) - set(tables_after) == {("incidents",)}
    assert not set(tables_after) - set(tables_before)


# ---- the schema --------------------------------------------------------------------------------


async def test_the_table_has_the_designed_columns_and_one_expiry_index(migrated):
    found = await rows(
        migrated,
        "select column_name, data_type, is_nullable from information_schema.columns "
        "where table_schema = 'public' and table_name = 'incidents' order by ordinal_position",
    )
    assert dict((name, (kind, null)) for name, kind, null in found) == {
        "id": ("uuid", "NO"),
        "demo_reference": ("character varying", "NO"),
        "session_key": ("character varying", "NO"),
        "primary_category": ("character varying", "NO"),
        "status": ("character varying", "NO"),
        "language": ("character varying", "NO"),
        "analysis_id": ("uuid", "YES"),
        "assessment_id": ("uuid", "YES"),
        "source_expires_at": ("timestamp with time zone", "YES"),
        "facts": ("jsonb", "NO"),
        "plan": ("jsonb", "NO"),
        "draft": ("jsonb", "YES"),
        "draft_stale": ("boolean", "NO"),
        "timeline": ("jsonb", "NO"),
        "ai_draft_count": ("smallint", "NO"),
        "revision": ("smallint", "NO"),
        "created_at": ("timestamp with time zone", "NO"),
        "updated_at": ("timestamp with time zone", "NO"),
        "expires_at": ("timestamp with time zone", "NO"),
    }
    names = {
        r[0]
        for r in await rows(
            migrated, "select indexname from pg_indexes where tablename = 'incidents'"
        )
    }
    assert names == {"pk_incidents", "uq_incidents_demo_reference", "ix_incidents_expires_at"}


async def test_there_is_no_foreign_key_to_the_source_tables(migrated):
    assert (
        await scalar(
            migrated,
            "select count(*) from pg_constraint where conrelid = 'public.incidents'::regclass "
            "and contype = 'f'",
        )
        == 0
    )


async def test_no_column_could_hold_a_secret_or_a_raw_message(migrated):
    columns = {
        r[0]
        for r in await rows(
            migrated,
            "select column_name from information_schema.columns where table_name = 'incidents'",
        )
    }
    assert not columns & {
        "message",
        "text",
        "image",
        "session_id",
        "otp",
        "pin",
        "password",
        "description",
    }


async def insert_raw(engine, **overrides):
    record = make_incident()
    values = dict(
        id=uuid4(),
        ref=record.demo_reference,
        key=record.session_key,
        cat="incorrect_amount",
        status="guidance_available",
        lang="en",
        facts="{}",
        plan="{}",
        draft=None,
        stale=False,
        timeline="[]",
        count=0,
        rev=1,
        created=T0,
        updated=T0,
        expires=T0 + timedelta(hours=24),
        aid=None,
        asid=None,
        src=None,
    )
    values.update(overrides)
    async with engine.begin() as connection:
        await connection.execute(
            text(
                "insert into incidents (id, demo_reference, session_key, primary_category, status,"
                " language, analysis_id, assessment_id, source_expires_at, facts, plan, draft,"
                " draft_stale, timeline, ai_draft_count, revision, created_at, updated_at,"
                " expires_at) values (:id, :ref, :key, :cat, :status, :lang, :aid, :asid, :src,"
                " cast(:facts as jsonb), cast(:plan as jsonb), cast(:draft as jsonb), :stale,"
                " cast(:timeline as jsonb), :count, :rev, :created, :updated, :expires)"
            ),
            values,
        )


async def test_the_baseline_row_is_valid_and_each_constraint_rejects_bad_data(migrated):
    await insert_raw(migrated)  # sanity: the helper's defaults satisfy every constraint
    bad = {
        "short session key": dict(key="abc"),
        "bad reference": dict(ref="KVC-DEMO-abc"),
        "bad category": dict(cat="fraud"),
        "bad status": dict(status="resolved_by_bank"),
        "bad language": dict(lang="fr"),
        "assessment without analysis": dict(asid=uuid4()),
        "outlives source": dict(aid=uuid4(), src=T0 + timedelta(hours=1)),
        "revision zero": dict(rev=0),
        "revision too high": dict(rev=101),
        "too many ai drafts": dict(count=11),
        "negative ai drafts": dict(count=-1),
        "expiry before creation": dict(expires=T0 - timedelta(hours=1)),
        "updated before created": dict(updated=T0 - timedelta(hours=1)),
        "facts not an object": dict(facts="[]"),
        "plan not an object": dict(plan="1"),
        "draft not an object": dict(draft="[]"),
        "stale without draft": dict(stale=True),
        "timeline not an array": dict(timeline="{}"),
        "timeline too long": dict(timeline="[" + ",".join(["{}"] * 61) + "]"),
    }
    for override in bad.values():
        override.setdefault("ref", new_demo_reference())
        with pytest.raises(IntegrityError):
            await insert_raw(migrated, **override)


async def test_a_duplicate_reference_is_rejected_by_the_database(migrated):
    await insert_raw(migrated, ref="KVC-DEMO-AAAAAAAA")
    with pytest.raises(IntegrityError):
        await insert_raw(migrated, ref="KVC-DEMO-AAAAAAAA")


# ---- security ----------------------------------------------------------------------------------


async def test_rls_is_on_with_no_policy_no_force_and_no_public_privilege(migrated):
    assert await rows(
        migrated,
        "select relrowsecurity, relforcerowsecurity from pg_class "
        "where oid = 'public.incidents'::regclass",
    ) == [(True, False)]
    assert (
        await scalar(migrated, "select count(*) from pg_policies where tablename = 'incidents'")
        == 0
    )
    assert (
        await scalar(
            migrated,
            "select count(*) from pg_class c cross join lateral "
            "aclexplode(coalesce(c.relacl, acldefault('r', c.relowner))) a "
            "where c.oid = 'public.incidents'::regclass and a.grantee = 0",
        )
        == 0
    )
    for privilege in ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER"):
        assert await scalar(
            migrated,
            "select has_table_privilege(current_user, 'public.incidents', :p)",
            p=privilege,
        ), privilege  # the owning backend role keeps access


async def test_the_owner_matches_the_other_application_tables(migrated):
    owners = await rows(
        migrated,
        "select distinct pg_get_userbyid(relowner) from pg_class "
        "where relnamespace = 'public'::regnamespace and relname in "
        "('incidents', 'analysis_records', 'payment_confirmations', 'payment_assessments')",
    )
    assert len(owners) == 1


async def test_a_public_grant_is_revoked_by_the_migration(engine, test_database_url, restore_head):
    await assert_disposable(engine)
    await run_alembic(test_database_url, "upgrade", "head")
    sql = load_migration().build_restrict_sql()
    async with engine.begin() as connection:
        await connection.execute(text("GRANT ALL PRIVILEGES ON TABLE public.incidents TO PUBLIC"))
    async with engine.begin() as connection:
        await connection.execute(text(sql))
    assert (
        await scalar(
            engine,
            "select count(*) from pg_class c cross join lateral "
            "aclexplode(coalesce(c.relacl, acldefault('r', c.relowner))) a "
            "where c.oid = 'public.incidents'::regclass and a.grantee = 0",
        )
        == 0
    )


async def test_the_role_loop_revokes_from_an_existing_role(migrated):
    role = "pg_monitor"
    if not await scalar(migrated, "select count(*) from pg_roles where rolname = :r", r=role):
        pytest.skip("predefined role pg_monitor is not available")
    async with migrated.begin() as connection:
        await connection.execute(text(f"GRANT SELECT, INSERT ON public.incidents TO {role}"))
    assert await scalar(
        migrated, "select has_table_privilege(:r, 'public.incidents', 'SELECT')", r=role
    )
    sql = load_migration().build_restrict_sql(client_roles=(role,))
    async with migrated.begin() as connection:
        await connection.execute(text(sql))
    assert not await scalar(
        migrated, "select has_table_privilege(:r, 'public.incidents', 'SELECT')", r=role
    )


async def test_the_migration_fails_closed_on_an_unremovable_effective_privilege(migrated):
    role = "pg_read_all_data"
    if not await scalar(migrated, "select count(*) from pg_roles where rolname = :r", r=role):
        pytest.skip("predefined role pg_read_all_data requires PostgreSQL 14 or later")
    sql = load_migration().build_restrict_sql(client_roles=(role,))
    with pytest.raises(Exception, match="migration 0004"):
        async with migrated.begin() as connection:
            await connection.execute(text(sql))


async def test_the_sql_is_self_contained_and_changes_nothing_else():
    sql = load_migration().build_restrict_sql()
    assert "ENABLE ROW LEVEL SECURITY" in sql and "REVOKE ALL PRIVILEGES" in sql
    assert "MAINTAIN" in sql and "server_version_num" in sql  # PostgreSQL 17 effective privilege
    assert "GRANT" not in sql.replace("REVOKE", "")
    upper = sql.upper()
    for forbidden in ("FORCE", "SERVICE_ROLE", "ALEMBIC_VERSION", "CREATE POLICY", "CREATE ROLE"):
        assert forbidden not in upper, forbidden
    assert "ALTER DEFAULT" not in upper
    source = MIGRATION.read_text(encoding="utf-8")
    assert "0003_restrict" not in source  # does not import the earlier migration
    assert "commit" not in source.lower().replace("issues no commit", "")


async def test_a_failing_security_block_rolls_the_new_table_back(
    engine, test_database_url, restore_head
):
    """The table and the security block are one transaction: if the block raises, no table stays."""
    await assert_disposable(engine)
    await run_alembic(test_database_url, "downgrade", "0003")
    module = load_migration()
    bad_sql = module.build_restrict_sql(client_roles=("pg_read_all_data",))
    with pytest.raises(Exception, match="migration 0004"):
        async with engine.begin() as connection:
            await connection.execute(text("create table public.incidents (id int)"))
            await connection.execute(text(bad_sql))
    assert await scalar(engine, "select to_regclass('public.incidents')") is None
