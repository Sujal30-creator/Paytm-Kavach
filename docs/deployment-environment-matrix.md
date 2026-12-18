# Deployment environment matrix

Every variable the code reads, from `backend/app/core/config.py` (one Pydantic Settings class) and
`frontend/src/lib/kavach.ts`. Names are case-insensitive for the backend. Values are read from the process environment
and, if present, `backend/.env` in the working directory (never deploy one). Empty values are ignored (the default
applies). Settings are validated at startup; an invalid combination stops the process with a message naming the
variable. **No real value appears in this document.**

Environments:
- **A** local development: mock AI, memory (`uv run uvicorn …`, `npm run dev`).
- **B** local live verification: Gemini, Supabase PostgreSQL ([live-verification-checklist.md](live-verification-checklist.md)).
- **C** public hosted demo: Render (`render.yaml`) + Vercel, mock AI, memory.
- **D** controlled hosted live demo: a separate Render service created by hand, Gemini, PostgreSQL.

R = required, O = optional (default applies), – = not used.

## Backend (runtime, Render or local)

| Variable | A | B | C | D | Default | Format and validation | Secret | Example |
|---|---|---|---|---|---|---|---|---|
| `APP_ENV` | O | O | R | R | `local` | `local`, `test`, `staging`, `production`. Staging/production refuse `CORS_ORIGINS=["*"]`, `DB_SSL_MODE=disable`, and a 0 AI rate limit with Gemini | no | `production` (C), `staging` (D) |
| `AI_PROVIDER` | O | R | R | R | `mock` | `mock` or `gemini`. Gemini never falls back to mock | no | `mock` (A, C), `gemini` (B, D) |
| `PERSISTENCE_MODE` | O | R | R | R | `memory` | `memory` or `postgres` (needs `DATABASE_URL`) | no | `memory` (A, C), `postgres` (B, D) |
| `GEMINI_API_KEY` | – | R | – | R | none | required when `AI_PROVIDER=gemini`; never logged | **yes** | `<gemini-api-key>` |
| `GEMINI_MODEL` | – | R | – | R | none | required for Gemini, no whitespace | no | `gemini-3.1-flash-lite` |
| `GEMINI_TEMPERATURE` | – | O | – | O | provider default | 0–2 | no | – |
| `PROMPT_VERSION` | O | R | O | R | `v1` | a directory under `app/ai/prompts/` (`v1`, `v2`) | no | `v2` (B, D) |
| `COMPLAINT_PROMPT_VERSION` | O | R | O | R | `v1` | a directory under `app/ai/prompts/complaint/` | no | `v2` (B, D) |
| `DATABASE_URL` | – | R | – | R | none | required for `postgres`; `postgresql+asyncpg://…`; Supabase Session Pooler, port 5432 | **yes** | `<session-pooler-url>` |
| `DB_SSL_MODE` | – | R | – | R | `require` | `require` or `disable` (`disable` only for local/test) | no | `require` |
| `DB_POOL_SIZE`, `DB_MAX_OVERFLOW` | – | O | – | O | 5, 5 | 1–20, 0–20 | no | – |
| `DB_POOL_TIMEOUT_SECONDS`, `DB_POOL_RECYCLE_SECONDS`, `DB_CONNECT_TIMEOUT_SECONDS` | – | O | – | O | 10, 1800, 10 | 1–60, 60–86400, 1–60 | no | – |
| `READINESS_DB_TIMEOUT_SECONDS` | – | O | – | O | 2 | 0.5–10 | no | – |
| `CORS_ORIGINS` | R* | R | R | R | `[]` (no browser origin allowed) | JSON list of exact origins `scheme://host[:port]`, no path or trailing slash; `*` only with `APP_ENV=local` | no | `["http://localhost:3000"]` (A, B), `["https://<project>.vercel.app"]` (C, D) |
| `AI_REQUEST_TIMEOUT_SECONDS` | O | O | O | O | 45 | 5–120; total per AI operation | no | 45 |
| `AI_ATTEMPT_TIMEOUT_SECONDS` | O | O | O | O | 25 | 2–60, not above the total | no | 25 |
| `AI_MAX_RETRIES` | O | R | O | R | 1 | 0–2 extra attempts; 1 means at most 2 provider attempts per operation | no | 1 |
| `AI_RETRY_BACKOFF_SECONDS` | O | O | O | O | 1.0 | 0.1–10 | no | – |
| `AI_MAX_CONCURRENCY` | – | O | – | O | 4 | 1–32; live AI only, per process | no | – |
| `AI_RATE_LIMIT_PER_MINUTE` | – | O | – | R | 20 | 0–600; live only, per process (not a spending cap); must be > 0 for Gemini in staging/production | no | 20 |
| `INCIDENT_MAX_AI_DRAFTS` | O | O | O | O | 3 | 1–10 per incident | no | 3 |
| `ML_MAX_CONCURRENCY` | O | O | O | O | 2 | 1–8 local ML checks at once (worker threads), per process | no | – |
| `ML_MAX_PENDING` | O | O | O | O | 32 | 0–256 waiting before 503 `service_busy` | no | – |
| `ML_RATE_LIMIT_PER_MINUTE` | O | O | O | O | 600 | 0–10000 local ML requests per minute, process-wide (0 disables) | no | – |
| `ML_WARMUP_ON_STARTUP` | O | O | O | O | true | prepare (load or, if allowed, fit) the local text models at startup instead of on the first request; with `ML_ARTIFACT_POLICY=required` they are always loaded at startup | no | – |
| `ML_ARTIFACT_POLICY` | O | O | O | O | unset: `required` if `APP_ENV=production`, else `auto` | `required` loads the build-time artifacts (`python -m scripts.build_ml_artifacts`) or stops startup, never fits; `auto` loads valid artifacts, else fits locally; `train` always fits (rollback switch). See `ml-cold-start-optimisation.md` | no | `required` (C) |
| `OPENBLAS_NUM_THREADS`, `OMP_NUM_THREADS`, `MKL_NUM_THREADS`, `NUMEXPR_NUM_THREADS` | – | – | O | O | library default (host core count) | read by the numerical libraries, not by Kavach settings; `1` on the 0.15 CPU Free instance so thread pools do not compete for one CPU quota | no | `1` (C) |
| `LOG_LEVEL` | O | O | O | O | `INFO` | `DEBUG` … `CRITICAL` | no | `INFO` |
| `ANALYSIS_RETENTION_HOURS` | O | O | O | O | 24 | 1–168 | no | – |
| `MEMORY_MAX_RECORDS` | O | – | O | – | 1000 | 10–100000; oldest evicted first | no | – |
| `CLEANUP_BATCH_SIZE` | – | O | – | O | 100 | 1–1000 (manual purge) | no | – |
| Input limits: `MAX_TEXT_CHARS`, `MAX_IMAGE_BYTES`, `MAX_IMAGE_WIDTH`, `MAX_IMAGE_HEIGHT`, `MAX_IMAGE_PIXELS`, `MAX_JSON_BODY_BYTES`, `MAX_INCIDENT_DESCRIPTION_CHARS`, `MAX_MONEY_AMOUNT` | O | O | O | O | 4000, 5 MiB, 4096, 4096, 12 MP, 16 KiB, 500, 10000000 | ranges in `.env.example` | no | – |
| Payment thresholds: `PAYMENT_SIGNIFICANT_PERCENT`, `PAYMENT_SIGNIFICANT_MIN_AMOUNT` | O | O | O | O | 10, 10.00 | demonstration heuristics; keep defaults | no | – |
| `APP_NAME`, `API_V1_PREFIX`, `DEBUG` | O | O | O | O | `Paytm Kavach API`, `/api/v1`, false | do not change `API_V1_PREFIX` (the frontend appends `/api/v1`) | no | – |

\* Without `CORS_ORIGINS` a browser on another origin is blocked.

Render-only (runtime image selection, not read by the app):

| Variable | C | D | Value |
|---|---|---|---|
| `PYTHON_VERSION` | R | R | a fully qualified 3.11 release, e.g. `3.11.11` (Render's default is 3.14.x) |
| `PORT` | set by Render | set by Render | default 10000; used by the start command |
| `UV_VERSION` | O | O | Render default if unset |

## Frontend (build time, Vercel or local)

| Variable | A | B | C | D | Default | Format | Secret | Example |
|---|---|---|---|---|---|---|---|---|
| `NEXT_PUBLIC_API_BASE_URL` | O | R | **R** | **R** | `http://localhost:8000` | backend origin, no trailing slash, no `/api/v1` (the app appends it); **https** for hosted; inlined into the browser bundle at build time, so it is public | no (public) | `http://127.0.0.1:8000` (B), `https://<service>.onrender.com` (C) |

The frontend needs no database URL, Gemini key or other secret. Vercel must not be given any backend secret.
On Vercel (`VERCEL=1`) the `prebuild` guard stops the build unless `NEXT_PUBLIC_API_BASE_URL` is an `https://`
origin with no path, query or fragment and not localhost or loopback. `VERCEL` is set by Vercel itself; do not set it
by hand.

**Public demo (C), must stay absent on Render:** `GEMINI_API_KEY`, `GEMINI_MODEL`, `DATABASE_URL`, `TEST_DATABASE_URL`
and any `KAVACH_*` test variable. `render.yaml` fixes `AI_PROVIDER=mock` and `PERSISTENCE_MODE=memory`.

Test-only (never on a hosted service): `TEST_DATABASE_URL` (loopback `kavach_test` only) and the `KAVACH_*` browser
suite variables (`frontend/scripts/browser/README.md`).
