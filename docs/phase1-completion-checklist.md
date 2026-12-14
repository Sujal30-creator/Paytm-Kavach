# Phase 1 completion checklist (Task 36.1 and 36.2)

Status date: 14 December 2026. Branch `sujal-backend-branch`. Spec: `.kiro/specs/backend-ai-foundation/`.

**Overall: Phase 1 is complete.** Task 36.3 was satisfied by the developer's consolidated live run
on 14 December 2026 (`docs/phase1-live-integration.md`), so Task 36 and Checkpoint 1.8 are closed.
Optional Task 35 is deferred and not implemented. The agent did not execute any live run.

Test results behind this checklist (from `backend/`):

| Run | Command | Result |
|---|---|---|
| Offline suite | `uv run pytest` | **1315 passed**, 52 deselected (42 `db` plus 10 `live_ai`) |
| Local PostgreSQL | `TEST_DATABASE_URL=<local kavach_test> uv run pytest -m db` | **42 passed** (disposable local database only) |
| Lint and format | `uv run ruff check .`, `uv run ruff format --check .` | both pass |
| Lock | `uv sync --locked` | passes |
| Live Gemini text | `PROMPT_VERSION=v2 uv run pytest -m live_ai` (manual, 13 Dec 2026) | 10 of 10 smoke tests passed |
| Live Gemini images | `scripts/evaluate_image_encodings` (manual, 14 Dec 2026) | JPEG 8 of 8, PNG 7 of 8 scenarios passed |
| Supabase Session Pooler | manual, 14 Dec 2026 | migration, restart persistence, session isolation, TLS 1.3, cleanup ran |
| Consolidated live run | manual, 14 Dec 2026 (`docs/phase1-live-integration.md`) | Gemini plus PostgreSQL: text 201, image 201, both retrieved after restart, other session 404 |

## 1. Definition of done (requirements section 17)

| # | Item | Implementation | Verification | Automated tests | Manual evidence | Status | Remaining limitations |
|---|---|---|---|---|---|---|---|
| 1 | All P0 requirements implemented and covered | `app/*`, `alembic/`, `tests/` | `uv run pytest` | 1315 offline tests, 42 `db` tests | none needed | **Met** | Several P0 criteria are covered by tests with fakes, not live calls |
| 2 | `uv sync` builds the environment from `pyproject.toml` and `uv.lock` | `backend/pyproject.toml`, `backend/uv.lock` | `uv sync --locked` | `test_architecture.py::test_there_is_no_independent_requirements_file` | | **Met** | |
| 3 | Starts with only `.env.example` copied and no credentials, with Swagger UI | `app/main.py`, `.env.example` | `cp .env.example .env && uv run uvicorn app.main:create_app --factory` | `test_config.py` (`.env.example` loads and documents every setting), `test_app.py::test_documentation_endpoints_are_available` | Smoke run of mock and memory mode on 14 Dec 2026: `/docs` 200 | **Met** | |
| 4 | `/health` is 200 and readiness reports `mock` and `memory` | `app/api/health.py`, `app/services/readiness.py` | `curl localhost:8000/health`, `curl localhost:8000/api/v1/health/ready` | `test_health.py`, `test_postgres_modes.py::test_readiness_reports_each_mode_truthfully_when_storage_is_up` | smoke run | **Met** | |
| 5 | Text analysis is deterministic for every mock fixture, including 499, Hindi, 500 unambiguous and the ambiguous case | `app/ai/mock/`, `app/services/analysis_service.py`, `extraction_postprocess.py` | `uv run pytest tests/api/test_analysis_text.py tests/ai/test_eval_dataset.py` | `test_analysis_text.py` (each catalogue sample), `test_eval_dataset.py::test_mock_fixture_results_match_the_dataset` | catalogue `docs/mock-fixture-catalogue.md` | **Met** | Mock recognises exact catalogue messages only |
| 6 | Image endpoint accepts JPEG, PNG and WebP and rejects unsupported, corrupt, oversized, animated and over-dimension files | `app/services/image_input.py`, `app/api/v1/analysis.py`, `app/core/middleware.py` | `uv run pytest tests/unit/test_image_input.py tests/api/test_analysis_image.py` | both files, plus `test_error_consistency.py` | live image evaluation `docs/image-encoding-evaluation.md` | **Met** | Image amounts are `not_checkable`. Starlette may spool large uploads to a temporary file |
| 7 | Retrieval returns the record to its owner, 404 to others and after expiry, in both persistence modes | `app/repositories/memory.py`, `postgres.py` | `uv run pytest tests/api/test_retrieval.py`, `-m db` | `repository_contract.py` run for memory and for PostgreSQL, `test_app_postgres.py` | Supabase: same-session 200 after restart, other session 404 | **Met** | Expired rows stay until `purge-expired` |
| 8 | One manual live run of text and image analysis and one PostgreSQL migration succeed, recorded without accuracy claims | `docs/phase1-live-integration.md`, `docs/supabase-verification.md`, `docs/gemini-text-evaluation.md`, `docs/image-encoding-evaluation.md` | Task 36.3 (manual) | | Consolidated live run with Gemini and Supabase PostgreSQL (text, image, restart retrieval), migration `0001 (head)` | **Met** | The migration is earlier evidence from the same project, not a step inside the consolidated run. One text and one image only, no accuracy claim |
| 9 | Each AI failure type returns its mapped error, with no mock fallback, no SDK retry multiplication and no leak | `app/ai/gemini.py`, `app/ai/retry.py`, `app/ai/errors.py` | `uv run pytest tests/ai tests/unit/test_retry.py tests/unit/test_no_fallback.py` | `test_gemini_provider.py`, `test_live_text_fake.py`, `test_live_image_fake.py`, `test_no_fallback.py` | | **Met** | Verified with fake SDK clients. Real provider error shapes may differ |
| 10 | Sensitive-logging, evidence-redaction and prompt-injection tests pass | `app/core/logging.py`, `redaction.py` | `uv run pytest tests/api/test_logging_privacy.py tests/api/test_injection.py tests/unit/test_redaction.py` | the three files plus `test_logging.py` | | **Met** | Redaction is heuristic. Injection resistance of a live model is not guaranteed. Python post-validation is the control |
| 11 | The synthetic dataset exists and matches the mock fixtures | `backend/tests/ai/eval/cases.jsonl` (37 cases), `eval/README.md` | `uv run pytest tests/ai/test_eval_dataset.py` | 110 tests | | **Met** | Never run against a live model. No accuracy figures. Five cases overlap the prompt's worked examples (labelled) |
| 12 | `ruff check`, `ruff format --check` and `pytest` pass | | the three commands | | | **Met** | |
| 13 | Documentation and `.env.example` complete, and a frontend developer can use mock mode from them alone | `backend/README.md`, `docs/frontend-handoff.md`, `docs/mock-fixture-catalogue.md`, `docs/examples/`, `.env.example` | follow `backend/README.md` | `test_handoff_examples.py`, `test_config.py` (`.env.example`) | | **Met** | The frontend developer has not yet worked from the documents alone |
| 14 | Concurrency limit and, for non-local Gemini, the rate limit are in place | `app/core/limits.py`, `app/main.py` | `uv run pytest tests/unit/test_limits.py` | `test_limits.py`, `test_live_text_fake.py` (rate limit, concurrency, release on cancel), `test_config.py` | | **Met** | Process-local, not a spending cap |
| 15 | No future-phase entity, endpoint or dependency was added | see section 3 | `uv run pytest tests/unit/test_architecture.py` | dependency and layer tests | Review in section 3 | **Met** | A permanent "no Phase 2 code" test would fail when Phase 2 starts, so that part is this manual review |

## 2. Milestone tasks that back the checklist

| Milestone | Tasks | Status |
|---|---|---|
| 1.3 to 1.5 | 1 to 21 | complete (Task 20.2 live, 10 of 10) |
| 1.6 screenshots | 22 to 26 | complete (Tasks 25.2 and 25.3 recorded in `docs/image-encoding-evaluation.md`) |
| 1.7 PostgreSQL | 27 to 31 | complete (Task 30.3 recorded in `docs/supabase-verification.md`) |
| 1.8 consolidation | 32, 33, 34, 36.1, 36.2 | complete |
| 1.8 consolidation | 35 (optional) | deferred |
| 1.8 consolidation | 36.3 and Checkpoint 1.8 | complete (`docs/phase1-live-integration.md`) |

## 3. Architecture review against the steering files (Task 36.2)

Reviewed on 14 December 2026 against `.kiro/steering/*.md` and `AGENTS.md`.

| Rule | Result | Evidence |
|---|---|---|
| Modular monolith, one deployable backend | pass | `backend/` only. No frontend, worker or second service |
| `api` is HTTP only, `services` hold rules, `repositories` own the database | pass | `test_architecture.py` (layer direction, no FastAPI in services, SQLAlchemy and asyncpg only in `app/db/*` and `app/repositories/postgres.py`) |
| `ai` does not import services, repositories or API. Vendor SDK only in the Gemini provider | pass | `test_architecture.py::test_only_the_gemini_module_imports_the_google_sdk` |
| The model has no tools and cannot authorise or execute anything | pass | `test_the_model_has_no_tools_or_function_calling_path`. The only side effect of any request is saving a result |
| Money is `Decimal` and never `float` | pass | `test_no_float_annotation_on_a_money_field`, `test_money_handling_modules_never_use_float`, JSONB stores decimal strings (`-m db`) |
| No hardcoded model identifiers, keys or URLs | pass | `test_no_hardcoded_model_identifiers_or_keys_in_application_code`. `.env` is ignored, `.env.example` holds placeholders (`test_the_env_file_is_ignored_and_the_example_holds_no_secret`) |
| No `requirements.txt`. `uv` and a committed lock file | pass | `uv sync --locked`, test above |
| Not-allowed technology (LangChain, LangGraph, Redis, Celery, vector databases, microservices) | pass | `test_pyproject_adds_no_forbidden_dependency`. scikit-learn, pandas, NumPy and OpenAI are also absent |
| Provider SDKs and ML libraries added only when needed | pass | Pillow and python-multipart arrived with screenshots. The deprecated `google-generativeai` is absent |
| No silent fallback (mock for live, memory for PostgreSQL) | pass | `test_no_fallback.py`, `test_postgres_modes.py::test_postgres_mode_never_falls_back_to_memory` |
| Never claim a recipient is verified or a payment is safe | pass | `meta.verification_performed` is always `false`. `test_injection.py::test_no_mock_fixture_claims_that_anything_is_safe_or_verified` |
| Untrusted input is data. Logs carry no message text, images, OTPs, keys or session ids | pass | `test_logging_privacy.py` (DEBUG level, text, image, failure flows), `test_logging.py` |
| API under `/api/v1`, `/health` the one exception, standard error body, snake_case JSON | pass | `test_openapi.py`, `test_error_consistency.py` |
| Alembic migrations run explicitly, never at startup | pass | `alembic/env.py`, `database-setup.md`, no import of Alembic in `app/` (`test_alembic_is_confined_to_the_migration_environment`) |
| Database tests marked, skippable and never destructive outside `kavach_test` on loopback | pass | `tests/db/conftest.py` guard. 42 tests passed locally |
| Do not touch `frontend/`. Do not commit secrets, `.env`, `.venv`, uploads | pass | `frontend/` is an empty directory and nothing was added to it. `git check-ignore` confirms `.env` and `backend/artifacts/` are ignored. No upload is stored |
| Phase 2 and Phase 4 functionality absent | pass (manual) | `app/` has `api`, `services`, `repositories`, `db`, `ai`, `core`, `schemas` only. There is no payment, simulation, comparison, risk-signal, grievance, trusted-contact or anomaly-detection module, table or endpoint. A search of `app/` for those terms finds nothing |

Deviations from the steering text (the design document is the authority for the layout):
- The provider interface is `app/ai/provider.py` and the structured output model is `app/ai/wire.py`
  plus `app/schemas/analysis.py`. The steering files name `app/ai/providers/base` and
  `app/ai/schemas`. No behaviour differs.
- Evaluation scripts live in `backend/scripts/`, which the steering layout does not list.
  They are developer tools, not part of the application.

Unrequested extras that were kept small: the image evaluation runner (Task 25.2) and the
maintenance command (Task 30.1). Optional Task 35 was not started.

## 4. Open limitations carried out of Phase 1
- Rate and concurrency limits are per process and not a spending cap.
- The demo session id is not authentication.
- Image-derived and words-only amounts are never verified. One PNG scenario (`unreadable_obscured`)
  was classified `completed` instead of `insufficient_input` in the live image evaluation.
- Redaction is heuristic. Prompt-injection resistance of a live model is not guaranteed.
- JPEG q90 re-encoding is lossy. The comparison used eight synthetic scenarios, one run each.
- The dataset has no accuracy results, and five of its 37 cases overlap the prompt's worked
  examples (labelled in `cases.jsonl`).
- Expired rows are purged by a manual command with no scheduler.
- TLS to the database encrypts but does not verify the server certificate. Supabase Data API
  exposure and Row Level Security were not checked. Direct connections and transaction pooling are
  untested.
- The Render start command is documented but not tried on a Render service.
- The consolidated live run was one text and one image. It shows the integration works, not how well
  the model reads. No real-world fraud accuracy and no verified merchant identity exist.

## 5. Findings that affect Phase 2

Concrete, in order of importance. None needs a redesign.

1. **Commit and merge first.** Milestones 1.6 to 1.8 are uncommitted on `sujal-backend-branch`, on top
   of a clean 1.5 commit. Commit, then follow the steering flow (`testing-branch`, then `main`)
   before Phase 2 files appear in the same working tree.
2. **Customer confirmation has no home yet.** Image amounts are `not_checkable`, and Phase 2 must let
   the customer confirm or correct them. The stored `AnalysisResult` is immutable and expires after
   24 hours. A confirmation therefore needs its own record (migration `0002`, new table, keyed by
   the session key and the analysis id). Decide in the Phase 2 spec whether a confirmation outlives
   the analysis (the retention rule in `ANALYSIS_RETENTION_HOURS` applies only to analyses).
3. **Comparison inputs are already deterministic and typed.** `requested_amount`, the per-amount
   roles, `currency` and `amount_ambiguity` are decimal-safe, so comparison can live in
   `app/services/` as pure code. Rule to carry over: compare only a `grounded` text amount or a
   customer-confirmed image amount, and treat `amount_ambiguity: true` as "no single expected
   amount".
4. **The recipient is never verified.** Only `claimed_recipient` exists. Phase 2 must keep the word
   "unconfirmed" unless a deterministic check against trusted synthetic data says otherwise. That
   needs a small synthetic data source. Do not use model output for it.
5. **Verify Supabase exposure before adding tables.** Row Level Security and the Data API for
   `analysis_records` were not verified. Check them before simulated balances or payments are
   stored there.
6. **Tests that will need a deliberate update.** `test_pyproject_adds_no_forbidden_dependency`
   rejects scikit-learn, pandas and NumPy until Phase 4. The OpenAPI endpoint test is a superset
   check and the error-table test allows new codes, so Phase 2 endpoints and codes will not break
   them.
7. **Rate limits cover AI calls only.** That fits Phase 2, where payment endpoints make no AI call.
   If the explanation step of a payment warning uses Gemini, it must go through the same
   `LiveAdmission` and retry path.
8. **Evaluation caution.** Do not describe the current dataset as an accuracy benchmark. Add
   non-overlapping cases for Phase 2 comparison scenarios before measuring anything.
