# Phase 2 completion checklist (contextual payment verification, Task 17)

Status date: 15 December 2026. Branch `sujal-backend-branch`. Spec: `.kiro/specs/contextual-payment-verification/`.

**Overall: Phase 2 is complete for the synthetic hackathon MVP.** The developer approved the implemented
functionality, ran the consolidated live verification (Task 16) and the hosted migration, and the final
checkpoint's acceptance criteria are met. No required acceptance criterion is unmet and there is no unresolved
blocker. Optional Task 18 (3 of 3 subtasks, one satisfied by `0003`) and optional Task 15.5 are deferred. The
agent did not execute any live run, did not call Gemini, did not connect to Supabase and did not read `.env`.
Everything labelled "hosted" or "live" below is **developer-run and developer-provided evidence**.

**This is not a claim of production readiness, fraud-detection accuracy, statistical validation, real merchant
verification, real payment execution or an independent security certification.**

## 1. Evidence legend

| Tag | Meaning |
|---|---|
| **I** | implemented in the repository |
| **O** | verified offline by the automated suite (`uv run pytest`) |
| **L** | verified against the disposable local PostgreSQL (`kavach_test`, `uv run pytest -m db`) |
| **H** | verified through the hosted synthetic integration (developer-run, Supabase PostgreSQL), see sections 6 and 7 |
| **D** | deferred, optional |
| **U** | unverified (stated openly) |

## 2. Automated results (from `backend/`, 15 December 2026)

| Run | Command | Result |
|---|---|---|
| Lock | `uv sync --locked` | passes (51 packages, no change) |
| Lint | `uv run ruff check .` | passes |
| Format | `uv run ruff format --check .` | passes (168 files) |
| Offline suite | `uv run pytest` | **2085 passed**, 113 deselected (103 `db` plus 10 `live_ai`) |
| Local PostgreSQL | `uv run pytest -m db` on the validated loopback `kavach_test` | **103 passed**, none skipped |
| `live_ai` tests | not run (they call Gemini) | not run in this pass |

History: Phase 1 closed at 1315 offline and 42 `db`. Milestone 2.2 to 2.6 added tests for the payment engine,
confirmation, repositories, migrations `0002` and `0003`, the four endpoints, Hindi templates, body limits, the
examples, the demo script and the live runner (offline test doubles only).

## 3. Definition of done (requirements section 9)

| # | Item | Evidence | Status |
|---|---|---|---|
| 1 | All P0 requirements implemented and covered by tests or a recorded manual check | section 5 | **Met** |
| 2 | Scenarios A to J through the API in mock mode | `tests/api/test_payments.py`, `test_payment_journeys.py`, `tests/unit/test_payment_scenarios.py`, `docs/examples/payments/` (22 captured), `scripts/demo_payment_journey.py` (10 journeys, run by the developer 10/10 in English and Hindi, also against hosted PostgreSQL) | **Met** (O, H) |
| 3 | `uv sync --locked`, `ruff check`, `ruff format --check`, `pytest` pass. `pytest -m db` passes locally | section 2 | **Met** (O, L) |
| 4 | Migration `0002` upgrades and downgrades locally | `tests/db/test_payment_migration.py`, `test_security_migration.py` (0001 to 0002 and back, Phase 1 data kept). `0003` is intentionally not fully reversible, see section 8 | **Met** (L). Deviation documented |
| 5 | Phase 1 behaviour unchanged apart from listed test amendments | Phase 1 API and schema tests pass unchanged. Amendments are additive (design sections 19, 26 to 29) | **Met** (O) |
| 6 | Frontend handoff and examples complete | `docs/payment-api-integration.md`, `frontend-handoff.md`, 22 examples with a drift test | **Met** (O). The frontend itself is not part of this repository work |
| 7 | One manual run on Supabase and Gemini recorded, with the security review | `phase2-live-integration.md` (Gemini plus hosted PostgreSQL, 15 December 2026) and `supabase-security-review.md` section 20 | **Met** (H, developer-reported) |
| 8 | No payment execution, no AI call in payment code, no new dependency, no Phase 3 or 4 feature | section 9 | **Met** (I, O) |

## 4. API inventory (nine endpoints)

| # | Method and path | Status | Session header |
|---|---|---|---|
| 1 | `GET /health` | 200 | no |
| 2 | `GET /api/v1/health/ready` | 200, or 503 with the readiness body | no |
| 3 | `POST /api/v1/analysis/text` | 201 + `Location` | yes |
| 4 | `POST /api/v1/analysis/image` | 201 + `Location` | yes |
| 5 | `GET /api/v1/analysis/{analysis_id}` | 200 | yes |
| 6 | `POST /api/v1/analysis/{analysis_id}/confirm` | 200 | yes |
| 7 | `POST /api/v1/payments/assess` | 201 + `Location` | yes |
| 8 | `GET /api/v1/payments/assessments/{assessment_id}` | 200 | yes |
| 9 | `GET /api/v1/demo/merchants` | 200 | no |

Verified: the OpenAPI document lists exactly these paths (checked for this pass). Errors use one envelope. Request
bodies for `confirm` and `assess` are limited to 16 KiB (413). Warnings are English or Hindi (`language`).

## 5. Requirements traceability (PV-01 to PV-18)

Paths are under `backend/` (`app/...`, `tests/...`). Tags are defined in section 1.

| Req | Implementation | Main automated tests | Evidence | Status and remaining limitation |
|---|---|---|---|---|
| **PV-01** payment context from a stored analysis | `app/services/payment_service.py`, `app/services/payments/context.py`, `app/api/v1/payments.py` | `tests/unit/test_payment_context.py`, `tests/api/test_payments.py`, `tests/api/test_payment_journeys.py` | I, O, H | **Met.** No client-supplied expected amount or confirmed flag exists in any request model. Same 404 for missing, expired and other-session |
| **PV-02** expected amount and provenance | `payments/context.py`, `schemas/payment.py` | `tests/unit/test_payment_context.py`, `test_payment_scenarios.py` | I, O, H | **Met.** Live: text grounded amount was used directly, a screenshot amount needed confirmation |
| **PV-03** customer confirmation | `payments/confirmation.py`, `payment_service.confirm`, `api/v1/analysis.py` | `test_payment_confirmation.py`, `tests/api/test_payments.py`, `tests/db/test_payment_repository.py`, `test_payment_app_postgres.py` | I, O, L, H | **Met**, with the Milestone 2.4 amendments (`not_grounded` amounts never selectable). A confirmation is the customer's statement, not verification. 3.10 (no auto-pick of competing amounts) covered |
| **PV-04** deterministic comparison | `payments/compare.py` | `tests/unit/test_payment_compare.py`, `test_payment_scenarios.py`, `test_architecture.py` (no float) | I, O, H | **Met.** `Decimal` only. Related-amount matching (total due, already paid) included |
| **PV-05** significance thresholds | `Settings.payment_significant_*`, `compare.py` | `test_payment_compare.py`, `tests/unit/test_config.py` | I, O | **Met.** Defaults 10 percent and INR 10.00 are prototype values, **not validated fraud indicators** |
| **PV-06** synthetic merchant directory | `app/core/synthetic_merchants.json`, `payments/merchants.py` | `tests/unit/test_merchants.py`, `tests/api/test_payments.py`, `tests/unit/test_redaction.py` | I, O, H | **Met.** Eight fictional merchants, `@kavachdemo`, exact matching only. Synthetic: a match is not verification |
| **PV-07** recipient comparison | `payments/recipient.py` | `test_payment_recipient.py`, `test_payment_recipient_wording.py` | I, O, H | **Met.** Live: `identifier_match` (A), `name_only_match` (B), `mismatch`/`identifier_conflict` (C). If a model omits the handle the result is `not_comparable`, not a match |
| **PV-08** signals, outcomes, precedence | `payments/assess.py` | `tests/unit/test_payment_assess.py` | I, O, H | **Met with an amendment:** 13 signals, not 12 (`significant_customer_correction` added in Milestone 2.4, recorded in requirements and design). No score or probability |
| **PV-09** warnings and actions (English and Hindi) | `payments/templates.py` | `test_payment_templates.py`, `test_payment_templates_hi.py` | I, O, H | **Met.** Deterministic, forbidden phrases scanned, same numbers in both languages. **Hindi is an unreviewed first draft** (no native-speaker review) |
| **PV-10** API endpoints and contracts | `app/api/v1/{analysis,payments,demo,router}.py`, `schemas/payment.py` | `tests/api/test_payments.py`, `test_openapi.py`, `test_payment_examples.py`, `test_error_consistency.py` | I, O, H | **Met, one partial item:** 10.6 asks for OpenAPI "examples". OpenAPI has descriptions, error responses, the "no payment is executed" statement and a money example, but **no inline per-response example objects**. The full examples are in `docs/examples/payments/` and the guide. Not a blocker |
| **PV-11** persistence | `alembic/versions/0002`, `0003`, `repositories/payments.py`, `postgres_payments.py`, `db/models.py` | `tests/unit/test_payment_repository.py`, `tests/db/test_payment_repository.py`, `test_payment_migration.py`, `test_security_migration.py`, `test_cleanup.py` | I, O, L, H | **Met with a documented deviation:** the requirement says one reversible migration `0002`. There are three: `0003` (security) is intentionally not fully reversible. Purge cascades (L). `purge-expired` is manual |
| **PV-12** session isolation and expiry | repositories scope by the SHA-256 session key, inherited `expires_at` | `tests/api/test_payments.py`, `test_payment_journeys.py`, `tests/db/test_payment_app_postgres.py` | I, O, L, H | **Met.** Cross-session 404 identical to a missing record. Live and after restart (H). The session UUID is demonstration isolation, **not authentication** |
| **PV-13** no AI, no execution | `services/payments/*` and `payment_service.py` | `tests/unit/test_architecture.py`, `test_payment_assess.py`, `tests/api/test_payments.py` (provider call counter) | I, O, H | **Met.** No `app.ai`, FastAPI, SQLAlchemy or httpx import in `services/payments/`. `ai_used`, `payment_executed`, `verification_performed` are false in every assessment (also checked on the live run). See the architecture note on a transitive import (section 9) |
| **PV-14** privacy and logging | allow-listed logger fields, hashed session key, no typed handle stored | `tests/api/test_payment_journeys.py` (sentinels), `test_logging_privacy.py`, `tests/db/test_payment_repository.py` | I, O, L | **Met.** Redaction is heuristic and can miss unusual formats |
| **PV-15** Supabase security review | `docs/supabase-security-review.md`, migration `0003` | `tests/db/test_security_migration.py` (local, fail-closed, one transaction) | I, L, H | **Met at the metadata level (developer-reported).** Not verified: a direct restricted-client Data API request, hosted constraints and indexes, the "automatically expose new tables" setting, other users of the Data API, API key custody |
| **PV-16** testing and compatibility | the whole suite, `tests/payment_repository_contract.py` | all of the above, plus `tests/db/test_payment_consistency.py` (memory and PostgreSQL give identical API bodies) | O, L | **Met.** Shared repository contract runs for memory and PostgreSQL |
| **PV-17** documentation and handoff | `docs/payment-api-integration.md`, `frontend-handoff.md`, `backend/README.md`, `.env.example`, `database-setup.md`, `docs/examples/payments/` | `tests/api/test_payment_examples.py`, `test_handoff_examples.py` | I, O | **Met.** 22 examples captured from the running mock backend and kept in sync by a drift test |
| **PV-18** optional improvements | PV-18.3 (RLS on `analysis_records`) is satisfied by `0003` | `test_security_migration.py` | I, L, H, D | **18.1 (`sensitive_data_requested` signal) and 18.2 (cap on assessments per analysis) are deferred and not implemented** |

Gaps and amendments are listed so nothing is overstated: PV-08 (13 signals), PV-10.6 (no inline OpenAPI
examples), PV-11.1 (three migrations).

## 6. Database evidence

### 6.1 Migration history

| Revision | Content | Reversible | Where applied and verified |
|---|---|---|---|
| `0001` | `analysis_records` | yes | local (L); hosted on 14 December 2026 (Phase 1) |
| `0002` | `payment_confirmations`, `payment_assessments`, RLS enabled, no policies | yes (drops the payment tables and their rows) | local (L); hosted on 15 December 2026 together with `0003` |
| `0003` | RLS on three application tables, revoke of `PUBLIC`, `anon`, `authenticated` privileges (role-guarded), fail-closed verification | **no, intentionally** (the downgrade keeps the restrictions) | local (L); hosted on 15 December 2026 |

### 6.2 Local PostgreSQL (disposable `kavach_test`, loopback only)

Migration up, down and up again with Phase 1 data kept; repeated `upgrade head` stable; the shared repository
contract; concurrent confirmation writes (no duplicate current confirmation, no repeated revision); historical
assessments unchanged after a correction; cascade on delete and on purge; restart durability at application
level; memory and PostgreSQL API bodies identical; `0003` fail-closed verification and one-transaction rollback of
`0002` and `0003` shown with a copied migration directory containing a failing revision. **103 `db` tests pass.**
**Not verified locally:** the real Supabase roles `anon` and `authenticated` (they do not exist locally and roles
are cluster-wide, so none were created).

### 6.3 Hosted Supabase PostgreSQL (developer-reported, 15 December 2026)

- Manual backup before the migration (custom-format `public` dump, 12400 bytes, listed and fully decoded, **not
  restored**). It is not stored or committed.
- `alembic upgrade 0003` from `0001`: exit status 0, `alembic current` = `0003 (head)`.
- RLS enabled on `analysis_records`, `payment_confirmations`, `payment_assessments`; FORCE off; owner `postgres`.
- 48 effective privilege checks for `anon` and `authenticated` (3 tables x 2 roles x 8 privileges): all false.
- No `PUBLIC` grants. No application RLS policies. `postgres` retains `SELECT`, `INSERT`, `UPDATE`, `DELETE`.
- Hosted mock demonstrations (`AI_PROVIDER=mock`): English 10/10 and Hindi 10/10.
- Source: `supabase-security-review.md` section 20.

## 7. Live Gemini integration (developer-run, 15 December 2026)

Source: `phase2-live-integration.md`, taken from the sanitised report.

| | Result |
|---|---|
| Configuration | `gemini`, live, `gemini-3.1-flash-lite`, prompt `v2`, PostgreSQL, revision `0003` |
| Scenario A, electricity | pass: 499.00 grounded, assess 4999.00, `strong_warning`, difference 4500.00, `identifier_match` |
| Scenario B, Hindi screenshot | pass: 1200.00 `not_checkable`, confirmation required, confirmed, assess 12000.00, `strong_warning`, difference 10800.00, `customer_confirmed`, Hindi warning, `name_only_match` |
| Scenario C, recipient mismatch | pass: 799.00 grounded, `strong_warning`, difference 0.00, `recipient_mismatch` / `identifier_conflict` |
| Restart verification | pass for A, B and C. 0 analysis requests made. Analyses, assessments and the confirmation unchanged. Other sessions got 404 |
| Overall | `complete_pass`, session isolation `pass` |

**Three synthetic payment journeys passed.** That is all it shows. It measures no accuracy, precision, recall or
fraud detection, and live extraction can vary between runs.

## 8. Intentional deviations and accepted behaviour

- Three migrations instead of one reversible `0002` (PV-11.1). `0003` is a security remediation whose downgrade
  deliberately keeps the restrictions so a rollback never re-opens access.
- Thirteen signals (PV-08.1) and candidate eligibility rules (PV-03) were refined during review and recorded in
  requirements and design.
- Request bodies for `confirm` and `assess` are size-limited (16 KiB), which was added after the Milestone 2.4 review.

## 9. Architecture review (Task 17.2)

| Area | Finding |
|---|---|
| Dependency direction | `api` to `services` to `repositories`. No service imports `app.api`; no repository imports a service (checked for this pass) |
| No AI in payment decision logic | `app/services/payments/*`, `schemas/payment.py` and `repositories/payments.py` import no `app.ai`, FastAPI, SQLAlchemy or httpx (checked, enforced by `test_architecture.py`) |
| Transitive import (**not a blocker**) | `payment_service.py` imports `AnalysisNotFound` from `analysis_service.py`, which imports `app.ai`. No AI object is reachable or called by payment code (provider counter tests, `ai_used: false`, restart verification made 0 analysis requests). A future cleanup is to move that exception to `app/core` |
| No extra Gemini calls | assess and confirm never touch the provider (unit, API and live evidence) |
| Decimal | no `float` in the payment modules (only inside `isinstance` guards and docstrings); money is `NUMERIC(12,2)` and decimal strings |
| Provider and repository abstractions | unchanged. `PaymentRepository` has in-memory and PostgreSQL implementations passing one contract suite |
| Immutable records | analysis records are never modified; assessments are snapshots, never recomputed; replacing a confirmation never touches an assessment (no foreign key to it) |
| Confirmation | provenance `customer_confirmed` / `customer_corrected`; revisions via compare-and-swap; a stale pin returns 409 |
| Isolation and expiry | SHA-256 session key; `expires_at` inherited from the analysis; cascades on delete |
| Masking and directory | a typed handle is never stored or echoed; masked identifiers stay `not_comparable`; the directory is synthetic |
| Templates | deterministic, English and Hindi; outcomes and codes are language-independent |
| API compatibility | Phase 1 contracts unchanged; Phase 2 changes are additive; one error envelope |
| No payment execution | no payment, bank or merchant API exists; `payment_executed` is always false |
| Dependencies | `pyproject.toml` and `uv.lock` have not changed since the Phase 1 commits (checked in Git history). No new dependency |
| No Phase 3 or 4 work | no grievance, ML or anomaly-detection module exists in `app/` |

**Genuine blockers: none.** Future improvements (not required): move `AnalysisNotFound` to `app/core`; embed
response examples in OpenAPI; a read-only "current confirmation" endpoint; a scheduler for `purge-expired`.

## 10. Security and privacy summary

Preserved hosted evidence: migration `0003` applied; RLS on the three tables; 48 `anon`/`authenticated` checks
false; no `PUBLIC` grants; no application policies; `postgres` CRUD retained (section 6.3).

Repository hygiene (checked for this pass, no secret printed): no `.env`, credential, evaluation artifact, session
file, database dump, `__pycache__` or virtual environment is tracked. `.env` and `backend/artifacts/` are
git-ignored (verified with `git check-ignore`). The strings that look like keys or database URLs in tracked
files are test placeholders. A database dump file pattern is not git-ignored, so keep dumps outside the repository.

Accepted and documented limitations:
- The backend database role bypasses RLS. RLS protects only against the Data API roles.
- `service_role` remains fully privileged. Its secret key must stay server-side.
- Default privileges for future `public` tables still grant to `anon` and `authenticated` unless a migration
  restricts them. `0003` covers only the three application tables.
- A direct request with the public key against the Data API was **not** run (optional Task 15.5).
- Hosted constraints and indexes were **not** independently queried.
- The "automatically expose new tables" setting and other users of the Data API are unconfirmed.
- The database connection (`DB_SSL_MODE=require`) encrypts but does not verify the server certificate.
- Session UUIDs are demonstration-level isolation, not authentication.
- Expired rows are hidden but removed only by the manual `purge-expired` command.
- Redaction is heuristic. Rate limiting is process-local.

## 11. Frontend integration readiness

Ready for the synthetic MVP. The documents are accurate and tested against the code:
`frontend-handoff.md` (Phase 1 plus a nine-endpoint table), `payment-api-integration.md` (flow, schemas, errors,
stale-confirmation handling, TypeScript types and client, Hindi, body limit, live-mode notes),
`docs/examples/payments/` (22 captured payloads, drift-tested), `mock-fixture-catalogue.md` and `backend/README.md`.

Remaining integration concerns (none blocking):
- Latency: about 6 s per analysis and 2.5 to 5 s per assessment flow was observed in one live run. Use progress states.
- A live model can read a message differently on another run, so the UI must handle every `recipient.status`.
- There is no read-only "current confirmation" endpoint (the documented stale-confirmation flow re-confirms).
- OpenAPI has no inline response examples. Use the example files.
- The frontend must localise enum and code labels itself. The server localises only the warning text, limitation
  notes and action labels. Hindi text is unreviewed.
- Records expire after 24 hours, and memory mode loses them on restart. The session id is per browser.

## 12. Task status

| Task | Status |
|---|---|
| 1 to 14 | complete (Milestones 2.2 to 2.5) |
| 15 Supabase security review | complete at the metadata level (15.5 optional hardening deferred) |
| 16 Live verification | **complete** (16.1 hosted migration, 16.2 live run, 16.3 recorded) |
| 17 Completion checklist | **complete** (this document: 17.1 traceability, 17.2 architecture review) |
| Checkpoint 2.6 (final) | **closed** |
| 18 Optional improvements | deferred (18.5 satisfied by `0003`; 18.3 and 18.4 not implemented) |

## 13. Remaining production limitations (not blockers for the MVP)

Synthetic directory; thresholds are demonstration values; no fraud-detection or accuracy measurement; Hindi text
unreviewed; no real merchant, bank or UPI integration; no real authentication; manual retention cleanup;
process-local rate limits; heuristic redaction; privileged `service_role` and a backend role that bypasses RLS;
future-table default privileges; unverified restricted-client Data API behaviour; certificate identity not
verified on the database connection.

## 14. Unresolved blockers before Phase 3

None.
