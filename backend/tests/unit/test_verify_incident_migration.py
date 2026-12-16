"""The hosted-migration verification utility, tested offline with synthetic catalogue metadata.

No database, no network, no .env. A fake session answers the utility's fixed queries from
dictionaries. Every host, login, password and project reference here is invented.
"""

import copy
import json
import os
import socket
import stat
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.core.config import ConfigurationError, Settings
from scripts import verify_incident_migration as v

REF = "abcdefghijklmnop"
PASSWORD = "synthetic-pw-12345"
HOST = "aws-0-eu-west-1.pooler.supabase.com"
URL = f"postgresql+asyncpg://postgres.{REF}:{PASSWORD}@{HOST}:5432/postgres"
OWNER = "postgres"
NOW = datetime(2026, 12, 15, 10, 0, tzinfo=UTC)
PRIVS7 = list(v.CORE_PRIVILEGES)
PRIVS8 = [*PRIVS7, "MAINTAIN"]


def make_settings(url: str = URL, **overrides) -> Settings:
    values = dict(
        app_env="test", persistence_mode="postgres", database_url=url, db_ssl_mode="require"
    )
    values.update(overrides)
    return Settings(_env_file=None, **values)


# ---- synthetic catalogue ----------------------------------------------------------------------


def build_catalog(stage: str, *, version: int = 170004) -> dict[str, list[dict]]:
    tables = v.ALL_TABLES if stage == "post" else v.EARLIER
    privs = PRIVS8 if version >= 170000 else PRIVS7
    data: dict[str, list[dict]] = {
        "server": [{"version_num": version, "server_version": f"{version // 10000}.4"}],
        "revision": [{"version_num": "0004" if stage == "post" else "0003"}],
        "tables": [
            {
                "name": t,
                "kind": "r",
                "rls": True,
                "force_rls": False,
                "owner": OWNER,
                "owner_or_member": True,
            }
            for t in tables
        ],
        "acl": [
            {"name": t, "grantee": OWNER, "grantor": OWNER, "privilege": p, "grantable": False}
            for t in tables
            for p in privs
        ],
        "default_acl": [
            {
                "role": OWNER,
                "ns": "public",
                "objtype": "r",
                "grantee": "anon",
                "privilege": "SELECT",
            }
        ],
        "policies": [],
        "client_roles": [{"role": "anon"}, {"role": "authenticated"}],
        "client_privileges": [
            {"role": r, "name": t, "privilege": p, "allowed": False}
            for r in v.CLIENT_ROLES
            for t in tables
            for p in PRIVS7
        ],
        "client_maintain": [
            {"role": r, "name": t, "privilege": "MAINTAIN", "allowed": False}
            for r in v.CLIENT_ROLES
            for t in tables
        ]
        if version >= 170000
        else [],
        "backend_role": [
            {"superuser": False, "bypass_rls": True, "schema_usage": True, "schema_create": True}
        ],
        "backend_privileges": [
            {"name": t, "privilege": p, "allowed": True}
            for t in tables
            for p in ("SELECT", "INSERT", "UPDATE", "DELETE")
        ],
        "ssl": [{"ssl": True, "version": "TLSv1.3", "cipher": "TLS_AES_256_GCM_SHA384"}],
    }
    if stage == "post":
        data["columns"] = [
            {"name": n, "type": t, "nullable": nullable} for n, t, nullable in v.EXPECTED_COLUMNS
        ]
        data["constraints"] = [
            {"name": n, "kind": k, "definition": "x"} for n, k in v.EXPECTED_CONSTRAINTS.items()
        ]
        data["indexes"] = [
            {"name": "pk_incidents", "definition": "CREATE UNIQUE INDEX pk_incidents ..."},
            {"name": "uq_incidents_demo_reference", "definition": "CREATE UNIQUE INDEX uq ..."},
            {
                "name": "ix_incidents_expires_at",
                "definition": "CREATE INDEX ix_incidents_expires_at ON public.incidents "
                "USING btree (expires_at)",
            },
        ]
        data["incident_count"] = [{"n": 0}]
    return data


def snapshot_from(pre_data: dict, heads=("0004",)) -> dict:
    checks, snapshot = v.analyse_preflight(pre_data, list(heads))
    assert all(c.ok for c in checks if c.required)
    return json.loads(json.dumps({**snapshot, "status": "pass"}, default=str))


def failed(checks: list[v.Check]) -> set[str]:
    return {c.id for c in checks if c.required and not c.ok}


def pre_checks(data: dict, heads=("0004",)) -> list[v.Check]:
    return v.analyse_preflight(data, list(heads))[0]


def post_checks(post: dict, pre_data: dict | None = None, heads=("0004",)) -> list[v.Check]:
    pre = snapshot_from(pre_data or build_catalog("pre", version=post["server"][0]["version_num"]))
    return v.analyse_postflight(post, list(heads), pre)


# ---- preflight --------------------------------------------------------------------------------


def test_healthy_preflight_passes_all_required_checks():
    checks, snapshot = v.analyse_preflight(build_catalog("pre"), ["0004"])
    assert [c.id for c in checks] == [f"P{n:02d}" for n in range(1, 19)]
    assert failed(checks) == set()
    assert snapshot["tables"].keys() == set(v.EARLIER)
    assert snapshot["revision"] == "0003"


@pytest.mark.parametrize(
    ("mutation", "expected"),
    [
        (lambda d: d["revision"][0].update(version_num="0002"), {"P01"}),
        (lambda d: d["revision"][0].update(version_num="0004"), {"P01"}),
        (lambda d: d["revision"].clear(), {"P01"}),
        (lambda d: d["tables"].append({**d["tables"][0], "name": "incidents"}), {"P03"}),
        (lambda d: d["tables"].pop(0), {"P04", "P15"}),
        (lambda d: d["tables"][1].update(rls=False), {"P07"}),
        (
            lambda d: d["acl"].append(
                {
                    "name": "analysis_records",
                    "grantee": "PUBLIC",
                    "grantor": OWNER,
                    "privilege": "SELECT",
                    "grantable": False,
                }
            ),
            {"P10"},
        ),
        (lambda d: d["client_privileges"][0].update(allowed=True), {"P09"}),
        (lambda d: d["client_maintain"][0].update(allowed=True), {"P09"}),
        (lambda d: d["backend_privileges"][0].update(allowed=False), {"P15"}),
        (lambda d: d["backend_role"][0].update(schema_create=False), {"P15"}),
        (
            lambda d: (
                d["backend_role"][0].update(bypass_rls=False),
                d["tables"][0].update(owner_or_member=False),
            ),
            {"P15"},
        ),
        (lambda d: d["server"][0].update(version_num=130000), {"P17"}),
    ],
)
def test_preflight_detects_problems(mutation, expected):
    data = build_catalog("pre")
    mutation(data)
    assert failed(pre_checks(data)) >= expected


def test_preflight_requires_the_repository_head_to_be_0004():
    assert failed(pre_checks(build_catalog("pre"), heads=("0003",))) == {"P02"}
    assert failed(pre_checks(build_catalog("pre"), heads=("0004", "0005"))) == {"P02"}


def test_preflight_records_informational_items_without_failing_them():
    data = build_catalog("pre")
    data["policies"] = [{"name": "analysis_records", "policy": "legacy"}]
    data["tables"][0]["force_rls"] = True
    checks = {c.id: c for c in pre_checks(data)}
    assert checks["P11"].ok and "legacy" in checks["P11"].detail
    assert checks["P08"].ok and "True" in checks["P08"].detail
    assert "client-to-pooler" in checks["P18"].detail
    assert "not certificate-verified" in checks["P18"].detail


def test_fingerprints_are_deterministic_and_change_with_content():
    data = build_catalog("pre")
    first = v.fingerprint(data["default_acl"])
    assert first == v.fingerprint(copy.deepcopy(data["default_acl"]))
    data["default_acl"][0]["grantee"] = "authenticated"
    assert v.fingerprint(data["default_acl"]) != first
    assert len(first) == 64


def test_snapshot_holds_names_and_booleans_not_raw_acl_rows_or_connection_info():
    _, snapshot = v.analyse_preflight(build_catalog("pre"), ["0004"])
    text = json.dumps(snapshot, default=str)
    for forbidden in (REF, PASSWORD, HOST, "postgresql", '"grantor"', '"privilege"'):
        assert forbidden not in text


# ---- postflight -------------------------------------------------------------------------------


def test_healthy_postflight_passes_every_check():
    checks = post_checks(build_catalog("post"))
    ids = [c.id for c in checks]
    assert ids[:15] == [f"Q{n:02d}" for n in range(1, 16)]
    assert {f"Q16-{t}" for t in v.EARLIER} <= set(ids)
    assert failed(checks) == set()


def test_postflight_on_postgres_16_marks_maintain_not_applicable():
    post = build_catalog("post", version=160004)
    checks = {c.id: c for c in post_checks(post)}
    assert checks["Q09"].ok and "MAINTAIN not applicable" in checks["Q09"].detail


def _incidents_tables(d):
    return next(t for t in d["tables"] if t["name"] == "incidents")


@pytest.mark.parametrize(
    ("mutation", "expected"),
    [
        (lambda d: d["revision"][0].update(version_num="0003"), {"Q01"}),
        (lambda d: _incidents_tables(d).update(kind="v"), {"Q03"}),
        (lambda d: _incidents_tables(d).update(owner="someone_else"), {"Q04"}),
        (lambda d: _incidents_tables(d).update(rls=False), {"Q05"}),
        (lambda d: _incidents_tables(d).update(force_rls=True), {"Q06"}),
        (lambda d: d["policies"].append({"name": "incidents", "policy": "open"}), {"Q07"}),
        (
            lambda d: d["acl"].append(
                {
                    "name": "incidents",
                    "grantee": "PUBLIC",
                    "grantor": OWNER,
                    "privilege": "SELECT",
                    "grantable": False,
                }
            ),
            {"Q08"},
        ),
        (
            lambda d: next(r for r in d["client_privileges"] if r["name"] == "incidents").update(
                allowed=True
            ),
            {"Q09"},
        ),
        (
            lambda d: next(r for r in d["client_maintain"] if r["name"] == "incidents").update(
                allowed=True
            ),
            {"Q09"},
        ),
        (
            lambda d: d["acl"].append(
                {
                    "name": "incidents",
                    "grantee": "authenticated",
                    "grantor": OWNER,
                    "privilege": "SELECT",
                    "grantable": False,
                }
            ),
            {"Q10"},
        ),
        (
            lambda d: next(r for r in d["backend_privileges"] if r["name"] == "incidents").update(
                allowed=False
            ),
            {"Q11"},
        ),
        (lambda d: d["columns"].pop(), {"Q12"}),
        (lambda d: d["columns"][0].update(type="text"), {"Q12"}),
        (lambda d: d["columns"][6].update(nullable=False), {"Q12"}),
        (lambda d: d["constraints"].pop(5), {"Q13"}),
        (
            lambda d: d["constraints"].append({"name": "fk_x", "kind": "f", "definition": "x"}),
            {"Q13"},
        ),
        (lambda d: d["indexes"].pop(), {"Q14"}),
        (
            lambda d: d["indexes"][-1].update(definition="CREATE INDEX x USING hash (expires_at)"),
            {"Q14"},
        ),
        (lambda d: d["incident_count"][0].update(n=3), {"Q15"}),
        (lambda d: d["tables"][0].update(rls=False), {"Q16-analysis_records"}),
        (lambda d: d["tables"][1].update(force_rls=True), {"Q16-payment_confirmations"}),
        (
            lambda d: d["policies"].append({"name": "payment_assessments", "policy": "p"}),
            {"Q16-payment_assessments"},
        ),
        (
            lambda d: d["acl"].append(
                {
                    "name": "analysis_records",
                    "grantee": "authenticated",
                    "grantor": OWNER,
                    "privilege": "SELECT",
                    "grantable": False,
                }
            ),
            {"Q16-analysis_records"},
        ),
        (
            lambda d: next(
                r for r in d["client_privileges"] if r["name"] == "analysis_records"
            ).update(allowed=True),
            {"Q17"},
        ),
        (lambda d: d["default_acl"][0].update(grantee="authenticated"), {"Q18"}),
    ],
)
def test_postflight_detects_problems(mutation, expected):
    post = build_catalog("post")
    mutation(post)
    assert failed(post_checks(post)) >= expected


def test_every_postflight_failure_is_reported_for_a_changed_privilege_on_the_earlier_tables():
    post = build_catalog("post")
    post["acl"].append(
        {
            "name": "payment_assessments",
            "grantee": "PUBLIC",
            "grantor": OWNER,
            "privilege": "SELECT",
            "grantable": False,
        }
    )
    assert {"Q16-payment_assessments", "Q17"} <= failed(post_checks(post))


# ---- the expected schema constants agree with the migration and the ORM ----------------------


def test_expected_schema_matches_the_orm_model():
    from app.db.models import IncidentRow

    table = IncidentRow.__table__
    assert [c.name for c in table.columns] == [name for name, _, _ in v.EXPECTED_COLUMNS]
    assert {c.name: c.nullable for c in table.columns} == {
        name: nullable for name, _, nullable in v.EXPECTED_COLUMNS
    }
    assert len(v.EXPECTED_COLUMNS) == 19
    assert len(v.EXPECTED_CONSTRAINTS) == 18
    assert not table.foreign_keys


def test_expected_check_names_match_the_migration_file():
    source = (Path(v.BACKEND) / "alembic" / "versions" / "0004_create_incidents.py").read_text()
    for name in v.EXPECTED_CHECKS:
        assert f'op.f("ck_incidents_{name}")' in source
    assert source.count("ck_incidents_") == len(v.EXPECTED_CHECKS)


def test_repository_heads_reports_0004_without_a_database():
    assert v.repository_heads() == ["0004"]


# ---- target validation ------------------------------------------------------------------------


def test_a_matching_target_is_accepted_and_prints_no_identifying_value():
    target = v.validate_target(make_settings(), REF)
    shown = "\n".join(target.safe_lines)
    for secret in (REF, PASSWORD, HOST, f"postgres.{REF}", "postgresql+asyncpg://"):
        assert secret not in shown
    assert "NOT verified" in shown
    assert REF in target.secrets and PASSWORD in target.secrets


@pytest.mark.parametrize(
    ("url", "ref", "overrides", "fragment"),
    [
        (URL, "zzzzzzzzzzzz", {}, "expected project reference"),
        (URL, None, {}, "expected project reference"),
        (URL, "BAD", {}, "expected project reference"),
        (URL.replace(HOST, "db.abcdefghijklmnop.supabase.co"), REF, {}, "Session Pooler"),
        (URL.replace(HOST, "evil.example.com"), REF, {}, "Session Pooler"),
        (URL.replace(":5432", ":6543"), REF, {}, "port"),
        (URL.replace("/postgres", "/other"), REF, {}, "database name"),
        (URL, REF, {"db_ssl_mode": "disable", "app_env": "test"}, "DB_SSL_MODE"),
        ("postgresql+asyncpg://u:p@localhost:5432/kavach_test", REF, {}, "local test database"),
        ("postgresql+asyncpg://u:p@127.0.0.1:5432/postgres", REF, {}, "local test database"),
        (URL.replace("/postgres", "/kavach_test"), REF, {}, "local test database"),
    ],
)
def test_unexpected_targets_are_refused(url, ref, overrides, fragment):
    settings = make_settings(url, **overrides)
    with pytest.raises(v.Refused) as info:
        v.validate_target(settings, ref)
    assert fragment in str(info.value)
    for secret in (PASSWORD, REF, HOST):
        assert secret not in str(info.value)


def test_a_missing_database_url_is_refused():
    settings = Settings(_env_file=None, app_env="test")
    with pytest.raises(v.Refused, match="DATABASE_URL"):
        v.validate_target(settings, REF)


def test_sanitise_replaces_every_secret_longest_first():
    secrets = (PASSWORD, f"postgres.{REF}", REF, HOST)
    text = f"login postgres.{REF} pw {PASSWORD} at {HOST}"
    cleaned = v.sanitise(text, secrets)
    assert "***" in cleaned and not any(s in cleaned for s in secrets)


# ---- the read-only guarantee ------------------------------------------------------------------


@pytest.mark.parametrize("name", sorted(v.QUERIES))
def test_every_query_is_a_single_read_only_statement(name):
    v.assert_read_only(v.QUERIES[name])
    assert ";" not in v.QUERIES[name]


@pytest.mark.parametrize(
    "sql",
    [
        "create table t (id int)",
        "alter table incidents add column x int",
        "drop table incidents",
        "update incidents set status = 'x'",
        "delete from incidents",
        "insert into incidents values (1)",
        "truncate incidents",
        "grant select on incidents to anon",
        "revoke all on incidents from anon",
        "select 1; drop table incidents",
        "select 1 /* ok */; delete from t",
        "with x as (delete from t returning 1) select * from x",
        "select * from t for update",
        "do $$ begin end $$",
        "copy incidents to stdout",
        "alembic upgrade 0004",
        "set role postgres",
        "begin",
        "commit",
        "",
    ],
)
def test_writes_and_anything_else_are_refused(sql):
    with pytest.raises(v.Refused):
        v.assert_read_only(sql)


def test_a_privilege_name_inside_a_string_literal_is_not_code():
    v.assert_read_only("select has_table_privilege('x', 1, 'DELETE')")
    v.assert_read_only("select has_table_privilege('x', 1, 'UPDATE')")
    v.assert_read_only("select has_table_privilege('x', 1, 'TRUNCATE')")


class Recorder:
    def __init__(self, mode="on"):
        self.sql: list[str] = []
        self.mode = mode

    async def __call__(self, sql):
        self.sql.append(sql)
        if sql.startswith("show"):
            return [{"transaction_read_only": self.mode}]
        return []


async def test_the_transaction_is_set_read_only_first_and_confirmed():
    recorder = Recorder()
    session = v.ReadOnlySession(recorder)
    await session.start()
    await session.rows("revision")
    assert recorder.sql[0] == "SET TRANSACTION READ ONLY"
    assert recorder.sql[1] == "show transaction_read_only"
    assert session.statements[0] == v.SETUP


async def test_a_transaction_the_server_does_not_report_read_only_is_refused():
    session = v.ReadOnlySession(Recorder(mode="off"))
    with pytest.raises(v.Refused, match="read-only"):
        await session.start()


async def test_queries_cannot_run_before_the_transaction_starts():
    recorder = Recorder()
    session = v.ReadOnlySession(recorder)
    with pytest.raises(v.Refused):
        await session.rows("revision")
    assert recorder.sql == []


async def test_collect_queries_maintain_only_on_postgres_17_and_later():
    for version, expect in ((170004, True), (160009, False)):
        seen: list[str] = []

        async def run(sql, version=version, seen=seen):
            seen.append(sql)
            if sql == "show transaction_read_only":
                return [{"transaction_read_only": "on"}]
            if sql == v.QUERIES["server"]:
                return [{"version_num": version, "server_version": "x"}]
            return []

        session = v.ReadOnlySession(run)
        await session.start()
        await v.collect(session, v.PREFLIGHT_QUERIES)
        assert (v.QUERIES["client_maintain"] in seen) is expect


# ---- the modes through main() -----------------------------------------------------------------


def fake_connect(data: dict, mode: str = "on"):
    by_sql = {sql: name for name, sql in v.QUERIES.items()}
    log: list[str] = []

    @asynccontextmanager
    async def connect(settings):
        async def run(sql):
            v.assert_read_only(sql)
            log.append(sql)
            if sql == v.SETUP:
                return []
            if sql == "show transaction_read_only":
                return [{"transaction_read_only": mode}]
            return data[by_sql[sql]]

        session = v.ReadOnlySession(run)
        await session.start()
        yield session

    connect.log = log
    return connect


def run_main(argv, tmp_path, monkeypatch, *, data=None, settings=None, heads=("0004",), mode="on"):
    monkeypatch.setattr(v, "ARTIFACTS", tmp_path / "artifacts")
    lines: list[str] = []
    connect = fake_connect(data or {}, mode)
    code = v.main(
        [*argv, "--expected-project-ref", REF],
        settings_loader=lambda: settings or make_settings(),
        connect=connect,
        heads_provider=lambda: list(heads),
        clock=lambda: NOW,
        out=lines.append,
    )
    return code, "\n".join(lines), connect


def test_preflight_writes_a_private_snapshot_and_exits_zero(tmp_path, monkeypatch):
    code, shown, connect = run_main(
        ["--preflight"], tmp_path, monkeypatch, data=build_catalog("pre")
    )
    snapshot = tmp_path / "artifacts" / v.PREFLIGHT_NAME
    assert code == v.EXIT_OK
    assert "PREFLIGHT: PASS" in shown
    assert stat.S_IMODE(snapshot.stat().st_mode) == 0o600
    assert stat.S_IMODE(snapshot.parent.stat().st_mode) == 0o700
    saved = json.loads(snapshot.read_text())
    assert saved["status"] == "pass" and saved["read_only_confirmed"] is True
    text = snapshot.read_text() + shown
    for secret in (REF, PASSWORD, HOST, "postgresql+asyncpg://"):
        assert secret not in text
    assert connect.log[0] == v.SETUP


def test_a_failed_preflight_exits_one_and_writes_no_snapshot(tmp_path, monkeypatch):
    data = build_catalog("pre")
    data["revision"][0]["version_num"] = "0002"
    code, shown, _ = run_main(["--preflight"], tmp_path, monkeypatch, data=data)
    assert code == v.EXIT_FAILED
    assert "[FAIL] P01" in shown and "PREFLIGHT: FAIL" in shown
    assert not (tmp_path / "artifacts" / v.PREFLIGHT_NAME).exists()


def test_an_existing_preflight_snapshot_is_never_overwritten(tmp_path, monkeypatch):
    target = tmp_path / "artifacts" / v.PREFLIGHT_NAME
    target.parent.mkdir()
    target.write_text("keep me")
    code, _, connect = run_main(["--preflight"], tmp_path, monkeypatch, data=build_catalog("pre"))
    assert code == v.EXIT_REFUSED
    assert target.read_text() == "keep me"
    assert connect.log == []  # refused before any query


def test_postflight_without_a_snapshot_is_refused_before_any_query(tmp_path, monkeypatch):
    code, _, connect = run_main(["--postflight"], tmp_path, monkeypatch, data=build_catalog("post"))
    assert code == v.EXIT_REFUSED
    assert connect.log == []


def test_postflight_with_a_failed_or_foreign_snapshot_is_refused(tmp_path, monkeypatch):
    target = tmp_path / "artifacts" / v.PREFLIGHT_NAME
    target.parent.mkdir()
    target.write_text(json.dumps({"kind": "preflight", "status": "fail"}))
    code, _, _ = run_main(["--postflight"], tmp_path, monkeypatch, data=build_catalog("post"))
    assert code == v.EXIT_REFUSED
    target.write_text("{not json")
    code, _, _ = run_main(["--postflight"], tmp_path, monkeypatch, data=build_catalog("post"))
    assert code == v.EXIT_REFUSED


def seed_snapshot(tmp_path, monkeypatch) -> Path:
    code, _, _ = run_main(["--preflight"], tmp_path, monkeypatch, data=build_catalog("pre"))
    assert code == v.EXIT_OK
    return tmp_path / "artifacts"


def test_a_correct_postflight_passes_and_writes_a_private_report(tmp_path, monkeypatch):
    seed_snapshot(tmp_path, monkeypatch)
    code, shown, _ = run_main(["--postflight"], tmp_path, monkeypatch, data=build_catalog("post"))
    report = tmp_path / "artifacts" / v.POSTFLIGHT_NAME
    assert code == v.EXIT_OK
    assert "POSTFLIGHT: PASS" in shown
    assert stat.S_IMODE(report.stat().st_mode) == 0o600
    saved = json.loads(report.read_text())
    assert saved["status"] == "pass" and saved["checks"]
    for secret in (REF, PASSWORD, HOST):
        assert secret not in report.read_text() + shown


def test_a_failed_postflight_exits_one_but_still_writes_the_report(tmp_path, monkeypatch):
    seed_snapshot(tmp_path, monkeypatch)
    post = build_catalog("post")
    next(r for r in post["client_privileges"] if r["name"] == "incidents").update(allowed=True)
    code, shown, _ = run_main(["--postflight"], tmp_path, monkeypatch, data=post)
    assert code == v.EXIT_FAILED
    assert "[FAIL] Q09" in shown
    assert json.loads((tmp_path / "artifacts" / v.POSTFLIGHT_NAME).read_text())["status"] == "fail"


def test_an_existing_postflight_report_is_never_overwritten(tmp_path, monkeypatch):
    seed_snapshot(tmp_path, monkeypatch)
    report = tmp_path / "artifacts" / v.POSTFLIGHT_NAME
    report.write_text("keep me")
    code, _, _ = run_main(["--postflight"], tmp_path, monkeypatch, data=build_catalog("post"))
    assert code == v.EXIT_REFUSED and report.read_text() == "keep me"


def test_a_read_only_transaction_that_cannot_be_confirmed_is_refused(tmp_path, monkeypatch):
    code, _, _ = run_main(
        ["--preflight"], tmp_path, monkeypatch, data=build_catalog("pre"), mode="off"
    )
    assert code == v.EXIT_REFUSED
    assert not (tmp_path / "artifacts" / v.PREFLIGHT_NAME).exists()


def test_a_wrong_project_or_host_is_refused_before_any_query(tmp_path, monkeypatch):
    for url in (URL.replace(HOST, "db.x.supabase.co"), URL.replace(REF, "qqqqqqqqqqqq")):
        code, _, connect = run_main(
            ["--preflight"],
            tmp_path,
            monkeypatch,
            data=build_catalog("pre"),
            settings=make_settings(url),
        )
        assert code == v.EXIT_REFUSED
        assert connect.log == []


def test_check_target_validates_without_connecting(tmp_path, monkeypatch):
    code, shown, connect = run_main(["--check-target"], tmp_path, monkeypatch)
    assert code == v.EXIT_OK and "TARGET OK" in shown and connect.log == []
    for secret in (REF, PASSWORD, HOST):
        assert secret not in shown


def test_a_driver_failure_prints_only_the_exception_class(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(v, "ARTIFACTS", tmp_path / "artifacts")

    @asynccontextmanager
    async def connect(settings):
        raise RuntimeError(f"password authentication failed for user postgres.{REF} {PASSWORD}")
        yield  # pragma: no cover

    code = v.main(
        ["--preflight", "--expected-project-ref", REF],
        settings_loader=make_settings,
        connect=connect,
        heads_provider=lambda: ["0004"],
        clock=lambda: NOW,
        out=lambda line: None,
    )
    err = capsys.readouterr().err
    assert code == v.EXIT_REFUSED
    assert "RuntimeError" in err
    for secret in (REF, PASSWORD):
        assert secret not in err


def test_invalid_settings_are_refused_not_crashed(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(v, "ARTIFACTS", tmp_path / "artifacts")

    def loader():
        raise ConfigurationError(["DATABASE_URL: bad"])

    code = v.main(["--preflight", "--expected-project-ref", REF], settings_loader=loader)
    assert code == v.EXIT_REFUSED
    assert "refused" in capsys.readouterr().err


def test_output_outside_the_artifacts_folder_is_refused(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(v, "ARTIFACTS", tmp_path / "artifacts")
    code = v.main(["--dry-run", "--output-dir", str(tmp_path / "elsewhere")])
    assert code == v.EXIT_REFUSED


def test_a_payload_containing_a_secret_is_never_written(tmp_path):
    with pytest.raises(RuntimeError):
        v.write_new_json(tmp_path / "x.json", {"note": f"pw {PASSWORD}"}, secrets=(PASSWORD,))
    assert not (tmp_path / "x.json").exists()


# ---- dry run ----------------------------------------------------------------------------------


def test_dry_run_is_the_default_and_touches_nothing(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(v, "ARTIFACTS", tmp_path / "artifacts")

    def forbidden(*args, **kwargs):
        raise AssertionError("dry run must not do this")

    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(v, "build_engine", forbidden)
    code = v.main(
        [],
        settings_loader=forbidden,
        connect=forbidden,
        heads_provider=forbidden,
    )
    shown = capsys.readouterr().out
    assert code == v.EXIT_OK
    assert "DRY RUN" in shown and "revision 0003" in shown and "revision 0004" in shown
    assert str(tmp_path / "artifacts" / v.PREFLIGHT_NAME) in shown
    assert not (tmp_path / "artifacts").exists()
    for secret in (REF, PASSWORD, HOST):
        assert secret not in shown


def test_dry_run_flag_behaves_like_the_default(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(v, "ARTIFACTS", tmp_path / "artifacts")
    assert v.main(["--dry-run"]) == v.EXIT_OK
    assert "DRY RUN" in capsys.readouterr().out


def test_the_utility_source_never_contains_write_statements_or_alembic_calls():
    source = (Path(v.BACKEND) / "scripts" / "verify_incident_migration.py").read_text()
    assert "command.upgrade" not in source and "command.downgrade" not in source
    assert "shell=True" not in source and "subprocess" not in source
    for sql in v.QUERIES.values():
        assert not any(
            word in sql.lower().split() for word in ("insert", "update", "delete", "drop", "alter")
        )


def test_snapshot_file_is_created_exclusively(tmp_path):
    path = tmp_path / "d" / "s.json"
    v.write_new_json(path, {"a": 1}, secrets=())
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    with pytest.raises(v.Refused):
        v.write_new_json(path, {"a": 2}, secrets=())
    assert json.loads(path.read_text()) == {"a": 1}


def test_postflight_detects_a_changed_server_version():
    post = build_catalog("post")
    post["server"][0]["version_num"] = 170005
    assert "Q19" in failed(post_checks(post, build_catalog("pre", version=170004)))


def test_a_missing_project_reference_is_refused_before_settings_are_loaded(capsys):
    def forbidden():
        raise AssertionError("settings must not be loaded yet")

    assert v.main(["--check-target"], settings_loader=forbidden) == v.EXIT_REFUSED
    assert "expected project reference" in capsys.readouterr().err
