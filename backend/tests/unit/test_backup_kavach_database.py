"""The hosted backup helper, tested offline with a fake process runner and temporary folders.

No pg_dump, no database, no network. Every host, login and password here is invented.
"""

import hashlib
import json
import os
import stat
import subprocess
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path

import pytest

from scripts import backup_kavach_database as b
from scripts import verify_incident_migration as v
from tests.unit.test_verify_incident_migration import HOST, PASSWORD, REF, URL, make_settings

NOW = datetime(2026, 12, 15, 10, 0, 5, tzinfo=UTC)
LISTING = "\n".join(
    [
        f"{i}; 1259 1{i} {kind} public {name} postgres"
        for i, (kind, name) in enumerate(
            [(k, n) for n in b.TABLES for k in ("TABLE", "TABLE DATA")], start=200
        )
    ]
)
ARCHIVE = b"PGDMP-synthetic-archive-bytes"


class FakeRunner:
    def __init__(self, *, listing=LISTING, dump_code=0, dump_bytes=ARCHIVE, decode_code=0,
                 client="pg_dump (PostgreSQL) 17.12", dump_stderr=""):  # fmt: skip
        self.calls: list[tuple[list[str], dict[str, str]]] = []
        self.listing, self.dump_code, self.dump_bytes = listing, dump_code, dump_bytes
        self.decode_code, self.client, self.dump_stderr = decode_code, client, dump_stderr

    def __call__(self, args, env, timeout):
        self.calls.append((list(args), dict(env)))
        tool = Path(args[0]).name
        if tool == "pg_dump" and args[1] == "--version":
            return 0, self.client + "\n", ""
        if tool == "pg_dump":
            file = next(a for a in args if a.startswith("--file=")).split("=", 1)[1]
            if self.dump_code == 0:
                Path(file).write_bytes(self.dump_bytes)
            return self.dump_code, "", self.dump_stderr
        if "--list" in args:
            return 0, self.listing, ""
        return self.decode_code, "", "decode problem" if self.decode_code else ""


def fake_connect(revision="0003", version=170004):
    @asynccontextmanager
    async def connect(settings):
        async def run(sql):
            if sql == v.SETUP:
                return []
            if sql == "show transaction_read_only":
                return [{"transaction_read_only": "on"}]
            if sql == v.QUERIES["revision"]:
                return [{"version_num": revision}]
            if sql == v.QUERIES["server"]:
                return [{"version_num": version, "server_version": "x"}]
            raise AssertionError("unexpected query")

        session = v.ReadOnlySession(run)
        await session.start()
        yield session

    return connect


@pytest.fixture
def setup(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name in ("pg_dump", "pg_restore"):
        (bin_dir / name).write_text("#!/bin/sh\n")
    return bin_dir, tmp_path / "backups"


def execute(setup, runner, *, revision="0003", version=170004, url=URL, ref=REF, extra=()):
    bin_dir, backups = setup
    lines: list[str] = []
    code = b.main(
        [
            "--execute", "--expected-project-ref", ref, "--backup-dir", str(backups),
            "--pg-bin", str(bin_dir), *extra,
        ],
        settings_loader=lambda: make_settings(url),
        connect=fake_connect(revision, version),
        run=runner,
        clock=lambda: NOW,
        out=lines.append,
    )  # fmt: skip
    return code, "\n".join(lines)


def files(backups: Path) -> list[str]:
    return sorted(p.name for p in backups.iterdir()) if backups.exists() else []


def test_a_successful_backup_is_validated_private_and_recorded(setup, capsys):
    runner = FakeRunner()
    code, shown = execute(setup, runner)
    backups = setup[1]
    dump = backups / "kavach-hosted-20261215T100005Z-rev0003.dump"
    manifest = Path(str(dump) + ".manifest.json")
    assert code == b.EXIT_OK
    assert files(backups) == [dump.name, manifest.name]  # no .partial left
    assert dump.read_bytes() == ARCHIVE
    assert stat.S_IMODE(dump.stat().st_mode) == 0o600
    assert stat.S_IMODE(manifest.stat().st_mode) == 0o600
    assert stat.S_IMODE(backups.stat().st_mode) == 0o700
    record = json.loads(manifest.read_text())
    assert record["sha256"] == hashlib.sha256(ARCHIVE).hexdigest()
    assert record["size_bytes"] == len(ARCHIVE)
    assert record["restore_tested"] is False
    assert record["alembic_revision"] == "0003"
    assert "public" in record["scope"] and "Supabase-managed" in record["excluded"]
    assert "NOT restore-tested" in shown
    combined = shown + manifest.read_text() + capsys.readouterr().err
    for secret in (REF, PASSWORD, HOST):
        assert secret not in combined


def test_credentials_reach_pg_dump_only_through_its_environment(setup):
    runner = FakeRunner()
    execute(setup, runner)
    dump_args, dump_env = next(c for c in runner.calls if "--format=custom" in c[0])
    assert "--format=custom" in dump_args and "--schema=public" in dump_args
    assert "--no-password" in dump_args
    for args, _ in runner.calls:
        assert all(PASSWORD not in a and REF not in a and HOST not in a for a in args)
        assert all(isinstance(a, str) for a in args)
    assert dump_env["PGPASSWORD"] == PASSWORD
    assert dump_env["PGHOST"] == HOST and dump_env["PGSSLMODE"] == "require"
    for _, env in runner.calls:  # validation steps get no credentials at all
        if "--format=custom" not in _:
            assert "PGPASSWORD" not in env and "PGHOST" not in env


def test_the_archive_is_listed_and_fully_decoded(setup):
    runner = FakeRunner()
    execute(setup, runner)
    kinds = [("--list" in a, any(x.startswith("--file=") for x in a)) for a, _ in runner.calls]
    restores = [a for a, _ in runner.calls if Path(a[0]).name == "pg_restore"]
    assert len(restores) == 2
    assert any(f"--file={os.devnull}" in a for a in restores)
    assert (True, False) in kinds


@pytest.mark.parametrize("revision", ["0002", "0004", "0001"])
def test_a_revision_other_than_0003_takes_no_backup(setup, revision, capsys):
    runner = FakeRunner()
    code, _ = execute(setup, runner, revision=revision)
    assert code == b.EXIT_REFUSED
    assert runner.calls == [] and files(setup[1]) == []
    assert "not exactly 0003" in capsys.readouterr().err


def test_an_older_pg_dump_than_the_server_is_refused(setup, capsys):
    runner = FakeRunner(client="pg_dump (PostgreSQL) 16.4")
    code, _ = execute(setup, runner, version=170004)
    assert code == b.EXIT_REFUSED
    assert files(setup[1]) == []
    assert "older than the server" in capsys.readouterr().err


def test_a_newer_client_than_the_server_is_allowed(setup):
    code, _ = execute(setup, FakeRunner(client="pg_dump (PostgreSQL) 17.12"), version=160009)
    assert code == b.EXIT_OK


def test_a_failed_dump_leaves_nothing_and_leaks_nothing(setup, capsys):
    noisy = f"connection to {HOST} failed for postgres.{REF} password {PASSWORD}"
    runner = FakeRunner(dump_code=1, dump_stderr=noisy)
    code, shown = execute(setup, runner)
    err = capsys.readouterr().err
    assert code == b.EXIT_REFUSED and files(setup[1]) == []
    assert "pg_dump failed" in err
    for secret in (REF, PASSWORD, HOST):
        assert secret not in err + shown


@pytest.mark.parametrize(
    ("runner", "fragment"),
    [
        (FakeRunner(dump_bytes=b""), "empty"),
        (FakeRunner(listing="nothing useful"), "incomplete"),
        (FakeRunner(listing="\n".join(LISTING.splitlines()[:-1])), "incomplete"),
        (FakeRunner(decode_code=1), "did not decode"),
    ],
)
def test_an_invalid_archive_is_rejected_and_the_partial_file_removed(
    setup, runner, fragment, capsys
):
    code, _ = execute(setup, runner)
    assert code == b.EXIT_REFUSED
    assert files(setup[1]) == []
    assert fragment in capsys.readouterr().err


def test_an_existing_backup_is_never_overwritten(setup, capsys):
    bin_dir, backups = setup
    backups.mkdir()
    existing = backups / "kavach-hosted-20261215T100005Z-rev0003.dump"
    existing.write_bytes(b"precious")
    runner = FakeRunner()
    code, _ = execute(setup, runner)
    assert code == b.EXIT_REFUSED
    assert existing.read_bytes() == b"precious"
    assert files(backups) == [existing.name]


def test_a_leftover_partial_file_is_not_touched(setup):
    _, backups = setup
    backups.mkdir()
    partial = backups / "kavach-hosted-20261215T100005Z-rev0003.dump.partial"
    partial.write_bytes(b"someone else's")
    code, _ = execute(setup, FakeRunner())
    assert code == b.EXIT_REFUSED and partial.read_bytes() == b"someone else's"


def test_a_wrong_project_is_refused_before_any_connection_or_process(setup):
    runner = FakeRunner()
    code, _ = execute(setup, runner, ref="zzzzzzzzzzzz")
    assert code == b.EXIT_REFUSED and runner.calls == [] and files(setup[1]) == []


def test_a_local_database_is_refused(setup):
    runner = FakeRunner()
    local = "postgresql+asyncpg://u:p@localhost:5432/kavach_test"
    code, _ = execute(setup, runner, url=local)
    assert code == b.EXIT_REFUSED and runner.calls == []


def test_a_backup_folder_inside_the_repository_is_refused(setup, capsys):
    runner = FakeRunner()
    bin_dir, _ = setup
    code = b.main(
        [
            "--execute", "--expected-project-ref", REF,
            "--backup-dir", str(b.REPO_ROOT / "docs" / "x"),
            "--pg-bin", str(bin_dir),
        ],
        settings_loader=make_settings,
        connect=fake_connect(),
        run=runner,
        out=lambda line: None,
    )  # fmt: skip
    assert code == b.EXIT_REFUSED and runner.calls == []
    assert "outside the repository" in capsys.readouterr().err


def test_a_missing_tool_is_refused(setup, tmp_path, monkeypatch):
    monkeypatch.setattr(b, "BREW_BIN", tmp_path / "nowhere")
    monkeypatch.setattr(b.shutil, "which", lambda name: None)
    code = b.main(
        ["--execute", "--expected-project-ref", REF, "--backup-dir", str(setup[1])],
        settings_loader=make_settings,
        connect=fake_connect(),
        run=FakeRunner(),
        out=lambda line: None,
    )
    assert code == b.EXIT_REFUSED


def test_the_dry_run_is_the_default_and_creates_nothing(tmp_path, capsys):
    def forbidden(*args, **kwargs):
        raise AssertionError("dry run must not do this")

    target = tmp_path / "backups"
    code = b.main(
        ["--backup-dir", str(target)], settings_loader=forbidden, connect=forbidden, run=forbidden
    )
    shown = capsys.readouterr().out
    assert code == b.EXIT_OK and "DRY RUN" in shown
    assert not target.exists()
    assert "never restores into Supabase" in shown and "Supabase-managed" in shown


def test_execute_and_dry_run_cannot_be_combined():
    with pytest.raises(SystemExit):
        b.main(["--execute", "--dry-run"])


def test_toc_problems_names_what_is_missing():
    assert b.toc_problems(LISTING) == []
    missing = b.toc_problems(LISTING.replace("TABLE DATA public alembic_version", "X"))
    assert missing == ["no table data entry for alembic_version"]
    assert len(b.toc_problems("")) == 8


def test_the_real_runner_uses_an_argument_list_and_no_shell(monkeypatch):
    seen = {}

    def fake_run(args, **kwargs):
        seen["args"], seen["kwargs"] = args, kwargs
        return subprocess.CompletedProcess(args, 0, "out", "err")

    monkeypatch.setattr(b.subprocess, "run", fake_run)
    assert b.run_process(["pg_dump", "--version"], {"PATH": "/bin"}, 5) == (0, "out", "err")
    assert isinstance(seen["args"], list) and not seen["kwargs"].get("shell")
    assert seen["kwargs"]["env"] == {"PATH": "/bin"}

    def timeout(args, **kwargs):
        raise subprocess.TimeoutExpired(args, 1)

    monkeypatch.setattr(b.subprocess, "run", timeout)
    assert b.run_process(["x"], {}, 1)[0] == 124


def test_the_source_has_no_shell_use_and_no_restore_into_a_database():
    source = Path(b.__file__).read_text()
    assert "shell=True" not in source and "os.system" not in source
    assert "--dbname" not in source and "--clean" not in source
