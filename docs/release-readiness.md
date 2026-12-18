# Release readiness (repository review, 6D.2)

A review of the repository at commit `16db0a3` for deploying the backend on Render, the frontend on Vercel, with
Supabase PostgreSQL and Gemini. **Nothing was deployed and no platform was contacted**: statements about Render and
Vercel are what the repository supports, not observed platform behaviour. Settings were checked in source
(`backend/app/core/config.py`) and by constructing `Settings` in an isolated process with synthetic values and no
`.env` file.

## Findings

| Area | What the repository does | Status |
|---|---|---|
| Frontend API base URL | `NEXT_PUBLIC_API_BASE_URL`, read at build time and baked into the bundle; fallback `http://localhost:8000` | Ready. **Set it in Vercel before the build**; a missing value silently points at localhost |
| Frontend project root | the Next.js app is in `frontend/` | Set Vercel's Root Directory to `frontend` |
| Backend start | `create_app()` factory; README start command `uv run uvicorn app.main:create_app --factory --host 0.0.0.0 --port $PORT` | Ready, **not verified on Render**. Build command `uv sync --locked`. Python version in `backend/.python-version` (3.11); whether Render picks it up is unverified |
| Workers | one process holds the memory store, rate limits and admission | Use **one worker**. Memory mode loses all records on every restart or sleep |
| Settings validation | Pydantic Settings, fails at startup; Gemini needs key and model; PostgreSQL needs `DATABASE_URL`; `DB_SSL_MODE=disable` refused outside local/test; `CORS_ORIGINS=["*"]` refused outside local; AI rate limit 0 refused for Gemini in staging/production | Ready. No silent fallback to mock |
| `.env` loading | `backend/.env` is read from the working directory if present | Platforms should use environment variables only; do not deploy a `.env` file |
| CORS | exact origins from `CORS_ORIGINS` (JSON list, no trailing slash), no credentials | Add the exact Vercel production origin. **Preview deployment URLs differ** and will be blocked unless listed. CORS is not access control: any client can call the API directly |
| Health | `GET /health` (liveness), `GET /api/v1/health/ready` (503 when not ready; never calls Gemini) | Ready. Use `/health` for the platform health check |
| Migrations | Alembic, explicit step (`uv run alembic upgrade head`), not run at startup | Ready. Hosted database already at `0004` (developer-reported); no pending migration |
| Lock files | `backend/uv.lock`, `frontend/package-lock.json` (`npm ci`, 0 vulnerabilities at the last check) | Ready |
| Database pooling | SQLAlchemy async engine, `pool_pre_ping`, pool 5 + overflow 5 (settings), Supabase Session Pooler on 5432 | Ready for one instance. Check the pooler's connection limit before raising pool size or instances |
| Database TLS | `DB_SSL_MODE=require` (encrypted; the server certificate is **not** verified) | Acceptable for the demo; documented in `database-setup.md` |
| Request budgets | frontend 15 s (75 s for AI); backend AI total 45 s, per attempt 25 s, 1 retry | Ready. Live non-AI requests took 1.7–4.9 s from a local backend to the hosted database |
| AI limits | per-process rate limit (default 20/min) and concurrency (4) | **Not a spending cap.** Set a quota or budget alert in Google Cloud |
| Draft allowance | 3 AI drafts per incident (`INCIDENT_MAX_AI_DRAFTS`) | Per incident, not per client: a client can create more incidents |
| Expiry and cleanup | records unreadable after expiry; physical deletion manual (`uv run python -m app.maintenance purge-expired`) | No scheduler. Run it by hand or add a scheduled job later |
| Secrets | `SecretStr`, never logged; `.env` files git-ignored; no keys in the frontend bundle (pattern scan) | Ready. Keys only in platform environment settings |
| Third-party resources | official resource links open only on click, https official hosts, `noopener noreferrer`; no third-party scripts or fonts loaded at runtime | Ready |
| Frontend privacy | only the session UUID in `sessionStorage`; no identifiers, amounts or complaint text in storage or URLs | Ready |
| Error recovery | typed errors, no automatic mutation retries, read-back after uncertain outcomes | Ready |
| Logging | JSON logs with request id, route, status, duration, session prefix (8 characters), record ids; no message text, images or complaint text | Ready. Record ids appear in platform logs |
| Sessions | random UUID per tab, no authentication; isolation by session only | Known limitation |
| API docs | `/docs`, `/redoc` and `/openapi.json` are always enabled | P2: acceptable for a demo; consider disabling for a public live deployment (code change, not done) |
| Default modes | `AI_PROVIDER=mock`, `PERSISTENCE_MODE=memory`, `APP_ENV=local` | Production settings must be explicit |

## Deployment blockers

None in the code for a mock deployment. Practical steps that block a working deployment until done:

1. `NEXT_PUBLIC_API_BASE_URL` set in Vercel before building, and Vercel Root Directory `frontend`.
2. `CORS_ORIGINS` set on Render to the exact Vercel origin.
3. Render start command with `--host 0.0.0.0 --port $PORT` and a single worker.
4. For live mode: a Google Cloud quota or budget alert, and an access decision (below), because the API has no
   authentication.

Not verified at all: Render's Python and `uv` detection, Next.js 16 on Vercel, cold starts and sleep on free plans.
Update (6E.1): the platform documentation was reviewed and the settings, commands and order are in
[deployment-guide.md](deployment-guide.md); a build without `NEXT_PUBLIC_API_BASE_URL` was confirmed to target
`http://localhost:8000` silently. Nothing has been deployed.

## Public demonstration strategy

Both configurations pass settings validation for `APP_ENV=staging` and `production` (checked with synthetic values).
No application change is required for either.

| | **A. Public demo**: `AI_PROVIDER=mock`, `PERSISTENCE_MODE=memory` | **B. Controlled live**: `AI_PROVIDER=gemini`, `PERSISTENCE_MODE=postgres` |
|---|---|---|
| Benefits | No cost, no keys, no database; deterministic answers; the full UI including RESOLVE works; footer says "Demo data" | Real Gemini extraction of any synthetic message or screenshot; records survive restarts; shows the actual product |
| Limitations | Only catalogue messages and screenshots are understood (others are "insufficient"); records vanish on restart or sleep | Costs per request; latency (text ~4 s, image ~11 s observed); depends on Gemini and Supabase availability |
| Reliability | High while the process is up; resets on restart | Depends on two hosted services and quotas |
| Spending exposure | None | Every analysis (up to 2 attempts) and AI draft (up to 2 attempts) is billable. Per-process limits are not a cap; anyone with the URL can call the API |
| Access control | Not needed (nothing to protect) | Needed but **not implemented**: no authentication; CORS does not stop direct calls. Keep the URL private, use a quota, and run it only during the session |
| Configuration | Mock is accepted in production; memory needs one worker | Requires key, model, `DATABASE_URL`, `DB_SSL_MODE=require`, non-zero AI rate limit |
| Judges (self-serve) | **Suitable**: safe to share widely | Not suitable as an open link |
| Live presentation | Suitable as a fallback | **Suitable** when operated by the team on a private URL |
| Recorded demonstration | Suitable for walkthroughs of the catalogue scenarios | **Suitable** for showing real AI on synthetic inputs |

**Recommendation:** deploy **A** as the public judge link, labelled as demo data, and run **B** only under the team's
control (a private URL or a local run, as in the live verification) for the live presentation and the recording, with a
Google Cloud budget alert. Reasons: B has no authentication, its limits are per process and not a spending cap, and the
data on Supabase must stay synthetic; A shows every journey with no exposure. Do not enable public unrestricted Gemini.
