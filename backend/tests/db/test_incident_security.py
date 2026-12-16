# ruff: noqa: F811  (pytest fixtures imported from sibling modules are used as parameters)
"""Task 12.3: security of migration 0004 on the disposable local test database only.

Complements ``test_incident_migration.py``. Every test runs against ``kavach_test`` on a loopback
host (see ``tests/db/conftest.py``). Supabase's real ``anon`` and ``authenticated`` roles are not
available locally, so the conditional revocation is exercised with predefined roles.
"""

import pytest
from sqlalchemy import text

from tests.db.conftest import assert_disposable, run_alembic
from tests.db.test_incident_migration import load_migration, restore_head, rows, scalar  # noqa: F401
from tests.db.test_security_migration import failing_script_dir, upgrade_with  # noqa: F401

pytestmark = pytest.mark.db

EARLIER = ("analysis_records", "payment_confirmations", "payment_assessments")


async def acl_state(engine, tables):
    return await rows(
        engine,
        "select relname, relrowsecurity, relforcerowsecurity, relacl::text, "
        "pg_get_userbyid(relowner) from pg_class where relnamespace = 'public'::regnamespace "
        "and relname = any(:t) order by 1",
        t=list(tables),
    )


async def default_acls(engine):
    return await rows(
        engine,
        "select defaclrole::regrole::text, defaclnamespace, defaclobjtype, defaclacl::text "
        "from pg_default_acl order by 1, 2, 3",
    )


async def test_the_upgrade_from_0003_is_one_transaction_a_later_failure_rolls_0004_back(
    engine,
    test_database_url,
    failing_script_dir,
    restore_head,  # noqa: F811
):
    await assert_disposable(engine)
    await run_alembic(test_database_url, "downgrade", "base")
    await run_alembic(test_database_url, "upgrade", "0003")
    before = await acl_state(engine, EARLIER)
    with pytest.raises(Exception, match="injected failure"):
        await upgrade_with(failing_script_dir, test_database_url, "0099")
    assert await scalar(engine, "select to_regclass('public.incidents')") is None
    assert await scalar(engine, "select version_num from alembic_version") == "0003"
    assert await acl_state(engine, EARLIER) == before


async def test_0004_changes_no_earlier_table_and_no_default_privilege(
    engine,
    test_database_url,
    restore_head,  # noqa: F811
):
    await assert_disposable(engine)
    await run_alembic(test_database_url, "downgrade", "base")
    await run_alembic(test_database_url, "upgrade", "0003")
    earlier, defaults = await acl_state(engine, EARLIER), await default_acls(engine)
    await run_alembic(test_database_url, "upgrade", "0004")
    assert await acl_state(engine, EARLIER) == earlier  # same RLS flags, grants and owners
    assert await default_acls(engine) == defaults  # no ALTER DEFAULT PRIVILEGES anywhere
    assert all(rls for _, rls, _, _, _ in earlier)  # the three earlier tables stay protected
    flags = await acl_state(engine, ("incidents",))
    assert [(rls, forced) for _, rls, forced, _, _ in flags] == [(True, False)]


async def test_a_grant_to_public_and_maintain_are_removed_by_the_migration_block(migrated):
    version = int(await scalar(migrated, "select current_setting('server_version_num')"))
    sql = load_migration().build_restrict_sql()
    async with migrated.begin() as connection:
        await connection.execute(text("GRANT ALL PRIVILEGES ON TABLE public.incidents TO PUBLIC"))
    async with migrated.begin() as connection:
        await connection.execute(text(sql))
    assert (
        await scalar(
            migrated,
            "select count(*) from pg_class c cross join lateral "
            "aclexplode(coalesce(c.relacl, acldefault('r', c.relowner))) a "
            "where c.oid = 'public.incidents'::regclass and a.grantee = 0",
        )
        == 0
    )
    assert version >= 0 and "MAINTAIN" in sql  # the 17+ check is part of the same block


async def test_maintain_is_revoked_from_a_client_role_on_postgresql_17_and_later(migrated):
    version = int(await scalar(migrated, "select current_setting('server_version_num')"))
    if version < 170000:
        pytest.skip("MAINTAIN exists only in PostgreSQL 17 and later")
    role = "pg_monitor"
    if not await scalar(migrated, "select count(*) from pg_roles where rolname = :r", r=role):
        pytest.skip("predefined role pg_monitor is not available")
    async with migrated.begin() as connection:
        await connection.execute(text(f"GRANT MAINTAIN, SELECT ON public.incidents TO {role}"))
    assert await scalar(
        migrated, "select has_table_privilege(:r, 'public.incidents', 'MAINTAIN')", r=role
    )
    sql = load_migration().build_restrict_sql(client_roles=(role,))
    async with migrated.begin() as connection:
        await connection.execute(text(sql))
    for privilege in ("MAINTAIN", "SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE"):
        assert not await scalar(
            migrated,
            "select has_table_privilege(:r, 'public.incidents', :p)",
            r=role,
            p=privilege,
        ), privilege


async def test_the_backend_role_keeps_full_crud_and_the_security_definitions_are_stable(migrated):
    for privilege in ("SELECT", "INSERT", "UPDATE", "DELETE"):
        assert await scalar(
            migrated,
            "select has_table_privilege(current_user, 'public.incidents', :p)",
            p=privilege,
        )
    assert (
        await scalar(migrated, "select count(*) from pg_policies where tablename = 'incidents'")
        == 0
    )
    owner = await scalar(
        migrated,
        "select pg_get_userbyid(relowner) from pg_class where oid = 'public.incidents'::regclass",
    )
    assert owner == await scalar(
        migrated,
        "select pg_get_userbyid(relowner) from pg_class "
        "where oid = 'public.analysis_records'::regclass",
    )
