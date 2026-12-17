# Integrated release verification (Prompts 6D.3 and 6D.4)

Final offline regression and release-candidate audit of `testing-branch` after the frontend redesign was integrated
(6D.3), and the test-only correction of finding F-10 (6D.4). Unless a row says **6D.4**, results were produced in 6D.3
and are carried forward unchanged.
Run by the agent on 17 December 2026 on macOS. **Offline and mock only:** no Gemini, OpenAI or Supabase request was
made, no secret was read, and nothing was deployed. Live evidence is not re-run here; it remains the developer-run
record in [final-live-integration-verification.md](final-live-integration-verification.md).

## Commit and ancestry

| Item | Value |
|---|---|
| Branch | `testing-branch` (local) |
| Commit verified | `ffc7a20` "docs(release): document live integration verification and MVP readiness" |
| `origin/feature/kavach-frontend-redesign` | `ffc7a20` (same commit; local remote-tracking ref, not re-fetched) |
| `origin/testing-branch` | `6368a63`; `testing-branch` is **6 commits ahead, 0 behind** (a fast-forward: `1f3c037` … `ffc7a20`) |
| Working tree | clean before and after this audit, apart from this document |
| Integration diff vs `origin/testing-branch` | 101 files: 85 added, 13 modified, 3 deleted (`AnalysisSummary.tsx`, `AssessmentResult.tsx`, `KavachWorkbench.tsx`, superseded in 6A.4, no remaining imports). 79 under `frontend/src`, 11 `frontend/scripts`, `package.json` (test scripts), `tsconfig.json` (`allowImportingTsExtensions`), 6 docs, 1 backend script and 1 backend test (F-04). No lock-file, dependency, migration or prompt changes |
| Release documents present and tracked | `final-live-integration-verification.md`, `mvp-completion-checklist.md`, `release-readiness.md`, `live-verification-checklist.md`, `full-product-integration-audit.md` |
| Merge conflict markers | none (tracked text files) |
| Tracked artefacts | none: no `.env`, `.env.local`, `.venv`, `node_modules`, `.next`, `__pycache__`, logs, dumps or `backend/artifacts`. Tracked images are only the synthetic fixtures in `backend/tests/ai/eval/images/` |
| Keys and URLs in tracked files | only fake test values (`AIzaSyFAKE…`, `postgresql+asyncpg://u:p@h.test…`) |

## Environment

- Clean checkout: `git archive HEAD` exported to a temporary directory (563 files, the same as `git ls-files`). No
  `.env`, `.env.local`, virtual environment, `node_modules` or build output came with it, so local files could not
  mask a missing dependency.
- Every command ran under `env -i` with only `PATH` and `HOME` (plus `TEST_DATABASE_URL` where stated), so inherited
  variables could not select live AI or hosted persistence.
- Tool versions: Python 3.11 (`backend/.python-version`; `requires-python >=3.11`), uv 0.13.15, Node 24.13.0
  (`package.json` declares no `engines`).
- Browser regression: production build served by `next start` on `localhost:54773`; backend started by the suite on
  `127.0.0.1:54772` with `AI_PROVIDER=mock`, `PERSISTENCE_MODE=memory` and a minimal environment; headless Chrome on
  DevTools port 9667; output in a temporary directory. One runner only.

## Commands and results

| Area | Command | Result |
|---|---|---|
| Backend lock | `uv sync --locked` | pass |
| Lint | `uv run ruff check .` | pass |
| Format | `uv run ruff format --check .` | pass (234 files) |
| Offline tests, minimal environment | `uv run pytest` | 6D.3: 3055 passed, 1 failed (F-10). **6D.4, after the fix: 3056 passed, twice** |
| Offline tests, documented procedure (`TEST_DATABASE_URL` set in the shell) | `uv run pytest` | **3056 passed** (baseline 3056) |
| Database target check | prints three booleans only (loopback, `kavach_test`, `postgresql+asyncpg`) | all `True` |
| Local PostgreSQL | `uv run pytest -m db` | **153 passed** (baseline 153) |
| Frontend install | `npm ci` | pass, 0 vulnerabilities |
| Lint / typecheck | `npm run lint`, `npm run typecheck` | pass |
| Unit tests | `npm test` | **237/237** (baseline 237) |
| Production build | `NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:54772 npm run build` | pass |
| Bundle scan | pattern search of `.next/static` for API keys, database URLs, Supabase hosts, AI endpoints, `GEMINI_API_KEY`, `DATABASE_URL` | nothing found; the only backend address is the build-time `http://127.0.0.1:54772` |
| Browser regression | `KAVACH_START_BACKEND=1 npm run test:browser` | see below |

## Browser regression

| Suite | Checks | Result |
|---|---|---|
| prevent | 15 | 15 passed |
| protect | 50 | 50 passed |
| protect-edit | 48 | 48 passed |
| resolve | 92 | 92 passed |
| journeys (A–J) | 51 | 51 passed |
| responsive (10 sizes × English/Hindi × 100%/200% text, plus reduced motion) | 642 | 642 passed |
| **Total** | **898** | **898 passed, 0 failed** (baseline 898) |

## Critical journey coverage

**MB** = mock browser suites (this run), **U** = backend unit/API tests, **DB** = local PostgreSQL tests, **FU** =
frontend unit tests, **LIVE** = developer-run live smoke test (not re-run). Mock results are not Gemini results.

| Journey | Evidence |
|---|---|
| English message analysis; ₹499 vs ₹4,999; ₹4,500 extra | MB (prevent, journeys A), U; LIVE |
| Hindi screenshot; confirm ₹1,200; ₹12,000; ₹10,800 | MB (journeys C, prevent), U; LIVE |
| Customer correction (₹1,250 → ₹10,750) and reassessment | MB (journeys D, prevent), U |
| Recipient mismatch (zero difference does not hide it) | MB (journeys B, prevent), U |
| Related amounts, total due, already paid | MB (journeys E, prevent), U |
| Standalone and linked Get help; no proposed payment treated as paid | MB (protect, journeys F, G), FU |
| Sensitive-information guidance, protection plan, official resources | MB (protect, journeys H), U |
| Incident review and creation (one request on repeated clicks) | MB (protect, journeys G), U, DB; LIVE |
| Incident sections and keyboard navigation | MB (resolve keyboard, responsive), FU |
| Standard and mock AI complaints, correct amounts | MB (resolve, journeys G), U; LIVE (live AI) |
| Per-request consent | MB (resolve I, J), FU, U |
| Allowance 3 → 2 and exhausted | MB (resolve K: "2 of 3"; Q: used up, 409 [API setup]), U. **Not observed live** |
| AI provider failure, AI timeout | MB with test doubles (resolve R, S), FU, U |
| Copy (exact `copy_text`), clipboard denied | MB with clipboard doubles, FU; LIVE (real macOS clipboard) |
| Customer review; customer-reported submission (`verified: false`) | MB (resolve M, T, U), U; LIVE |
| Edits and stale drafts | MB (protect-edit, resolve N–P, journeys I), U |
| Closure and read-only state | MB (resolve V, W), U; LIVE |
| New session confirmation | MB (resolve X, protect-edit U); LIVE |
| Session isolation and expiry | MB (resolve Z, protect-edit V, W), U, DB; LIVE (direct API 404) |

## Release-candidate audit

- **API operations:** 14 in the backend; 13 with typed clients; **11 used by the UI**; `getAnalysis` and
  `getAssessment` typed but unused; `GET /health` backend-only. Unchanged from the 6C.1 audit; contract types match the
  committed examples (FU, U `test_contract_consistency`, `test_openapi`).
- **Frontend API address:** `NEXT_PUBLIC_API_BASE_URL`, baked in at build time (fallback `http://localhost:8000`).
- **CORS:** exact origins from `CORS_ORIGINS` (JSON list, no trailing slash, `*` refused outside local), no
  credentials.
- **Backend start:** `create_app()` factory; documented start command `uv run uvicorn app.main:create_app --factory
  --host 0.0.0.0 --port $PORT` (not run on a platform). One worker is required for memory mode and for the
  per-process limits.
- **Health:** `/health` liveness; `/api/v1/health/ready` 503 when not ready, never calls Gemini.
- **Modes:** mock + memory and Gemini + PostgreSQL both pass settings validation for staging and production (6D.2).
  Live mode needs `GEMINI_API_KEY`, `GEMINI_MODEL`, `DATABASE_URL`, `DB_SSL_MODE=require` and a non-zero AI rate
  limit.
- **Migrations:** repository head `0004`; hosted database at `0004` (developer-reported); local `kavach_test` used here.
  No migration is pending.
- **Locks:** `backend/uv.lock` (`uv sync --locked` pass) and `frontend/package-lock.json` (`npm ci` pass).

## Findings

| Id | Severity | Finding |
|---|---|---|
| F-10 | **P2** (test defect, not product). **Fixed in 6D.4** | `tests/unit/test_verify_live_incident.py::test_the_script_never_imports_a_database_driver_or_a_vendor_sdk` fails whenever `TEST_DATABASE_URL` is **unset**. Its last assertion is `assert os.environ.get("TEST_DATABASE_URL", "") not in source`; with the variable unset this becomes `"" not in source`, which is always false. Reproduction: in a clean shell, `env -i PATH=… HOME=… uv run pytest tests/unit/test_verify_live_incident.py::test_the_script_never_imports_a_database_driver_or_a_vendor_sdk` → 1 failed; with any non-empty value → 1 passed. Earlier runs passed because the developer's shell exports the variable. A CI runner without it would fail. Recommended correction: only check when the variable is set, for example `url = os.environ.get("TEST_DATABASE_URL"); assert not url or url not in source`. Not changed in this audit |

No P0 or P1 findings. No product defect found.

## F-10 correction (6D.4)

- **Reproduced** at `ffc7a20` in a clean environment (`env -i` with only `PATH` and `HOME`, no `.env` file): the test
  failed on `assert '' not in '"""Phase 3 …'`, confirming the check of an empty string.
- **Root cause:** `os.environ.get("TEST_DATABASE_URL", "")` returns `""` when the variable is unset, and `""` is a
  substring of every string, so the assertion can only pass when the variable is set.
- **Correction** (`backend/tests/unit/test_verify_live_incident.py` only; the script and application are unchanged):

  ```python
  url = os.environ.get("TEST_DATABASE_URL")
  leaked = bool(url) and url in source
  assert not leaked, "TEST_DATABASE_URL appears in the script source"
  ```

  An unset or empty value is not checked; a non-empty value still is. The comparison is reduced to a boolean with a
  fixed message, so a failure never prints the URL. The forbidden-import list (`sqlalchemy`, `asyncpg`, `google.genai`,
  `load_settings`, `dotenv`, `env_file`) is unchanged.
- **Verification (6D.4, isolated copy of the tracked tree plus the corrected test, no `.env`):**

  | Condition | Result |
  |---|---|
  | A. `TEST_DATABASE_URL` unset | passed |
  | B. set to an empty string | passed |
  | C. a synthetic non-empty URL not in the source | passed |
  | D. a synthetic value that does occur in the source (`def main(`) | **failed as intended**, message only, value not printed |
  | E. a synthetic `import sqlalchemy` appended to a temporary copy of the script | **failed as intended** (copy restored and checked identical to `HEAD`; the repository script was never modified) |

- **Gates (6D.4):** `uv sync --locked`, `ruff check .`, `ruff format --check .` pass; the affected file 48/48; the full
  offline suite with no `TEST_DATABASE_URL` **3056 passed** on two consecutive runs; `pytest -m db` on the verified
  loopback `kavach_test` (asyncpg) **153 passed**. No live AI, hosted database or external service was used.
- **Not re-run in 6D.4** (no application, frontend or script change): `npm ci`, lint, typecheck, 237 unit tests, the
  production build and the 898 browser checks keep their 6D.3 results above.

## Known limitations (unchanged)

Live allowance decrement, full browser reload, Hindi AI complaint, Safari, mobile devices and screen readers not
verified; Hindi copy not reviewed by a native speaker; no authentication (the session id is not access control);
per-process AI limits are not a spending cap; manual cleanup of expired records; no incident list or recovery after a
full reload; `/docs` exposed; Render and Vercel behaviour not verified.

## Recommendation

`testing-branch` at `ffc7a20` plus the F-10 test correction is a **release candidate** for deployment preparation
(Phase 6E). With F-10 fixed, the offline suite passes 3056/3056 in a clean environment with or without
`TEST_DATABASE_URL`, so a CI runner needs no database variable. No deployment and no additional live Gemini verification
was performed in 6D.3 or 6D.4.

Deployment prerequisites (from [release-readiness.md](release-readiness.md)): set `NEXT_PUBLIC_API_BASE_URL` before the
Vercel build and Root Directory `frontend`; exact Vercel origin in `CORS_ORIGINS`; Render start command with
`--host 0.0.0.0 --port $PORT` and one worker; for live mode a Google Cloud budget or quota and an access decision.
