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
Three migrations exist:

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
echo "$TEST_DATABASE_URL" | sed -E 's#//[^@]*@#//***@#'     # must be 127.0.0.1 ... /kavach_test
DATABASE_URL="$TEST_DATABASE_URL" APP_ENV=local DB_SSL_MODE=disable uv run alembic upgrade head
```
### Hosted (Supabase) status
**Applied on 15 December 2026 by the developer** (developer-reported): `alembic upgrade 0003` from `0001`, exit 0,
`alembic current` = `0003 (head)`. `0002` and `0003` ran in one transaction. A manual backup was taken first (the
free plan has no automatic backup). Post-migration metadata checks passed: RLS on the three application tables,
no `PUBLIC`, `anon` or `authenticated` privileges, no policies, backend privileges present. See
`supabase-security-review.md` section 20. Not verified: an actual restricted-role Data API request, the hosted
constraints and indexes, the "Automatically expose new tables" setting. The live Gemini verification is separate
(`phase2-live-integration.md`).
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
