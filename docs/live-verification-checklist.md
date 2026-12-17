# Live verification checklist (developer-run, not yet executed)

For Prompt 6D.1. A developer runs every step by hand with their own credentials.

**Status (recorded in 6D.2):** the developer ran this procedure on 17 December 2026 at commit `16db0a3` for the core
journeys (F–K). The results, with what was and was not observed, are in
[final-live-integration-verification.md](final-live-integration-verification.md). Not observed live: the allowance
decrement, a full browser reload, a Hindi AI complaint. The procedure below is kept unchanged for repeat runs. Never paste a key, connection string, project reference, session id or incident
id into any file, issue or chat.

The automated suites (`npm run test:browser`, `uv run pytest`) are mock-only and refuse a live backend; they are not
part of this procedure and never consume Gemini requests.

## A. Configuration (environment only, never committed)

Setting names and defaults were checked in `backend/app/core/config.py` and `backend/.env.example` (6C.1). Settings are
read from the process environment and from `backend/.env` relative to the working directory.

| Setting | Live value | Notes |
|---|---|---|
| `AI_PROVIDER` | `gemini` | allowed: `mock`, `gemini` (default `mock`) |
| `GEMINI_API_KEY` | set | required when `AI_PROVIDER=gemini`; never logged |
| `GEMINI_MODEL` | `gemini-3.1-flash-lite` | required for Gemini, no default; the model the live scripts expect |
| `PROMPT_VERSION` | `v2` | text and image analysis; must be a directory under `app/ai/prompts/` (default `v1`) |
| `COMPLAINT_PROMPT_VERSION` | `v2` | `app/ai/prompts/complaint/v2` (default `v1`) |
| `AI_REQUEST_TIMEOUT_SECONDS` | `45` | default 45; total budget per AI operation |
| `AI_ATTEMPT_TIMEOUT_SECONDS` | `25` | default 25; must not exceed the total |
| `AI_MAX_RETRIES` | `1` | default 1: **at most 2 provider attempts per AI operation** |
| `AI_RATE_LIMIT_PER_MINUTE` | `20` | default 20; 0 is refused for Gemini in `staging`/`production` |
| `PERSISTENCE_MODE` | `postgres` | requires `DATABASE_URL` |
| `DATABASE_URL` | hosted Session Pooler URL | environment only |
| `DB_SSL_MODE` | `require` | default `require`; `disable` is refused outside `local`/`test` |
| `CORS_ORIGINS` | `["http://localhost:3000"]` | a JSON list; each item `scheme://host[:port]`, no path or slash. Open the app at exactly this origin (`http://127.0.0.1:3000` is a different origin) |
| `INCIDENT_MAX_AI_DRAFTS` | `3` | default 3; the UI shows the server's number |

Frontend: `NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8000` **at build time** (it is baked into the bundle; the fallback
without it is `http://localhost:8000`). No other frontend setting exists.

## B. Hosted database revision

- [ ] From `backend/`: `uv run alembic current` reports `0004 (head)` and `uv run alembic heads` reports `0004 (head)`.
      Do not run `upgrade`: no migration is pending and none was added.

## C. Frontend production build

- [ ] `cd frontend && NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8000 npm run build && npx next start -p 3000`.
- [ ] Optional bundle check: `grep -rlE "AIza|supabase\.co|postgres(ql)?://" .next/static` prints nothing.

## D. Backend startup

- [ ] `cd backend && uv run uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000`. Startup fails loudly
      on a missing key or database URL; it never falls back to mock.

## E. Readiness (no provider call: readiness never contacts Gemini)

- [ ] `GET /health` 200.
- [ ] `GET /api/v1/health/ready` 200: `ai_provider: gemini`, `ai_execution_mode: live`, `persistence: postgres`,
      database `operational`, AI provider `configured`. The app footer shows "Live AI mode".

## F–I. Browser journeys, in this order (one tab, synthetic data)

The linked incident must be created from the ₹499 assessment **before** any other analysis: a new analysis replaces
the payment journey's in-memory context.

| Step | Action | Expected | Gemini operations |
|---|---|---|---|
| F1 | Home, Paste a message, the synthetic sample "electricity bill of INR 499 … sunrise.power@kavachdemo", Analyse | Analysis shows ₹499 | **1** text analysis (billable; up to 2 attempts) |
| F2 | Continue, enter ₹4,999, recipient Sunrise Power Ltd, Check payment | "You may be paying ₹4,500 extra" | 0 |
| G1 | On that result, Get help | "Started from your payment check", nothing preselected | 0 |
| G2 | "I made the payment", Wrong amount + "The amount was wrong", private details No, "Use ₹499", paid ₹4,999, UPI, Next | Plan with "Difference you reported ₹4,500" | 0 |
| G3 | Review and create, tick the confirmation, Create incident record | "Your incident", "₹4,500 difference reported", demo reference | 0 |
| G4 | Complaint tab, Create a standard draft | "Kavach standard template" | 0 |
| H1 | Prepare another draft, Prepare with AI: the disclosure must be the **live** wording (Gemini; no amounts, dates, names or description). Tick "I agree to this for this one draft", Prepare with AI, Replace draft | "AI-assisted wording" (never "Demo AI generator"); allowance 3 → 2 | **1** complaint draft (billable; up to 2 attempts; counted even if it fails) |
| H2 | Copy complaint, I have reviewed this draft, Where did you send it: My bank, Record that I submitted it | "Reported by you · Not verified by Kavach" | 0 |
| H3 | Overview, Close incident, confirm | "Closed by you", read-only | 0 |
| I1 | Home (the incident stays resumable), Upload a screenshot `backend/tests/ai/eval/images/hi_electricity_1200.png`, Analyse | Screenshot reading ₹1,200 | **1** image analysis (billable; up to 2 attempts) |
| I2 | Continue, ₹12,000, Check payment, confirm ₹1,200 | ₹10,800 difference | 0 |

Totals for F–I: **3 Gemini operations, at most 6 provider attempts.** Do not press "Check again in हिन्दी", "Try AI
again" or repeat Analyse unless deliberately testing it: each is another billable operation. A Hindi AI complaint is
**optional and separate**: only if the developer decides, create a new Hindi incident and press Prepare with AI once
(1 more operation, up to 2 attempts). Nothing generates a Hindi AI draft automatically.

Record for each AI step: HTTP status, duration, `generation.execution` (`live`), provider and model, prompt version,
and `ai_drafts` before and after.

## J. Backend restart and retrieval

- [ ] Stop and start the backend (same configuration). In the same tab, Home, Resume current incident (or Refresh on
      the incident): same demo reference, revision, status "Closed by you", draft and "Not verified by Kavach". 0
      Gemini operations.

## K. Session isolation (direct API, not UI)

- [ ] With a new random `X-Demo-Session-Id`, `GET /api/v1/incidents/{id}` returns 404 `incident_not_found`. Take the id
      from the browser's network panel; do not record it.
- [ ] In the tab, New session asks first ("You will lose access to the current incident…"); after confirming, Resume
      is gone and nothing is deleted on the server.

## L. Safe reporting

- Report pass or fail per step, HTTP statuses, durations, model and prompt versions, `generation` metadata and the
  number of Gemini operations observed.
- Do not include keys, connection strings, project references, session or incident ids, message text or complaint
  text.
- `scripts/verify_live_payment_journey.py` and `scripts/verify_live_incident_journey.py` write sanitised reports; keep
  them git-ignored. Do not overwrite earlier live evidence in `docs/phase*-live-integration.md`.
