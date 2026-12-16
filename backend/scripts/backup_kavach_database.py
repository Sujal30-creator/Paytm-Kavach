"""Developer-run backup of the hosted Kavach database before migration 0004.

From ``backend/``:

    uv run python -m scripts.backup_kavach_database                       # dry run (the default)
    uv run python -m scripts.backup_kavach_database --execute --expected-project-ref <ref>

The agent has NOT run ``--execute``. No backup has been taken by the agent.

What it does (``--execute`` only):
  1. Validates the target exactly as ``verify_incident_migration`` does (Session Pooler host, port
     5432, database ``postgres``, ``DB_SSL_MODE=require``, your expected project reference).
  2. Reads the Alembic revision in a read-only transaction and refuses unless it is exactly 0003.
  3. Refuses if the installed ``pg_dump`` is older than the server's major version.
  4. Runs ``pg_dump --format=custom --schema=public`` into a temporary file, then validates it:
     exit status, non-empty output, ``pg_restore --list`` shows the four tables, their TABLE DATA
     and ``alembic_version``, a full ``pg_restore`` decode to a discard destination, and a SHA-256.
  5. Moves the file to its final timestamped name without overwriting anything, and writes a
     small manifest next to it. Partial files are removed on any failure.

Scope: the ``public`` schema only (the application tables, their data, ``alembic_version``, and the
table-level grants and RLS settings that belong to them). Supabase-managed schemas (auth, storage,
realtime and others) and cluster roles are NOT included. Nothing here is a restore test: a readable
archive proves the file decodes, not that a restore into a database works. The tool never restores
into Supabase.

Credentials: the host, login and password reach ``pg_dump`` only through the child process's
environment (never argv, never a file, never printed). No shell is used.
"""

import argparse
import asyncio
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.core.config import ConfigurationError, Settings, load_settings  # noqa: E402
from app.db.engine import database_url  # noqa: E402
from scripts.verify_incident_migration import (  # noqa: E402
    EXIT_FAILED,
    EXIT_OK,
    EXIT_REFUSED,
    EXPECTED_BEFORE,
    Refused,
    check_expected_ref,
    open_session,
    sanitise,
    validate_target,
)

DEFAULT_BACKUP_DIR = Path.home() / "Documents" / "Paytm-Kavach-Backups"
REPO_ROOT = BACKEND.parent
BREW_BIN = Path("/opt/homebrew/opt/postgresql@17/bin")
TABLES = ("analysis_records", "payment_confirmations", "payment_assessments", "alembic_version")
DUMP_TIMEOUT_SECONDS = 1800
CHECK_TIMEOUT_SECONDS = 600
SCOPE = "schema public only: application tables, data and alembic_version"
EXCLUDED = "Supabase-managed schemas (auth, storage, realtime and others) and cluster roles"

# (returncode, stdout, stderr)
Result = tuple[int, str, str]
Runner = Callable[[list[str], dict[str, str], int], Result]


def run_process(args: list[str], env: dict[str, str], timeout: int) -> Result:
    """The real subprocess runner: argument list, no shell, a minimal explicit environment."""
    try:
        done = subprocess.run(  # noqa: S603
            args, env=env, capture_output=True, text=True, timeout=timeout, check=False
        )
    except subprocess.TimeoutExpired:
        return 124, "", "timed out"
    return done.returncode, done.stdout, done.stderr


def find_tool(name: str, bin_dir: Path | None) -> str:
    for folder in (bin_dir, BREW_BIN):
        if folder and (folder / name).is_file():
            return str(folder / name)
    found = shutil.which(name)
    if not found:
        raise Refused(f"{name} was not found. Install the PostgreSQL client tools or use --pg-bin")
    return found


def major_of(version_text: str) -> int:
    match = re.search(r"(\d+)(?:\.\d+)*", version_text)
    if not match:
        raise Refused("the pg_dump version could not be read")
    return int(match.group(1))


def child_env(settings: Settings) -> dict[str, str]:
    """Connection parameters for the child, in its environment only. Never argv."""
    url = database_url(settings)
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "PGHOST": url.host or "",
        "PGPORT": str(url.port or 5432),
        "PGDATABASE": url.database or "",
        "PGUSER": url.username or "",
        "PGSSLMODE": "require",
        "PGCONNECT_TIMEOUT": "30",
    }
    if url.password:
        env["PGPASSWORD"] = url.password
    return env


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def toc_problems(listing: str) -> list[str]:
    """What the archive table of contents lacks (entries read ``TABLE public <name>``)."""
    problems = []
    for table in TABLES:
        if not re.search(rf"\bTABLE public {re.escape(table)}\b", listing):
            problems.append(f"no table entry for {table}")
        if not re.search(rf"\bTABLE DATA public {re.escape(table)}\b", listing):
            problems.append(f"no table data entry for {table}")
    return problems


def ensure_backup_dir(path: Path) -> Path:
    resolved = path.expanduser().resolve()
    if resolved == REPO_ROOT or REPO_ROOT in resolved.parents:
        raise Refused("the backup directory must be outside the repository")
    resolved.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(resolved, 0o700)
    return resolved


def dry_run(backup_dir: Path) -> int:
    print("Kavach database backup: DRY RUN")
    print("  no network connection, no settings or .env read, no file created\n")
    print("  with --execute this will:")
    print(
        f"    1. validate the target and confirm the Alembic revision is exactly {EXPECTED_BEFORE}"
    )
    print("    2. check pg_dump is not older than the server")
    print("    3. pg_dump --format=custom --schema=public into a temporary .partial file")
    print("    4. validate: exit status, size, pg_restore --list, full decode, SHA-256")
    print("    5. finalise without overwriting, write a manifest")
    print(f"\n  scope    : {SCOPE}")
    print(f"  excluded : {EXCLUDED}")
    print(f"  location : {backup_dir}  (directory 0700, files 0600)")
    print("  name     : kavach-hosted-<UTC timestamp>-rev0003.dump (+ .manifest.json)")
    print("  never restores into Supabase. A readable archive is not a restore test")
    print("\n  next: --execute --expected-project-ref <ref>")
    return EXIT_OK


async def read_revision(settings: Settings, connect: Callable[[Settings], Any]) -> tuple[str, int]:
    async with connect(settings) as session:
        revision = await session.rows("revision")
        server = await session.rows("server")
    if len(revision) != 1:
        raise Refused("the Alembic revision could not be read")
    return revision[0]["version_num"], int(server[0]["version_num"]) // 10000


def _fail(text: str, secrets: tuple[str, ...]) -> str:
    return sanitise(text.strip().replace("\n", " "), secrets)[:300]


def create_backup(
    settings: Settings,
    *,
    backup_dir: Path,
    secrets: tuple[str, ...],
    server_major: int,
    revision: str,
    pg_dump: str,
    pg_restore: str,
    run: Runner,
    now: datetime,
    out: Callable[[str], None],
) -> Path:
    env = child_env(settings)
    code, stdout, stderr = run([pg_dump, "--version"], {"PATH": env["PATH"]}, 30)
    client_major = major_of(stdout)
    if code != 0 or client_major < server_major:
        raise Refused(
            f"pg_dump {client_major} is older than the server ({server_major}). "
            "Install a matching client first"
        )
    stamp = now.strftime("%Y%m%dT%H%M%SZ")
    final = backup_dir / f"kavach-hosted-{stamp}-rev{revision}.dump"
    manifest = final.with_name(final.name + ".manifest.json")
    partial = final.with_name(final.name + ".partial")
    if final.exists() or manifest.exists():
        raise Refused("a backup with this name already exists. It is never overwritten")
    try:
        descriptor = os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        raise Refused(
            "a partial backup file already exists. Inspect and remove it yourself"
        ) from None
    os.close(descriptor)
    started = datetime.now(UTC)
    try:
        dump_args = [
            pg_dump,
            "--format=custom",
            "--schema=public",
            "--no-password",
            f"--file={partial}",
        ]
        code, _, stderr = run(dump_args, env, DUMP_TIMEOUT_SECONDS)
        if code != 0:
            raise Refused(f"pg_dump failed (exit {code}): {_fail(stderr, secrets)}")
        size = partial.stat().st_size
        if size == 0:
            raise Refused("pg_dump produced an empty file")
        quiet = {"PATH": env["PATH"]}
        code, listing, stderr = run(
            [pg_restore, "--list", str(partial)], quiet, CHECK_TIMEOUT_SECONDS
        )
        if code != 0:
            raise Refused(f"pg_restore --list failed: {_fail(stderr, secrets)}")
        problems = toc_problems(listing)
        if problems:
            raise Refused("the archive is incomplete: " + "; ".join(problems))
        code, _, stderr = run(
            [pg_restore, f"--file={os.devnull}", str(partial)], quiet, CHECK_TIMEOUT_SECONDS
        )
        if code != 0:
            raise Refused(f"the archive did not decode: {_fail(stderr, secrets)}")
        digest = sha256_of(partial)
        os.chmod(partial, 0o600)
        try:
            os.link(partial, final)  # fails if the name exists: never clobbers
        except FileExistsError:
            raise Refused(
                "the final backup name appeared meanwhile. Nothing was overwritten"
            ) from None
        os.unlink(partial)
    except BaseException:
        partial.unlink(missing_ok=True)
        raise
    record = {
        "created_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "duration_seconds": round((datetime.now(UTC) - started).total_seconds(), 1),
        "file": final.name,
        "size_bytes": size,
        "sha256": digest,
        "pg_dump_version": stdout.strip(),
        "alembic_revision": revision,
        "format": "custom",
        "scope": SCOPE,
        "excluded": EXCLUDED,
        "validation": [
            "pg_dump exit status 0",
            "non-empty file",
            "pg_restore --list shows the tables and table data",
            "full pg_restore decode to a discard destination",
        ],
        "restore_tested": False,
    }
    text = json.dumps(record, indent=2) + "\n"
    if any(secret in text for secret in secrets if secret):
        final.unlink(missing_ok=True)
        raise RuntimeError("refusing to write a manifest that contains a forbidden value")
    fd = os.open(manifest, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(text)
    out(f"backup   : {final}")
    out(f"manifest : {manifest}")
    out(f"size     : {size} bytes")
    out(f"sha256   : {digest}")
    return final


def main(
    argv: list[str] | None = None,
    *,
    settings_loader: Callable[[], Settings] = load_settings,
    connect: Callable[[Settings], Any] = open_session,
    run: Runner = run_process,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    out: Callable[[str], None] = print,
) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--dry-run", action="store_true", help="print the plan only (default)")
    parser.add_argument("--execute", action="store_true", help="take the backup")
    parser.add_argument("--expected-project-ref", default=os.environ.get("EXPECTED_PROJECT_REF"))
    parser.add_argument("--backup-dir", type=Path, default=DEFAULT_BACKUP_DIR)
    parser.add_argument("--pg-bin", type=Path, default=None, help="folder holding pg_dump")
    args = parser.parse_args(argv)
    if args.execute and args.dry_run:
        parser.error("--execute and --dry-run cannot be combined")
    secrets: tuple[str, ...] = ()
    try:
        if not args.execute:
            return dry_run(args.backup_dir.expanduser())
        check_expected_ref(args.expected_project_ref)
        try:
            settings = settings_loader()
        except ConfigurationError as exc:
            raise Refused(f"the settings are invalid: {exc}") from None
        target = validate_target(settings, args.expected_project_ref)
        secrets = target.secrets
        for line in target.safe_lines:
            out(f"  {line}")
        backup_dir = ensure_backup_dir(args.backup_dir)
        pg_dump = find_tool("pg_dump", args.pg_bin)
        pg_restore = find_tool("pg_restore", args.pg_bin)
        try:
            revision, server_major = asyncio.run(read_revision(settings, connect))
        except Refused:
            raise
        except Exception as exc:
            raise Refused(f"could not read the revision ({type(exc).__name__})") from None
        if revision != EXPECTED_BEFORE:
            raise Refused(
                f"the database revision is not exactly {EXPECTED_BEFORE}. No backup taken"
            )
        create_backup(
            settings,
            backup_dir=backup_dir,
            secrets=secrets,
            server_major=server_major,
            revision=revision,
            pg_dump=pg_dump,
            pg_restore=pg_restore,
            run=run,
            now=clock(),
            out=out,
        )
        out("\nBACKUP OK (archive validated; NOT restore-tested). Keep it until 0004 is verified.")
        return EXIT_OK
    except Refused as exc:
        print(f"refused: {sanitise(str(exc), secrets)}", file=sys.stderr)
        return EXIT_REFUSED
    except Exception as exc:
        print(f"failed: {type(exc).__name__}", file=sys.stderr)
        return EXIT_FAILED


if __name__ == "__main__":
    sys.exit(main())
