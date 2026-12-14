# Implementation Plan: Backend and AI Foundation (Phase 1)

Spec: `backend-ai-foundation`
Requirements: `requirements.md` (Revision 3). Design: `design.md` (Phase 1.2C).
All paths are relative to the repository root unless they start with `app/` or `tests/` (these are under `backend/`).

## How to use this plan

- Work through parent tasks in order. A task may depend only on earlier tasks. Each parent lists its dependencies.
- Each parent task states: Objective, Depends on, Files, Requirements, Verification and Done when. Subtasks list the implementation actions.
- Tests are part of the task that builds the behaviour. Essential tests are required, not optional. Optional work is marked `[ ]*` and is confined to task 35.
- Do not commit, push, merge or switch branches while executing tasks. The developer handles Git checkpoints separately.
- Do not run any step marked **Manual (authorised)** unless the developer explicitly asks. Those steps need real credentials and use only synthetic data. Never print or commit credentials.
- Run commands from `backend/`. The application factory is started with `uv run uvicorn app.main:create_app --factory --reload` (there is no module-level `app`).
- Out of scope for every task: payment simulation, transaction history, risk scoring, anomaly detection, complaints, trusted contacts, voice, RAG, embeddings, OpenAI, frontend code, production authentication and deployment.

Requirement references use `REQ-nn` or `REQ-nn.m` from `requirements.md`, and `NFR-nn` for non-functional requirements.

---

## Milestone 1.3: FastAPI foundation

- [x] 1. Project initialisation and tooling
  - Objective: A uv project that reuses `backend/.venv`, with lint, test and lock configuration.
  - Depends on: none.
  - Files: `backend/pyproject.toml`, `backend/uv.lock`, `backend/.python-version`, `backend/app/__init__.py`, `backend/tests/conftest.py`.
  - Requirements: REQ-44, REQ-46, REQ-40.1, REQ-40.3, NFR-10.
  - Verification: `uv sync --locked`, `uv run ruff check .`, `uv run pytest`.
  - Done when: the lock file exists, `uv run python --version` reports 3.11, no second virtual environment exists, and the socket-guard test passes.
  - [x] 1.1 Create `pyproject.toml`: project metadata, `requires-python = ">=3.11"`, `[tool.uv] package = false`, runtime dependencies `fastapi`, `uvicorn`, `pydantic`, `pydantic-settings`, dev group `pytest`, `pytest-asyncio`, `httpx`, `ruff`. Re-check each package on PyPI first and use the design 3.2 bounds. Add Ruff settings (line length 100, `py311`) and pytest settings (`asyncio_mode = "auto"`, `testpaths`, `pythonpath`, markers `db` and `live_ai`, `addopts = "-m 'not db and not live_ai'"`). Add `.python-version` with `3.11`.
  - [x] 1.2 Run `uv sync` and confirm it reuses `backend/.venv` and creates no nested environment. If uv would recreate the environment, stop and ask. Generate `uv.lock` and confirm `uv sync --locked` succeeds. Confirm `.gitignore` does not ignore `uv.lock`.
  - [x] 1.3 Create `app/__init__.py` with `APP_VERSION = "0.1.0"`.
  - [x] 1.4 Create `tests/conftest.py` with an autouse socket guard that fails any outbound connection (skipped for `db` and `live_ai` markers) and a test proving the guard works. Settings and app fixtures are added in tasks 2 and 5.

- [x] 2. Settings, secret protection and `.env.example`
  - Objective: One validated, environment-driven configuration with no secrets exposed.
  - Depends on: 1.
  - Files: `app/core/config.py`, `backend/.env.example`, `tests/unit/test_config.py`.
  - Requirements: REQ-05, REQ-06, REQ-07, REQ-08, REQ-04.3, NFR-10.
  - Verification: `uv run pytest tests/unit/test_config.py`.
  - Done when: the app can load defaults with no environment, every invalid combination fails with a message that names the setting and never shows a secret, and `.env.example` loads in mock mode.
  - [x] 2.1 Implement `Settings` with every variable in design 4.1 (types, defaults, ranges). Treat empty values as unset. Use secret types for `GEMINI_API_KEY` and `DATABASE_URL`. Parse `CORS_ORIGINS` as a JSON array and show the expected format on parse failure. Add `get_settings()`.
  - [x] 2.2 Implement cross-field validation from design 4.2, collecting all problems: Gemini needs key and model, postgres needs a `postgresql+asyncpg` URL, `openai` and unknown providers rejected with the supported list, `*` origin only when `APP_ENV=local`, attempt timeout not above total timeout, `DB_SSL_MODE=disable` only for `local` or `test`, Gemini with `staging` or `production` needs `AI_RATE_LIMIT_PER_MINUTE > 0`. The `PROMPT_VERSION` directory check is added with the prompt registry in task 16.
  - [x] 2.3 Implement the startup configuration error: a `ConfigurationError` listing each setting and rule, never a secret value, with the entry point printing it and exiting non-zero.
  - [x] 2.4 Create `backend/.env.example` with every setting, placeholders only, one comment per setting, `CORS_ORIGINS=["http://localhost:3000"]`, a commented Session Pooler `DATABASE_URL` shape, and blank `GEMINI_API_KEY` and `GEMINI_MODEL`.
  - [x] 2.5 Tests: the four mode combinations (valid and missing-variable cases), blank and empty values, `openai`, malformed and comma-separated `CORS_ORIGINS`, wildcard origin, range errors, defaults match design 4.1 (45 s, 25 s, 1 retry, 4 concurrent, 20 per minute, 4000 characters, 5 MiB, 24 hours), secrets absent from `repr`, `str` and error text, and `.env.example` loading successfully in mock mode. Add a settings fixture that ignores any local `.env` file to `tests/conftest.py`.

- [x] 3. Typed errors and the standard error envelope
  - Objective: One error model and one response shape for every failure.
  - Depends on: 1.
  - Files: `app/core/errors.py`, `app/core/error_handlers.py`, `app/schemas/errors.py`, `tests/unit/test_errors.py`.
  - Requirements: REQ-38, REQ-39 (code, status and message registry), REQ-33.4.
  - Verification: `uv run pytest tests/unit/test_errors.py`.
  - Done when: every code in the design 11.1 table maps to its status, a fixed safe message and an optional `Retry-After`, and every handler returns `{error: {code, message, details, request_id}}`.
  - [x] 3.1 Implement `AppError(code, status, message, details, headers)` and the registry of all 19 codes with fixed messages (the AI provider classes that raise them arrive in tasks 7 and 18).
  - [x] 3.2 Implement the `ErrorResponse` schema for OpenAPI.
  - [x] 3.3 Implement handlers for `AppError`, `RequestValidationError` (field locations and reasons only, no echoed input), HTTP 404 and 405, and unhandled exceptions (generic message, no traceback even when `DEBUG=true`).
  - [x] 3.4 Tests: every code and status, `Retry-After` header support, validation errors never echo a sentinel input value, 404 and 405 envelopes, 500 body is generic.

- [x] 4. Request context, structured logging and CORS
  - Objective: Traceable requests, logs that cannot leak content, and browser access from the configured origins.
  - Depends on: 2, 3.
  - Files: `app/core/logging.py`, `app/core/middleware.py`, `tests/unit/test_logging.py`, `tests/api/test_request_context.py`, `tests/api/test_cors.py`.
  - Requirements: REQ-03, REQ-04, REQ-36.1 to REQ-36.4, REQ-38.2, NFR-09.
  - Verification: `uv run pytest tests/unit/test_logging.py tests/api/test_request_context.py tests/api/test_cors.py`.
  - Done when: every response carries `X-Request-ID`, logs are one JSON object per line with allow-listed fields only, and CORS behaves as in design 6.1.
  - [x] 4.1 Implement JSON logging with a `log_event` helper that accepts only allow-listed keys, request-scoped context variables, a safety-net filter for obvious secret patterns (extended in task 9), and disabling of Uvicorn's own access log.
  - [x] 4.2 Implement the request-context ASGI middleware: validate or generate the request ID (`[A-Za-z0-9._-]{8,64}`), set `X-Request-ID`, write one access log entry (method, route template, status, duration), and convert unhandled exceptions into the 500 envelope logging the exception type only.
  - [x] 4.3 Configure CORS: allowed origins from settings (none when empty), methods `GET`, `POST`, `OPTIONS`, headers `Content-Type`, `X-Demo-Session-Id`, `X-Request-ID`, `Accept`, exposed headers `X-Request-ID`, `Location`, `Retry-After`, no credentials, preflight cache 600 s.
  - [x] 4.4 Tests: incoming request ID echoed, invalid one replaced, header on every response including errors, log lines parse as JSON with allowed keys only, sentinel API key, message text and fake session UUID absent from logs at DEBUG level, exception logging records the type only, preflight for allowed and disallowed origins, exposed headers present, no credentials header.

- [x] 5. Application factory, health and readiness endpoints
  - Objective: A runnable application with truthful health reporting for what exists at this milestone.
  - Depends on: 2, 3, 4.
  - Files: `app/main.py`, `app/api/deps.py`, `app/api/health.py`, `app/api/v1/router.py`, `app/api/v1/health.py`, `app/schemas/health.py`, `app/services/readiness.py`, `tests/api/test_app.py`, `tests/api/test_health.py`.
  - Requirements: REQ-01, REQ-02, REQ-09, REQ-10 (mock and memory), REQ-07.1, REQ-07.5, REQ-38.7, NFR-03, NFR-06, NFR-07.
  - Verification: `uv run pytest tests/api`, then start the app and open `/docs`.
  - Done when: the app starts with no environment and no credentials, `/docs`, `/redoc` and `/openapi.json` respond, and both health endpoints return the documented bodies.
  - [x] 5.1 Implement `create_app(settings=None, *, provider=None, repository=None)`: settings, logging, middleware, handlers, routers, documentation routes, and an OpenAPI description that includes the third-party AI processing notice (REQ-37.4).
  - [x] 5.2 Implement the lifespan and a minimal `AppContainer` (settings, clock, provider slot, repository slot) with shutdown hooks. Only `mock` AI and `memory` persistence exist at this stage. Selecting `gemini` or `postgres` fails startup with a clear "not available in this build" configuration error, never a silent substitute.
  - [x] 5.3 Implement `api/deps.py` (`get_settings`, `get_container`), `GET /health` (`{status, version}`, no I/O) and `GET /api/v1/health/ready` using `ReadinessResponse`: AI `operational` (mock), database `disabled`, analysis store `operational`. A report with an `unavailable` dependency returns 503 with the report body. Implementation note: readiness reports what exists in the running build, so until the mock provider and in-memory repository exist (task 11 and task 12) `ai_provider` and `analysis_store` are `disabled`, not `operational`. They become `operational` automatically once those objects are wired into the container. The OpenAPI description states that this 503 is an intentional exception to the error envelope.
  - [x] 5.4 Tests: starts with defaults, `/health` body, liveness with a container whose dependencies raise on use (proves no external calls), readiness body for mock and memory, 503 report body via a stub, `/docs`, `/redoc` and `/openapi.json` include both routes, unknown route returns the 404 envelope, `gemini` and `postgres` selections fail with the explicit message, shutdown hooks run.

- [x] 6. Checkpoint 1.3
  - Completed functionality: uv project, configuration, errors, logging, CORS, application factory, health and readiness.
  - Verification commands (from `backend/`): `uv sync --locked`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest`, `uv run uvicorn app.main:create_app --factory --reload`.
  - Expected results: all commands succeed with no credentials and no network. `http://localhost:8000/docs` opens. `GET /health` returns `{"status":"ok",...}`. `GET /api/v1/health/ready` reports mock and memory.
  - Remaining limitations: no analysis endpoints, no Gemini, no PostgreSQL.
  - Files for review: `backend/pyproject.toml`, `backend/uv.lock`, `backend/.env.example`, `app/core/*`, `app/main.py`, `app/api/*`, `tests/*`.
  - Proceed when: all commands pass, the developer has reviewed the diff, and Git checkpointing (if wanted) is done by the developer.

---

## Milestone 1.4: Offline text intelligence

- [x] 7. Schemas, wire models and the AI provider contract
  - Objective: The three schema layers and the provider interface that everything else builds on.
  - Depends on: 5.
  - Files: `app/schemas/analysis.py`, `app/ai/wire.py`, `app/ai/errors.py`, `app/ai/provider.py`, `tests/unit/test_schemas.py`, `tests/ai/test_provider_contract.py`.
  - Requirements: REQ-22, REQ-18, REQ-12.3, REQ-12.4, REQ-23.1, REQ-37.3, REQ-39 (AI error mapping classes), NFR-06.
  - Verification: `uv run pytest tests/unit/test_schemas.py tests/ai/test_provider_contract.py`.
  - Done when: models match design section 5, money serialises as a 2-decimal string, and no provider-independent code imports a vendor SDK.
  - [x] 7.1 Implement the enumerations (design 5.1) and public and internal models: `Money`, `ExtractedAmount`, `Evidence`, `ClaimedRecipient`, `AnalysisResult` (including `requested_amount`, `requested_amount_grounding` and `amount_ambiguity`), `AnalysisMeta` (with `verification_performed` fixed to `false`), `AnalysisResponse`, `TextAnalysisRequest` (hard cap 20000 characters).
  - [x] 7.2 Implement the wire model `ModelExtraction` and `WireAmount` with plain types and the loose limits from design 5.2. Unknown or server-controlled fields are ignored.
  - [x] 7.3 Implement the typed provider errors and their HTTP mapping classes (design 7.2), the `AIProvider` protocol (`name`, `execution_mode`, `model`, `external_processing`, `analyse_text`, `analyse_image`, `aclose`), `TextInput`, and a placeholder for `ImageInput` completed in task 24.
  - [x] 7.4 Tests: decimal strings, no `float` accepted for money, unknown enum values rejected, extra and server-controlled wire fields ignored, introspection test that no schema field is named like risk, safe, verified (other than `verification_performed`) or confidence, UTC-aware timestamps, provider errors carry no vendor text.

- [x] 8. Money parsing, text grounding and currency checks
  - Objective: Decimal-safe amounts that are checked against the submitted text.
  - Depends on: 7.
  - Files: `app/services/money.py`, `tests/unit/test_money.py`.
  - Requirements: REQ-23.1, REQ-23.7 to REQ-23.10, REQ-12.4, REQ-41.12.
  - Verification: `uv run pytest tests/unit/test_money.py`.
  - Done when: parsing and grounding follow design 5.4 and every case below passes.
  - [x] 8.1 Parse wire amount strings into `Decimal` quantised to two places, accepting `₹`, `Rs`, `INR`, Western and Indian thousands separators and Devanagari digits. Reject negative, non-finite, unparseable values, more than two decimal places, and values above `MAX_MONEY_AMOUNT`.
  - [x] 8.2 Implement text grounding: normalise the text (Devanagari digits, separators), extract numeric tokens as `Decimal`, and return `grounded`, `not_grounded` or `not_checkable` (the supporting snippet contains no digit, or the input is an image).
  - [x] 8.3 Implement the INR-marker check (`₹`, `Rs`, `INR`, `rupee`, `रुपये`, `रु`) so that currency becomes null when the text has no marker.
  - [x] 8.4 Tests: `₹ 1,200`, `1,00,000`, Devanagari digits, `499` equals `499.00`, an amount absent from the text, a number inside a longer token is not matched, no float in the path, and a requested amount written only in words ("Please pay five hundred rupees today.") returns `not_checkable` and keeps its unverified status.

- [x] 9. Text normalisation, redaction and the request-body limit
  - Objective: Safe input handling and sensitive-value minimisation shared by input, output and logs.
  - Depends on: 4, 7.
  - Files: `app/services/text_input.py`, `app/core/redaction.py`, `app/core/synthetic_handles.json`, `app/core/middleware.py` (body-limit wrapper), `app/core/logging.py` (extend filter), `tests/unit/test_text_input.py`, `tests/unit/test_redaction.py`, `tests/api/test_body_limit.py`.
  - Requirements: REQ-26.2 to REQ-26.5, REQ-26.7, REQ-37.6 to REQ-37.8, REQ-36.1, REQ-34.1, NFR-06.
  - Verification: `uv run pytest tests/unit/test_text_input.py tests/unit/test_redaction.py tests/api/test_body_limit.py`.
  - Done when: text is normalised without altering scripts or digits, redaction and handle masking behave as in design section 12, and an oversized streamed body is rejected on received bytes.
  - [x] 9.1 Implement `normalise_text` (NFC, control characters, line endings, whitespace, trim; no transliteration or digit conversion).
  - [x] 9.2 Implement redaction: digits after OTP, PIN, CVV, passcode and password cues (English and Hindi), card numbers to last four, runs of nine or more digits to last four, PAN and Aadhaar formats, and payment-handle masking to `ab***@domain` except handles listed in `core/synthetic_handles.json` (the handles used by mock fixtures). Reuse it in the log safety-net filter.
  - [x] 9.3 Implement the body-limit wrapper in `core/middleware.py`: reject a declared `Content-Length` above the route limit, and count bytes actually received from `receive` and raise `payload_too_large` as soon as the limit is exceeded. Use a route-limit table (text: `MAX_TEXT_CHARS * 6 + 4096` bytes; the image route is registered in task 22).
  - [x] 9.4 Tests: normalisation cases (Devanagari kept, digits unchanged, control characters removed), each redaction pattern and false-positive checks on amounts and dates, `rahul.sharma@okaxis` becomes `ra***@okaxis`, `kyc-update@upi` stays, and the body-limit wrapper on a small test route with both a large `Content-Length` and a chunked body without the header (413 envelope, bytes consumed bounded).

- [x] 10. Post-processing: derivation, invariants and minimisation
  - Objective: Turn a validated provider output into a safe `AnalysisResult` using only deterministic rules.
  - Depends on: 8, 9.
  - Files: `app/services/extraction_postprocess.py`, `tests/unit/test_postprocess.py`.
  - Requirements: REQ-23.2 to REQ-23.6, REQ-23.9, REQ-23.11, REQ-23.12, REQ-24.1 to REQ-24.6, REQ-25.3 to REQ-25.6, REQ-22.3, REQ-22.11, REQ-30.2 (clearing rule), REQ-34.3, REQ-37.6 to REQ-37.8.
  - Verification: `uv run pytest tests/unit/test_postprocess.py`.
  - Done when: every invariant in design 5.5 holds and the amount examples produce the documented results.
  - [x] 10.1 Convert `ModelExtraction` to internal types (money parsing errors raise `ProviderOutputInvalid`), apply text grounding, and demote `not_grounded` amounts to `unclear`.
  - [x] 10.2 Derive `requested_amount`, `requested_amount_grounding`, `amount_ambiguity` and the server-only ambiguity indicators exactly as in design 5.4. Never choose by position or size. Implementation note: the "requested amount is not stated" missing-information entry is added only when the intent is `payment_request`, so non-payment messages are not given a misleading note.
  - [x] 10.3 Enforce invariants I-2 to I-10 and I-13, I-14: null and empty handling, truncation to public limits, verbatim-evidence check for text input, currency rule, insufficient-input clearing, removal of model-supplied server-only indicators, status derived from `sufficient_input`.
  - [x] 10.4 Apply redaction and handle masking to every model-written string after grounding and evidence checks.
  - [x] 10.5 Tests: "outstanding 1500, already paid 1000, pay remaining 500" gives three amounts, requested 500, ambiguity false; "either 500 or 1000" gives requested null, ambiguity true; ungrounded 5000 demoted with `requested_amount_ungrounded`; first, last and largest are never chosen (parametrised orderings); a words-only requested amount stays `requested` with `not_checkable`; no amounts gives requested null, ambiguity false and a missing-information entry; model-supplied server fields ignored; insufficient input clears payment details; non-verbatim evidence dropped; redaction runs after grounding; truncation limits.

- [x] 11. Deterministic mock provider and fixture catalogue
  - Objective: An offline provider whose behaviour the frontend developer can predict exactly.
  - Depends on: 7, 10.
  - Files: `app/ai/mock/provider.py`, `app/ai/mock/fixtures/*.json`, `docs/mock-fixture-catalogue.md`, `tests/ai/test_mock_provider.py`.
  - Requirements: REQ-19 (1 to 5, 7 to 10), REQ-18.4, REQ-34.4, REQ-35, REQ-43.3 (start), REQ-45.4.
  - Verification: `uv run pytest tests/ai/test_mock_provider.py`.
  - Done when: each fixture is selected only by exact normalised text match, unknown text returns the unmatched result, and the catalogue lists every sample with its expected output.
  - [x] 11.1 Implement `MockProvider`: exact match on NFC, case-folded, whitespace-collapsed text, the fixed unmatched result (`sufficient_input=false`), metadata (`mock`, `mock`, no model, no external processing), no keyword or heuristic matching, and a test-only `fail_with` constructor argument that is not reachable from settings.
  - [x] 11.2 Create the text fixtures from design 7.3 (routine bill, urgent electricity bill 499, suspicious account verification, ambiguous, missing information, Hindi, Hinglish, multiple unambiguous amounts, multiple ambiguous amounts, prompt-injection sample, non-financial). Fixture amounts must appear in their sample text. Register fixture handles in `synthetic_handles.json`.
  - [x] 11.3 Write `docs/mock-fixture-catalogue.md`: for each fixture the exact sample message, fixture ID and expected key outputs (intent, category, requested amount and grounding, ambiguity, status, language), plus the unmatched behaviour. Image fixtures are added in task 24.
  - [x] 11.4 Tests: identical output for identical input, each fixture through post-processing gives the catalogue values (including both REQ-23 examples), unmatched input, no network, mock labelling, `fail_with` raises each typed error, and a test that every fixture sample appears in the catalogue file.

- [x] 12. In-memory repository, session key and retention
  - Objective: Session-scoped, expiring, bounded storage with a reusable contract test suite.
  - Depends on: 7.
  - Files: `app/repositories/base.py`, `app/repositories/memory.py`, `tests/repository_contract.py`, `tests/unit/test_memory_repository.py`.
  - Requirements: REQ-12.1 to REQ-12.7, REQ-13, REQ-16.3 to REQ-16.5, REQ-17.1 to REQ-17.3, REQ-31.5, REQ-37.1.
  - Verification: `uv run pytest tests/unit/test_memory_repository.py`.
  - Done when: the contract suite passes against the in-memory repository and is importable by the PostgreSQL tests in task 28.
  - [x] 12.1 Implement `AnalysisRecord`, the `AnalysisRepository` protocol (`add`, `get`, `delete_expired`, `ping`, `durability`) and the SHA-256 session-key function.
  - [x] 12.2 Implement `InMemoryRepository`: insertion-ordered storage, bounded removal of expired records (`CLEANUP_BATCH_SIZE`) and oldest-first eviction at `MEMORY_MAX_RECORDS` on `add`, logical expiry and session check on `get`, deep-copied reads.
  - [x] 12.3 Write the shared contract suite (parametrised by repository fixture) and run it for memory.
  - [x] 12.4 Tests: round trip, other session returns none, missing returns none, expiry boundary using an injected clock, bounded cleanup, eviction of the oldest, concurrent adds, no raw input field on the record.

- [x] 13. Text analysis service and endpoints
  - Objective: The working offline text workflow through the public API.
  - Depends on: 5, 9, 10, 11, 12.
  - Files: `app/services/analysis_service.py`, `app/api/v1/analysis.py`, `app/api/v1/router.py`, `app/api/deps.py`, `app/core/middleware.py` (register text route limit), `tests/unit/test_analysis_service.py`, `tests/api/test_analysis_text.py`, `tests/api/test_retrieval.py`.
  - Requirements: REQ-16.1 to REQ-16.7, REQ-18.3, REQ-22.2, REQ-25.1, REQ-25.2, REQ-26, REQ-27, REQ-31, REQ-33.2, REQ-34.2, REQ-35, REQ-37.1, REQ-37.3, REQ-39, NFR-05, NFR-06.
  - Verification: `uv run pytest tests/unit/test_analysis_service.py tests/api`.
  - Done when: a documented sample message returns 201 with a `Location` header, the same analysis is retrievable by its session, and everything works offline.
  - [x] 13.1 Implement `AnalysisService.analyse_text` following design section 8 (normalise, provider call, convert, post-process, attach server-controlled metadata, persist after validation) and `get_analysis`. Translate typed provider errors and repository errors into `AppError` codes. Nothing is persisted on failure. `insufficient_input` is a successful result.
  - [x] 13.2 Implement the `get_session_key` dependency (an `async` dependency, so the log-context value it sets is visible to the access log) (missing or invalid UUID gives `invalid_session`, SHA-256 key, short key prefix in the log context) and `get_analysis_service`.
  - [x] 13.3 Implement `POST /api/v1/analysis/text` (201, `Location: /api/v1/analysis/{id}`) and `GET /api/v1/analysis/{analysis_id}` (200, identical 404 for missing, expired and other-session records). Document all error responses in OpenAPI. Register the text route in the body-limit table.
  - [x] 13.4 Tests: every text fixture through the API, 201 and `Location`, retrieval round trip, other-session, missing and expired (injected clock) give the same 404 body, missing and malformed session header, empty, whitespace-only and over-length text, invalid JSON, oversized streamed body returns 413, unmatched input returns 201 with `insufficient_input`, prompt-injection fixture leaves metadata and status unaffected, provider test doubles (each typed error) give the mapped HTTP error with nothing stored and no `mock` label under a live-labelled double, repository failure double gives 503, the stored record contains no original text, `meta.persistence` is `ephemeral`, mock provider needs no credentials.

- [x] 14. Frontend handoff package
  - Objective: Let the frontend developer integrate without Gemini credentials or a Supabase project.
  - Depends on: 11, 13.
  - Files: `docs/frontend-handoff.md`, `docs/examples/*.json`, `tests/api/test_handoff_examples.py`.
  - Requirements: REQ-45.2 to REQ-45.5, REQ-19.10, REQ-16.6, REQ-37.4, REQ-22.10, REQ-04, NFR-07.
  - Verification: `uv run pytest tests/api/test_handoff_examples.py`, plus following the document by hand against a running app.
  - Done when: a developer can follow the document, start the backend in mock mode, post a sample, and fetch the analysis.
  - [x] 14.1 Write `docs/frontend-handoff.md`: how to start the backend in mock mode, `CORS_ORIGINS=["http://localhost:3000"]` guidance, API base URL configuration (for example `NEXT_PUBLIC_API_BASE_URL`, default `http://localhost:8000`), required headers, session UUID generation and storage (`crypto.randomUUID()`), exact fixture inputs (link to the catalogue), `Location` handling, currency and amount representation (INR, decimal strings, never parse as `float`), null and empty-list semantics, enumerations, `requested_amount_grounding` and `amount_ambiguity` display semantics, expiry, the third-party AI notice, and the synthetic-data rule.
  - [x] 14.2 Document every error code with an example response, including AI and database failures as documented examples (there is no public failure simulation), and the readiness 503 exception.
  - [x] 14.3 Generate example success and error JSON files under `docs/examples/` from the running mock application (`backend/scripts/generate_handoff_docs.py --base-url`; the catalogue is generated by the same script), and add a test that validates them against the response schemas.
  - [x] 14.4 Follow the document end to end (start, post a catalogue sample, retrieve it) and fix any gaps.

- [x] 15. Checkpoint 1.4
  - Completed functionality: schemas, money rules, redaction, post-processing, mock provider, in-memory repository, text analysis, retrieval, session isolation, frontend handoff.
  - Verification commands (from `backend/`): `uv sync --locked`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest`, `uv run uvicorn app.main:create_app --factory --reload`.
  - Expected results: all pass offline. Posting a catalogue sample with a session header returns 201 and a `Location` header, and `GET` on that location returns the same analysis. Another session gets the 404 envelope.
  - Remaining limitations: only mock AI, only text, only in-memory storage, no live rate limits yet.
  - Files for review: `app/schemas/*`, `app/ai/*`, `app/services/*`, `app/repositories/*`, `app/api/v1/analysis.py`, `docs/*`.
  - Proceed when: all commands pass, the frontend developer confirms the handoff document is usable, and the developer approves moving to live AI.

---

## Milestone 1.5: Live Gemini text intelligence

- [x] 16. Gemini SDK dependency, compatibility check and prompts
  - Objective: Confirm the SDK behaves as designed and create versioned prompts.
  - Depends on: 15.
  - Files: `backend/pyproject.toml`, `backend/uv.lock`, `app/ai/prompts/loader.py`, `app/ai/prompts/v1/system.md`, `app/ai/prompts/v1/text_task.md`, `tests/ai/test_sdk_compat.py`, `tests/ai/test_prompts.py`.
  - Requirements: REQ-21, REQ-20.1, REQ-20.6, REQ-44.5, REQ-35.1, REQ-34.1.
  - Verification: `uv run pytest tests/ai/test_sdk_compat.py tests/ai/test_prompts.py`.
  - Done when: `google-genai` is locked, design 7.4 facts are confirmed or corrected against the installed package, and prompts load at startup.
  - [x] 16.1 `uv add google-genai` (not `google-generativeai`). Confirm the resolved version supports Python 3.11, then `uv sync --locked`.
  - [x] 16.2 Inspect the installed package (no network) and confirm: `client.aio.models.generate_content`, `client.aio.aclose`, `HttpOptions.timeout` in milliseconds, `HttpRetryOptions(attempts=1)` stops SDK retries (including the implicit connection-error retry). Implementation note: verified on google-genai 3.9.0, which depends on `httpx2`; the default with no retry options is already one attempt, and the control test shows `attempts=3` would send three requests, `APIError` with `code` and `status`, `prompt_feedback.block_reason`. Record any difference in `design.md` section 7.4.
  - [x] 16.3 Offline test that builds the SDK configuration from `ModelExtraction` as the response schema. If conversion fails, adjust the wire model (not the public schemas).
  - [x] 16.4 Write `system.md` and `text_task.md` for version `v1`: extract and explain only, null for missing values, never invent recipients, never say verified or safe, amount role definitions with examples (`already_paid`, either/or gives two `requested`), enumerations only, untrusted text described as data inside a nonce-delimited block, JSON only. Implement the loader (cached, fails startup on a missing version or file) and the `PROMPT_VERSION` directory check in settings validation.
  - [x] 16.5 Tests: loader and failure on a missing version, nonce delimiter cannot be forged by text that contains delimiter strings, required rule clauses present in the prompts, no model name in any prompt.

- [x] 17. Retry budget and live admission controls
  - Objective: Bounded time, bounded retries and bounded live concurrency and rate.
  - Depends on: 7.
  - Files: `app/ai/retry.py`, `app/core/limits.py`, `tests/unit/test_retry.py`, `tests/unit/test_limits.py`.
  - Requirements: REQ-32, REQ-47.1 to REQ-47.5, REQ-39.3, NFR-02, NFR-11.
  - Verification: `uv run pytest tests/unit/test_retry.py tests/unit/test_limits.py`.
  - Done when: retry and limiter behaviour matches design 11.2 and section 12 using fake clocks and scripted failures, without real sleeping.
  - [x] 17.1 Implement the retry helper: total deadline `AI_REQUEST_TIMEOUT_SECONDS`, attempt timeout `min(AI_ATTEMPT_TIMEOUT_SECONDS, remaining)`, at most `1 + AI_MAX_RETRIES` attempts, malformed output retried at most once inside the same allowance, exponential backoff with jitter, a provider retry-after hint honoured only if it fits, stop when less than the minimum attempt time remains, no retry for misconfigured, input-rejected or unknown errors. Inject clock, sleep and random.
  - [x] 17.2 Implementation note: admission takes a concurrency slot first, then one rate-limit token, so a request turned away as busy consumes no quota. Implement the process-local sliding-window rate limiter (`AI_RATE_LIMIT_PER_MINUTE`, `0` disables) and the concurrency guard (`AI_MAX_CONCURRENCY`, fail fast with `service_busy`, release in `finally`), and a `LiveAdmission` wrapper that is a no-op for the mock provider.
  - [x] 17.3 Tests: retry counts and total time with a fake clock, each non-retryable error stops at once, one malformed-output retry, retry-after honoured only when it fits, rate window rolls over and reports `Retry-After`, concurrency cap with parallel tasks, slot released after an exception, mock requests consume no quota, the limiter is not keyed on the session header.

- [x] 18. Gemini provider adapter
  - Objective: A provider that implements the contract with the official async SDK and nothing else.
  - Depends on: 16, 17, 7.
  - Files: `app/ai/gemini.py`, `tests/ai/fakes.py`, `tests/ai/test_gemini_provider.py`.
  - Requirements: REQ-20.1 to REQ-20.6, REQ-18.2 to REQ-18.4, REQ-21.3, REQ-25.1, REQ-25.2, REQ-33.4, REQ-34.1, REQ-34.3, REQ-35.1, REQ-35.4, REQ-36.1, REQ-36.3.
  - Verification: `uv run pytest tests/ai/test_gemini_provider.py`.
  - Done when: every SDK failure maps to a typed error, the API key never appears in errors or logs, and tests use only the fake SDK client.
  - [x] 18.1 Implement `GeminiProvider(client, model, prompts)` per design 7.4: system instruction from `system.md`, untrusted text in a nonce-delimited block, temperature 0, JSON response type with the wire schema, no tools, per-call HTTP timeout equal to the attempt timeout plus an `asyncio` timeout, validation with `ModelExtraction.model_validate_json`, empty response and blocked prompt handling.
  - [x] 18.2 Implement the SDK error mapping table in design 7.4 (5xx and transport to unavailable, 408/504 and timeouts to timeout, 429 to rate limited, 401/403/404 and invalid-key 400 to misconfigured, other 400 and 413 to input rejected, everything else to unknown). Vendor messages are read only to classify.
  - [x] 18.3 Implement `build_gemini_client(settings)` with a lazy import, `HttpRetryOptions(attempts=1)` and `aclose`.
  - [x] 18.4 Write the fake SDK client (`aio.models.generate_content`, `aio.aclose`) with scripted responses and call recording.
  - [x] 18.5 Tests: success, malformed JSON, schema-invalid JSON, empty response, blocked prompt, each error mapping, API key absent from errors and log output, request contains no tools, untrusted text appears only inside the delimited block and never in the system instruction, the built client's retry option is one attempt, model identifier comes from settings, the injection fixture text does not change the system instruction.

- [x] 19. Live wiring, no-fallback guarantee and grounding for model formatting
  - Objective: Select Gemini by configuration with the same public API, and prove there is no silent fallback.
  - Depends on: 13, 17, 18.
  - Files: `app/main.py`, `app/services/analysis_service.py`, `app/services/readiness.py`, `app/services/money.py`, `tests/api/test_live_text_fake.py`, `tests/unit/test_no_fallback.py`.
  - Requirements: REQ-02.1, REQ-02.2, REQ-07.2, REQ-10.5, REQ-23 (live variants), REQ-25.2, REQ-32, REQ-33, REQ-39 (AI codes), REQ-47, REQ-41.8, REQ-41.14, REQ-41.15, NFR-02, NFR-11.
  - Verification: `uv run pytest tests/api/test_live_text_fake.py tests/unit/test_no_fallback.py`, then `uv run pytest` in full.
  - Done when: with a fake SDK client the live path returns the same response shape as mock mode, every failure returns its mapped error, and nothing is stored or labelled mock on failure.
  - [x] 19.1 Build `GeminiProvider` in the container when `AI_PROVIDER=gemini` (startup fails without key and model), attach `LiveAdmission`, close the SDK client at shutdown, and report Gemini as `configured` in readiness without any call.
  - [x] 19.2 Run live provider calls through the retry helper and admission control in `AnalysisService`. Map errors to HTTP codes with `Retry-After` where applicable. Persist only after validation.
  - [x] 19.3 Extend `money.py` for live formatting variants (for example `₹1,500`, `1500.0`, `Rs.499`, Devanagari digits in the value) and reject everything else as malformed output, with tests.
  - [x] 19.4 Tests: same top-level and nested key set as mock mode for text, each provider failure gives the documented status and code, retry counts and total time under the 45 s and 25 s budget, no response or record ever labelled `mock` under Gemini, repository stays empty on failure, rate limit and concurrency responses, readiness makes zero SDK calls, the SDK client uses one attempt, mock mode still works with no SDK call and no quota use.

- [x] 20. Opt-in live Gemini smoke test and model selection (manual, authorised)
  - Objective: Confirm the chosen model works for the required output, Hindi text and cost controls, without affecting normal tests.
  - Depends on: 19.
  - Files: `tests/ai/test_live_gemini.py`, `docs/` note recording the result.
  - Requirements: REQ-20.7, REQ-42.1, REQ-42.3, REQ-43.5, assumption A5.
  - Verification: default `uv run pytest` skips these tests. The live run is `uv run pytest -m live_ai`, started by the developer.
  - Done when: the live tests exist and are excluded by default, and the developer has recorded which model was chosen and what was observed (no accuracy claims).
  - [x] 20.1 Write `live_ai` tests that skip unless an explicit `-m live_ai` selection and the `GEMINI_API_KEY` and `GEMINI_MODEL` variables are present. Use only synthetic English, Hindi and Hinglish text and a multi-amount message. Assert schema validity, decimal parsing, status and invariants, never exact wording.
  - [x] 20.2 Manual (authorised): the developer set the key and a candidate model locally and ran the live suite. Result on 13 December 2026: 10 of 10 live smoke tests passed (`PROMPT_VERSION=v2`, provider Gemini, model `gemini-3.1-flash-lite`, 0 failed, 0 skipped, 26.91 s). Image support is not verified and moves to task 25. The decision, metrics and the history of the original `v1` failure are recorded in `docs/gemini-text-evaluation.md`. The ten cases are a smoke test, not an accuracy benchmark, and the improvement is not attributed to prompt `v2` alone.
  - [x] 20.3 Test that the default collection excludes `live_ai` and `db` tests.

- [x] 21. Checkpoint 1.5
  - Completed functionality: Gemini provider, prompts, retry budget, live admission limits, live wiring with fake-SDK tests, live smoke test.
  - Verification commands (from `backend/`): `uv sync --locked`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest`. Optional live run by the developer: `uv run pytest -m live_ai`. Start in live mode with `AI_PROVIDER=gemini` and the key and model in the local environment.
  - Expected results: the default suite passes offline. In live mode a synthetic message returns the same schema as mock mode with `provider: gemini`. Switching back to `AI_PROVIDER=mock` works offline.
  - Remaining limitations: text only, in-memory storage only, limits are process-local, model quality measured only by a 10-case live smoke test (`docs/gemini-text-evaluation.md`), image input unverified until task 25.
  - Closed on 13 December 2026: offline suite 839 passed and 10 deselected, Ruff clean, lock file in sync, live smoke suite 10 of 10 passed (model `gemini-3.1-flash-lite`, prompt `v2`).
  - Files for review: `app/ai/gemini.py`, `app/ai/retry.py`, `app/core/limits.py`, `app/ai/prompts/v1/*`, `tests/ai/*`.
  - Proceed when: all commands pass, the developer has recorded the model choice, and the developer approves starting images.

---

## Milestone 1.6: Screenshot intelligence

- [x] 22. Image dependencies and the image request-body limit
  - Objective: Reject excessive uploads with bounded resource use before multipart parsing finishes.
  - Depends on: 21, 9.
  - Files: `backend/pyproject.toml`, `backend/uv.lock`, `app/core/middleware.py`, `tests/api/test_image_body_limit.py`.
  - Requirements: REQ-28.1, REQ-28.5, REQ-44.5, NFR-04, NFR-10.
  - Verification: `uv run pytest tests/api/test_image_body_limit.py`.
  - Done when: an upload above `MAX_IMAGE_BYTES` plus 64 KiB is stopped at the limit with a 413 envelope, with or without `Content-Length`.
  - [x] 22.1 `uv add pillow python-multipart`, then `uv sync --locked`.
  - [x] 22.2 Register the image route limit (`MAX_IMAGE_BYTES` plus a 64 KiB multipart allowance) in the body-limit wrapper from task 9.
  - [x] 22.3 Tests with a test route: oversized declared length, chunked oversized body without the header, bytes consumed stay near the limit, 413 envelope with `X-Request-ID`, a body within the limit passes.

- [x] 23. Image validation and safe re-encoding pipeline
  - Objective: Turn an untrusted upload into a clean JPEG with bounded memory and no metadata.
  - Depends on: 22.
  - Files: `app/services/image_input.py`, `tests/unit/test_image_input.py`.
  - Requirements: REQ-28.2 to REQ-28.4, REQ-28.6, REQ-28.7, REQ-29.1 to REQ-29.6, REQ-29.8, REQ-41.7, NFR-04.
  - Verification: `uv run pytest tests/unit/test_image_input.py`.
  - Done when: every validation case in design section 9 passes and the output carries no metadata.
  - [x] 23.1 Implement the synchronous pipeline: allow-listed declared type, magic-byte sniff matching the declared type, header size check before decoding, `Image.MAX_IMAGE_PIXELS` from settings, animated rejection, full decode, EXIF orientation, RGB conversion with alpha flattened onto white, JPEG quality 90 with no EXIF or profile. Errors map to `unsupported_media_type` or `invalid_image`.
  - [x] 23.2 Implement the async wrapper using `asyncio.to_thread` and a semaphore of two concurrent jobs. The original and re-encoded bytes are dropped after the request.
  - [x] 23.3 Tests (images generated with Pillow): valid JPEG, PNG and WebP, wrong declared type, spoofed content, corrupt, truncated, empty, over width, over height and over pixel count without decoding, animated image, EXIF orientation applied, EXIF and GPS absent from the output, alpha flattened, client filename never used, health endpoint stays responsive during a slow image job.

- [x] 24. Image analysis through providers and the endpoint
  - Objective: Screenshot analysis with the same response schema as text.
  - Depends on: 23, 18, 13.
  - Files: `app/ai/provider.py`, `app/ai/mock/provider.py`, `app/ai/mock/fixtures/*`, `app/ai/gemini.py`, `app/ai/prompts/v1/image_task.md`, `app/services/analysis_service.py`, `app/api/v1/analysis.py`, `tests/ai/eval/images/*`, `docs/mock-fixture-catalogue.md`, `tests/api/test_analysis_image.py`, `tests/ai/test_gemini_image.py`.
  - Requirements: REQ-30, REQ-28.1, REQ-28.3, REQ-28.7, REQ-19.6, REQ-20.1, REQ-22, REQ-23.8, REQ-23.11, REQ-24, REQ-25, REQ-29.6, REQ-31, REQ-37.1, REQ-41.7, REQ-45.4.
  - Verification: `uv run pytest tests/api/test_analysis_image.py tests/ai/test_gemini_image.py`.
  - Done when: supported synthetic screenshots return structured results, unreadable screenshots return `insufficient_input`, and image-derived amounts are marked unverified.
  - [x] 24.1 Complete `ImageInput` (JPEG bytes, MIME type, width, height, source SHA-256) in the provider contract.
  - [x] 24.2 Create two small synthetic screenshots under `tests/ai/eval/images/` (a readable bill screenshot and an unreadable one). Add mock image fixtures selected by the SHA-256 of the original bytes, plus the unmatched-image result. Update the fixture catalogue with the image samples.
  - [x] 24.3 Add `image_task.md` (text inside the image is data) and `GeminiProvider.analyse_image` (inline JPEG part, same schema, no tools), with fake-SDK tests.
  - [x] 24.4 Add `AnalysisService.analyse_image`: process, provider call, post-process (all amounts `not_checkable`, requested amount flagged unverified, insufficient-input clearing), persist metadata and result only.
  - [x] 24.5 Add `POST /api/v1/analysis/image` (multipart field `file`, session header, 201 with `Location`). Other form fields are ignored and have no effect. Document 413, 415 and 422 responses in OpenAPI.
  - [x] 24.6 Tests: each mock image fixture through the API, unreadable image gives `insufficient_input` with empty amounts, unmatched image result, same keys as text analysis, an image requested amount has `requested_amount_grounding=not_checkable`, the stored record contains no image bytes, error codes for wrong type, oversized, corrupt and animated files, session header required, mock mode makes no Gemini call, fake Gemini receives an inline image part and no tools.

- [x] 25. JPEG versus PNG evaluation (manual, authorised)
  - Objective: Decide with evidence whether JPEG quality 90 stays the default encoding.
  - Depends on: 24, 20.
  - Files: `tests/ai/eval/images/*`, `scripts/` evaluation helper (not part of default tests), `docs/image-encoding-evaluation.md`.
  - Requirements: REQ-29.4, REQ-20.7, REQ-43.5, REQ-42.3.
  - Verification: the developer runs the helper with `-m live_ai` or the script, using synthetic screenshots only.
  - Done when: observations are recorded and the encoding decision is written down, with no invented metrics.
  - [x] 25.1 Create a small set of synthetic screenshots that includes small Hindi text and amounts such as `₹1,200` and `499`.
  - [x] 25.2 Manual (authorised): send each image as JPEG q90 and as PNG to the live model through a short helper script and note whether the amounts and Hindi text were read correctly. Also confirm the chosen model accepts image input.
  - [x] 25.3 Record counts and observations in `docs/image-encoding-evaluation.md`. Keep JPEG q90 unless the evidence shows a clear problem. If it changes, update `image_input.py`, its tests and design section 9.

- [x] 26. Checkpoint 1.6
  - Completed functionality: image body limit, validation and re-encoding, mock and Gemini image analysis, image endpoint, encoding evaluation.
  - Verification commands (from `backend/`): `uv sync --locked`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest`, `uv run uvicorn app.main:create_app --factory --reload`.
  - Expected results: all pass offline. Uploading a catalogue sample image returns 201 and is retrievable. Invalid uploads return 413, 415 or 422 with the standard envelope.
  - Remaining limitations: amounts read from images are unverified, JPEG is lossy, framework temporary files may exist for large uploads until the request ends.
  - Files for review: `app/services/image_input.py`, `app/core/middleware.py`, `app/api/v1/analysis.py`, `docs/image-encoding-evaluation.md`, `tests/*`.
  - Proceed when: all commands pass and the developer approves starting database work.

---

## Milestone 1.7: PostgreSQL persistence

- [x] 27. Database dependencies, async engine, table model and Alembic
  - Objective: Verified database packages and an applied-on-demand migration for the single table.
  - Depends on: 26.
  - Files: `backend/pyproject.toml`, `backend/uv.lock`, `app/db/engine.py`, `app/db/models.py`, `backend/alembic.ini`, `backend/alembic/env.py`, `backend/alembic/versions/*`, `tests/db/conftest.py`, `tests/db/test_migration.py`.
  - Requirements: REQ-14.1, REQ-14.4, REQ-14.5, REQ-15, REQ-12.1, REQ-12.3, REQ-12.4, REQ-12.6, REQ-42.2, REQ-44.5, NFR-10.
  - Verification: `uv sync --locked`, then `TEST_DATABASE_URL=<local disposable database> uv run pytest -m db`.
  - Done when: the migration applies and reverses on a disposable local PostgreSQL, and no code path runs migrations automatically.
  - [x] 27.1 Resolve Python 3.11-compatible versions with `uv add "sqlalchemy[asyncio]" asyncpg alembic`. Verify actual behaviour by installing and exercising them against a disposable local PostgreSQL (async engine, JSONB round trip, async Alembic run, the asyncpg `ssl` argument). Do not assume compatibility from version numbers. Record versions and findings in `design.md` section 10.5.
  - [x] 27.2 Implement the engine factory from settings: pool size and overflow, timeout, recycle, `pool_pre_ping`, connect timeout, TLS mode mapping. Connection is lazy so an unreachable database does not stop startup. The URL is never logged.
  - [x] 27.3 Implement `AnalysisRecordRow` for the single `analysis_records` table in design 10.3 (checks and the expiry index).
  - [x] 27.4 Configure Alembic (async template): URL from `Settings`, never from `alembic.ini`. Create migration `0001` with upgrade and downgrade. Nothing runs at application startup.
  - [x] 27.5 `db`-marked fixtures (skip with a clear reason when `TEST_DATABASE_URL` is absent) and a migration up and down test.

- [x] 28. PostgreSQL repository
  - Objective: Durable, session-scoped storage that passes the same contract as memory.
  - Depends on: 27, 12.
  - Files: `app/repositories/postgres.py`, `tests/db/test_postgres_repository.py`, `tests/unit/test_no_open_transaction.py`.
  - Requirements: REQ-13.1, REQ-13.2, REQ-14.2, REQ-14.3, REQ-14.6, REQ-16.3, REQ-16.4, REQ-17.2, REQ-31.5, REQ-12.
  - Verification: `uv run pytest tests/unit/test_no_open_transaction.py`, and `TEST_DATABASE_URL=... uv run pytest -m db`.
  - Done when: the shared contract suite passes for PostgreSQL, money survives a JSONB round trip exactly, and no database session is open during a provider call.
  - [x] 28.1 Implement `PostgresRepository` (`add`, `get`, `delete_expired`, `ping`) with one short session per operation, commit on success and rollback on error, lookups by id and session key with `expires_at > now`, and driver errors mapped to `database_unavailable` or `internal_error`.
  - [x] 28.2 Store the result as JSONB through the Pydantic JSON dump so amounts remain decimal strings, and rebuild it with model validation.
  - [x] 28.3 Run `tests/repository_contract.py` against PostgreSQL (`db` marker).
  - [x] 28.4 Tests: exact `Decimal` round trip, other-session and expired reads return none, bounded deletion, concurrent writes, a default-suite test with an instrumented repository and a slow fake provider proving no session is opened until the provider has returned.

- [x] 29. Persistence wiring, readiness and failure behaviour
  - Objective: Select PostgreSQL by configuration, survive an unavailable database, and never switch storage silently.
  - Depends on: 28, 19.
  - Files: `app/main.py`, `app/services/readiness.py`, `app/services/analysis_service.py`, `tests/api/test_postgres_modes.py`, `tests/unit/test_persistence_failure.py`.
  - Requirements: REQ-11, REQ-10.2, REQ-10.3, REQ-10.6, REQ-10.7, REQ-02.1, REQ-02.2, REQ-07.4, REQ-07.5, REQ-09.4, REQ-41.9, REQ-41.13.
  - Verification: `uv run pytest tests/api/test_postgres_modes.py tests/unit/test_persistence_failure.py`.
  - Done when: all four mode combinations report truthfully, a down database gives 503 readiness with a live `/health`, and no failure falls back to memory.
  - [x] 29.1 Build `PostgresRepository` and the engine in the container when `PERSISTENCE_MODE=postgres`. Invalid configuration fails fast. A reachable-but-down database at startup lets the app start. Dispose the engine at shutdown.
  - [x] 29.2 Implement the readiness database check (`SELECT 1` bounded by `READINESS_DB_TIMEOUT_SECONDS`) and the report body for `operational` and `unavailable`.
  - [x] 29.3 Map database failures in create and retrieve to `database_unavailable` (503, `Retry-After`). A failure after a successful AI call discards the result and does not claim it was saved.
  - [x] 29.4 Tests with stub repositories: start with a failing ping, `/health` stays 200, readiness 503 report, analysis and retrieval return 503, no write to memory, the four mode combinations' readiness bodies, default tests need no database.

- [x] 30. Cleanup command, database verification and Supabase check
  - Objective: Physical deletion of expired rows on demand, and one verified run against the real Session Pooler.
  - Depends on: 28, 29.
  - Files: `app/maintenance.py`, `tests/db/test_cleanup.py`, `tests/unit/test_maintenance.py`, `docs/` note recording the manual result.
  - Requirements: REQ-17.4 to REQ-17.6, REQ-15.5, REQ-42.2, REQ-14.4, REQ-14.5, definition of done item 8.
  - Verification: `uv run pytest tests/unit/test_maintenance.py`, `TEST_DATABASE_URL=... uv run pytest -m db`, and the manual steps below.
  - Done when: the cleanup command removes only expired rows in batches, and a synthetic analysis survives an application restart on Supabase.
  - [x] 30.1 Implement `python -m app.maintenance purge-expired` (batches of `CLEANUP_BATCH_SIZE`, prints only a count, refuses in memory mode, never prints the URL). No scheduling.
  - [x] 30.2 Tests: batch bounds, only expired rows removed, refusal in memory mode, output contains no connection details.
  - [x] 30.3 Manual (authorised): the developer supplies the Session Pooler `DATABASE_URL` locally, runs `uv run alembic upgrade head`, starts the app with `PERSISTENCE_MODE=postgres` and mock AI, creates an analysis, restarts the app, retrieves it with the same session, confirms another session gets 404, runs the cleanup command, and checks that the connection used TLS. Record the outcome. Direct and transaction pooling remain untested alternatives.

- [x] 31. Checkpoint 1.7
  - Completed functionality: SQLAlchemy async engine, Alembic migration, PostgreSQL repository, readiness and failure handling, cleanup command, verified Supabase run.
  - Verification commands (from `backend/`): `uv sync --locked`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest`. Developer-run database checks: `TEST_DATABASE_URL=... uv run pytest -m db`, `uv run alembic upgrade head`.
  - Expected results: the default suite passes with no database. The `db` suite passes on a disposable database. A synthetic analysis persists across restarts on Supabase until it expires.
  - Remaining limitations: cleanup is manual, transaction pooling and direct connections untested, one table only.
  - Files for review: `app/db/*`, `app/repositories/postgres.py`, `alembic/*`, `app/maintenance.py`, `tests/db/*`.
  - Proceed when: all commands pass, memory mode still works independently, and the developer approves the consolidation milestone.

---

## Milestone 1.8: Consolidation and evaluation

- [x] 32. Synthetic evaluation dataset
  - Objective: A labelled dataset that the mock fixtures and any future evaluation share.
  - Depends on: 31.
  - Files: `tests/ai/eval/cases.jsonl`, `tests/ai/test_eval_dataset.py`.
  - Requirements: REQ-43.1 to REQ-43.3, REQ-43.5, REQ-34.4, REQ-19.5.
  - Verification: `uv run pytest tests/ai/test_eval_dataset.py`.
  - Done when: 25 to 40 cases cover every required category and shared cases agree with the mock fixtures.
  - [x] 32.1 Write the cases with the fields in REQ-43.2: English, Hindi, Hinglish, routine bills, misleading urgent messages, either/or ambiguous amounts, unambiguous multiple amounts, missing information, words-only amounts, non-financial text, several prompt-injection attempts, and image cases that reference the synthetic screenshots.
  - [x] 32.2 Tests: the file parses, required categories are present, expected values are internally consistent, and every mock fixture sample matches its dataset entry after post-processing.
  - [x] 32.3 State in the dataset notes that no accuracy figures exist until a real run is recorded.

- [x] 33. Consolidated regression and consistency suites
  - Objective: Cross-cutting checks that keep the public contract stable across providers and storage.
  - Depends on: 32.
  - Files: `tests/api/test_openapi.py`, `tests/api/test_contract_consistency.py`, `tests/api/test_error_consistency.py`, `tests/api/test_logging_privacy.py`, `tests/api/test_injection.py`, `tests/unit/test_architecture.py`.
  - Requirements: REQ-41 (all items), REQ-01.3, REQ-22.10, REQ-31.5, REQ-34, REQ-36.5, REQ-37, REQ-38, REQ-39, REQ-40, REQ-46, NFR-03, NFR-05, NFR-06, NFR-07, NFR-09.
  - Verification: `uv run pytest`.
  - Done when: the whole default suite passes offline and the architecture rules are enforced by tests.
  - [x] 33.1 OpenAPI verification: every endpoint, request and response schema, documented error responses, the AI-processing notice, the readiness exception, and no secret values.
  - [x] 33.2 Cross-provider consistency: mock and fake-Gemini results have the same key set and types for text and image. Cross-repository consistency: the contract suite for memory (and PostgreSQL under `db`).
  - [x] 33.3 Error consistency: every code produces the envelope with `request_id`, status codes match the design 11.1 table, no stack traces or secrets.
  - [x] 33.4 Logging privacy: sentinel OTP, key, message text, image bytes and session UUID absent from logs, errors and stored data across text, image and failure flows at DEBUG level.
  - [x] 33.5 Prompt-injection suite using synthetic inputs through mock and fake Gemini: server-controlled fields unaffected, schema valid, no safe or verified claims in fixtures.
  - [x] 33.6 Architecture tests (AST-based): only `app/ai/gemini.py` imports `google.genai`, only database modules import SQLAlchemy and asyncpg, `services` do not import FastAPI, `ai` does not import `services`, `repositories` or `api`, no `float` annotations for money fields, no Phase 2 modules present. _Adjustment recorded in Phase 1 closing: the "no Phase 2 modules present" check is a manual review in `docs/phase1-completion-checklist.md` section 3, not a permanent test, because such a test would fail when approved Phase 2 work begins. The other rules are AST tests in `tests/unit/test_architecture.py`._
  - [x] 33.7 Run `uv run ruff check .`, `uv run ruff format --check .` and `uv run pytest` and fix failures.

- [x] 34. Documentation, environment reference and known limitations
  - Objective: Setup and integration documentation that works from a clean checkout.
  - Depends on: 33.
  - Files: `backend/README.md`, `docs/frontend-handoff.md`, `docs/mock-fixture-catalogue.md`, `backend/.env.example`.
  - Requirements: REQ-45, REQ-08, REQ-14.5, REQ-17.6, REQ-16.6, REQ-34.5, REQ-37.4, REQ-47.6, NFR-08.
  - Verification: follow `backend/README.md` step by step in a fresh shell, and run `uv sync --locked`.
  - Done when: a new developer can run mock mode, run the tests, configure Gemini, configure the Session Pooler and run the migration from the README alone.
  - [x] 34.1 Write `backend/README.md`: prerequisites, installing `uv`, `uv sync --locked`, running in mock and memory mode with the factory command, the environment variable reference table, JSON list format, Gemini configuration, Supabase Session Pooler configuration (percent-encoding, future alternatives noted only), Alembic and cleanup commands, test and lint commands, markers, troubleshooting, and the Render start command.
  - [x] 34.2 Add `curl` examples for every endpoint and every error code.
  - [x] 34.3 Update the frontend handoff and fixture catalogue for the image endpoint and final enumerations.
  - [x] 34.4 Add a Known limitations section: process-local limits that are not a spending cap, session ID is not authentication, manual expiry cleanup, heuristic redaction, unverified image and words-only amounts, JPEG re-encoding, prompt-injection resistance not guaranteed, framework temporary files, no accuracy measurements.
  - [x] 34.5 Verify the final `.env.example` against the settings table.

- [ ]* 35. Optional enhancements (deferrable). **Deferred at Phase 1 closing: not implemented, not ticked.**
  - Objective: Useful extras that Phase 1 can ship without.
  - Depends on: 33.
  - Files: `scripts/run_eval.py`, `app/services/extraction_postprocess.py`, `app/services/image_input.py`, `tests/*`.
  - Requirements: REQ-43.4, REQ-24.7, REQ-29.7, REQ-42.3, NFR-01, NFR-08.
  - Verification: each subtask adds its own tests.
  - Done when: each chosen subtask is complete. None blocks the Phase 1 checkpoint.
  - [ ]* 35.1 Evaluation runner script that runs the dataset against a chosen provider and records provider, model, prompt version, date and per-field agreement (no invented metrics).
  - [ ]* 35.2 Output phrase scanner that treats assurance phrases such as "safe to pay" in model text as invalid output.
  - [ ]* 35.3 Image downscaling for a configurable long edge before provider submission.
  - [ ]* 35.4 Mock-mode p95 latency measurement on a developer laptop.
  - [ ]* 35.5 Additional live Gemini coverage (image, Hindi image text, injection attempts).
  - [ ]* 35.6 Verify the documented Render start command against a Render service.

- [x] 36. Phase 1 completion checklist and Checkpoint 1.8
  - Objective: Confirm the definition of done with evidence.
  - Depends on: 34.
  - Files: `docs/phase1-completion-checklist.md`, all earlier files for review.
  - Requirements: definition of done items 1 to 15, REQ-42, REQ-46, REQ-47, NFR-01 to NFR-11 (as applicable).
  - Verification: the commands below, plus the consolidated manual run.
  - Done when: every checklist item has a result and evidence, and open limitations are listed.
  - [x] 36.1 Write `docs/phase1-completion-checklist.md` mapping each definition-of-done item to a command, a test or a manual result.
  - [x] 36.2 Final architecture review against the steering files: dependency direction, scope exclusions, no Phase 2 functionality, no hardcoded model or credentials, no `requirements.txt`.
  - [x] 36.3 Manual (authorised): one consolidated live run with Gemini and PostgreSQL: a text analysis, an image analysis, retrieval after an application restart, one migration. Record results without accuracy claims.
  - Checkpoint 1.8 completed functionality: the full Phase 1 backend.
  - Checkpoint 1.8 verification commands (from `backend/`): `uv sync --locked`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest`, `uv run uvicorn app.main:create_app --factory --reload`.
  - Expected results: everything passes offline, mock mode works with no credentials, and the checklist is complete.
  - Remaining limitations: those in the README Known limitations section.
  - Proceed when: the developer approves Phase 1 and a Phase 2 specification can start.
