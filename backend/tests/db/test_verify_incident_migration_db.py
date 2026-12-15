"""The verification utility's own queries against the disposable local test database.

Local ``kavach_test`` only (the ``db`` fixtures refuse anything else). This is the check that the
hand-written expected schema in ``verify_incident_migration`` agrees with a really migrated
PostgreSQL, and that the backup helper's archive checks recognise a real ``pg_dump`` table of
contents. The local database has no Supabase roles, so the anon/authenticated checks are vacuous
here. They are exercised with synthetic metadata in the unit tests.
"""

import json
import os
import shutil
import subprocess
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.engine import make_url

from scripts import backup_kavach_database as b
from scripts import verify_incident_migration as v
from tests.db.conftest import assert_disposable, run_alembic

pytestmark = pytest.mark.db


def local_connect(engine):
    @asynccontextmanager
    async def connect(settings):
        async with engine.connect() as conn:

            async def run(sql):
                v.assert_read_only(sql)
                result = await conn.execute(text(sql))
                return [dict(r) for r in result.mappings().all()] if result.returns_rows else []

            session = v.ReadOnlySession(run)
            await session.start()
            try:
                yield session
            finally:
                await conn.rollback()

    return connect


@pytest.fixture
async def restore_head(engine, test_database_url):
    yield
    await run_alembic(test_database_url, "upgrade", "head")
    async with engine.begin() as connection:
        await connection.execute(text("TRUNCATE TABLE analysis_records CASCADE"))
        await connection.execute(text("TRUNCATE TABLE incidents"))


async def test_preflight_at_0003_then_postflight_at_0004_pass_locally(
    engine, test_database_url, restore_head, db_settings
):
    await assert_disposable(engine)
    connect = local_connect(engine)
    await run_alembic(test_database_url, "upgrade", "head")
    await run_alembic(test_database_url, "downgrade", "0003")

    async with connect(db_settings) as session:
        pre_data = await v.collect(session, v.PREFLIGHT_QUERIES)
    checks, snapshot = v.analyse_preflight(pre_data, ["0004"])
    assert [c.id for c in checks if c.required and not c.ok] == []
    assert session.statements[:2] == [v.SETUP, "show transaction_read_only"]

    await run_alembic(test_database_url, "upgrade", "0004")
    async with connect(db_settings) as session:
        post_data = await v.collect(session, v.POSTFLIGHT_QUERIES)
    pre = json.loads(json.dumps({**snapshot, "status": "pass"}, default=str))
    post = v.analyse_postflight(post_data, ["0004"], pre)
    assert [c.id for c in post if c.required and not c.ok] == []
    assert len(post_data["columns"]) == 19
    assert len(post_data["constraints"]) == 18


async def test_the_expected_schema_constants_equal_the_migrated_schema(migrated, db_settings):
    await assert_disposable(migrated)
    async with local_connect(migrated)(db_settings) as session:
        data = await v.collect(session, v.POSTFLIGHT_QUERIES)
    columns = tuple((r["name"], r["type"], bool(r["nullable"])) for r in data["columns"])
    assert columns == v.EXPECTED_COLUMNS
    assert {r["name"]: r["kind"] for r in data["constraints"]} == v.EXPECTED_CONSTRAINTS
    assert {r["name"] for r in data["indexes"]} == v.EXPECTED_INDEXES
    assert data["incident_count"] == [{"n": 0}]


async def test_a_postflight_check_fails_when_the_local_table_is_changed(
    migrated, db_settings, restore_head
):
    await assert_disposable(migrated)
    async with migrated.begin() as conn:
        await conn.execute(text("ALTER TABLE incidents DISABLE ROW LEVEL SECURITY"))
    try:
        async with local_connect(migrated)(db_settings) as session:
            data = await v.collect(session, v.POSTFLIGHT_QUERIES)
        pre_data = dict(data)
        _, snapshot = v.analyse_preflight(
            {**pre_data, "revision": [{"version_num": "0003"}]}, ["0004"]
        )
        checks = v.analyse_postflight(data, ["0004"], {**snapshot, "status": "pass"})
        assert "Q05" in {c.id for c in checks if c.required and not c.ok}
    finally:
        async with migrated.begin() as conn:
            await conn.execute(text("ALTER TABLE incidents ENABLE ROW LEVEL SECURITY"))


def test_a_real_pg_dump_of_the_local_test_database_matches_the_archive_checks(
    migrated, test_database_url, tmp_path
):
    pg_dump = shutil.which("pg_dump") or str(b.BREW_BIN / "pg_dump")
    pg_restore = shutil.which("pg_restore") or str(b.BREW_BIN / "pg_restore")
    if not (Path(pg_dump).is_file() and Path(pg_restore).is_file()):
        pytest.skip("pg_dump and pg_restore are not installed")
    url = make_url(test_database_url)
    assert url.host in v.LOOPBACK and url.database == "kavach_test"
    env = {
        "PATH": os.environ.get("PATH", ""),
        "PGHOST": url.host,
        "PGPORT": str(url.port or 5432),
        "PGDATABASE": url.database,
        "PGUSER": url.username or "",
    }
    if url.password:
        env["PGPASSWORD"] = url.password
    archive = tmp_path / "local.dump"
    done = subprocess.run(
        [pg_dump, "--format=custom", "--schema=public", "--no-password", f"--file={archive}"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    if done.returncode != 0:
        pytest.skip("local pg_dump could not connect or is older than the server")
    listing = subprocess.run(
        [pg_restore, "--list", str(archive)], capture_output=True, text=True, check=True
    ).stdout
    assert b.toc_problems(listing) == []
    decoded = subprocess.run(
        [pg_restore, f"--file={os.devnull}", str(archive)], capture_output=True, check=False
    )
    assert decoded.returncode == 0
