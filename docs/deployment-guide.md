# Deployment guide (Phase 6E.1, updated for the AI/ML release in 6E.2A; prepared, not deployed)

How to deploy Paytm Kavach: backend on Render, frontend on Vercel, optional Supabase PostgreSQL and Gemini. **Nothing
has been deployed.** Platform facts below were read from the official documentation on 17 December 2026 (links in
[Sources](#sources)); anything not stated there is marked **unverified**. Variables: see
[deployment-environment-matrix.md](deployment-environment-matrix.md). Checks after deploying:
[hosted-verification-checklist.md](hosted-verification-checklist.md).

## Recommended architecture

| | Public demo (shared with judges) | Controlled live demo (team only) |
|---|---|---|
| Frontend | Vercel production deployment, public | the same Vercel frontend is not used; run the frontend locally (`next start`) or a second, protected Vercel project |
| Backend | Render web service from `render.yaml`: `AI_PROVIDER=mock`, `PERSISTENCE_MODE=memory` | the backend on the presenter's machine, exactly as in the developer-run live verification |
| AI | offline mock (catalogue messages and screenshots) | Gemini, with a project spend cap |
| Storage | process memory (lost on restart or spin-down) | Supabase PostgreSQL (Session Pooler) |
| Spend | none | bounded by the Gemini project spend cap and Prepay balance; see [AI access](#ai-access-and-spending) |

Reasons: the API has no authentication, CORS does not stop direct calls, and the AI limits are per process, so a
public URL to a live backend could be called by anyone. The public demo carries no spend and still shows every
PREVENT, PROTECT and RESOLVE screen. The live demo shows real Gemini behaviour where the team controls who uses it.

## Backend on Render

### Compatibility (checked)

- Native Python runtime, no Docker needed. Render adds `uv` automatically when the service's **root directory**
  contains `uv.lock` (`backend/uv.lock` exists). [render-uv]
- Render's default Python for new services is 3.14.x. The project is verified on **3.11** (`backend/.python-version`,
  `requires-python >=3.11`). Render reads `.python-version` from the **repository root**, and this file is in
  `backend/`, so set `PYTHON_VERSION` to a fully qualified 3.11 release (`render.yaml` uses `3.11.11`). [render-python]
  The exact patch 3.11.11 was not installed locally; 3.11.17 was.
- All runtime files are under `backend/app/` and tracked in Git: prompts, mock fixtures (including
  `pay_refund_collect_2000.json`), `core/synthetic_merchants.json`, `core/synthetic_handles.json`, guidance and
  resources, and the local ML data `ml/data/scam_dataset.json` and `ml/scam_patterns.json` (synthetic customer
  profiles are in `ml/personas.py`). Files outside `backend/` (`docs/examples`, `.gitignore`,
  `frontend/scripts/browser/fixtures.json`) are needed only by tests. Verified in 6E.2A by running the production
  install from a `git archive` of `backend/` alone.
- **Local ML (6E.2A, build-time artifacts since 6F.5).** `scikit-learn` and `numpy` are runtime dependencies
  (locked 1.9.1 and 2.4.6 for Python 3.11; `scipy`, `joblib` and `threadpoolctl` come with them). They are installed
  by `--no-dev`. No model file is downloaded. The static text models (scam classifier, semantic pattern index) are
  fitted **once during the build** by `python -m scripts.build_ml_artifacts` and written to `app/ml/model_artifacts`
  (git-ignored, about 5.5 MB, non-executable JSON + NumPy arrays). At startup they are verified and loaded; with
  `APP_ENV=production` nothing is fitted, and missing or invalid artifacts stop startup
  (`ML_ARTIFACT_POLICY`, see `docs/ml-cold-start-optimisation.md`). Isolation Forest models are still fitted on first
  use per synthetic profile and cached. The Render logs of the previous build showed `ml.warmup_completed` at
  108.4 s (and 70.2 s before that) with runtime training; measured on a MacBook after 6F.5: about 1.9 s from process
  start to the first readiness 200 (about 4.9 s before), about 211 MB resident memory, within the 512 MB of a Free
  instance (**the Render figure is unverified until the next deploy**). The ML checks run in 2 worker threads with a
  process-wide limit of 600 per minute (`ML_*` settings); like the AI limits these are per process.
- `uv sync --locked --no-dev --compile-bytecode` installs the runtime set only and compiles its bytecode at build time (verified: pytest, ruff and httpx absent; FastAPI,
  Uvicorn, Pydantic Settings, google-genai, Pillow, python-multipart, SQLAlchemy, asyncpg and Alembic present; the
  Gemini provider module imports).
- `uv run --no-sync …` is needed at start: plain `uv run` would sync the default groups again, including dev tools.
- The app must bind `0.0.0.0` on `$PORT` (Render's default 10000). [render-web]
- Health check `/health` (liveness, no dependencies). Render requires a 2xx/3xx within 5 s; a new deploy must pass
  within 15 minutes. [render-health] Do not use `/api/v1/health/ready` as the platform check: it reports 503 while the
  database is unavailable, which would make Render restart the instance.
- One instance and **one worker** (`--workers 1`): memory storage, rate limits and admission are per process.
- Filesystem: nothing is written at runtime (uploaded screenshots are processed in memory). Render's filesystem is
  ephemeral anyway. [render-free]
- Settings come from environment variables; `backend/.env` is read only if present in the working directory. Never
  deploy one.

### Free plan behaviour [render-free]

A Free web service spins down after 15 minutes without inbound traffic and takes about a minute to spin up; memory
mode then starts empty: analyses, assessments, incidents and drafts from before are gone (a page showing an old result
gets "not found" and the customer starts again), and the ML models are retrained at startup. Memory storage is per
process and capped at `MEMORY_MAX_RECORDS` (oldest evicted first). Render may restart a Free service at any time, and may suspend one that initiates
uncommonly high outbound traffic (external APIs or databases). Free services have no shell or one-off jobs. 750 Free
instance hours per workspace per month. For the public demo this is acceptable; open the site a few minutes before a
judging session. A paid instance avoids spin-down (pricing not reviewed here).

### Settings

Use the Blueprint (`render.yaml` at the repository root): Render Dashboard, **New > Blueprint**, select the repository
and the branch to deploy (`testing-branch` for this release, or `main` once the release is merged there, per the Git
workflow). It creates:

| Setting | Value |
|---|---|
| Service type | Web Service, runtime Python, plan **Free** (stated explicitly: a Blueprint without `plan` selects a paid type [render-blueprint]) |
| Root Directory | `backend` |
| Build Command | `uv sync --locked --no-dev --compile-bytecode && uv run --no-sync python -m scripts.build_ml_artifacts && uv run --no-sync python -m compileall -q app` |
| Start Command | `uv run --no-sync uvicorn app.main:create_app --factory --host 0.0.0.0 --port "$PORT" --workers 1` |
| Health Check Path | `/health` |
| Environment | `PYTHON_VERSION=3.11.11`, `APP_ENV=production`, `AI_PROVIDER=mock`, `PERSISTENCE_MODE=memory`, `LOG_LEVEL=INFO`, `ML_ARTIFACT_POLICY=required`, `OPENBLAS_NUM_THREADS=1`, `OMP_NUM_THREADS=1`, `MKL_NUM_THREADS=1`, `NUMEXPR_NUM_THREADS=1`; `CORS_ORIGINS` is asked for at creation (`sync: false`) |

`AI_PROVIDER` and `PERSISTENCE_MODE` are fixed in the file, so a Blueprint sync restores mock and memory if someone
changes them in the Dashboard. Values marked `sync: false` are requested only when the Blueprint is first created and
ignored on later syncs. [render-blueprint] No `preDeployCommand`: no migration runs. Without a Blueprint, enter the same
values on **New > Web Service**.

**Existing service (manually created):** editing `render.yaml` does not change it. In the Dashboard set the Build
Command above and add the five environment variables listed (see `docs/ml-cold-start-optimisation.md`,
"Deployment"). If the Build Command is not updated, the new code refuses to start without artifacts and the deploy
fails its health check; the previous deploy keeps serving.

## Frontend on Vercel

### Compatibility (checked)

- Next.js 16.5.1 (`engines.node >=20.9.0`), React 19.3.1. The home page is prerendered; all API calls are made from
  the browser to `NEXT_PUBLIC_API_BASE_URL`. No server-side secret, database or Gemini credential is used by the
  frontend.
- `NEXT_PUBLIC_API_BASE_URL` is inlined at **build time** (verified: a build with `https://kavach-api.example.invalid`
  contains only that origin). Changing it requires a new deployment.
- **Build guard (6E.2A, implemented).** `npm run build` runs `prebuild` (`scripts/check-api-base-url.mjs`) first. On
  Vercel (`VERCEL=1`) it stops the build with a clear message when `NEXT_PUBLIC_API_BASE_URL` is missing, not a URL,
  not `https://`, a localhost or loopback address, or has a path (such as `/api/v1`), query, fragment or credentials.
  Local builds, loopback browser tests and local production builds are unchanged; `KAVACH_REQUIRE_PUBLIC_API=1`
  applies the hosted rules locally. Verified: missing, `/api/v1` and loopback values fail; a synthetic
  `https://kavach-api-demo.onrender.com` builds and is the only API origin in the bundle.
- The backend URL must be **https** (a page served over https cannot call an http API). Render serves https on
  `onrender.com`. [render-web]
- `next.config.ts` enables `cacheComponents`, `partialPrefetching` and an experimental Turbopack option. The production
  build passes locally; behaviour on Vercel's build is **unverified** until the first deployment.
- Node: Vercel offers 26.x (default), 24.x and 22.x; `engines.node` in `package.json` overrides the dashboard.
  [vercel-node] The project is verified on Node 24. Select **24.x** in the dashboard. No `engines` field was added: it
  would also change the root entry of `package-lock.json`.
- No `vercel.json` is needed: the Next.js preset handles install, build and output.

### Settings

| Setting | Value |
|---|---|
| Framework Preset | Next.js |
| Root Directory | `frontend` [vercel-monorepo] |
| Node.js Version | 24.x |
| Install / Output | preset defaults (package manager detected from `package-lock.json`) |
| Build Command | `npm run build` (runs the `prebuild` guard, then `next build`). If the dashboard shows a different default, override it with exactly this |
| Production Branch | the branch being released (`testing-branch` for this release, or `main` once merged); the same branch as Render |
| Environment variable | `NEXT_PUBLIC_API_BASE_URL=https://<render-service>.onrender.com` for **Production**. Do not set it for Preview unless that backend lists the preview origin in `CORS_ORIGINS` |

Preview deployments get different URLs, so the backend blocks them (CORS); that is intended. Vercel's Standard
Deployment Protection protects preview URLs and leaves the production domain public. [vercel-protection] Password
protection is a paid feature and not needed for the public demo.

## Deployment order and CORS

CORS stays exact-origin throughout; no wildcard is ever set (`*` is refused outside `APP_ENV=local`).

1. **Render first.** Create the Blueprint. When asked for `CORS_ORIGINS`, enter `[]` (no browser origin yet). Wait for
   the deploy; open `https://<service>.onrender.com/health` (200) and `/api/v1/health/ready` (`mock`, `memory`). The
   service URL is on the service page.
2. **Vercel.** Import the repository, Root Directory `frontend`, Node 24.x, and set Production
   `NEXT_PUBLIC_API_BASE_URL=https://<service>.onrender.com` (no trailing slash, no `/api/v1`). Deploy. The stable
   origin is the project's production domain under **Settings > Domains** (for example `https://<project>.vercel.app`),
   not the per-deployment URL.
3. **Back to Render.** Set `CORS_ORIGINS=["https://<project>.vercel.app"]` (JSON list, exact scheme and host, no path,
   no trailing slash) and redeploy so the new value is loaded.
4. **Verify preflight** from your machine:

   ```sh
   curl -si -X OPTIONS "https://<service>.onrender.com/api/v1/analysis/text" \
     -H "Origin: https://<project>.vercel.app" \
     -H "Access-Control-Request-Method: POST" \
     -H "Access-Control-Request-Headers: content-type,x-demo-session-id" | grep -i "^access-control-allow-origin"
   ```

   Expect the exact origin. Any other origin (for example a preview URL) must get no `access-control-allow-origin`
   (verified locally: 400 for an unlisted origin).
5. **Custom domain later:** add it in Vercel, then add its exact origin to `CORS_ORIGINS` (a list may hold both) and
   redeploy Render. The frontend needs no rebuild unless the backend URL changes; if the backend moves, update
   `NEXT_PUBLIC_API_BASE_URL` and redeploy Vercel.

The `X-Demo-Session-Id` header is unchanged and allowed by the backend's CORS headers.

## Database (controlled live only)

From the repository and earlier verification; Supabase was not contacted in 6E.1.

- asyncpg through SQLAlchemy, `pool_pre_ping`, pool 5 + overflow 5, connect timeout 10 s, `DB_SSL_MODE=require`
  (encrypted; the server certificate is not verified).
- Supabase recommends the **shared pooler, session mode (port 5432)** for persistent backends on IPv4-only networks;
  direct connections are IPv6 unless the paid IPv4 add-on is enabled. [supabase-connect] The project already uses the
  Session Pooler. Whether a given host has IPv6 is **unverified**.
- Migrations: head `0004`, hosted database at `0004` (developer-reported). Migrations are an explicit developer step,
  never run at startup or from `render.yaml`. No migration is pending.
- Incidents and analyses are read back after a restart (developer-verified). Expiry is logical; physical deletion is
  manual: `uv run python -m app.maintenance purge-expired` from the developer's machine (Render Free has no shell).
- The backend connects with the privileged database role used so far; RLS and revoked `anon`/`authenticated`
  privileges protect the Data API, not this connection (`supabase-security-review.md`). Improvement (not done): a
  dedicated least-privilege role for the application, separate from the migration role.
- A database outage returns typed 503 errors; readiness reports `database: unavailable`.

## AI access and spending

| Option | Effort | Judges | Spend risk | Extra implementation |
|---|---|---|---|---|
| **A.** Public mock + memory; separate controlled live demo | none (this guide) | open link; live AI shown by the team | none on the public link | none |
| **B.** Public frontend, protected live backend for evaluators | high | needs credentials | bounded only if the protection is server-side | backend authentication (tokens per evaluator, checked by FastAPI). A frontend password or a token embedded in the bundle does **not** protect the backend |
| **C.** Fully restricted live deployment | medium–high | invited evaluators only | low if access is enforced at the backend | platform protection does not cover a separate Render API; backend authentication still needed |
| **D.** Public live with a server-side budget | high | open link | bounded by the budget | a persistent, global budget (for example a counter in PostgreSQL checked before every Gemini call), abuse controls per client, and the spend cap below |

Facts to plan with:
- Per-process limits (`AI_RATE_LIMIT_PER_MINUTE`, `AI_MAX_CONCURRENCY`, `INCIDENT_MAX_AI_DRAFTS`) are not a spending cap;
  sessions can be recreated freely and the API can be called without the frontend.
- Google documents **project spend caps** (experimental; overages possible for about 10 minutes while billing data
  catches up) and tier caps per billing account; on Prepay the API serves requests only while the credit balance is
  positive, and auto-reload has an optional monthly limit. [gemini-billing] A budget **alert** is not a cap.
- Each analysis and each AI draft is one operation with up to 2 provider attempts (`AI_MAX_RETRIES=1`).

**Recommendation: Option A.** Zero spend on the shared link, no new code, and the live behaviour is already verified.
For the presentation and the recording, run the live backend locally (or a second, unpublicised Render service created
by hand, never from `render.yaml`) with a Gemini project spend cap and a small Prepay balance with auto-reload off.
B, C and D need new server-side code and are listed for approval only.

### Controlled live procedure

Follow [live-verification-checklist.md](live-verification-checklist.md). If a hosted live backend is wanted, create it
by hand as a separate Render service with `AI_PROVIDER=gemini`, `PERSISTENCE_MODE=postgres` and the secrets entered in
the Dashboard, `APP_ENV=staging`, its own `CORS_ORIGINS`, and do not share its URL. Suspend it after the session.

## Hosted performance

| Observed (live, local backend) | Limit | Risk on hosting |
|---|---|---|
| Text analysis 3.95 s, image 10.72 s, AI drafts 4.50–6.63 s | browser 75 s; backend AI budget 45 s total, 25 s per attempt, 1 retry | low; a retry adds up to one more attempt within the same 45 s |
| Assessment 2.63–3.09 s, incident 4.91 s, PATCH ~3.5 s | browser 15 s | mostly database round trips from a local machine; a Render service in a region near the database should be faster (**unverified**) |
| Free spin-up ~1 minute [render-free] | browser 15 s | the first request after idle can time out; the UI says Kavach is not reachable and keeps the input. Warm the service before demos |
| Backend startup after spin-up: 131 s observed on Render before 6F.5 (108.4 s of it ML training) | frontend readiness window 150 s | 6F.5 loads build-time artifacts instead of training and compiles bytecode at build time; MacBook 4.9 s → 1.9 s. The Render figure must be re-measured after the next deploy (`ml-cold-start-optimisation.md`) |
| Image upload | 5 MiB, 4096 px, 12 MP (settings) | larger images are refused with a typed error |
| Duplicate clicks | create, edit, draft and review are locked and never retried | covered by tests |

No timeout, retry or payment logic was changed.

## Items for developer approval

1. ~~Build guard for `NEXT_PUBLIC_API_BASE_URL`~~: implemented in 6E.2A (see [Frontend on Vercel](#frontend-on-vercel)).
2. Backend authentication or a persistent global AI budget (options B–D), only if a public live link is required.
3. A least-privilege database role for the hosted application.
4. Optionally disable `/docs`, `/redoc` and `/openapi.json` in production (currently always on).

## Sources

- [render-python] https://render.com/docs/python-version
- [render-uv] https://render.com/docs/uv-version
- [render-web] https://render.com/docs/web-services
- [render-health] https://render.com/docs/health-checks
- [render-free] https://render.com/docs/free
- [render-monorepo] https://render.com/docs/monorepo-support
- [render-blueprint] https://render.com/docs/blueprint-spec
- [vercel-node] https://vercel.com/docs/functions/runtimes/node-js/node-js-versions
- [vercel-monorepo] https://vercel.com/docs/monorepos
- [vercel-env] https://vercel.com/docs/environment-variables/framework-environment-variables
- [vercel-protection] https://vercel.com/docs/deployment-protection
- [supabase-connect] https://supabase.com/docs/guides/database/connecting-to-postgres
- [gemini-billing] https://aistudio.google.com/docs/billing (redirected from ai.google.dev)

Not consulted or unverified: Render pricing and paid plan names, Render outbound IPv6, Vercel build behaviour for this
exact Next.js configuration, Gemini per-model rate limits for this project.
