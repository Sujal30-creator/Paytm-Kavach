# Database setup (PostgreSQL, Milestone 1.7)

Default development needs **no database**: `AI_PROVIDER=mock` and `PERSISTENCE_MODE=memory`.
PostgreSQL is used only when `PERSISTENCE_MODE=postgres`. There is no fallback to memory: if
PostgreSQL is configured and down, requests fail with `503 database_unavailable`.

## 1. Settings

| Variable | Notes |
|---|---|
| `PERSISTENCE_MODE` | `memory` (default) or `postgres` |
| `DATABASE_URL` | required for `postgres`. Format below. Held as a secret, never logged |
| `DB_SSL_MODE` | `require` (default) or `disable`. `disable` is accepted only when `APP_ENV` is `local` or `test` |
| `DB_POOL_SIZE`, `DB_MAX_OVERFLOW` | 5 and 5 by default (kept small for pooler client limits) |
| `DB_POOL_TIMEOUT_SECONDS`, `DB_POOL_RECYCLE_SECONDS`, `DB_CONNECT_TIMEOUT_SECONDS` | 10, 1800, 10 |
| `READINESS_DB_TIMEOUT_SECONDS` | bound for the readiness `SELECT 1` (default 2) |
| `ANALYSIS_RETENTION_HOURS`, `CLEANUP_BATCH_SIZE` | 24 and 100 |

URL format (SQLAlchemy with the asyncpg driver, no query parameters):

```
postgresql+asyncpg://<user>:<password>@<host>:<port>/<database>
```

- The scheme must be `postgresql+asyncpg`. A plain `postgresql://` URL, a missing host or database,
  or any `?query` part is rejected at startup. Use `DB_SSL_MODE` instead of `?ssl=` or `?sslmode=`.
- **Percent-encode the password.** Characters such as `@ : / ? # %` break the URL otherwise:
  `python3 -c "import urllib.parse,getpass; print(urllib.parse.quote(getpass.getpass(), safe=''))"`
- Invalid configuration stops startup with a message that never contains the URL. A valid
  configuration with an unreachable database lets the app start (connections are lazy).

## 2. TLS
`DB_SSL_MODE=require` passes `ssl="require"` to asyncpg 0.32. Verified behaviour: the connection is
encrypted and **never falls back to plain text** (a server without TLS is refused). It does not
verify the server certificate, like libpq `sslmode=require`. `DB_SSL_MODE=disable` passes
`ssl=False` and is for a local server without TLS only.

## 3. Local PostgreSQL on macOS (disposable test database)
```bash
brew install postgresql@17
brew services start postgresql@17
createdb kavach_test            # a throwaway database, safe to wipe
psql kavach_test -c "select current_database()"
```
Homebrew's server trusts local connections for your macOS user, so no password is needed. The URL:
```bash
export TEST_DATABASE_URL='postgresql+asyncpg://<your-mac-user>@127.0.0.1:5432/kavach_test'
```
Use `127.0.0.1`, not a socket path. The `db` tests are destructive (migration downgrade, `TRUNCATE`)
and therefore **refuse to run** unless the host is `127.0.0.1`, `localhost` or `::1`, the database
is named `kavach_test`, and the live connection reports that name. They never read `DATABASE_URL`.
The local server has no TLS, and the tests set `DB_SSL_MODE=disable` themselves.

```bash
cd backend
uv run pytest -m db -v --tb=short      # needs TEST_DATABASE_URL, otherwise every db test is skipped
uv run pytest                          # the default suite never touches PostgreSQL
```

## 4. Migrations (Alembic)
Four migrations exist:

| Revision | File | What it does |
|---|---|---|
| `0001` | `0001_create_analysis_records` | the `analysis_records` table and its index |
| `0002` | `0002_create_payment_tables` | `payment_confirmations` and `payment_assessments`, RLS enabled, no policies |
| `0003` | `0003_restrict_application_table_privileges` | RLS on all three application tables and **revokes** `PUBLIC`, `anon` and `authenticated` privileges on them (roles that do not exist are skipped, so a plain local PostgreSQL works). It then verifies the result and fails the whole upgrade if anything is left. It does not touch `service_role`, `postgres`, ownership, default privileges, other tables or roles. See `supabase-security-review.md` section 17 |
| `0004` | `0004_create_incidents` | One new table, `incidents` (Phase 3). Created and secured in the same transaction with the `0003` approach: RLS on, no policy, `PUBLIC`, `anon` and `authenticated` privileges revoked, then verified fail-closed (including `MAINTAIN` on PostgreSQL 17 and later). No foreign key to `analysis_records` or the payment tables. **The downgrade drops only `incidents` and so deletes every stored incident.** Verified locally only (Milestone 3.4). It has NOT been applied to the hosted database, which needs a separate, explicit developer decision |

The app **never** runs migrations. Run them yourself, from `backend/`:
```bash
uv run alembic upgrade head      # apply (each upgrade runs as ONE transaction)
uv run alembic current           # show the revision (expect 0004 (head) once 0004 is applied)
uv run alembic downgrade base    # reverse (drops the tables: back up first on any real database)
```
**Downgrade is not a full reversal of `0003`.** Its `downgrade()` does nothing on purpose, because the removed
privileges were platform defaults that differ between installations and re-granting them would re-open access.
After `downgrade 0002` or `downgrade 0001`, `analysis_records` keeps RLS enabled and the revoked privileges. Grant
back exact privileges by hand if you ever need them. `downgrade 0001` still drops the payment tables and all
their rows.

The URL comes from `DATABASE_URL` through the application settings, never from `alembic.ini`.
To run against a local database (no TLS), set `APP_ENV=local DB_SSL_MODE=disable` as well. **Alembic
uses whatever `DATABASE_URL` your environment or `.env` holds**, so check it before running.
### Applying the migrations to the local test database only
Your shell may export a hosted `DATABASE_URL`, and Alembic reads it. Bind the process to the local database
explicitly, and check the target first:
```bash
cd backend
# Prints two booleans only. Never the URL, the user name or the password. Both must be True.
uv run python -c "import os; from sqlalchemy.engine import make_url as m; u = m(os.environ['TEST_DATABASE_URL']); print('loopback host:', u.host in ('127.0.0.1', 'localhost', '::1'), '| database is kavach_test:', u.database == 'kavach_test')"
DATABASE_URL="$TEST_DATABASE_URL" APP_ENV=local DB_SSL_MODE=disable uv run alembic upgrade head
```
### Hosted (Supabase) status
**Applied on 15 December 2026 by the developer** (developer-reported): `alembic upgrade 0003` from `0001`, exit 0,
`alembic current` = `0003 (head)` at that time (the repository head was then `0003`). `0002` and `0003` ran in one transaction. A manual backup was taken first (the
free plan has no automatic backup). Post-migration metadata checks passed: RLS on the three application tables,
no `PUBLIC`, `anon` or `authenticated` privileges, no policies, backend privileges present. See
`supabase-security-review.md` section 20. Not verified: an actual restricted-role Data API request, the hosted
constraints and indexes, the "Automatically expose new tables" setting. The live Gemini verification is separate
(`phase2-live-integration.md`).
### Hosted migration 0003 to 0004 (APPLIED by the developer on 15 December 2026)
**Status: done (developer-run, Task 15.1).** The developer ran the preflight, took a fresh backup at revision `0003`,
upgraded to `0004`, ran the postflight (all required checks passed) and ran the English and Hindi mock demonstrations
against the hosted database (developer-reported: 10/10 scenarios and 77 checks each). The record, with what the sanitised
reports show and what is developer-reported only, is `supabase-security-review.md` section 21. **The backup was not
restore-tested**, and an actual restricted-role Data API request was not tried. The steps below are kept as the procedure
that was followed. Boxes are ticked only where the developer reported the result or a sanitised report shows it. The
reports and the archive are git-ignored and were never committed. Do not paste a real connection string into any file in
this repository.
**Why it matters.** The application code of Milestone 3.4 already expects the `incidents` table. Until `0004` was
applied to the hosted database, the Phase 3 incident endpoints failed there (the stored data cannot be reached), and
`uv run python -m app.maintenance purge-expired` also failed, because it now purges incidents first. Phase 1 and 2
endpoints are unaffected.

**Tooling (run by the developer against the hosted database on 15 December 2026).** Two developer-run utilities do the verification and
the backup. Both default to a dry run that makes no connection and reads no settings. Neither runs a migration.

| Utility | Purpose |
| --- | --- |
| `uv run python -m scripts.verify_incident_migration` | `--check-target`, `--preflight`, `--postflight`. Read-only. |
| `uv run python -m scripts.backup_kavach_database` | `--execute` takes a validated `pg_dump` archive of schema `public`. |

Both refuse to run unless the target is a Supabase **Session Pooler** host (`*.pooler.supabase.com`), port 5432,
database `postgres`, `DB_SSL_MODE=require`, and the connection's login belongs to the project reference you supply.
Supply it through the environment (`export EXPECTED_PROJECT_REF=<your project reference>`) or `--expected-project-ref`.
Local test databases are refused. They print no host, login, password, URL or project reference. `DB_SSL_MODE=require`
encrypts the connection to the pooler but does **not** verify the server certificate. Neither utility claims it does.

**Step A. Pre-migration checks** (from `backend/`, with `DATABASE_URL` set for the hosted database in your shell or `.env`)
- [ ] (not separately reported; the preflight, backup and postflight each run the same validation first) The target is the intended project. This validates the URL without connecting and prints no secret:
      `uv run python -m scripts.verify_incident_migration --check-target` (expect `TARGET OK. No connection was made.`).
- [x] `uv run alembic current` identifies **`0003`** (it does not say `(head)`, because the repository head is now `0004`).
      Anything else: stop.
- [x] `uv run alembic heads` identifies **`0004 (head)`**.
- [x] `uv run python -m scripts.verify_incident_migration --preflight` ends with `PREFLIGHT: PASS (0 required check(s) failed)`
      and writes `backend/artifacts/evaluations/incident_migration_preflight.json` (mode 0600, git-ignored, never
      overwritten). It checks, read-only, the revision, the repository head, that `incidents` is absent, the three tables,
      RLS, FORCE RLS (recorded), `anon`/`authenticated` effective privileges, `PUBLIC` grants, policies and owners (recorded),
      ACL and default-privilege fingerprints, the backend role's access, the server version and `pg_stat_ssl` (the
      pooler-to-database leg only).
- [ ] (not reported) No other person or process is migrating the same database.
- [ ] (not reported for this run; last run by the agent on 15 December 2026 before the migration) The tests that cover this migration passed on the local database: `uv run pytest -m db`.

**Step B. Fresh backup** (the free plan has no automatic backup; the downgrade of `0004` deletes incident rows)
- [ ] (not reported) `uv run python -m scripts.backup_kavach_database` (dry run) shows the plan.
- [x] `uv run python -m scripts.backup_kavach_database --execute` writes
      `~/Documents/Paytm-Kavach-Backups/kavach-hosted-<UTC timestamp>-rev0003.dump` and a `.manifest.json` beside it
      (directory 0700, files 0600, never overwritten). It first confirms revision `0003`, then runs
      `pg_dump --format=custom --schema=public` into a `.partial` file and validates it: exit status, non-empty,
      `pg_restore --list` shows the three tables, `alembic_version` and their table data, a full `pg_restore` decode to a
      discard destination, and a SHA-256. Partial files are removed on failure.
- [ ] (not reported; the manifest holds both) You recorded the time and the SHA-256 from the manifest, and `shasum -a 256 <file>` matches it.
- Scope: schema `public` only (the application tables, their data, `alembic_version`, and their grants and RLS settings).
  Supabase-managed schemas (auth, storage, realtime and others) and cluster roles are **not** included. The utility never
  restores into Supabase. A readable archive is evidence that the file decodes, **not** a restore test. Restoring means
  creating a scratch database yourself and running `pg_restore --no-owner --dbname <scratch>`. Do that only if you want
  that evidence.

**Step C. The migration command** (applied; the exit status was not reported, but the postflight shows revision `0004`) (from `backend/`, with `DATABASE_URL` pointing at the hosted database). Name the
revision explicitly, never `head`:
```bash
uv run alembic upgrade 0004
uv run alembic current            # expect: 0004 (head)
```
`0004` creates the table and secures it in one transaction. If the security verification fails the whole upgrade rolls
back and no `incidents` table remains.

**Step D. Postflight**
- [x] `uv run python -m scripts.verify_incident_migration --postflight` ends with `POSTFLIGHT: PASS` and writes
      `backend/artifacts/evaluations/incident_migration_postflight.json`. It compares against the preflight snapshot and
      checks the revision, the owner, RLS, FORCE RLS (off by design), no policies, no `PUBLIC` grants, none of the eight
      privileges (SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER, and MAINTAIN on PostgreSQL 17 and
      later) for `anon` and `authenticated`, backend CRUD, 19 columns, 18 constraints with no foreign key, the expiry
      index, that `incidents` is empty, and that the earlier tables and the default privileges are unchanged.

**Step E. Hosted mock demonstrations** (done; developer-reported 10/10 English and 10/10 Hindi) (synthetic data, no AI provider call; see section 5 for running against PostgreSQL)
Run the local app against the hosted database in mock AI mode, then the English and Hindi demos. The demos write
synthetic incident rows. They expire by themselves, or run `uv run python -m app.maintenance purge-expired`.
```bash
AI_PROVIDER=mock PERSISTENCE_MODE=postgres uv run uvicorn app.main:create_app --factory   # terminal 1
uv run python -m scripts.demo_incident_journey --language en                               # terminal 2
uv run python -m scripts.demo_incident_journey --language hi
```
Run the postflight **before** the demos: its "incidents is empty" check fails afterwards.

**Stop immediately** (do not continue to the next step) if: the target check is refused; `alembic current` is not `0003`;
the preflight reports any required failure; the backup is refused, incomplete or its checksum differs; the upgrade does
not exit 0; `alembic current` is not `0004 (head)`; or the postflight reports any required failure. Do not run a
downgrade to "fix" a failed postflight: it deletes incident rows. Investigate first.

**Read-only verification queries** (run in the Supabase SQL editor or `psql`; none of them changes anything).
Expected results are in the comments.
```sql
-- 1. Revision                                   expect 0004
select version_num from alembic_version;

-- 2. Row Level Security, no FORCE, owner        expect: incidents | t | f | <the owner of the other tables>
select relname, relrowsecurity, relforcerowsecurity, pg_get_userbyid(relowner)
from pg_class where oid = 'public.incidents'::regclass;

-- 3. No policies                                expect 0
select count(*) from pg_policies where schemaname = 'public' and tablename = 'incidents';

-- 4. PUBLIC grants (grantee 0 is PUBLIC)        expect 0
select count(*) from pg_class c
cross join lateral aclexplode(coalesce(c.relacl, acldefault('r', c.relowner))) a
where c.oid = 'public.incidents'::regclass and a.grantee = 0;

-- 5. Every direct grant on incidents            expect only the owner and trusted server roles, never PUBLIC, anon or authenticated
select coalesce(nullif(a.grantee, 0)::regrole::text, 'PUBLIC') as grantee, a.privilege_type
from pg_class c
cross join lateral aclexplode(coalesce(c.relacl, acldefault('r', c.relowner))) a
where c.oid = 'public.incidents'::regclass order by 1, 2;

-- 6. Effective privileges of the client roles   expect every has_privilege = false (roles that do not exist return no rows)
--    MAINTAIN exists only on PostgreSQL 17 and later: delete that line on an older server, or the query errors.
select r.rolname, p.priv, has_table_privilege(r.rolname, 'public.incidents', p.priv) as has_privilege
from pg_roles r
cross join (values ('SELECT'), ('INSERT'), ('UPDATE'), ('DELETE'), ('TRUNCATE'), ('REFERENCES'),
                   ('TRIGGER'), ('MAINTAIN')) as p(priv)
where r.rolname in ('anon', 'authenticated') order by 1, 2;

-- 7. The backend connection can do CRUD         run it as the backend's own user. expect t, t, t, t
select p, has_table_privilege(current_user, 'public.incidents', p)
from unnest(array['SELECT', 'INSERT', 'UPDATE', 'DELETE']) as p;

-- 8. The three earlier tables are still protected   expect relrowsecurity t for all three, and the same ACLs as before
select relname, relrowsecurity, relforcerowsecurity, pg_get_userbyid(relowner), relacl::text
from pg_class where relnamespace = 'public'::regnamespace
  and relname in ('analysis_records', 'payment_confirmations', 'payment_assessments') order by 1;

-- 9. Default privileges unchanged               expect the same rows as your pre-migration snapshot
select defaclrole::regrole::text, defaclnamespace::regnamespace::text, defaclobjtype, defaclacl::text
from pg_default_acl order by 1, 2, 3;

-- 10. Columns                                   expect 19 rows (id, demo_reference, session_key, primary_category, status,
--                                               language, analysis_id, assessment_id, source_expires_at, facts, plan, draft,
--                                               draft_stale, timeline, ai_draft_count, revision, created_at, updated_at, expires_at)
select column_name, data_type, is_nullable from information_schema.columns
where table_schema = 'public' and table_name = 'incidents' order by ordinal_position;

-- 11. Constraints                               expect 18 rows: 1 'p' (pk_incidents), 1 'u' (uq_incidents_demo_reference),
--                                               16 'c' (ck_incidents_...), and NO 'f' (no foreign key to the source tables)
select conname, contype from pg_constraint where conrelid = 'public.incidents'::regclass order by contype, conname;

-- 12. Indexes                                   expect pk_incidents, uq_incidents_demo_reference, ix_incidents_expires_at
select indexname, indexdef from pg_indexes where schemaname = 'public' and tablename = 'incidents' order by 1;

-- 13. Empty after the upgrade                   expect 0
select count(*) from incidents;
```
**Rollback implications.** `uv run alembic downgrade 0003` runs `drop table incidents`: it **deletes every stored
incident, draft and timeline** and nothing else. The three earlier tables keep their rows, RLS and revoked privileges.
It is safe to run only before real use. After incidents exist, prefer a forward fix. Restoring the backup also discards
every record created since it was taken.

**After a successful migration** (recorded in Task 15, not here): the live runner (`scripts/verify_live_incident_journey.py`,
see `phase3` documents when they exist) and the checklist items stay pending until the developer runs them.

## 5. Running the app against PostgreSQL
```bash
PERSISTENCE_MODE=postgres DATABASE_URL=<url> uv run uvicorn app.main:create_app --factory
```
Mock AI works with PostgreSQL (`AI_PROVIDER=mock`), and so does Gemini.

| Situation | `/health` | `/api/v1/health/ready` | Analysis requests |
|---|---|---|---|
| Database up | 200 | 200, `database: operational` | normal |
| Database down | 200 | 503, `database: unavailable` (a readiness report, not the error envelope) | 503 `database_unavailable`, `Retry-After: 5` |
| Down after the AI call succeeded | | | 503, the result is discarded and nothing is claimed as saved |

Readiness runs `SELECT 1` bounded by `READINESS_DB_TIMEOUT_SECONDS`. Pooled connections reconnect on
their own when the database returns (`pool_pre_ping`).

## 6. Retention
Records expire after `ANALYSIS_RETENTION_HOURS`. Every read hides expired records, so an expired
record gives the same 404 as a missing one. Expired rows stay on disk until you purge them:
```bash
uv run python -m app.maintenance purge-expired
```
It deletes in batches of `CLEANUP_BATCH_SIZE` (oldest first, active rows untouched), prints only
`Deleted N expired analysis record(s).`, refuses to run in memory mode, and has no scheduler. It
uses the `DATABASE_URL` of your environment, so **do not run it against a database you have not
chosen on purpose**.

What is stored: the structured result (amounts as decimal strings in JSONB), the SHA-256 of the
demo-session id, and metadata. Never stored: message text, screenshots, raw provider responses,
credentials, or the original session UUID.

## 7. Supabase Session Pooler (manual verification, Task 30.3, not yet executed)
Requirements:
- Supabase Dashboard, Connect, choose **Session pooler** (shared pooler, port **5432**).
- Host `aws-0-<region>.pooler.supabase.com` (copy it from the dashboard), user
  `postgres.<project-ref>`, database `postgres`.
- `DATABASE_URL=postgresql+asyncpg://postgres.<project-ref>:<encoded-password>@<pooler-host>:5432/postgres`
- `DB_SSL_MODE=require` (the default). Nothing else is needed. Direct connections (IPv6) and
  transaction pooling (port 6543) are untested and not configured.

Planned manual steps (the developer runs them, with synthetic data only):
1. Put the URL in the local, untracked `backend/.env`.
2. `uv run alembic upgrade head`
3. Start the app with `PERSISTENCE_MODE=postgres AI_PROVIDER=mock`.
4. `POST /api/v1/analysis/text` with a catalogue sample and one session id. Note the `Location`.
5. Stop and restart the app. `GET` the `Location` with the same session id (200), then with another
   session id (404).
6. `uv run python -m app.maintenance purge-expired` (deletes nothing while the record is active).
7. Confirm TLS: in the Supabase SQL editor run
   `select ssl from pg_stat_ssl join pg_stat_activity using (pid) where usename like 'postgres.%'`
   (expect `true`), and record the result in `docs/`.

## 8. Troubleshooting
| Symptom | Likely cause |
|---|---|
| `DATABASE_URL: must use the postgresql+asyncpg scheme` | the URL starts with `postgres://` or `postgresql://` |
| `must not contain query parameters` | remove `?sslmode=...`, set `DB_SSL_MODE` |
| Readiness `unavailable`, app log `db.unavailable` with `ConnectionError` | wrong host or port, server down, or `require` against a server with no TLS (set `DB_SSL_MODE=disable` locally) |
| `db.unavailable` with `InvalidPasswordError` or a Supabase "Tenant or user not found" | wrong user (`postgres.<project-ref>`), wrong password, or password not percent-encoded |
| `db.error` with `ProgrammingError` (relation does not exist) | the migration has not been run: `uv run alembic upgrade head` |
| `db` tests all skipped | `TEST_DATABASE_URL` is not set in that shell |
| `db` tests fail with REFUSED | the URL is not loopback or the database is not named `kavach_test` |
| `alembic` says `DATABASE_URL is not set` | set it in the environment or `backend/.env` |
Log lines carry only the operation and the exception type, never the URL, statements or values.
