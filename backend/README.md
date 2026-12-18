# Paytm Kavach backend

FastAPI backend for Paytm Kavach, an AI-assisted financial trust tool. It reads a message or a
screenshot, extracts the amounts, roles and signals in it as structured data, and stores the
result for 24 hours. It is a hackathon prototype on **synthetic data only**. It moves no money,
approves nothing and never says a payment, sender or recipient is verified or safe. Phase 1 covers
analysis and storage. Phase 2 adds contextual payment verification: it compares what the customer
was told with the simulated payment they enter (see "Payment verification" below). Phase 3 adds
protection guidance, incidents and complaint drafts (see "Protect and resolve" below). It submits
nothing to any bank, company or authority. **Phase 3 is complete for the synthetic hackathon MVP** (15 December
2026): hosted migration `0004`, the official resource review, one passing live Gemini and PostgreSQL run with
complaint prompt `v2`, and the final review (`../docs/phase3-completion-checklist.md`).

## Architecture

A modular monolith. A request flows route, service, then repository or AI provider.

```
app/
  api/            HTTP only: routes, dependencies (health, /api/v1/analysis/*)
  services/       analysis orchestration, text and image input handling, post-processing, readiness
  schemas/        public Pydantic models (the API contract)
  repositories/   storage interface, in-memory and PostgreSQL implementations
  db/             async engine and the one table definition
  ai/             provider interface, mock provider, Gemini provider, wire schema, prompts, retry
  core/           settings, logging, errors, middleware, limits, redaction
  maintenance.py  `purge-expired` command
alembic/          migrations 0001 (analysis_records), 0002 (payment tables), 0003 (RLS and client-privilege restriction)
tests/            unit, api, ai, db (mirrors app/)
```

- Language models **extract and explain**. Python **decides**: amounts are `Decimal` (JSON decimal
  strings), grounding is checked against the text, and ambiguity is computed in code.
- Providers: `mock` (offline and deterministic) and `gemini`. There is never a silent fallback from
  one to the other, or from PostgreSQL to memory.
- Prompts are files in `app/ai/prompts/<version>/`. Models and keys come only from settings.

## Prerequisites

- Python 3.11
- [`uv`](https://docs.astral.sh/uv/): `curl -LsSf https://astral.sh/uv/install.sh | sh` or `brew install uv`
- Optional: PostgreSQL 17 for the database tests (`brew install postgresql@17`)

## Setup and first run (mock mode, no credentials)

```bash
cd backend
uv sync --locked                 # creates backend/.venv from pyproject.toml and uv.lock
cp .env.example .env             # optional: the defaults already run mock + memory
uv run uvicorn app.main:create_app --factory --reload
```

It listens on `http://127.0.0.1:8000`.

| URL | Purpose |
|---|---|
| `GET /health` | liveness |
| `GET /api/v1/health/ready` | readiness (mode and dependency status) |
| `POST /api/v1/analysis/text` | analyse a message |
| `POST /api/v1/analysis/image` | analyse a screenshot (`multipart/form-data`, field `file`) |
| `GET /api/v1/analysis/{analysis_id}` | read a saved analysis |
| `/docs`, `/redoc`, `/openapi.json` | Swagger UI, ReDoc, OpenAPI document |

Dependencies are declared only in `pyproject.toml`, with `uv.lock` committed. There is no
`requirements.txt`.

## Try it with curl

Every `/api/v1/analysis/*` request needs `X-Demo-Session-Id`: a UUID your client makes up. It
separates one demo user's analyses from another's. **It is not authentication.**

```bash
SESSION=3f2b6c1e-8f1a-4d0e-9a52-6a0c0d6f2b11

curl -s http://localhost:8000/health
curl -s http://localhost:8000/api/v1/health/ready

curl -i -X POST http://localhost:8000/api/v1/analysis/text \
  -H "Content-Type: application/json" -H "X-Demo-Session-Id: $SESSION" \
  -d '{"text": "URGENT: Your electricity bill of Rs. 499 is overdue. Pay today or your power will be disconnected."}'

curl -i -X POST http://localhost:8000/api/v1/analysis/image \
  -H "X-Demo-Session-Id: $SESSION" \
  -F "file=@tests/ai/eval/images/en_electricity_499.png;type=image/png"

curl -i http://localhost:8000/api/v1/analysis/<analysis_id> -H "X-Demo-Session-Id: $SESSION"
```

In mock mode only the catalogue messages and screenshots are recognised
(`../docs/mock-fixture-catalogue.md`). Anything else returns `201` with
`status: "insufficient_input"`.

### Errors
Every error uses one body: `{"error": {"code", "message", "details", "request_id"}}`. The
`X-Request-ID` header repeats the id. Captured bodies are in `../docs/examples/errors/`. The one
intentional exception is a `503` from readiness, which returns the readiness report.

| Trigger | Status and code | Try |
|---|---|---|
| Empty or too long text, bad body | 422 `validation_error` | `curl -i -X POST .../analysis/text -H "X-Demo-Session-Id: $SESSION" -H "Content-Type: application/json" -d '{"text":" "}'` |
| Missing or malformed session header | 422 `invalid_session` | same call without the header |
| Unknown, expired or other-session analysis | 404 `analysis_not_found` | `curl -i .../analysis/00000000-0000-0000-0000-000000000000 -H "X-Demo-Session-Id: $SESSION"` |
| Unknown route / wrong method | 404 `not_found` / 405 `method_not_allowed` | `curl -i .../nowhere`, `curl -i -X DELETE .../health` |
| Request body over the limit | 413 `payload_too_large` | `head -c 300000 /dev/zero \| curl -i -X POST .../analysis/text -H "Content-Type: application/json" --data-binary @-` |
| Not a JPEG, PNG or WebP | 415 `unsupported_media_type` | `curl -i -X POST .../analysis/image -H "X-Demo-Session-Id: $SESSION" -F "file=@README.md;type=image/png"` |
| Corrupt, animated or oversized-dimension image | 422 `invalid_image` | upload a truncated PNG |
| Database unreachable | 503 `database_unavailable` (`Retry-After: 5`) | stop PostgreSQL in postgres mode |
| Too many requests / busy | 429 `rate_limit_exceeded`, 503 `service_busy` | live mode only |
| AI failures | 504 `ai_timeout`, 429 `ai_rate_limited`, 503 `ai_provider_unavailable`, 503 `ai_provider_misconfigured`, 422 `ai_input_rejected`, 502 `ai_output_invalid`, 502 `ai_provider_error` | live mode only |
| Anything unexpected | 500 `internal_error` | |

## Payment verification (Phase 2)
The customer is told something (a message or a screenshot), then enters a payment in a simulated
screen. These endpoints compare the two. **No payment is executed, approved or blocked, no
recipient is verified, and no AI is called** during confirmation or assessment.

| Endpoint | Purpose |
|---|---|
| `GET /api/v1/demo/merchants` | The eight synthetic merchants (no session header) |
| `POST /api/v1/analysis/{analysis_id}/confirm` | The customer confirms a candidate amount or types a correction |
| `POST /api/v1/payments/assess` | Compare a proposed payment with the analysis (English or Hindi warning with `language`) |
| `GET /api/v1/payments/assessments/{assessment_id}` | A saved assessment, as saved |

The frontend guide, with types, a client and 22 example payloads, is
[`../docs/payment-api-integration.md`](../docs/payment-api-integration.md).

### Run the demonstration journeys
Start the backend (mock mode is the default), then in a second terminal, from `backend/`:
```bash
uv run uvicorn app.main:create_app --factory                      # terminal 1
uv run python -m scripts.demo_payment_journey                      # terminal 2: ten journeys
uv run python -m scripts.demo_payment_journey --language hi        # Hindi warnings
uv run python -m scripts.demo_payment_journey --scenario overpayment
uv run python -m scripts.demo_payment_journey --base-url http://127.0.0.1:8765
```
Scenarios: `matching`, `overpayment`, `recipient-mismatch`, `screenshot-confirmation`, `total-due`,
`competing-amounts`, `completed-payment`, `significant-correction`, `saved-retrieval`,
`session-isolation`. The script generates a fresh session id, uses finite timeouts and prints
amounts, outcome, difference, recipient status, the warning and PASS or FAIL. It exits 0 when every
check passes, 1 when one fails and 2 when it refuses to run. It refuses any non-loopback address and
any backend that is not in mock AI mode, so it cannot make a paid AI call. It uses the standard
library only.

### Live Phase 2 verification (Task 16.2, run by the developer)
`scripts/verify_live_payment_journey.py` checks the whole payment journey against a **live** local server
(real Gemini, real PostgreSQL). It is separate from the mock demo script above, talks to the server over HTTP
only, never contacts Gemini or the database itself, and never starts or stops the server. Everything is synthetic.
The agent has **not** run it live (the offline tests use a test-double backend only). The developer ran it on
15 December 2026 and the result is recorded in `docs/phase2-live-integration.md`.

1. **Start the server in live mode** (terminal 1). `GEMINI_API_KEY` and `DATABASE_URL` come from your own
   untracked `backend/.env` or environment. Never put them in a command you share.
   ```bash
   cd backend
   AI_PROVIDER=gemini PERSISTENCE_MODE=postgres PROMPT_VERSION=v2 GEMINI_MODEL=gemini-3.1-flash-lite \
     uv run uvicorn app.main:create_app --factory --port 8000
   ```
2. **Dry run** (terminal 2, the default; sends nothing, needs no credentials). It validates the fixtures and the
   request bodies, and prints the plan: 3 analysis requests and at most 6 provider attempts.
   ```bash
   uv run python -m scripts.verify_live_payment_journey
   ```
3. **Live run.** Checks readiness first and refuses a mock or in-memory server. Sends exactly three analysis
   requests (electricity text, Hindi screenshot, gas text), then assesses, confirms, retrieves and checks session
   isolation. The runner never repeats a failed analysis. The backend itself retries a transient failure once per
   request, so three requests can cause up to six Gemini attempts (this is billable).
   ```bash
   uv run python -m scripts.verify_live_payment_journey --live
   ```
4. **Restart the backend:** stop Uvicorn (Ctrl+C) and start it again with the same command as step 1.
5. **Verify persistence** (no analysis is re-submitted, so Gemini is not called):
   ```bash
   uv run python -m scripts.verify_live_payment_journey --verify-restart
   ```

Options: `--base-url` (loopback only, default `http://127.0.0.1:8000`), `--output` (default
`artifacts/evaluations/phase2_live_results.json`), `--expected-model` (default `gemini-3.1-flash-lite`: the
backend must report exactly this model), `--state-file`, `--keep-state`.

Exit status: `0` all passed, `1` a check failed or a scenario was incomplete, `2` the run was refused (non-loopback
target, wrong server mode, an existing report, a missing fixture, or missing state).

**Files** (both under `backend/artifacts/evaluations/`, git-ignored, mode `0600`):

| File | Holds | Share it? |
|---|---|---|
| `phase2_live_results.json` | the sanitised report: date, provider, model, prompt version, scenarios, amounts, outcomes, signal codes, recipient status, durations, failure categories, restart result. **No** session id, message text, image, key, database URL or model response | yes, after you read it |
| `.phase2_live_session.json` | the reusable demo-session id, record ids and digests of the stored results, needed only for step 5 | **no.** Removed automatically after a passing step 5. Delete it by hand with `rm artifacts/evaluations/.phase2_live_session.json` |

An existing report is never overwritten: choose another `--output` or move the old file. The report is rewritten
after every scenario, so finished scenarios survive a later failure.

**Reading a failure** (`failure_category` in the report):

| Category | Meaning | What to do |
|---|---|---|
| `configuration` | the server reported mock output, another provider, model or prompt version, or non-durable storage | fix the server settings. Mock output is never accepted as live evidence and stops the run |
| `provider_failure` | a Gemini or provider error code (`ai_*`) such as `ai_output_invalid` or `ai_timeout` | not a payment-logic bug. Do not edit the fixture. Re-run later if you wish (a new report path) |
| `http_error` | any other unexpected HTTP status or connection failure | read the status and error code in the report |
| `model_extraction` | Gemini returned a different amount, grounding, language, no candidate, or no comparable recipient identifier | a model result, not a comparison bug. The expectation is not weakened and the scenario is not counted as passed |
| `deterministic_comparison` | the amounts, difference, outcome or signal differ from the expected values although the extraction was right | a real defect in the payment rules or response. Investigate |
| `safety` | an assessment reported an AI call, an executed payment or a verification | investigate immediately |
| `persistence` | a saved record differs from the original, is missing, or expired (records last 24 hours) | check the database and the time between runs |
| `session_isolation` | another session could read a record | investigate immediately |

The report is a synthetic smoke check of three scenarios. It measures no accuracy, precision, recall or fraud
detection. Record the outcome in `docs/phase2-live-integration.md`.

## Protect and resolve (Phase 3)
After a suspicious request or a payment problem the customer can get guidance, record an incident and
prepare a complaint draft for **their own** review. **Nothing is submitted anywhere, no bank, company or
authority is contacted, no payment is executed, and no recipient or resource is verified.** Every incident
response says so (`meta.demo_only`, `meta.complaint_submitted: false`, `meta.payment_executed: false`).
| Endpoint | Purpose |
|---|---|
| `POST /api/v1/protection/plan` | Stateless guidance for what happened. No AI, nothing stored (200) |
| `POST /api/v1/incidents` | Save the facts the customer confirmed (201 and `Location`) |
| `GET /api/v1/incidents/{incident_id}` | The saved incident, plan, draft state and timeline. Never regenerates (200) |
| `POST /api/v1/incidents/{incident_id}/draft` | `template` (deterministic) or `ai` (needs `consent_external_ai: true`) (200) |
| `PATCH /api/v1/incidents/{incident_id}` | `update_facts`, `mark_reviewed`, `report_external_submission`, `close` (200) |
All five need `X-Demo-Session-Id` (the same one as Phases 1 and 2) and use the standard error envelope. That makes
**fourteen operations** for the MVP. The local ML protection checks add five more, for **nineteen** (see
`docs/aiml-integration-corrections.md`). The four JSON routes share the 16 KiB body limit, and CORS allows `PATCH`.
- **AI use.** Only `POST .../draft` in mode `ai` can reach a provider, and then only with the language, the
  incident category, the draft kind and placeholder names. Amounts, dates, names, the description and identifiers
  are inserted by Python afterwards. The model's text is validated strictly and never repaired. There is no
  automatic fallback to a template.
- **AI allowance.** At most `INCIDENT_MAX_AI_DRAFTS` (default 3) *admitted* AI drafting operations per incident. The
  allowance is reserved atomically before the provider is called. A provider failure keeps the operation counted
  (cost protection for this MVP), except a server misconfiguration. Template drafts are never counted, and an edit
  never resets the allowance.
- **Stale drafts.** Changing a fact a draft depends on makes it stale (`draft_state: "stale"`, `draft: null`).
  A draft finished after the facts changed is discarded (`409 invalid_transition`).
- **Expiry.** An incident lasts 24 hours and never outlives its source. An expired, missing or foreign incident is the
  same `404 incident_not_found`. Memory mode loses incidents on restart. PostgreSQL (migration `0004`, one table
  `incidents`) keeps them. `purge-expired` also removes expired incidents.
- **Resources.** Only `verified` registry entries can be returned, and only when a guidance action cites them and they
  apply to the incident. Four are cited today. `rbi_awareness` is also verified (Task 15.2) but no action cites it.
  `rbi_cms` and `npci_upi_dispute` stay `pending`, and `rbi_liability_rules` is `superseded`. All three stay internal.
The frontend guide (screens, lifecycle, TypeScript, errors, retry rules, copy) is
[`../docs/incident-api-integration.md`](../docs/incident-api-integration.md), with 21 captured API examples in
`../docs/examples/incidents/api/` and the response bodies in `../docs/examples/incidents/`.
### Run the demonstration (mock, local only)
```bash
uv run uvicorn app.main:create_app --factory                          # terminal 1 (mock + memory)
uv run python -m scripts.demo_incident_journey                          # terminal 2: hero + scenarios A to I
uv run python -m scripts.demo_incident_journey --language hi
uv run python -m scripts.demo_incident_journey --scenario hero
```
The hero journey is: analyse the INR 499 electricity message, assess INR 4999 (difference INR 4500, strong
warning), an unpaid protection plan, then a clearly separate incident where the customer reports having paid INR 4999,
a template draft, a consented mock-AI draft, an edit that makes the draft stale, a new draft, review, a
customer-reported external submission, closure, cross-session 404 and the closed-state errors. Scenarios: `hero`,
`A` unpaid proposed payment, `B` paid the wrong amount, `C` wrong recipient, `D` sensitive information, `E`
suspicious message, `F` insufficient information, `G` Hindi, `H` retrieval, `I` another session. It refuses any
non-loopback address and any backend that is not in mock AI mode, ignores proxy settings and never follows a redirect.
Exit status 0 passed, 1 a check failed, 2 refused.
### Live Phase 3 verification (run by the developer)
`scripts/verify_live_incident_journey.py` follows the Phase 2 runner pattern. It talks to a **running** local server over
HTTP only, never contacts Gemini or the database itself, and uses one standalone synthetic incident, so it needs no
analysis request.
```bash
uv run python -m scripts.verify_live_incident_journey                  # dry run (the default): nothing is sent
uv run python -m scripts.verify_live_incident_journey --live           # real Gemini + PostgreSQL
uv run python -m scripts.verify_live_incident_journey --verify-restart # after restarting the server
```
`--live` sends one incident creation, one template draft (no Gemini call) and **one AI drafting request** with explicit
consent, then marks the draft reviewed, reads the incident back and checks that another session gets 404. The backend
may retry a transient provider failure once (`AI_MAX_RETRIES=1`), so at most two provider attempts for that one
request. The runner never repeats it and reports only what the API shows (`ai_drafts.used`), never an SDK attempt
count. It refuses a mock or memory backend, an existing report or state file, a non-loopback target and any path
outside `backend/artifacts/evaluations/` (git-ignored). Files are written with mode 0600 and hold no session id,
description, draft text, model response or database URL. `--verify-restart` makes only `GET` requests. The agent has
**not** run `--live`. Use `--expected-complaint-prompt v2` with `COMPLAINT_PROMPT_VERSION=v2`, and fresh `--output` and
`--state-file` names for every run. The developer's results (one failed v1 run, one passing v2 run) are in
`../docs/phase3-live-integration.md`.
A natural model answer may still be rejected by the strict complaint validator (it accepts only request-form
sentences with no digits or claimed events). That is reported as `structured_output_validation`, and the validator is
not loosened to make a run pass.
## Configuration

All settings are environment variables (or `backend/.env`, which is ignored by Git). Copy
`.env.example`, which holds placeholders only. List values are JSON arrays with double quotes. An
empty value counts as unset.

| Variable | Default | Notes |
|---|---|---|
| `APP_ENV` | `local` | `local`, `test`, `staging`, `production` |
| `APP_NAME`, `DEBUG`, `LOG_LEVEL`, `API_V1_PREFIX` | see `.env.example` | `DEBUG` never changes error bodies |
| `CORS_ORIGINS` | `[]` | JSON array, for example `["http://localhost:3000"]`. Exact origins, no trailing slash. `*` only when `APP_ENV=local` |
| `AI_PROVIDER` | `mock` | `mock` or `gemini` |
| `GEMINI_API_KEY`, `GEMINI_MODEL` | none | required when `AI_PROVIDER=gemini`. No model has a default |
| `GEMINI_TEMPERATURE` | unset | optional, 0 to 2 |
| `PROMPT_VERSION` | `v1` | `v1` or `v2` (see below) |
| `AI_REQUEST_TIMEOUT_SECONDS`, `AI_ATTEMPT_TIMEOUT_SECONDS` | 45, 25 | whole request and one attempt |
| `AI_MAX_RETRIES`, `AI_RETRY_BACKOFF_SECONDS` | 1, 1.0 | one retry at most for transient failures |
| `AI_MAX_CONCURRENCY`, `AI_RATE_LIMIT_PER_MINUTE` | 4, 20 | process-wide, live mode only |
| `PERSISTENCE_MODE` | `memory` | `memory` or `postgres` |
| `DATABASE_URL` | none | required for `postgres`. `postgresql+asyncpg://user:pass@host:5432/db`, no query string, password percent-encoded |
| `DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `DB_POOL_TIMEOUT_SECONDS`, `DB_POOL_RECYCLE_SECONDS`, `DB_CONNECT_TIMEOUT_SECONDS` | 5, 5, 10, 1800, 10 | |
| `DB_SSL_MODE` | `require` | `disable` only when `APP_ENV` is `local` or `test` |
| `READINESS_DB_TIMEOUT_SECONDS` | 2 | bound for the readiness check |
| `MAX_TEXT_CHARS` | 4000 | |
| `MAX_IMAGE_BYTES`, `MAX_IMAGE_WIDTH`, `MAX_IMAGE_HEIGHT`, `MAX_IMAGE_PIXELS` | 5 MiB, 4096, 4096, 12,000,000 | |
| `MAX_JSON_BODY_BYTES` | 16384 | raw size limit of the JSON bodies of `confirm`, `assess`, `protection/plan`, `incidents`, `incidents/{id}/draft` and `PATCH incidents/{id}` (413 above it) |
| `COMPLAINT_PROMPT_VERSION` | `v1` | the complaint-drafting prompt (`app/ai/prompts/complaint/<version>`), separate from `PROMPT_VERSION`. `v2` is recommended for live use (see `../docs/phase3-live-integration.md`) |
| `INCIDENT_MAX_AI_DRAFTS` | 3 | admitted AI drafting operations per incident (1 to 10). Template drafts are not counted |
| `MAX_INCIDENT_DESCRIPTION_CHARS` | 500 | the optional description, redacted and never sent to AI (100 to 1000) |
| `MAX_MONEY_AMOUNT` | 10000000 | largest amount accepted from AI output and from a payment |
| `PAYMENT_SIGNIFICANT_PERCENT`, `PAYMENT_SIGNIFICANT_MIN_AMOUNT` | 10, 10.00 | a difference is significant only if it is at least this percent AND at least this many rupees. Demonstration values, not validated |
| `ANALYSIS_RETENTION_HOURS`, `MEMORY_MAX_RECORDS`, `CLEANUP_BATCH_SIZE` | 24, 1000, 100 | |

Invalid settings stop startup with a message that never contains a secret value.

### Gemini mode
```bash
AI_PROVIDER=gemini GEMINI_API_KEY=<key> GEMINI_MODEL=<model> PROMPT_VERSION=v2 \
  uv run uvicorn app.main:create_app --factory
```
- Submitted text and screenshots are sent to Google's Gemini service. **Use synthetic data only.**
- Live mode never falls back to mock output. Failures return the typed errors above.
- `PROMPT_VERSION=v1` is the default and is kept for reproducibility. `v2` has clearer rules for
  telling the requested amount from a total or balance, and is the recommended version for live use.
- Recommended live settings for the hackathon MVP: `AI_PROVIDER=gemini`, `PERSISTENCE_MODE=postgres`,
  `GEMINI_MODEL=gemini-3.1-flash-lite`, `PROMPT_VERSION=v2`, `COMPLAINT_PROMPT_VERSION=v2`, `AI_MAX_RETRIES=1`.
  The code defaults stay mock, memory and `v1`, so nothing needs credentials by default.
- Live runs and evaluations: `../docs/live-ai-testing.md`, `../docs/gemini-text-evaluation.md`,
  `../docs/image-encoding-evaluation.md`.

### Persistence
- **Memory** (default): nothing to install. Records vanish on restart. Run one worker.
- **PostgreSQL**: durable. Setup, Supabase Session Pooler settings, TLS, migrations, local test
  database and troubleshooting are in `../docs/database-setup.md`. The recorded Supabase check is in
  `../docs/supabase-verification.md`.

```bash
uv run alembic upgrade head          # run migrations explicitly. The app never runs them
PERSISTENCE_MODE=postgres DATABASE_URL=<url> uv run uvicorn app.main:create_app --factory
uv run python -m app.maintenance purge-expired   # delete expired analyses and incidents (postgres mode only)
```
If PostgreSQL is configured but unreachable, the app still starts: `/health` returns 200, readiness
returns 503, and analysis requests return `503 database_unavailable`.

## Tests and checks
```bash
uv run ruff check .
uv run ruff format --check .
uv run pytest                                   # offline: no network, no credentials, no database
TEST_DATABASE_URL=postgresql+asyncpg://<you>@127.0.0.1:5432/kavach_test uv run pytest -m db -v
PROMPT_VERSION=v2 uv run pytest -m live_ai -v   # real Gemini calls (billable), opt-in only
```
Markers: `db` (needs a disposable local database named `kavach_test`, refuses anything else) and
`live_ai` (calls Gemini). Both are excluded by default. The synthetic dataset is
`tests/ai/eval/cases.jsonl`.

## Deployment (Render)
See `../docs/deployment-guide.md` and the Blueprint `../render.yaml` (public demo: mock AI, memory).
Root directory `backend`, `PYTHON_VERSION` set to a 3.11 release (Render's default Python is newer).
```
uv sync --locked --no-dev                                                   # build
uv run --no-sync uvicorn app.main:create_app --factory --host 0.0.0.0 --port "$PORT" --workers 1   # start
```
`--no-sync` keeps the start from reinstalling dev tools. One worker: memory storage and AI limits are
per process. Migrations (`uv run alembic upgrade head`) are a separate developer step, never at start.

## Troubleshooting
| Symptom | Cause and fix |
|---|---|
| Startup prints `GEMINI_API_KEY: required ...` | `AI_PROVIDER=gemini` without a key or model |
| `CORS_ORIGINS` rejected | use a JSON array: `["http://localhost:3000"]` |
| Browser blocked | the frontend origin is not in `CORS_ORIGINS`, or it has a trailing slash |
| Every image returns `insufficient_input` in mock mode | mock mode only knows the catalogue screenshots |
| Readiness 503 | the database is unreachable. See `../docs/database-setup.md` |
| `relation "analysis_records" does not exist` | run `uv run alembic upgrade head` |
| `db` tests skipped | `TEST_DATABASE_URL` is not set in that shell |
| The app picks up a surprising setting | `backend/.env` is read automatically. Environment variables override it |

## Known limitations
- **Not a spending cap.** Rate and concurrency limits are in this process only. They reset on
  restart and do not add up across workers. Set a quota in Google's console.
- **The session id is not authentication.** Anyone who knows a UUID can read its analyses.
- **Image-derived amounts are unverified.** Every amount from a screenshot is `not_checkable`. It is
  a reading of an image, never confirmed. Phase 2 must ask the customer to confirm it.
- **Amounts written in words are unverified.** They are converted and marked `not_checkable`.
- **Redaction is heuristic.** OTPs, PINs, card and account numbers and handles are masked by
  patterns. Unusual formats can be missed.
- **Expired rows stay until purged.** Reads hide them, but `purge-expired` is manual and has no
  scheduler.
- **Screenshots are re-encoded as JPEG quality 90.** It is lossy. A live comparison of eight
  synthetic scenarios found identical extractions in PNG and JPEG (one PNG case differed on the
  insufficient-input decision). It is a small sample, not a general claim.
- **Prompt-injection resistance is not guaranteed.** Untrusted content is delimited and treated as
  data, and Python validates the output, but a live model may still follow an instruction. The
  server sets all status, grounding, ambiguity and verification fields.
- **No accuracy measurements.** The 10 live text tests and the 16 live image runs are smoke and
  comparison results on small synthetic sets. Several cases resemble worked examples in the v2
  prompt (`tests/ai/eval/README.md`).
- **TLS does not verify the server certificate** (`DB_SSL_MODE=require` encrypts only). Supabase
  Data API exposure and Row Level Security were not verified.
- **Framework temporary files.** Starlette may spool a large multipart upload to a temporary file
  until the request ends. The application stores no upload.
- **Direct database connections and transaction pooling are untested.**
- **Phase 2 limitations.**
  - The merchant directory is synthetic. A match means only "matches a synthetic demo directory
    entry". It is not verification.
  - A customer confirmation records what the customer says. It is not verification by a merchant
    or Paytm, and a screenshot amount is only a reading until the customer confirms it.
  - The significance thresholds are demonstration values. Nothing here has a measured accuracy or
    fraud-detection performance.
  - Hindi warning text is a first draft and has not been reviewed by native speakers.
  - Migrations `0002` and `0003` were applied to Supabase by the developer (see `../docs/database-setup.md`).
    Hosted restricted-role behaviour is unverified. `0003` revokes `PUBLIC`, `anon` and `authenticated` privileges on the three application
    tables and is intentionally not fully reversible. `service_role` and `postgres` keep full access.
  - No endpoint reads the current confirmation on its own (a stale pin is fixed by confirming again).
  - Rate and concurrency limits are in-process, and `purge-expired` is still manual.
- **Phase 3 limitations.**
  - Nothing is submitted: a draft is text for the customer to copy and send themselves. A recorded external
    submission is the customer's own statement and is never verified.
  - Migration `0004` (the `incidents` table) was applied to Supabase by the developer on 15 December 2026, with a fresh
    backup first (Task 15.1, `../docs/supabase-security-review.md` section 21). The backup was **not restore-tested**,
    covers schema `public` only, and the hosted TLS certificate is not verified. An actual restricted-role Data API
    request was not tried.
  - Live evidence is two developer runs of one synthetic English incident (`../docs/phase3-live-integration.md`). With
    complaint prompt `v1` the AI draft failed (`502 ai_output_invalid`, reason not recorded). With `v2` it passed: a
    live Gemini draft was stored and survived a restart. That request took about 30 seconds because the first
    provider attempt timed out and was retried once. This is not a reliability or accuracy measurement, and Hindi live
    drafting was not exercised.
  - A failed AI drafting operation still uses one of the three allowed operations, and a live provider is not called
    again automatically. There is no list-incidents endpoint and edits to a draft are not stored.
  - Hindi guidance and draft text are machine-authored and have not had independent human review. Only four official
    resources are verified. Memory mode loses incidents on restart.
