# Phase 3 tasks: Protect and Resolve

Status: Milestones 3.2 (tasks 1 to 3), 3.3 (tasks 4 to 6), 3.4 (tasks 7 to 11) and the offline part of 3.5 (tasks 12 to 14) implemented and checked on 15 December 2026 (migration 0004 verified on the local `kavach_test` database only, never hosted; the live runner has never been run live). Task 15 (manual, developer-run) and the final checkpoint are open. Spec: `requirements.md` (PI-xx) and `design.md`.
Branch `sujal-backend-branch`. Work from `backend/`. The agent never connects to Supabase, runs live AI, reads `.env`, or
commits. Hosted and live steps are the developer's.

## How to use this plan

- Tasks are small and ordered by dependency. Do one task, run its verification, then tick it. Tick a task only when its
  "Done when" is met by evidence.
- Every task keeps `uv run ruff check .`, `uv run ruff format --check .` and `uv run pytest` green. Database work also runs
  `uv run pytest -m db` against the validated disposable loopback `kavach_test` only.
- Optional work (task 16) is separate and never a prerequisite.
- Cut line if time runs short: tasks 14 (demo script and live runner) and the Hindi AI draft are first to simplify. Tasks 1
  to 11 and 13 form the demonstrable MVP.

## Milestone 3.2: Guidance, schemas and deterministic classification

Files: `app/schemas/incident.py`, `app/services/incidents/{classify,facts,guidance,resources,plan}.py`,
`app/core/protection_{resources,guidance}.json`, `app/core/{config,errors,logging}.py`, steering files, tests.
Deliverable: a tested, offline protection plan in English and Hindi. No endpoint yet.

- [x] 1. Schemas, settings, error codes and steering amendments
  - Objective: the typed foundation every later task uses.
  - Depends on: none.
  - Files: `app/schemas/incident.py`, `app/core/config.py`, `app/core/errors.py`, `app/core/logging.py`, `.env.example`, `.kiro/steering/{ai-guidelines,product}.md`, `tests/unit/test_incident_schemas.py`.
  - Requirements: PI-05, PI-06, PI-11.
  - Verification: `uv run pytest tests/unit/test_incident_schemas.py tests/unit/test_config.py tests/unit/test_errors.py`.
  - Done when: invalid requests are rejected with the right reasons, a proposed payment can never become a made payment, and the registry and settings tests pass.
  - [x] 1.1 Apply the minimum steering amendments of design section 19 (two lines in `ai-guidelines.md`, one in `product.md`).
  - [x] 1.2 Add the enums, `CustomerFacts`, `PlanRequest`, `CreateIncidentRequest`, `PatchRequest` (tagged union), `DraftRequest`, the classification, context, plan, timeline and draft-metadata models. `IncidentResponse` and `DraftView` arrive with tasks 9 and 5. `extra="forbid"`, strict money (`MoneyString`), tri-states, date window, list limits, `customer_confirmed` must be true.
  - [x] 1.3 Add the setting `MAX_INCIDENT_DESCRIPTION_CHARS` (`INCIDENT_MAX_AI_DRAFTS` arrives with task 9 and `COMPLAINT_PROMPT_VERSION` with task 4) with `.env.example`, four error codes (`incident_not_found` 404, `incident_closed` 409, `invalid_transition` 409, `draft_limit_reached` 409) and the four log fields.
  - [x] 1.4 Tests: unknown and secret-like fields rejected, amounts as numbers rejected, future and old dates rejected, description normalised and redacted with the `sensitive_value_removed` warning and no echo, list limits, settings validation.

- [x] 2. Official resource registry and verification
  - Objective: every phone number, address and named channel in one verified file.
  - Depends on: 1.
  - Files: `app/core/protection_resources.json`, `app/services/incidents/resources.py`, `tests/unit/test_protection_resources.py`.
  - Requirements: PI-03.
  - Verification: `uv run pytest tests/unit/test_protection_resources.py`.
  - Done when: the registry loads with four verified entries, one `verified_excerpt`, two `pending` and one `superseded` entry, a `pending` entry can never be returned, and the sources and dates match design section 7.
  - [x] 2.1 Write the registry (`cybercrime_portal`, `sanchar_saathi_chakshu`, `sanchar_saathi_trusted_contacts`, `paytm_app_upi_complaint` verified; `rbi_awareness` verified_excerpt; `rbi_cms`, `npci_upi_dispute` pending; `rbi_liability_rules` superseded) and a loader that validates fields and fails fast (unknown verification, missing source, a number on a pending entry).
  - [x] 2.2 Re-open each source (read-only research), update `last_checked`, `verification` and notes, and record anything that changed. Resources that cannot be verified stay `pending`. Invent nothing.
  - [x] 2.3 Tests: only `verified` is returned, a scan finds no phone number or URL outside the registry in any guidance or template string, and the Chakshu scope text says it is not for reporting a financial loss.

- [x] 3. Classification, facts, plan engine and guidance (English and Hindi)
  - Objective: the deterministic protection plan.
  - Depends on: 1, 2.
  - Files: `services/incidents/{classify,facts,guidance,plan}.py`, `app/core/protection_guidance.json`, `tests/unit/test_incident_{classify,facts,plan}.py`.
  - Requirements: PI-02, PI-03, PI-04, PI-05, PI-07, PI-14.
  - Verification: `uv run pytest tests/unit -k incident`.
  - Done when: scenarios A, D, E, F and the Hindi plan produce the plans of design section 10, English and Hindi have identical codes and numbers, and no plan states a loss without a reported payment.
  - [x] 3.1 `classify.py`: the priority table with reason codes. Assessment observations never change the result.
  - [x] 3.2 `facts.py`: reported discrepancy with `compare_amounts` (exact, direction, basis), `missing_information`, and prefill from a stored analysis and assessment with provenance (a proposed amount is never offered as reported).
  - [x] 3.3 `guidance.py` and the catalogue: about 16 actions with `priority`, `basis`, `resource_ids`, `order` (the *when* rules are Python predicates in `plan.py`), English and Hindi text, situation templates, fixed limitation codes. `plan.py`: `build_plan`.
  - [x] 3.4 Tests: one case per classification row, discrepancy cases (over, equal, under, missing), every action reachable, key and placeholder parity en/hi, numbers identical, `official_guidance` cites only non-pending resources, forbidden-claim scan ("safe", "verified", "guaranteed", "refund will") in both languages, Hindi first-draft note.
- [x] Checkpoint 3.2
  - Completed: schemas, resources, classification, discrepancy, plan engine.
  - Verification: `uv sync --locked`, `ruff check`, `ruff format --check`, `uv run pytest`.
  - Proceed when: the twelve offline walkthroughs run and are reviewed (`tests/unit/test_incident_walkthroughs.py`).

## Milestone 3.3: Gemini complaint drafting, validation and fact preservation

Files: `app/ai/{provider,wire,gemini}.py`, `app/ai/mock/provider.py`, `app/ai/prompts/complaint/v1/`,
`app/services/incidents/{draft,draft_templates}.py`, tests. Deliverable: a safe draft generator tested offline with the mock
and a fake Gemini client. No live call.

- [x] 4. Draft contracts, prompt and mock provider
  - Objective: one new AI task behind the existing abstraction.
  - Depends on: 1.
  - Files: `app/ai/provider.py`, `app/ai/wire.py`, `app/ai/prompts/complaint/v1/{system,draft_task}.md`, `app/ai/prompts/loader.py` (a separate loader function), `app/ai/mock/provider.py`, `tests/ai/fakes.py`, `tests/ai/test_draft_contract.py`.
  - Requirements: PI-08, PI-09, PI-13.
  - Verification: `uv run pytest tests/ai`.
  - Done when: the mock returns deterministic, schema-valid narrative in English and Hindi, labelled mock, and every existing provider test still passes.
  - [x] 4.1 Add `DraftInput` (enums and placeholder names only), `ModelDraft` (three bounded strings) and `AIProvider.draft_complaint`. Update test fakes.
  - [x] 4.2 Write the `complaint/v1` prompt files and a loader that validates them separately (the released analysis prompt versions are not edited). The prompt states the output is a draft, not a statement of fact.
  - [x] 4.3 `MockProvider.draft_complaint`: deterministic text per category, draft kind and language, using only allowed placeholders.

- [x] 5. Draft validation, assembly and template mode
  - Objective: Python owns every fact in the draft.
  - Depends on: 3, 4.
  - Files: `services/incidents/draft.py`, `services/incidents/draft_templates.py`, `tests/unit/test_incident_draft.py`.
  - Requirements: PI-08, PI-09, PI-14.
  - Verification: `uv run pytest tests/unit/test_incident_draft.py`.
  - Done when: a model output with any digit, unavailable placeholder, URL, forbidden phrase or wrong script is rejected, assembled drafts contain exactly the stored facts, and English and Hindi drafts carry identical values.
  - [x] 5.1 Validators for `ModelDraft` in `app/ai/draft_validation.py` (the `ai` layer cannot import services): character allow-list, placeholder grammar and per-field rules, approved sentence openers, tense, number, date, currency, claim, legal, organisation and category-gated vocabulary, script, discrepancy consistency.
  - [x] 5.2 `assemble_draft` (subject, summary, details with provenance, discrepancy, requested assistance, evidence checklist, `copy_text` (the customer description is omitted in the MVP), notice, limitations, `generation`, facts digest) and the template-mode catalogue in both languages.
  - [x] 5.3 Tests: values equal the facts, no invented reference, missing facts omit rows and are listed, mock and template labels are truthful, staleness digest, `draft_kind` for a payment not made carries no loss wording.

- [x] 6. Gemini draft task
  - Objective: the real provider implements the new task safely.
  - Depends on: 4, 5.
  - Files: `app/ai/gemini.py`, `tests/ai/test_gemini_draft.py`.
  - Requirements: PI-08, PI-09, PI-13.
  - Verification: `uv run pytest tests/ai/test_gemini_draft.py` (a fake client only).
  - Done when: a fake Gemini client returns valid, invalid, blocked and empty outputs and each maps to the right typed error, and the prompt sent contains no amount, date, name or customer text.
  - [x] 6.1 `GeminiProvider.draft_complaint`: structured output with `ModelDraft`, the same timeout, error mapping and no tools as analysis, validators run in `_parse`.
  - [x] 6.2 Tests with the fake client: schema failure and validator failure become `ProviderOutputInvalid` (one retry then `ai_output_invalid` through the existing budget helper), blocked content is `ai_input_rejected`, and the rendered prompt is asserted to hold only enums and placeholder names.
- [x] Checkpoint 3.3
  - Completed: draft contracts, mock, validators, assembler, templates, Gemini task (fake client).
  - Verification: the standard commands. No live call.
  - Proceed when: drafts for scenarios B and G are reproduced offline in all three modes (template, mock, fake Gemini).

## Milestone 3.4: Persistence, service and APIs

Files: `app/repositories/{incidents,postgres_incidents}.py`, `app/db/models.py`, `alembic/versions/0004_create_incidents.py`,
`app/services/{incident_service,incidents/lifecycle}.py`, `app/api/v1/{protection,incidents,router}.py`, `app/api/deps.py`,
`app/core/{container,logging}.py`, `app/main.py`, `app/maintenance.py`, tests.

- [x] 7. Incident repository contract, in-memory implementation and lifecycle
  - Objective: storage interface with one shared contract suite, and the lifecycle rules.
  - Depends on: 1.
  - Files: `app/repositories/incidents.py`, `services/incidents/lifecycle.py`, `tests/incident_repository_contract.py`, `tests/unit/test_incident_{repository,lifecycle}.py`.
  - Requirements: PI-01, PI-10, PI-12.
  - Verification: `uv run pytest tests/unit -k "incident_repository or incident_lifecycle"`.
  - Done when: the contract passes for memory (session scope, expiry boundary, compare-and-swap, bounded purge, copies) and every lifecycle transition and rejection is tested.
  - [x] 7.1 `IncidentRecord`, the `IncidentRepository` protocol, typed errors (`RevisionConflict`, `ReferenceCollision`) and `InMemoryIncidentRepository` (bounded, logical expiry).
  - [x] 7.2 `lifecycle.py`: transition table, timeline events from the injected clock, closed read-only, revision cap.
  - [x] 7.3 The shared contract suite and the lifecycle tests.

- [x] 8. Migration 0004 and the PostgreSQL repository
  - Objective: one secured table, verified on the disposable local database only.
  - Depends on: 7.
  - Files: `app/db/models.py`, `alembic/versions/0004_create_incidents.py`, `app/repositories/postgres_incidents.py`, `app/maintenance.py`, `tests/unit/test_architecture.py`, `tests/db/test_incident_{migration,repository}.py`.
  - Requirements: PI-12.
  - Verification: `TEST_DATABASE_URL=<local kavach_test> uv run pytest -m db`.
  - Done when: `0003` to `0004` upgrades and downgrades locally, RLS is on, no PUBLIC or client privilege remains (catalogue check, fail-closed verification proven with a predefined role), the contract passes for PostgreSQL, and `purge-expired` removes expired incidents.
  - [x] 8.1 `IncidentRow` and migration `0004` (table, checks, unique reference, expiry index, then the `0003`-style RLS block for this table only: no grants, no `FORCE`, no default-privilege change). The downgrade drops the table. Run only locally.
  - [x] 8.2 `PostgresIncidentRepository`: short sessions, compare-and-swap `UPDATE ... WHERE revision = :expected`, unique-reference violation mapping, sanitised errors.
  - [x] 8.3 `db` tests: migration up and down, schema and constraints, RLS flag, no PUBLIC or client privileges, the shared contract, concurrent updates, restart durability, source expiry independence, purge, no raw data columns.
  - [x] 8.4 Allow-list `postgres_incidents.py` and the new migration in the architecture test, and extend `purge-expired` to incidents.

- [x] 9. IncidentService, wiring, limits and CORS
  - Objective: orchestration with ownership and the AI path.
  - Depends on: 3, 5, 6, 7.
  - Files: `app/services/incident_service.py`, `app/api/deps.py`, `app/core/container.py`, `app/main.py`, `tests/api/test_incidents.py`, `tests/api/test_incidents_gemini.py`.
  - Requirements: PI-01, PI-05, PI-06, PI-08, PI-10, PI-13.
  - Verification: `uv run pytest tests/api/test_incidents.py tests/api/test_incidents_gemini.py tests/api/test_cors.py`. The service is tested through the real HTTP stack with stub and failing repositories (deviation: no separate `test_incident_service.py`).
  - Done when: the service creates, reads, patches and drafts through stub repositories and providers with correct ownership, error mapping and no write before the pure computation.
  - [x] 9.1 `IncidentService`: `plan`, `create` (ownership of analysis and assessment, assessment-belongs-to-analysis, prefill, confirmation, reference generation with collision retry), `get`, `patch` with the lifecycle.
  - [x] 9.2 Draft path: consent check, cap, `template` mode, `ai` mode under `LiveAdmission` and `call_with_budget`, validators, atomic save of draft and timeline, no fallback, `ai_*` errors untouched.
  - [x] 9.3 Wiring: `incident_repository` in `AppContainer` and `create_app` (memory or PostgreSQL, shared engine, closed at shutdown), `get_incident_service`, body-limit patterns for the four new routes, `PATCH` in `ALLOWED_METHODS`.
  - [x] 9.4 Unit tests with stubs: repository failures map to 503, closed and invalid transitions, draft cap, consent, no AI call on get or patch, a source removed early (for example evicted from memory) yields `source_state = removed_early` and `source_available = false`, while a source that expires ends the incident (`incident_not_found`).

- [x] 10. Endpoints and OpenAPI
  - Objective: the five routes, thin.
  - Depends on: 9.
  - Files: `app/api/v1/{protection,incidents,router}.py`, `tests/api/test_openapi.py`.
  - Requirements: PI-11.
  - Verification: `uv run pytest tests/api`.
  - Done when: the five endpoints answer as in design section 10 and the nine existing endpoints are unchanged.
  - [x] 10.1 Routes for plan (200), create (201 and `Location`), get (200), draft (200), patch (200) with `response_model`s and the error responses.
  - [x] 10.2 OpenAPI summaries, descriptions and the "demo only, nothing is submitted" statement, money as strings, language enum, new schemas.
  - [x] 10.3 Compatibility check: the existing path list, schemas and Phase 1 and 2 API tests pass, additive test amendments only.

- [x] 11. API and integration tests
  - Objective: scenarios A to J through HTTP.
  - Depends on: 10.
  - Files: `tests/api/test_incidents.py`, `tests/api/test_protection_plan.py`, `tests/db/test_incident_app_postgres.py`.
  - Requirements: PI-01 to PI-15.
  - Verification: `uv run pytest tests/api -k "incident or protection"` and `-m db`.
  - Done when: every scenario of design section 18 passes and every error code of section 10.1 is reached.
  - [x] 11.1 Scenarios A to G through the API (mock mode): plan, create from an assessment, independent incident, wrong amount (4500.00), wrong recipient, sensitive information, missing information, Hindi plan and draft with identical numbers.
  - [x] 11.2 Ownership, expiry and validation: other-session 404s (identical bodies), expired incident and sources, body limit and CORS `PATCH`, closed incident, invalid transitions, stale draft after `update_facts`.
  - [x] 11.3 AI paths: consent required, cap reached, provider unavailable (scenario J) with the plan still readable and an explicit template retry, no mock fallback in live mode, no AI call on `GET` or `PATCH`, privacy sentinels in logs and bodies.
  - [x] 11.4 `db`: memory and PostgreSQL give identical API bodies, retrieval after an application restart (scenario H), purge of expired incidents.
- [x] Checkpoint 3.4
  - Completed: repositories, migration `0004` (local only), service, five endpoints, scenario tests.
  - Verification: `uv sync --locked`, `ruff check`, `ruff format --check`, `uv run pytest`, and `uv run pytest -m db` on the validated local database.
  - Proceed when: scenarios A to J pass and the developer approves the API shape.

## Milestone 3.5: Consolidated verification, handoff and live verification

- [x] 12. Consolidated verification
  - Objective: cross-cutting rules enforced by tests.
  - Depends on: 11.
  - Files: `tests/unit/test_architecture.py`, `tests/api/test_incident_{contract,privacy,financial_regression}.py` (the existing `test_openapi`, `test_logging_privacy` and `test_contract_consistency` files are unchanged), `tests/db/test_incident_security.py`, and two small test-cleanup fixes for warnings (`tests/conftest.py`, `tests/unit/test_verify_live_journey.py`).
  - Requirements: PI-12, PI-13, PI-15.
  - Verification: `uv run pytest`.
  - Done when: architecture, privacy, OpenAPI and RLS tests cover the new code and pass.
  - [x] 12.1 AST tests: `services/incidents` imports no `app.ai`, FastAPI, SQLAlchemy or httpx; no `float` in incident money paths; only database modules import SQLAlchemy.
  - [x] 12.2 OpenAPI, logging at DEBUG with sentinels, error-envelope and `meta` flag checks for the five endpoints.
  - [x] 12.3 Local security tests: RLS enabled, no PUBLIC privilege, fail-closed migration check, one-transaction upgrade from `0003`.

- [x] 13. Frontend handoff and examples
  - Objective: Developer 2 can build the seven screens from documents alone.
  - Depends on: 12.
  - Files: `docs/incident-api-integration.md`, `docs/frontend-handoff.md`, `scripts/generate_handoff_docs.py`, `docs/examples/incidents/`, `backend/README.md`, `docs/database-setup.md`, `tests/api/test_incident_examples.py`.
  - Requirements: PI-15.
  - Verification: `uv run pytest tests/api/test_incident_examples.py tests/api/test_handoff_examples.py`.
  - Done when: the guide covers screens, navigation, state changes, errors, TypeScript types and examples, and the example files are validated and drift-tested.
  - [x] 13.1 Write `incident-api-integration.md` (screen flow of design section 16, request and response schemas, error table, restart behaviour, honesty rules, Hindi note, TypeScript types and client) and add a pointer in the handoff.
  - [x] 13.2 Extend the generator to capture the ten example payloads of design section 10 plus a template draft and a `PATCH` from the running mock backend, with deterministic identifiers and times.
  - [x] 13.3 Drift and model-validation tests for the examples. Update the README, settings table, database setup (`0004`, hosted steps) and limitations.

- [x] 14. Demonstration script and live runner
  - Objective: a scripted demo and one reusable live check.
  - Depends on: 11.
  - Files: `scripts/demo_incident_journey.py`, `scripts/verify_live_incident_journey.py`, `tests/unit/test_{demo_incident,verify_live_incident}.py`.
  - Requirements: PI-15.
  - Verification: `uv run pytest tests/unit -k incident` and a local mock run of the demo script.
  - Done when: the demo script passes scenarios A to I against a local mock server, and the live runner (dry run by default, loopback only, mock refused, no overwrite, sanitised report) is tested offline with test doubles.
  - [x] 14.1 `demo_incident_journey.py` (mock only, loopback only, English and Hindi, PASS or FAIL per scenario).
  - [x] 14.2 `verify_live_incident_journey.py` following the Phase 2 runner pattern: readiness gate (Gemini live, PostgreSQL), one incident, one explicit AI draft (at most two provider attempts), retrieval, restart verification without any AI call, sanitised report, temporary state file.
  - [x] 14.3 Offline tests for both scripts (refusals, classification of failures, report sanitisation, no analysis or draft call during restart).

- [x] 15. Live verification and Phase 3 completion checklist (manual, authorised)
  - Objective: one consolidated run on the real stack and a closed checklist.
  - Depends on: 13, 14.
  - Files: `docs/phase3-live-integration.md`, `docs/phase3-completion-checklist.md`, `docs/supabase-security-review.md` (section for `0004`).
  - Requirements: PI-12, PI-15, definition of done.
  - Verification: the developer's run, recorded. The agent runs no live step.
  - Done when: migration `0004` is applied on Supabase by the developer, the live draft and restart checks pass or failures are recorded truthfully, and every definition-of-done item has evidence.
  - [x] 15.1 Developer: backup, `alembic upgrade head` (`0003` to `0004`), the read-only post-migration queries for `incidents` (RLS, privileges, constraints), recorded.
    - Recorded 15 December 2026: `docs/supabase-security-review.md` section 21 and `docs/database-setup.md`. Evidence is the developer's run (sanitised preflight and postflight reports, backup manifest) plus developer-reported figures. The backup was not restore-tested.
  - [x] 15.2 Developer: re-check the `verified_excerpt` and `pending` resources against their official pages and update the registry if anything changed.
    - Re-checked 15 December 2026 from public official pages. `rbi_awareness` is now `verified` (full booklet read, no customer-visible change because no guidance action cites it). `rbi_cms` and `npci_upi_dispute` stay `pending` (human-verification page, HTTP 403). `rbi_liability_rules` stays `superseded`. Full record: `docs/protection-resource-review.md`.
  - [x] 15.3 Developer: run the live runner (dry run, live, restart, verify-restart) and record outcomes and limitations. No accuracy claim.
    - First attempt (15 December 2026, complaint prompt v1): AI draft HTTP 502 `ai_output_invalid` (6280 ms). Template draft and the restart check of the saved template incident passed. No live AI complaint generated or persisted. Rejection reason not recorded. Offline follow-up: privacy-safe rejection diagnostics, complaint prompt v2 (opt-in), runner outcomes that separate template and AI persistence. Record: `docs/phase3-live-integration.md`. Second attempt (15 December 2026 UTC, complaint prompt v2): `complete_pass`, HTTP `[201, 200, 200, 200, 200, 404]`, AI draft 30182 ms after one first-attempt `ai_timeout` (23531 ms) and a retry, 26 of 26 checks, restart 13 of 13 with no mutating request, AI draft persistence verified.
  - [x] 15.4 Agent: the requirements traceability, architecture and security review, and the completion checklist (as in Phase 2 task 17).
    - Done 15 December 2026: `docs/phase3-completion-checklist.md`. One closure defect fixed (incident date used the UTC calendar).
- [x] Checkpoint 3.5 (final)
  - Verification: the standard commands, `pytest -m db` locally, and the recorded manual runs.
  - Expected: Phase 3 MVP complete. Stated limitations: synthetic demo, no submission, unverified resources, unreviewed Hindi, privileged backend role.
  - Proceed when: the developer approves Phase 3.
  - **Phase 3 complete for the synthetic hackathon MVP (15 December 2026).** Optional Task 16 deferred.

---

## Optional improvements (P1, deferrable, never prerequisites)

- [ ]* 16. Optional enhancements
  - Depends on: 15.
  - Requirements: PI-16.
  - [ ]* 16.1 Downloadable PDF complaint summary.
  - [ ]* 16.2 Opt-in: send the redacted description to Gemini (second consent, nonce-delimited, untrusted, still validated).
  - [ ]* 16.3 Store the customer's edited draft text.
  - [ ]* 16.4 Verify and enable the `pending` NPCI and Paytm resources.
  - [ ]* 16.5 Additional languages, voice input, advanced incident history.

---

## Summary

| Milestone | Parent tasks | Subtasks | Complexity | Required |
|---|---|---|---|---|
| 3.2 | 1, 2, 3 (+ checkpoint) | 4 + 3 + 4 = 11 | M | P0 |
| 3.3 | 4, 5, 6 (+ checkpoint) | 3 + 3 + 2 = 8 | M | P0 |
| 3.4 | 7, 8, 9, 10, 11 (+ checkpoint) | 3 + 4 + 4 + 3 + 4 = 18 | L | P0 |
| 3.5 | 12, 13, 14, 15 (+ final checkpoint) | 3 + 3 + 3 + 4 = 13 | M (partly manual) | P0 |
| P1 | 16 | 5 | S to M | optional |

Totals: 16 parent tasks (15 required, 1 optional), 4 checkpoints, 55 subtasks (50 required, 5 optional).
Traceability: PI-01 (1, 7, 9, 10), PI-02 (3, 10), PI-03 (2, 3), PI-04 (3), PI-05 (1, 3, 9), PI-06 (1, 9), PI-07 (3),
PI-08 (4, 5, 6, 9, 10), PI-09 (4, 5, 6), PI-10 (7, 9), PI-11 (1, 9, 10, 11), PI-12 (7, 8), PI-13 (5, 6, 9, 12),
PI-14 (3, 5), PI-15 (11, 12, 13, 14, 15), PI-16 (16).
