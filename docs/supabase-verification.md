# Supabase Session Pooler verification (Task 30.3)

Manual verification performed by the developer on **14 December 2026**. The agent did not connect
to Supabase. This page records what the developer reported. It contains no connection string,
password, session identifier or analysis identifier. All data was synthetic.

## Configuration used
| Item | Value |
|---|---|
| Connection | Supabase Session Pooler, port 5432 |
| Driver | SQLAlchemy with asyncpg (`postgresql+asyncpg`) |
| `DB_SSL_MODE` | `require` |
| `AI_PROVIDER` | `mock` (no Gemini call was made) |
| `PERSISTENCE_MODE` | `postgres` |
| `PROMPT_VERSION` | `v2` |

## Results
| Step | Command or action | Observed |
|---|---|---|
| Migration | `uv run alembic upgrade head`, then `uv run alembic current` | revision `0001 (head)` |
| Readiness | `GET /api/v1/health/ready` | HTTP 200. AI provider, database and analysis store all `operational` |
| Create | one synthetic multiple-amount message | total due 1500.00 INR, already paid 1000.00 INR, requested amount 500.00 INR, grounding `grounded`, ambiguity `false`, `meta.persistence = durable` |
| Retrieve after restart | the FastAPI application was stopped and started again, then the analysis was fetched with the same demo session | HTTP 200, the same analysis and the same result. Requested amount `500.00 INR`, persistence `durable` |
| Session isolation | the same analysis fetched with a different demo session | HTTP 404 |
| TLS | connection details read after enabling Supabase SSL enforcement, with `DB_SSL_MODE=require` | TLS in use: version TLSv1.3, cipher `TLS_AES_256_GCM_SHA384` |
| Cleanup command | `PERSISTENCE_MODE=postgres AI_PROVIDER=mock uv run python -m app.maintenance purge-expired` | `Deleted 0 expired analysis record(s).` |

## What this does and does not show
- The migration, durable storage across an application restart, session scoping, readiness and an
  encrypted connection all work against the Session Pooler.
- The cleanup command ran successfully, but **no record had expired**, so it deleted nothing. Actual
  deletion was verified on a disposable local PostgreSQL database (`uv run pytest -m db`, 42 tests
  passed), not on Supabase. Destructive tests are never run against Supabase.
- **Server certificate verification is not claimed.** With `DB_SSL_MODE=require` the connection is
  encrypted and does not fall back to plain text, but the server certificate is not verified (the
  same as libpq `sslmode=require`). Verifying the certificate (for example with Supabase's CA
  certificate) is a later hardening step.
- **Data API exposure and Row Level Security were not verified.** The backend connects as a
  database user through the pooler and never uses the Supabase Data API. Whether the Data API is
  disabled for `analysis_records`, and whether RLS is enabled, was not checked and is not
  claimed. Review this in the Supabase dashboard before the database holds anything beyond
  synthetic data.
- Direct connections (IPv6) and transaction pooling (port 6543) remain untested.
- The run used the mock AI provider. A live Gemini run with PostgreSQL together is Task 36.3.
