# Implementation Plan: Contextual Payment Verification (Phase 2)

Spec: `contextual-payment-verification`. Requirements: `requirements.md` (PV-01 to PV-18). Design:
`design.md`. Paths start under `backend/` unless they begin with `docs/` or `.kiro/`.

## How to use this plan
- Work in order. Each parent task lists its dependencies. Tests are part of the task that builds the
  behaviour. `[ ]*` marks optional P1 work (task 18 and the cut-line subtasks).
- Do not commit, push, merge or switch branches. The developer handles Git.
- Steps marked **Manual (authorised)** need the developer. Never connect to Supabase, run a migration on a
  remote database, call Gemini or read `.env` unless the developer explicitly asks.
- Run commands from `backend/`. Destructive database tests run only on the disposable local `kavach_test`
  database through `TEST_DATABASE_URL` (see `docs/database-setup.md`).
- Out of scope: real payments, balances, history, anomaly detection, complaints, trusted contacts, voice,
  new AI calls, new dependencies, frontend code.
- Milestone 2.1 is this specification (done when it is approved).

---
## Milestone 2.2: Payment schemas, deterministic comparison and assessment engine
Dependencies: Phase 1 complete. Files: `app/schemas/payment.py`, `app/core/config.py`,
`app/core/errors.py`, `app/services/payments/{compare,context,assess,templates}.py`, `.env.example`,
`tests/unit/test_payment_*.py`. Deliverables: pure, fully tested functions that turn an analysis, an
optional confirmation and a proposed payment into signals, an outcome and a warning. No API, no database.
Acceptance: scenarios A, B, D, E, G, H (amount part) give the expected outcomes from stored mock analyses
in unit tests. Verify: `uv run pytest tests/unit -k payment`, `uv run ruff check .`. Complexity: M.

> Milestone 2.2 completed. Implementation names differ slightly from the task text: the engine entry point is
> `assess_payment(...)`, the recipient input is `RecipientView`, `find_related_amounts(amounts, proposed=...,
> proposed_currency=...)` takes keyword arguments, and illustrative error examples plus a short error table in
> `docs/frontend-handoff.md` were added for the five new codes because existing tests require every registry
> code to be documented. Existing tests amended additively: `test_errors.py`, `test_error_consistency.py`.

- [x] 1. Payment schemas, settings and error codes
  - Objective: The vocabulary every later task uses.
  - Depends on: none.
  - Files: `app/schemas/payment.py`, `app/core/config.py`, `app/core/errors.py`, `.env.example`, `tests/unit/test_payment_schemas.py`, `tests/unit/test_errors.py`, `tests/unit/test_config.py`.
  - Requirements: PV-05, PV-10, PV-04.4.
  - Verification: `uv run pytest tests/unit/test_payment_schemas.py tests/unit/test_errors.py tests/unit/test_config.py`.
  - Done when: enums, request and response models validate and serialise decimal strings, the five error codes are registered, and the two settings load.
  - [x] 1.1 Define the enums of design section 4 and the models `ProposedPayment`, `RecipientInput`, `AssessRequest`, `ConfirmRequest`, `ConfirmationResponse`, `AssessmentResponse` and their parts. `extra="forbid"`. Reuse `Money` rules: reject `float`, at most two decimals, positive, at most `MAX_MONEY_AMOUNT`.
  - [x] 1.2 Register `confirmation_not_applicable` (422), `invalid_candidate` (422), `unsupported_currency` (422), `stale_confirmation` (409), `assessment_not_found` (404) with fixed messages. Amend `tests/unit/test_errors.py` to the new registry (design section 19, item 2).
  - [x] 1.3 Add `PAYMENT_SIGNIFICANT_PERCENT` and `PAYMENT_SIGNIFICANT_MIN_AMOUNT` to `Settings` and `.env.example` with their bounds and comments that they are demo defaults.
  - [x] 1.4 Tests: model validation (float rejected, three-decimal rejected, zero and negative rejected, unknown field rejected, `confirmed: true` rejected), enum values, serialisation of `Decimal` as a two-place string.

- [x] 2. Deterministic amount comparison
  - Objective: Exact, explainable arithmetic.
  - Depends on: 1.
  - Files: `app/services/payments/compare.py`, `tests/unit/test_payment_compare.py`.
  - Requirements: PV-04 (including 04.7 and 04.8), PV-05.
  - Verification: `uv run pytest tests/unit/test_payment_compare.py`.
  - Done when: the boundary table of design section 7 passes and no `float` or division appears in the significance test.
  - [x] 2.1 Implement `compare_amounts(expected, proposed, *, percent, min_amount)` returning difference, direction, exact match, `relative_percent` (one decimal, half up) and `significant` (`abs_diff * 100 >= percent * expected` and `abs_diff >= min_amount`).
  - [x] 2.2 Reject expected amount zero (`invalid_expected_amount`) before any arithmetic.
  - [x] 2.3 Tests: every row of the boundary table, off-by-paise, equal amounts, expected 499 versus 4999 (4500.00, 901.8), 1200 versus 12000 (10800.00, 900.0), 1950 versus 1500 (450.00, 23.1), rounding of the displayed percent only, large amounts at `MAX_MONEY_AMOUNT`, a property check that over and under are symmetric in difference.
  - [x] 2.4 Implement `find_related_amounts(analysis_amounts, expected, proposed, proposed_currency)` (design section 7, related amounts): eligible roles and currencies, exact match, one specific reason or `proposed_matches_multiple_amounts`, `uncertain` for `not_checkable`, quoted single paid amount for a total match, never changes the expected amount. Pure function on structured fields.

- [x] 3. Payment context and expected-amount resolution
  - Objective: Decide from stored data what can be compared and what needs the customer.
  - Depends on: 1.
  - Files: `app/services/payments/context.py`, `tests/unit/test_payment_context.py`.
  - Requirements: PV-01, PV-02, PV-03.2 to PV-03.3.
  - Verification: `uv run pytest tests/unit/test_payment_context.py`.
  - Done when: the classification and expected-amount tables of design section 5 pass for text, image, words-only, ambiguous, missing-amount, completed-payment and unreadable analyses.
  - [x] 3.1 Implement `build_context(analysis, confirmation)` returning the context kind (`payable`, `completed_payment`, `insufficient`), candidates (`c1`, `c2`, in stored order, roles `requested` and `unclear`), the expected amount with `source`, and the confirmation state.
  - [x] 3.2 Currency handling: unstated currency treated as `INR` with limitation `expected_currency_unstated`. `other` yields a currency flag for the engine.
  - [x] 3.3 Tests built from real mock results (run the mock provider and `postprocess`, as in `tests/ai/test_eval_dataset.py`): the ten scenario inputs of design section 20, confirmation overriding a grounded amount, a confirmation never created for non-payable contexts, input analyses unchanged after the call (deep equality).

- [x] 4. Signals, outcome precedence and warning templates
  - Objective: The explainable assessment.
  - Depends on: 2, 3.
  - Files: `app/services/payments/assess.py`, `app/services/payments/templates.py`, `tests/unit/test_payment_assess.py`, `tests/unit/test_payment_templates.py`.
  - Requirements: PV-08, PV-09, PV-04.7 to PV-04.8.
  - Verification: `uv run pytest tests/unit/test_payment_assess.py tests/unit/test_payment_templates.py`.
  - Done when: precedence, deduplication, ordering and the forbidden-phrase scan pass, and scenario A produces the exact warning text of design section 13.
  - [x] 4.1 Implement `assess(context, comparison, recipient_result, urgency)` producing deduplicated, ordered signals (severity, then table order), the outcome by the five-step precedence, `recommended_actions` and `limitations`.
  - [x] 4.2 Implement English templates with the `₹4,999` formatter (Indian grouping, whole rupees without decimals), `{source}` wording, the related-amount sentences (design section 11) and the closing limitation sentence. Version `1`.
  - [x] 4.3 Tests: precedence matrix (strong over confirmation over review over insufficient over none), strong never hidden by weaker signals, dedupe, urgency alone is `no_detected_mismatch`, amount match gives no signal and never "safe", contradiction cases (confirmation wins, corrected amount adds the limitation), determinism (same input twice gives equal output), forbidden phrases absent from every template, numbers in text equal the structured fields.
  - [x] 4.4 The recipient input is an interface (`RecipientResult`) so this task can be tested before task 6.

- [x] Checkpoint 2.2
  - Completed: schemas, comparison, context, assessment engine, templates.
  - Verification: `uv sync --locked`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest`.
  - Expected: all pass, no Phase 1 test weakened, no application endpoint changed.
  - Proceed when: scenario A, D and E results are correct in unit tests and the developer agrees.

---
## Milestone 2.3: Customer confirmation and synthetic merchant directory
Dependencies: Milestone 2.2. Files: `app/services/payments/{merchants.json,merchants,recipient,confirmation}.py`,
`app/core/synthetic_handles.json`, `app/ai/mock/fixtures/pay_*.json`, `tests/ai/eval/cases.jsonl`,
`tests/unit/test_merchants.py`, `tests/unit/test_payment_recipient.py`, `tests/unit/test_payment_confirmation.py`.
Deliverables: the directory, the recipient decision table, confirmation rules, and four demo fixtures.
Acceptance: scenarios C (confirmation part), E, F, I produce the expected results in unit tests. Verify:
`uv run pytest tests/unit tests/ai`. Complexity: M.

- [x] 5. Synthetic merchant directory
  - Objective: A small labelled fictional directory.
  - Depends on: 1.
  - Files: `app/core/synthetic_merchants.json`, `app/services/payments/merchants.py`, `app/core/redaction.py`, `app/core/synthetic_handles.json` (description only), `tests/unit/test_merchants.py`.
  - Requirements: PV-06, PV-07.6.
  - Verification: `uv run pytest tests/unit/test_merchants.py tests/unit/test_redaction.py tests/ai/test_mock_provider.py`.
  - Done when: eight merchants load and validate, every handle is on the Phase 1 allow-list, and lookups are exact only.
  - [x] 5.1 Create `merchants.json` with the eight merchants of design section 8, `synthetic: true`, `directory_version: "1"` and the notice text.
  - [x] 5.2 Implement the loader with import-time validation (6 to 10 merchants, unique ids, handles and normalised aliases, `@kavachdemo` suffix) and lookups by id, handle (lower-cased) and `match_key` name or alias.
  - [x] 5.3 Make `core/redaction.synthetic_handles()` the union of the Phase 1 list and the directory handles (the directory file is the single source of its handles). Test that the lists do not overlap and that other handles are still masked.
  - [x] 5.4 Tests: schema, uniqueness, exact alias match, near-miss names do not match (no fuzzy), Hindi display name matches, the synthetic label is present.

- [x] 6. Recipient classification and comparison
  - Objective: Honest recipient results, never "verified".
  - Depends on: 5.
  - Files: `app/services/payments/recipient.py`, `tests/unit/test_payment_recipient.py`.
  - Requirements: PV-07.
  - Verification: `uv run pytest tests/unit/test_payment_recipient.py`.
  - Done when: every row of the design section 9 table has a test and masked or missing recipients are never matched.
  - [x] 6.1 Implement `classify_expected(analysis_result)` and `classify_proposed(recipient_input)` and `compare_recipients(expected, proposed)` returning status, reason, summaries and the signal to raise.
  - [x] 6.2 Resolve the proposed recipient and discard a typed handle after resolution. Reject more than one of `merchant_id`, `handle`, `display_name`.
  - [x] 6.3 Tests: the full table, masked handle (`su***@kavachdemo`) is `not_comparable`, ambiguity from `recipient_unclear`, a name-only match is never `identifier_match`, unlisted handle equal to the message handle stays `unknown`, scenario F strong and name-based conflict review.

- [x] 7. Customer confirmation rules
  - Objective: Server-side, auditable confirmation.
  - Depends on: 3.
  - Files: `app/services/payments/confirmation.py`, `tests/unit/test_payment_confirmation.py`.
  - Requirements: PV-03.
  - Verification: `uv run pytest tests/unit/test_payment_confirmation.py`.
  - Done when: each row of the design section 6 table passes against an in-memory store.
  - [x] 7.1 Implement `apply_confirmation(context, request, current)` returning a new or unchanged `ConfirmationRecord` (kind, candidate id, amount, currency, `differs_from_extracted`, revision) or a typed error.
  - [x] 7.2 Idempotence and revision: identical repeat keeps id and revision, a changed value gets a new id and `revision + 1`.
  - [x] 7.3 Tests: confirm, correct, repeat, replace, unknown candidate, wrong currency, non-payable analysis, correction limits, competing amounts never auto-selected, a "confirmed" boolean is rejected by the schema, stale pin detection helper.

- [x] 8. Demo fixtures and dataset cases
  - Objective: Mock-mode inputs for scenarios A, B, F, G.
  - Depends on: 5.
  - Files: `app/ai/mock/fixtures/pay_electricity_499_pending.json`, `pay_broadband_1950.json`, `pay_gas_799_to_handle.json`, `pay_confirmation_water.json`, `tests/ai/eval/cases.jsonl`, `tests/ai/eval/README.md`, `tests/ai/test_eval_dataset.py`, `docs/mock-fixture-catalogue.md`, `docs/examples/analysis/*.json`.
  - Requirements: PV-16.1, PV-17.2.
  - Verification: `uv run pytest tests/ai tests/api/test_handoff_examples.py`.
  - Done when: the four fixtures validate, each has one dataset case, and the catalogue and captured examples are regenerated.
  - [x] 8.1 Write the four fixtures from design section 20. Fixtures A and F (`pay_gas_799_to_handle`) set `claimed_recipient_handle` to a directory handle. Fixture G uses roles `already_paid` and intent `informational`.
  - [x] 8.2 Add four dataset cases and amend `test_eval_dataset.py` and `tests/ai/eval/README.md` (41 cases, bound 45, design section 19, item 4). Label their prompt overlap truthfully.
  - [x] 8.3 Regenerate the catalogue and the example JSON with `scripts/generate_handoff_docs.py` against a running mock server (design section 19, item 5).

- [x] Checkpoint 2.3
  - Completed: directory, recipient comparison, confirmation rules, demo fixtures.
  - Verification: `uv sync --locked`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest`.
  - Expected: all pass. Scenarios C (confirmation), E, F, I verified in unit tests.
  - Proceed when: recipient table and confirmation behaviour are approved.

> Milestone 2.3 completed with two approved refinements to Milestone 2.2 (incomplete recipient comparison
> is review level for an eligible payment with a proposed payee, and the displayed percent has two
> decimals). Deviations: the directory data file is `app/core/synthetic_merchants.json`; fixture F is
> `pay_gas_799_to_handle`; fixture A includes a synthetic payee; confirmation rules take `now`, the
> analysis expiry and an id factory. See design section 26.

---
## Milestone 2.4: API endpoints, repository integration and persistence
Dependencies: Milestone 2.3. Files: `app/repositories/{payments,postgres_payments}.py`, `app/db/models.py`,
`alembic/versions/0002_create_payment_tables.py`, `app/services/payment_service.py`,
`app/api/v1/{payments,demo,analysis}.py`, `app/api/deps.py`, `app/core/{container,logging}.py`, `app/main.py`,
`tests/unit/test_payment_repository.py`, `tests/db/test_payment_repository.py`, `tests/api/test_payments_*.py`.
Deliverables: four endpoints, in-memory and PostgreSQL storage, migration `0002` verified on the local test
database. Acceptance: scenarios A to J pass through the API in mock mode. Verify: `uv run pytest`,
`TEST_DATABASE_URL=<local kavach_test> uv run pytest -m db`. Complexity: L.

- [x] 9. PaymentRepository contract and in-memory implementation
  - Objective: The storage interface with one shared contract suite.
  - Depends on: 1.
  - Files: `app/repositories/payments.py`, `tests/payment_repository_contract.py`, `tests/unit/test_payment_repository.py`.
  - Requirements: PV-11.3, PV-12, PV-14.2.
  - Verification: `uv run pytest tests/unit/test_payment_repository.py`.
  - Done when: the contract passes for memory and is ready to run for PostgreSQL.
  - [x] 9.1 Define `ConfirmationRecord`, `AssessmentRecord` (frozen Pydantic, session-key scoped, `expires_at`), the `PaymentRepository` protocol and `ParentRecordMissing`.
  - [x] 9.2 Implement `InMemoryPaymentRepository` (bounded, logical expiry, replace per analysis, deep copies).
  - [x] 9.3 Write the shared contract: round trip with `Decimal`, replace on save, other session gets `None`, expiry boundary, bounded `delete_expired`, concurrent saves, returned records cannot mutate stored data.

- [x] 10. Database tables, migration 0002 and PostgreSQL repository
  - Objective: Durable storage with cascade, verified locally.
  - Depends on: 9.
  - Files: `app/db/models.py`, `alembic/versions/0002_create_payment_tables.py`, `app/repositories/postgres_payments.py`, `tests/db/test_payment_migration.py`, `tests/db/test_payment_repository.py`.
  - Requirements: PV-11, PV-12, PV-14.
  - Verification: `TEST_DATABASE_URL=<local kavach_test> uv run pytest -m db`.
  - Done when: migration `0002` upgrades, downgrades and re-upgrades on `kavach_test`, the shared contract passes for PostgreSQL, and deleting an analysis cascades.
  - [x] 10.1 Add `PaymentConfirmationRow` and `PaymentAssessmentRow` (design section 14: numeric(12,2), checks, unique `analysis_id`, FK `ON DELETE CASCADE`, expiry indexes).
  - [x] 10.2 Write migration `0002` by hand with `op.f` names, `ENABLE ROW LEVEL SECURITY` on both tables, and a symmetric downgrade. Do not run it on any remote database.
  - [x] 10.3 Implement `PostgresPaymentRepository` (short sessions, compare-and-swap (`INSERT`, or `UPDATE ... WHERE id = <expected>`; unique violation and zero rows give `ConfirmationConflict`), SQL-level session and expiry checks, error mapping as Phase 1, FK failure to `ParentRecordMissing`).
  - [x] 10.4 `db` tests: migration up and down and the real schema, the shared contract, exact `Decimal` round trip, cascade on analysis deletion and on `purge-expired`, FK failure, no row holds a handle or message text, other session isolation, unreachable database gives `RepositoryUnavailable`.
  - [x] 10.5 Update the architecture test importer allow-list (design section 19, item 3).

- [x] 11. PaymentService, dependency injection and endpoints
  - Objective: The four endpoints, mock and PostgreSQL modes.
  - Depends on: 4, 6, 7, 9, 10.
  - Files: `app/services/payment_service.py`, `app/api/v1/payments.py`, `app/api/v1/demo.py`, `app/api/v1/analysis.py`, `app/api/v1/router.py`, `app/api/deps.py`, `app/core/container.py`, `app/core/logging.py`, `app/main.py`, `tests/unit/test_payment_service.py`.
  - Requirements: PV-01, PV-03, PV-06.4, PV-10, PV-12, PV-13, PV-14.
  - Verification: `uv run pytest tests/unit/test_payment_service.py tests/api -k payment`.
  - Done when: all four endpoints work in all four AI by persistence modes, and no AI object is reachable from the payment service.
  - [x] 11.1 `PaymentService.confirm(analysis_id, request, session_key, request_id)` and `.assess(...)` and `.get_assessment(...)`: load analysis, load confirmation, pure computation, write. Map `RepositoryUnavailable` to `database_unavailable` and `ParentRecordMissing` to `analysis_not_found`. Honour a pinned `confirmation_id` (`stale_confirmation`).
  - [x] 11.2 Wire a `payment_repository` into `AppContainer` and `create_app(payment_repository=...)`: memory by default, PostgreSQL when `PERSISTENCE_MODE=postgres`, disposed at shutdown, never a fallback.
  - [x] 11.3 Routes: `POST /analysis/{id}/confirm` (200), `POST /payments/assess` (201 and `Location`), `GET /payments/assessments/{id}` (200, P0), `GET /demo/merchants` (200, no session header). OpenAPI summaries, descriptions, error responses and the "no payment is executed, nothing is verified" notice.
  - [x] 11.4 Extend the log allow-list (`assessment_id`, `outcome`, `confirmation_state`) and log `payment.assessed` and `payment.confirmed` only.
  - [x] 11.5 Unit tests with stub repositories: failures map to 503 or 404, writes only after computation, no session or provider call before the pure step, deterministic repeat.

- [x] 12. API scenario, error and isolation tests
  - Objective: Demonstration scenarios A to J through HTTP, plus the failure paths.
  - Depends on: 11, 8.
  - Files: `tests/api/test_payments_scenarios.py`, `tests/api/test_payments_confirmation.py`, `tests/api/test_payments_errors.py`, `tests/api/test_retrieval.py`.
  - Requirements: PV-03, PV-10, PV-12, PV-13, PV-16.
  - Verification: `uv run pytest tests/api -k payment`.
  - Done when: scenarios A to J match design section 20 and the standard envelope is used everywhere.
  - [x] 12.1 Scenario tests A to J on the mock app (use real fixtures and the screenshot files). Assert amounts, difference, outcome, signals, actions, `payment_executed: false`.
  - [x] 12.2 Confirmation API tests: confirm then assess (scenario C), correct, repeat, replace, stale pin 409, invalid candidate, wrong currency, not applicable, extra field rejected, other session and expired give the same 404 as Phase 1.
  - [x] 12.3 Error tests: every new code returns the envelope with `request_id`, validation errors (zero, negative, three decimals, float, unknown merchant, two recipient fields), 503 when storage is down, no `analysis_id` leak.
  - [x] 12.4 Safety tests: the mock provider call counter and a fake Gemini call counter stay at zero during confirm and assess, response flags `ai_used`, `payment_executed`, `verification_performed` are false, no forbidden phrase in any response.
  - [x] 12.5 Amend `test_retrieval.py` (design section 19, item 1). Run the Phase 1 API tests unchanged to prove backward compatibility.

- [x] Checkpoint 2.4
  - Completed: repositories, migration `0002` (local only), endpoints.
  - Verification: `uv sync --locked`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest`, and `TEST_DATABASE_URL=<local kavach_test> uv run pytest -m db`.
  - Expected: all pass. A local smoke run in mock plus memory and in mock plus local PostgreSQL passes scenarios A, C, E.
  - Proceed when: scenarios A to J pass and the developer approves the API shape.

---

Implementation notes (Milestone 2.4): tests are `tests/api/test_payments.py` (one module, parameterised, instead of the three
planned modules), `tests/db/test_payment_{migration,repository,app_postgres}.py` and the shared
`tests/payment_repository_contract.py`. There is no separate `test_payment_service.py`: the service is exercised
through the API with injected failing stores. The mock plus memory smoke run passed in Milestone 2.4. The mock plus local PostgreSQL HTTP smoke run (including a
server restart on the same database) was completed in Milestone 2.5 and passed. The `db` app-level tests also cover
restart durability and concurrency. Scenario letters A to J are
covered by the API tests and the earlier twelve offline walkthroughs. The developer approved the API shape before Milestone 2.5.

## Milestone 2.5: Consolidated tests, documentation and frontend handoff
Dependencies: Milestone 2.4. Files: `tests/unit/test_architecture.py`, `tests/api/test_openapi.py`,
`tests/api/test_logging_privacy.py`, `docs/frontend-handoff.md`, `backend/README.md`, `docs/database-setup.md`,
`docs/mock-fixture-catalogue.md`, `docs/examples/payments/*.json`. Deliverables: a frontend developer can build the
Phase 2 screens from the documents alone. Acceptance: tests pass, examples captured from the running mock
backend. Verify: `uv run pytest`. Complexity: S to M.

- [x] 13. Consolidated Phase 2 verification
  - Objective: Cross-cutting rules enforced by tests.
  - Depends on: 12.
  - Files: `tests/unit/test_architecture.py`, `tests/api/test_openapi.py`, `tests/api/test_logging_privacy.py`, `tests/api/test_contract_consistency.py`.
  - Requirements: PV-13, PV-14, PV-16.
  - Verification: `uv run pytest`.
  - Done when: the architecture, OpenAPI and privacy tests cover the new endpoints and pass.
  - [x] 13.1 AST tests: `services/payments` imports no `app.ai` and no FastAPI, no `float` in payment modules (isinstance guards only), only database modules import SQLAlchemy.
  - [x] 13.2 OpenAPI: the four new paths, request and response schemas, error responses, the no-execution notice, money documented as strings.
  - [x] 13.3 Logging privacy at DEBUG over confirm and assess flows with sentinel handle, name, amount text and session UUID: absent from logs, errors and stored rows.
  - [x] 13.4 Contract consistency: memory and stub-PostgreSQL payment repositories give identical API bodies. Both repository test modules subclass the shared contract.

- [x] 14. Documentation and frontend handoff
  - Objective: Everything a Next.js developer needs.
  - Depends on: 13.
  - Files: `docs/frontend-handoff.md`, `backend/README.md`, `docs/database-setup.md`, `docs/mock-fixture-catalogue.md`, `docs/examples/payments/`, `backend/.env.example`, `scripts/generate_handoff_docs.py`.
  - Requirements: PV-17.
  - Verification: `uv run pytest tests/api/test_handoff_examples.py`.
  - Done when: the handoff has a Phase 2 section with flow, schemas, errors, wording rules and examples for scenarios A to J.
  - [x] 14.1 Extend `scripts/generate_handoff_docs.py` to capture payment and confirmation examples from a running mock backend into `docs/examples/payments/`.
  - [x] 14.2 Handoff Phase 2 section: the screen flow (analyse, enter payment, assess, confirm if required, reassess), the confirmation UX, wording rules (never "safe" or "verified"), provenance labels, `recommended_actions` are suggestions, error table, curl examples, TypeScript types.
  - [x] 14.3 README endpoints, settings table, limitations (synthetic directory, thresholds not validated, advisory only). `database-setup.md`: migration `0002` command and cascade note.
  - [x] 14.4 Add a test that every example JSON validates against the response models.
  - [x] 14.5 Basic Hindi templates for the main warning and related-amount sentences, selected by `language: "hi"` (English stays the default). Tests assert the same forbidden-phrase and number-consistency rules. No translation service, no AI call.

- [x] Checkpoint 2.5
  - Completed: consolidated tests and documentation.
  - Verification: `uv sync --locked`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest`.
  - Expected: all pass. Frontend developer confirms the handoff is enough to start.
  - Proceed when: both developers approve the contract. Contract changes after this point need agreement.

---

Implementation notes (Milestone 2.5):
- Added tests: `tests/api/test_payment_journeys.py` (journeys, privacy, isolation), `tests/api/test_payment_examples.py`
  (examples validate and match the backend, guide coverage), `tests/unit/test_payment_templates_hi.py`,
  `tests/unit/test_demo_script.py`, `tests/db/test_payment_consistency.py` (memory and PostgreSQL give identical
  bodies), and extensions of `test_openapi.py` and `test_body_limit.py`. Architecture, no-`float` and AST checks for
  the payment modules already existed from 2.2 to 2.4 and were kept.
- Language: `language` (`en` default, `hi`) on `POST /payments/assess` is the only selector. The response gains
  `warning.limitation_notes[]` and `warning.action_labels[]` (`{code, text}`), additive and empty on older snapshots.
- Request bodies: `MAX_JSON_BODY_BYTES` (16384) for `confirm` (a path pattern) and `assess`.
- Request money is documented in OpenAPI as a decimal string (documentation only, validation is unchanged).
- Task 14.1 captures 22 examples with `generate_handoff_docs.py --base-url ... --payments`. Identifiers, times and the
  request id are normalised so the files are stable, and a drift test regenerates them in process.
- Guides: `docs/payment-api-integration.md` (new), `docs/frontend-handoff.md` (pointer), `backend/README.md`,
  `docs/phase2-completion-checklist.md`.
- Milestone 2.4 follow-up: the mock plus local PostgreSQL HTTP smoke run (restart included) passed. Phase 2 is not
  complete until Milestone 2.6.

## Milestone 2.6: Live verification and final checkpoint
Dependencies: Milestone 2.5. Files: `docs/supabase-security-review.md`, `docs/phase2-live-integration.md`,
`docs/phase2-completion-checklist.md`. Deliverables: recorded Supabase review and one consolidated live run.
Complexity: S (manual, developer).

- [x] 15. Supabase security review (Manual, authorised)
  - Objective: Know what the database exposes before storing Phase 2 data there.
  - Depends on: 10.
  - Files: `docs/supabase-security-review.md`.
  - Requirements: PV-15.
  - Verification: developer-run read-only queries in the Supabase SQL editor.
  - Done when: the document records, without overclaiming, Data API exposure, RLS state and role privileges for `analysis_records`, `payment_confirmations`, `payment_assessments`, the connection role, and a decision on a `0003` RLS migration.
  - [x] 15.1 Write the checklist and the exact read-only queries of design section 15 in the document (agent). Make no connection.
    - Done: `docs/supabase-security-review.md` (queries A1 to A15, a read-only backend-role diagnostic, dashboard review, Stage B queries, backup prerequisites, the `0003` decision). Nothing was executed and no connection was made. 15.2, 15, 16, 17 and Checkpoint 2.6 stay pending.
  - [x] 15.2 The developer runs the queries and records results. Any exposure found is fixed by the developer before the live run.
    - Progress (15 December 2026): the initial review ran and its developer-reported evidence is recorded in `docs/supabase-security-review.md` section 16. It found default privileges that would give `anon` and `authenticated` every privilege on the new tables. The exposure was fixed by `0003` and re-checked after the hosted migration (section 20). Fields still unconfirmed are listed in section 20.4 and are recorded limitations or optional hardening.
  - [x] 15.3 Remediation: migration `0003_restrict_application_table_privileges` (agent). RLS on the three application tables, revoke of `PUBLIC`, `anon` and `authenticated` privileges (role-guarded), in-migration fail-closed verification, security-preserving no-op downgrade. Verified on the local `kavach_test` only, including one-transaction rollback of `0002` and `0003` by failure injection.
  - [x] 15.4 Hosted application (developer): manual backup (custom-format `public` dump, listed and decoded, not restored), `alembic upgrade 0003` (exit 0, `alembic current` = `0003 (head)`), and the post-migration metadata queries (revision, owner, RLS and FORCE flags, 48 effective `anon`/`authenticated` privilege checks all false, no `PUBLIC` grants, no policies, backend privileges) all as expected. Developer-reported, section 20 of `docs/supabase-security-review.md`.
  - [ ]* 15.5 Optional hardening, not required for the synthetic demonstration: an actual restricted-role Data API request with the public key, hosted schema queries B1 to B3, confirm the "Automatically expose new tables" setting, other users of the Data API, API key custody.
    - Accepted limitations: the backend role bypasses RLS, `service_role` keeps full access, default privileges for future tables are unchanged, manual purge, `DB_SSL_MODE=require` does not verify the certificate.
- [x] 16. Live verification (Manual, authorised)
  - Objective: One consolidated run on the real stack.
  - Depends on: 14, 15.
  - Files: `docs/phase2-live-integration.md`.
  - Requirements: PV-11.7, PV-17.
  - Verification: the developer's run, recorded.
  - Done when: the migrations (`0002` and `0003`, applied together) are on Supabase, and scenarios A and C (confirmation, restart, retrieval) and a recipient mismatch run with `AI_PROVIDER=gemini` and `PERSISTENCE_MODE=postgres`, with results recorded and no accuracy claim.
  - [x] 16.1 Developer: `uv run alembic upgrade 0003` and `alembic current`. Done 15 December 2026: exit 0, `0003 (head)` (developer-reported). The hosted mock demonstrations (English 10/10 and Hindi 10/10) also passed against the migrated database.
  - [x] 16.2 Developer: run `scripts/verify_live_payment_journey.py` (dry run, then `--live`, restart Uvicorn, then `--verify-restart`). It covers live text analysis of the 499 message, assess with 4999, confirm and assess a screenshot, restart the app and retrieve the assessment (if GET is implemented), other session returns 404.
    - Done 15 December 2026 (developer-run, developer-provided; sanitised report read by the agent): live Gemini (`gemini-3.1-flash-lite`, prompt `v2`) with hosted PostgreSQL at `0003`. Scenarios A, B and C passed, restart verification passed for all three with 0 analysis requests, session isolation passed. Three synthetic journeys only, no accuracy claim.
  - [x] 16.3 Record outcomes, limitations and the date in `docs/phase2-live-integration.md` (the developer ran the runner and the page was completed from the sanitised report).
    - Recorded in `docs/phase2-live-integration.md` (no session ids, record ids, keys or connection strings).

- [x] 17. Phase 2 completion checklist and final checkpoint
  - Objective: Close Phase 2 with evidence.
  - Depends on: 16.
  - Files: `docs/phase2-completion-checklist.md`.
  - Requirements: all P0 requirements, definition of done.
  - Verification: `uv sync --locked`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest`, `-m db` locally.
  - Done when: every definition-of-done item has evidence and the open limitations are listed.
  - [x] 17.1 Map each PV requirement to implementation, test and evidence, as in `docs/phase1-completion-checklist.md`.
  - [x] 17.2 Architecture review: dependency direction, no AI import in payment code, no float, no new dependency, no Phase 3 or 4 feature.
  - [x] Checkpoint 2.6 (final)
    - Closed 15 December 2026. `docs/phase2-completion-checklist.md` records the evidence. Optional Task 18 and 15.5 are deferred. Phase 2 is complete for the synthetic hackathon MVP. No Phase 3 work was started.
    - Verification: the commands above plus the recorded manual runs.
    - Expected: Phase 2 complete. The synthetic directory, advisory-only behaviour and unverified thresholds are stated limitations.
    - Proceed when: the developer approves Phase 2.

---
## Optional improvements (P1, deferrable)
- [ ]* 18. Optional improvements
  - Depends on: 12.
  - Requirements: PV-18.
  - Moved out of this task by review: Hindi templates (now 14.5) and related-amount matching (now 2.4 and 4.2, P0). Numbers 18.1 and 18.2 are intentionally unused.
  - [ ]* 18.3 `sensitive_data_requested` info signal for credential requests.
  - [ ]* 18.4 Cap assessments per analysis (for example 20) with a documented error.
  - [x]* 18.5 Migration `0003` enabling Row Level Security on `analysis_records` after the Supabase review. Satisfied by the security migration `0003` (broader scope: it also revokes client privileges and covers the two payment tables), applied locally and on the hosted database. 18.3 and 18.4 remain deferred, so Task 18 stays open.

---
## Summary
| Milestone | Parent tasks | Subtasks | Complexity | Required |
|---|---|---|---|---|
| 2.2 | 1, 2, 3, 4 (+ checkpoint) | 4 + 4 + 3 + 4 = 15 | M | P0 |
| 2.3 | 5, 6, 7, 8 (+ checkpoint) | 4 + 3 + 3 + 3 = 13 | M | P0 |
| 2.4 | 9, 10, 11, 12 (+ checkpoint) | 3 + 5 + 5 + 5 = 18 | L | P0 |
| 2.5 | 13, 14 (+ checkpoint) | 4 + 5 = 9 | S to M | P0 |
| 2.6 | 15, 16, 17 (+ final checkpoint) | 2 + 3 + 2 = 7 | S (manual) | P0 |
| P1 | 18 | 3 | S | optional |
Totals: 18 parent tasks (17 required, 1 optional), 5 milestone checkpoints, 65 subtasks (62 required, 3 optional).

Traceability: PV-01 (3, 7, 11), PV-02 (3), PV-03 (7, 9, 10, 11, 12), PV-04 (2, 4), PV-05 (1, 2),
PV-06 (5, 11), PV-07 (5, 6), PV-08 (4), PV-09 (4, 14), PV-10 (1, 11, 12), PV-11 (9, 10), PV-12 (9, 11, 12),
PV-13 (11, 12, 13), PV-14 (9, 12, 13), PV-15 (15), PV-16 (12, 13, 14), PV-17 (14, 17), PV-18 (18).
