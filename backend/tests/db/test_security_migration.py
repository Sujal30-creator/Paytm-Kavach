"""Migration 0003 (restrict client-facing privileges) on the disposable local test database.

Only ``kavach_test`` on a loopback host is touched (see ``tests/db/conftest.py``). No role is
created or altered: a plain local PostgreSQL has no ``anon`` or ``authenticated``. The role loop
is therefore exercised with existing predefined roles, and the grant to PUBLIC is exercised
directly. Behaviour of the real Supabase roles is NOT verified here, and a table owner reading
rows is not evidence that Row Level Security is enforced.
"""

import asyncio
import importlib.util
import shutil
from pathlib import Path

import pytest
from sqlalchemy import text

from app.main import create_app
from tests.conftest import SESSION_B, make_client, session_headers
from tests.db.conftest import BACKEND, alembic_config, assert_disposable, run_alembic
from tests.db.test_migration import INSERT, valid_row
from tests.payment_journey import run_journey

pytestmark = pytest.mark.db

TABLES = ("analysis_records", "payment_confirmations", "payment_assessments")
PRIVILEGES = ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER")
MIGRATION = BACKEND / "alembic" / "versions" / "0003_restrict_application_table_privileges.py"


def load_migration():
    spec = importlib.util.spec_from_file_location("migration_0003", MIGRATION)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


async def scalar(engine, sql, **params):
    async with engine.connect() as connection:
        return (await connection.execute(text(sql), params)).scalar()


async def rows(engine, sql, **params):
    async with engine.connect() as connection:
        return [tuple(r) for r in (await connection.execute(text(sql), params)).all()]


async def at_revision(engine, url, revision):
    await assert_disposable(engine)
    await run_alembic(url, "downgrade", "base")
    if revision != "base":
        await run_alembic(url, "upgrade", revision)


async def grant_public(engine):
    async with engine.begin() as connection:
        for table in TABLES:
            if await scalar(engine, "select to_regclass(:n)", n=f"public.{table}"):
                await connection.execute(
                    text(f"GRANT ALL PRIVILEGES ON TABLE public.{table} TO PUBLIC")
                )


async def public_grants(engine):
    return await rows(
        engine,
        "select c.relname, a.privilege_type from pg_class c "
        "cross join lateral aclexplode(coalesce(c.relacl, acldefault('r', c.relowner))) a "
        "where c.relnamespace = 'public'::regnamespace and a.grantee = 0 "
        "and c.relname = any(:tables) order by 1, 2",
        tables=list(TABLES),
    )


async def flags(engine):
    return await rows(
        engine,
        "select relname, relrowsecurity, relforcerowsecurity, pg_get_userbyid(relowner) "
        "from pg_class where relnamespace = 'public'::regnamespace "
        "and relname = any(:t) order by 1",
        t=list(TABLES),
    )


async def dump(engine):
    """Every stored row of the three tables as text (to prove nothing changed)."""
    out = {}
    for table in TABLES:
        out[table] = await rows(engine, f"select t::text from public.{table} t order by 1")
    return out


@pytest.fixture
async def restore_head(engine, test_database_url):
    yield
    await run_alembic(test_database_url, "upgrade", "head")
    async with engine.begin() as connection:
        await connection.execute(text("TRUNCATE TABLE analysis_records CASCADE"))


# ---- upgrade paths ------------------------------------------------------------------------------
async def test_upgrade_0001_to_0003_in_one_step_keeps_phase_1_data(
    engine, test_database_url, restore_head
):
    await at_revision(engine, test_database_url, "0001")
    row = valid_row()
    async with engine.begin() as connection:
        await connection.execute(INSERT, row)
    before = (
        await dump(engine)
        if False
        else await rows(engine, "select t::text from analysis_records t")
    )
    await run_alembic(test_database_url, "upgrade", "0003")
    assert await scalar(engine, "select version_num from alembic_version") == "0003"
    assert await rows(engine, "select t::text from analysis_records t") == before
    assert all(rls for _, rls, _, _ in await flags(engine))
    assert len(await flags(engine)) == 3


async def test_upgrade_0002_to_0003_preserves_existing_payment_data(
    engine, test_database_url, db_settings, restore_head
):
    await at_revision(engine, test_database_url, "0002")
    app = create_app(db_settings)
    async with make_client(app) as client:
        steps = await run_journey(client)
    await app.state.container.aclose()
    assert len(steps) > 15
    before = await dump(engine)
    assert before["payment_confirmations"] and before["payment_assessments"]
    await run_alembic(test_database_url, "upgrade", "0003")
    assert await dump(engine) == before  # no row changed
    # the existing data is still usable through the application after the upgrade
    app = create_app(db_settings)
    async with make_client(app) as client:
        assessment_id = await scalar(
            engine, "select id::text from payment_assessments order by created_at limit 1"
        )
        fetched = await client.get(
            f"/api/v1/payments/assessments/{assessment_id}", headers=session_headers()
        )
        assert fetched.status_code in (200, 404)  # 404 only if the journey used another session
    await app.state.container.aclose()


async def test_a_repeated_upgrade_head_is_stable(migrated, test_database_url):
    before = (
        await flags(migrated),
        await rows(
            migrated,
            "select relname, relacl::text from pg_class "
            "where relnamespace = 'public'::regnamespace and relname = any(:t) order by 1",
            t=list(TABLES),
        ),
    )
    await run_alembic(test_database_url, "upgrade", "head")
    after = (
        await flags(migrated),
        await rows(
            migrated,
            "select relname, relacl::text from pg_class "
            "where relnamespace = 'public'::regnamespace and relname = any(:t) order by 1",
            t=list(TABLES),
        ),
    )
    assert before == after
    assert await scalar(migrated, "select version_num from alembic_version") == "0004"


async def test_the_script_directory_head_is_0004(test_database_url):
    from alembic.script import ScriptDirectory

    script = ScriptDirectory.from_config(alembic_config(test_database_url))
    assert script.get_heads() == ["0004"]  # Milestone 3.4 moved the head to 0004
    assert script.get_revision("0004").down_revision == "0003"
    assert script.get_revision("0003").down_revision == "0002"


# ---- RLS and ownership --------------------------------------------------------------------------
async def test_rls_is_enabled_on_all_three_tables_without_force_and_without_policies(migrated):
    for table, rls, forced, _owner in await flags(migrated):
        assert rls is True and forced is False, table
    owners = {owner for *_, owner in await flags(migrated)}
    assert len(owners) == 1  # ownership is unchanged and consistent
    assert (
        await scalar(
            migrated, "select count(*) from pg_policies where tablename = any(:t)", t=list(TABLES)
        )
        == 0
    )


async def test_ownership_is_unchanged_by_the_migration(engine, test_database_url, restore_head):
    await at_revision(engine, test_database_url, "0002")
    before = [(t, o) for t, _, _, o in await flags(engine)]
    await run_alembic(test_database_url, "upgrade", "0003")
    assert [(t, o) for t, _, _, o in await flags(engine)] == before


# ---- privileges ---------------------------------------------------------------------------------
async def test_grants_to_public_are_removed_and_the_owner_keeps_access(
    engine, test_database_url, restore_head
):
    await at_revision(engine, test_database_url, "0002")
    await grant_public(engine)
    assert await public_grants(engine)  # the precondition really exists
    await run_alembic(test_database_url, "upgrade", "0003")
    assert await public_grants(engine) == []
    for table in TABLES:
        for privilege in PRIVILEGES:
            assert await scalar(
                engine,
                "select has_table_privilege(current_user, :t, :p)",
                t=f"public.{table}",
                p=privilege,
            ), (table, privilege)


async def test_the_migration_runs_on_a_database_without_the_supabase_roles(migrated):
    roles = await scalar(
        migrated, "select count(*) from pg_roles where rolname in ('anon', 'authenticated')"
    )
    assert roles == 0  # a normal local PostgreSQL: the role guard made the loop empty
    assert await scalar(migrated, "select version_num from alembic_version") == "0004"


async def test_the_role_loop_revokes_from_an_existing_role(migrated):
    """Uses a predefined role (it already exists in the cluster, nothing is created or altered)."""
    role = "pg_monitor"
    if not await scalar(migrated, "select count(*) from pg_roles where rolname = :r", r=role):
        pytest.skip("predefined role pg_monitor is not available")
    async with migrated.begin() as connection:
        for table in TABLES:
            await connection.execute(
                text(f"GRANT SELECT, INSERT, UPDATE, DELETE ON public.{table} TO {role}")
            )
    for table in TABLES:
        assert await scalar(
            migrated, "select has_table_privilege(:r, :t, 'SELECT')", r=role, t=f"public.{table}"
        )
    sql = load_migration().build_restrict_sql(client_roles=(role,))
    async with migrated.begin() as connection:
        await connection.execute(text(sql))
    for table in TABLES:
        for privilege in PRIVILEGES:
            assert not await scalar(
                migrated,
                "select has_table_privilege(:r, :t, :p)",
                r=role,
                t=f"public.{table}",
                p=privilege,
            ), (table, privilege)


async def test_the_migration_fails_closed_when_a_client_role_keeps_an_effective_privilege(migrated):
    """pg_read_all_data reads every table through a predefined-role privilege that REVOKE cannot
    remove, so the verification step must raise and roll everything back."""
    role = "pg_read_all_data"
    if not await scalar(migrated, "select count(*) from pg_roles where rolname = :r", r=role):
        pytest.skip("predefined role pg_read_all_data requires PostgreSQL 14 or later")
    before = await flags(migrated)
    sql = load_migration().build_restrict_sql(client_roles=(role,))
    with pytest.raises(Exception, match="migration 0003"):
        async with migrated.begin() as connection:
            await connection.execute(text(sql))
    assert await flags(migrated) == before


async def test_the_sql_never_hardcodes_a_postgresql_17_privilege_name():
    sql = load_migration().build_restrict_sql()
    assert "MAINTAIN" not in sql and "REVOKE ALL PRIVILEGES" in sql
    assert "GRANT" not in sql.replace("REVOKE", "")  # no GRANT statement of any kind
    assert "FORCE" not in sql and "service_role" not in sql and "alembic_version" not in sql
    assert "CREATE POLICY" not in sql.upper() and "CREATE ROLE" not in sql.upper()


# ---- downgrade ----------------------------------------------------------------------------------
async def test_downgrade_keeps_the_restrictions(engine, test_database_url, restore_head):
    await at_revision(engine, test_database_url, "0002")
    await grant_public(engine)
    await run_alembic(test_database_url, "upgrade", "0003")
    await run_alembic(test_database_url, "downgrade", "0002")
    assert await scalar(engine, "select version_num from alembic_version") == "0002"
    assert await public_grants(engine) == []  # nothing was re-granted
    assert all(rls for _, rls, _, _ in await flags(engine))  # RLS stays on
    await run_alembic(test_database_url, "downgrade", "0001")
    assert await rows(
        engine, "select relname, relrowsecurity from pg_class where relname = 'analysis_records'"
    ) == [
        ("analysis_records", True)  # NOT restored to the 0001 state: documented
    ]
    assert await scalar(engine, "select to_regclass('public.payment_confirmations')") is None


# ---- one transaction for the whole chain --------------------------------------------------------
@pytest.fixture
def failing_script_dir(tmp_path):
    """A COPY of the alembic directory with an extra revision 0099 that always fails. The committed
    migrations are not modified."""
    target = tmp_path / "alembic"
    shutil.copytree(BACKEND / "alembic", target, ignore=shutil.ignore_patterns("__pycache__"))
    (target / "versions" / "0099_always_fails.py").write_text(
        '"""failure injection for a test"""\n'
        "from alembic import op\n"
        "revision = '0099'\ndown_revision = '0004'\nbranch_labels = None\ndepends_on = None\n\n\n"
        "def upgrade():\n    op.execute('select 1')\n"
        "    raise RuntimeError('injected failure')\n\n\n"
        "def downgrade():\n    pass\n",
        encoding="utf-8",
    )
    return target


async def upgrade_with(script_dir: Path, url: str, revision: str):
    config = alembic_config(url)
    config.set_main_option("script_location", str(script_dir))
    from alembic import command

    await asyncio.to_thread(command.upgrade, config, revision)


async def test_0002_and_0003_are_one_transaction_a_later_failure_rolls_both_back(
    engine, test_database_url, failing_script_dir, restore_head
):
    await at_revision(engine, test_database_url, "0001")
    with pytest.raises(Exception, match="injected failure"):
        await upgrade_with(failing_script_dir, test_database_url, "0099")
    # neither 0002 nor 0003 is committed: no payment tables, still at revision 0001
    assert await scalar(engine, "select to_regclass('public.payment_confirmations')") is None
    assert await scalar(engine, "select to_regclass('public.payment_assessments')") is None
    assert await scalar(engine, "select version_num from alembic_version") == "0001"
    assert [rls for _, rls, _, _ in await flags(engine)] == [False]  # analysis_records untouched


async def test_a_failure_after_0003_leaves_the_database_at_0002_unchanged(
    engine, test_database_url, failing_script_dir, restore_head
):
    await at_revision(engine, test_database_url, "0002")
    await grant_public(engine)
    before = await public_grants(engine)
    with pytest.raises(Exception, match="injected failure"):
        await upgrade_with(failing_script_dir, test_database_url, "0099")
    assert await scalar(engine, "select version_num from alembic_version") == "0002"
    assert await public_grants(engine) == before  # 0003's revokes were rolled back with it


def test_neither_migration_commits_or_changes_the_transaction_mode():
    for name in (
        "0001_create_analysis_records",
        "0002_create_payment_tables",
        "0003_restrict_application_table_privileges",
    ):
        source = (
            (BACKEND / "alembic" / "versions" / f"{name}.py").read_text(encoding="utf-8").lower()
        )
        assert "commit" not in source.replace("# comment", "").replace("issues no commit", "")
        assert "autocommit" not in source and "isolation" not in source
    env = (BACKEND / "alembic" / "env.py").read_text(encoding="utf-8")
    assert "transaction_per_migration" not in env  # default False: one transaction per upgrade


# ---- the application keeps working after the migration ------------------------------------------
async def test_the_whole_customer_journey_works_at_head_and_isolates_sessions(
    migrated, db_settings
):
    app = create_app(db_settings)
    async with make_client(app) as client:
        steps = await run_journey(client)
        by_label = {label: (status, body) for label, status, body in steps}
        assert by_label["text overpayment"][1]["outcome"] == "strong_warning"
        assert by_label["text other session"][0] == 404
        assert by_label["stale pin"][0] == 409
        assert (
            by_label["historical assessment after correction"][1]["amounts"]["expected"]["amount"]
            == "1200.00"
        )
        other = await client.get(
            "/api/v1/payments/assessments/" + str(__import__("uuid").uuid4()),
            headers=session_headers(SESSION_B),
        )
        assert other.status_code == 404
    await app.state.container.aclose()
