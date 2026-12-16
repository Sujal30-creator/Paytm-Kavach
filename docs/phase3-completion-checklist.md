# Phase 3 completion checklist (Protect and Resolve, Task 15.4)

Status date: 15 December 2026 (UTC). Branch `sujal-backend-branch`. Spec: `.kiro/specs/protect-and-resolve/`.

**Overall: Phase 3 is complete for the synthetic hackathon MVP.** Every P0 requirement (PI-01 to PI-15) is implemented
and covered by automated tests, and the definition of done is met. Migration `0004` was applied to Supabase by the
developer. One developer-run live verification with Gemini and hosted PostgreSQL passed with complaint prompt `v2`
after a recorded failure with `v1`. Optional Task 16 (PI-16) is deferred. No mandatory acceptance criterion is unmet.

The agent did not run any live evaluation, call Gemini, connect to Supabase or read `.env`. Everything labelled "hosted"
or "live" is **developer-run evidence** that the agent checked against the sanitised reports.
**This is not a claim of production readiness, reliability, fraud-detection accuracy, financial accuracy, real
complaint submission, real payment execution or an independent security certification.**

## 1. Evidence legend

| Tag | Meaning |
|---|---|
| **I** | implemented in the repository |
| **O** | verified offline by the automated suite (`uv run pytest`) |
| **L** | verified on the disposable local PostgreSQL (`kavach_test`, `uv run pytest -m db`) |
| **H** | verified by the developer on hosted Supabase PostgreSQL (sanitised reports read by the agent) |
| **G** | verified by the developer's live Gemini run (sanitised report read by the agent) |
| **D** | deferred, optional |

## 2. Automated results (from `backend/`, final pass)

| Run | Command | Result |
|---|---|---|
| Lock | `uv sync --locked` | passes (51 packages, no change) |
| Lint | `uv run ruff check .` | passes |
| Format | `uv run ruff format --check .` | passes (234 files) |
| Offline suite | `uv run pytest` | **3047 passed**, 163 deselected (153 `db`, 10 `live_ai`), 0 warnings. Three consecutive runs in the previous pass were all green, and the formerly flaky privacy test passed 30 of 30 repeats |
| Local PostgreSQL | `uv run pytest -m db`, after checking `TEST_DATABASE_URL` is loopback `kavach_test` with `postgresql+asyncpg` | **153 passed** |
| `live_ai` | not run (billable) | 10 collected only when selected |
| Mock smoke | temporary mock and memory server on a free port (`/health`, readiness, `/docs`, `/openapi.json`, text and screenshot analysis, confirmation, assessment, plan, incident lifecycle, template and mock AI drafts, isolation) | **30 of 30 checks** |
| Demonstrations | `scripts/demo_payment_journey.py` and `scripts/demo_incident_journey.py`, English and Hindi | **10/10 scenarios each** in all four runs |

Growth since Phase 2 closure (2085 offline, 103 `db`): Phase 3 Milestones 3.2 to 3.5 and Task 15.

## 3. Definition of done (requirements section 9)

| # | Item | Evidence | Status |
|---|---|---|---|
| 1 | All P0 requirements implemented and covered by tests or a recorded manual check | section 5 | **Met** (I, O, L, H, G) |
| 2 | Scenarios A to J through the API in mock mode, and J with a failing provider | `tests/api/test_incident_financial_regression.py`, `tests/unit/test_incident_walkthroughs.py`, `tests/unit/test_incident_draft_walkthroughs.py`, `tests/api/test_incidents.py` (failing provider, no fallback), `scripts/demo_incident_journey.py` (10/10, English and Hindi) | **Met** (O) |
| 3 | `uv sync --locked`, `ruff check`, `ruff format --check`, `pytest` pass. `pytest -m db` passes locally | section 2 | **Met** (O, L) |
| 4 | Migration `0004` upgrades and downgrades locally, with RLS enabled and no client privileges | `tests/db/test_incident_migration.py`, `tests/db/test_incident_security.py`, `tests/db/test_verify_incident_migration_db.py` | **Met** (L). Also applied to Supabase (H, section 6) |
| 5 | Phase 1 and 2 behaviour unchanged apart from listed amendments | all Phase 1 and 2 tests pass. Additive amendments are in `design.md` section 19 | **Met** (O) |
| 6 | Frontend handoff and examples complete | `docs/incident-api-integration.md`, `docs/frontend-handoff.md` (sections 9d and 9e), 21 API captures in `docs/examples/incidents/api/` and the body examples in `docs/examples/incidents/`, drift-tested | **Met** (O) |
| 7 | One developer-run live verification (Gemini and PostgreSQL) recorded without accuracy claims | `docs/phase3-live-integration.md`: v1 failed (recorded), v2 passed (26 of 26 checks, restart 13 of 13, AI draft persistence verified) | **Met** (G, H) |
| 8 | No payment execution, complaint submission, external contact, new dependency or Phase 4 feature | section 7 | **Met** (I, O) |

## 4. API inventory (fourteen operations)

| # | Method and path | Phase | Success |
|---|---|---|---|
| 1 | `GET /health` | 1 | 200 |
| 2 | `GET /api/v1/health/ready` | 1 | 200 (or 503 with the readiness body) |
| 3 | `POST /api/v1/analysis/text` | 1 | 201 + `Location` |
| 4 | `POST /api/v1/analysis/image` | 1 | 201 + `Location` |
| 5 | `GET /api/v1/analysis/{analysis_id}` | 1 | 200 |
| 6 | `POST /api/v1/analysis/{analysis_id}/confirm` | 2 | 200 |
| 7 | `POST /api/v1/payments/assess` | 2 | 201 + `Location` |
| 8 | `GET /api/v1/payments/assessments/{assessment_id}` | 2 | 200 |
| 9 | `GET /api/v1/demo/merchants` | 2 | 200 |
| 10 | `POST /api/v1/protection/plan` | 3 | 200 |
| 11 | `POST /api/v1/incidents` | 3 | 201 + `Location` |
| 12 | `GET /api/v1/incidents/{incident_id}` | 3 | 200 |
| 13 | `PATCH /api/v1/incidents/{incident_id}` | 3 | 200 |
| 14 | `POST /api/v1/incidents/{incident_id}/draft` | 3 | 200 |

All fourteen are in OpenAPI (`tests/api/test_openapi.py`) and were exercised in the final mock smoke test.

## 5. Requirements traceability (PI-01 to PI-16)

All paths are relative to `backend/` unless they start with `docs/`. Every path was checked to exist.

| Req | Pri | Implementation | Tests | Evidence | Status | Limitations and notes |
|---|---|---|---|---|---|---|
| PI-01 Entry paths and ownership | P0 | `app/api/v1/incidents.py`, `app/services/incident_service.py`, `app/repositories/incidents.py`, `app/repositories/postgres_incidents.py` | `tests/api/test_incidents.py`, `tests/api/test_incident_contract.py`, `tests/unit/test_incident_walkthroughs.py` | O, L, G (other session 404) | **Met** | Session UUIDs are demonstration-level isolation, not authentication |
| PI-02 Protection plan | P0 | `app/services/incidents/plan.py`, `app/services/incidents/guidance.py`, `app/core/protection_guidance.json` | `tests/unit/test_incident_plan.py`, `tests/unit/test_incident_walkthroughs.py`, `tests/api/test_incident_financial_regression.py` | O, G (no fraud action for an accidental error) | **Met** | Guidance is general, not legal or financial advice |
| PI-03 Official resources | P0 | `app/core/protection_resources.json`, `app/services/incidents/resources.py` | `tests/unit/test_protection_resources.py`, `tests/unit/test_incident_plan.py` | O, `docs/protection-resource-review.md` (Task 15.2) | **Met** | Deviation: the registry field is `organisation`, not `authority` (same meaning). `rbi_cms` and `npci_upi_dispute` stay `pending`, `rbi_awareness` is verified but not cited |
| PI-04 Classification | P0 | `app/services/incidents/classify.py` | `tests/unit/test_incident_classify.py` | O | **Met** | Approved amendment: `primary_category` plus `additional_concerns` |
| PI-05 Facts and provenance | P0 | `app/services/incidents/facts.py`, `app/schemas/incident.py` | `tests/unit/test_incident_facts.py`, `tests/api/test_incident_financial_regression.py` | O, G (customer-reported amounts) | **Met** | Approved amendment: `payment_status` replaces `payment_made` |
| PI-06 Intake and validation | P0 | `app/schemas/incident.py`, `app/services/incidents/facts.py`, `app/core/redaction.py` | `tests/unit/test_incident_schemas.py`, `tests/unit/test_incident_facts.py`, `tests/api/test_incidents.py` | O | **Met** | Redaction is heuristic. **Defect fixed at closure:** "not in the future" now uses the India calendar date (it used the UTC date and rejected today's date for 5.5 hours after midnight IST) |
| PI-07 Reported discrepancy | P0 | `app/services/incidents/facts.py` (`compute_discrepancy`, reusing `compare_amounts`) | `tests/unit/test_incident_facts.py`, `tests/api/test_incident_financial_regression.py` | O, G (4999.00 minus 499.00 is 4500.00, `over`, `customer_reported`) | **Met** | |
| PI-08 Complaint draft | P0 | `app/services/incident_drafting.py`, `app/services/incidents/draft.py`, `app/services/incidents/draft_templates.py`, `app/ai/gemini.py`, `app/ai/mock/draft_narratives.py`, `app/ai/prompts/complaint/v1/`, `app/ai/prompts/complaint/v2/` | `tests/unit/test_incident_draft.py`, `tests/ai/test_gemini_draft.py`, `tests/ai/test_draft_contract.py`, `tests/api/test_incidents_gemini.py`, `tests/api/test_incidents.py` | O, G (live draft, consent, cap counted once) | **Met** | A failed AI operation still uses one of three. Recommended live prompt is `v2` |
| PI-09 Draft safety | P0 | `app/ai/draft_validation.py`, `app/services/incidents/draft.py` | `tests/ai/test_draft_contract.py`, `tests/ai/test_draft_rejection_diagnostics.py`, `tests/ai/test_complaint_prompt_v2.py`, `tests/unit/test_incident_draft_walkthroughs.py` | O, G (no placeholder left, no fabricated claim, amounts inserted by Python) | **Met** | Approved amendment: staleness is `draft_state: "stale"` with `draft: null` instead of `stale = true`. The validator cannot prove a sentence is well written |
| PI-10 Reference and lifecycle | P0 | `app/services/incidents/lifecycle.py`, `app/services/incident_service.py` | `tests/unit/test_incident_lifecycle.py`, `tests/api/test_incidents.py` | O, G (review), smoke (closure) | **Met** | **Implementation deviation (not a defect):** the reference is `KVC-DEMO-` plus 8 base32 characters (`varchar(24)` in `0004`), not `KAV-DEMO-` plus 6 hexadecimal characters as written in requirements and design section 11. It keeps the "not a complaint number" notice and is documented in `docs/incident-api-integration.md`. The spec text was not amended |
| PI-11 API and contracts | P0 | `app/api/v1/incidents.py`, `app/core/errors.py`, `app/main.py` (CORS `PATCH`), `app/core/limits.py` | `tests/api/test_openapi.py`, `tests/api/test_cors.py`, `tests/api/test_body_limit.py`, `tests/api/test_incident_contract.py` | O, smoke (14 operations) | **Met** | |
| PI-12 Persistence and security | P0 | `alembic/versions/0004_create_incidents.py`, `app/repositories/postgres_incidents.py`, `app/repositories/incidents.py`, `app/maintenance.py` | `tests/db/test_incident_migration.py`, `tests/db/test_incident_security.py`, `tests/db/test_incident_repository.py`, `tests/db/test_incident_app_postgres.py`, `tests/unit/test_incident_repository.py`, `tests/unit/test_incident_purge.py` | O, L, H (`docs/supabase-security-review.md` section 21), G (restart) | **Met** | See section 8 |
| PI-13 Privacy and AI controls | P0 | `app/core/logging.py`, `app/ai/errors.py`, `app/ai/retry.py`, `app/services/incident_service.py` | `tests/api/test_incident_privacy.py`, `tests/api/test_logging_privacy.py`, `tests/ai/test_draft_rejection_diagnostics.py`, `tests/unit/test_log_scan.py` | O, G (log shows codes only) | **Met** | PI-13.4: the server's `generation_notice` names Gemini and what it received. The pre-consent notice copy was added to `docs/incident-api-integration.md` at closure; the frontend shows it |
| PI-14 Localisation | P0 | `app/services/incidents/draft_templates.py`, `app/core/protection_guidance.json`, `app/core/protection_resources.json` | `tests/unit/test_incident_draft.py`, `tests/unit/test_incident_plan.py`, `tests/unit/test_incident_draft_walkthroughs.py` | O, demos in Hindi 10/10 | **Met** | Hindi is machine-authored and not reviewed by a native speaker. Hindi live drafting was not exercised |
| PI-15 Testing and handoff | P0 | `docs/incident-api-integration.md`, `scripts/demo_incident_journey.py`, `scripts/verify_live_incident_journey.py`, `scripts/generate_handoff_docs.py` | `tests/api/test_incident_examples.py`, `tests/unit/test_incident_examples.py`, `tests/unit/test_demo_incident.py`, `tests/unit/test_verify_live_incident.py`, `tests/incident_repository_contract.py` | O, L, G | **Met** | |
| PI-16 Optional enhancements | P1 | none | none | none | **D** (Task 16) | PDF summary, sending the redacted description to Gemini, stored draft edits, more languages and voice, resolving pending resources |

## 6. Database and live evidence

| Item | Evidence |
|---|---|
| Local migration `0004` | upgrade, downgrade, RLS, no client privileges, constraint and index names (L) |
| Hosted migration `0003` to `0004` | developer-run, preflight and postflight passed, backup at revision `0003` (public schema, not restore-tested). `docs/supabase-security-review.md` section 21, `docs/database-setup.md` (H) |
| Live attempt 1 (complaint prompt v1) | AI draft `502 ai_output_invalid` after 6280 ms, reason not recorded. Template draft and template restart passed (G) |
| Live attempt 2 (complaint prompt v2) | `complete_pass`: HTTP `[201, 200, 200, 200, 200, 404]`, AI draft 30182 ms after one first-attempt `ai_timeout` (23531 ms) and a retry, 26 of 26 checks, restart 13 of 13 with no mutating request, AI draft persistence verified (G, H). `docs/phase3-live-integration.md` |

## 7. Architecture review (Task 15.4)

| Check | Result |
|---|---|
| Modular monolith, one deployable app | unchanged |
| Services, repositories, `db` and `ai` import no FastAPI; repositories, `db` and `ai` import no services or API code | confirmed by search and `tests/unit/test_architecture.py` |
| Only `app/ai/gemini.py` imports `google.genai`. No OpenAI, scikit-learn, pandas, NumPy, LangChain, Redis or Celery import | confirmed by search |
| Complaint generation behind the provider boundary (`AIProvider.draft_complaint`, `DraftInput` allow-list) | confirmed. The prompt holds four labels only (`tests/api/test_incident_privacy.py`) |
| No AI call in payment assessment, protection planning or template drafts | `payment_service.py`, `plan.py`, `draft_templates.py` import no provider. `tests/api/test_incidents.py` counts provider calls |
| Money | `Decimal` and decimal strings. No `float` in monetary code (the only `float` mentions are validators that reject floats) |
| No database transaction during model inference | `reserve_ai_draft` is one conditional `UPDATE` in its own transaction, committed before the provider call. The draft is stored afterwards with compare-and-swap on `revision` |
| Atomic AI reservation, revision and stale-draft behaviour | `tests/unit/test_incident_repository.py`, `tests/db/test_incident_repository.py`, `tests/api/test_incidents.py` |
| No Phase 4 code, no new runtime dependency | `pyproject.toml` and `uv.lock` last changed in Phase 1 (commit `c5e16fd`) and are unchanged in the working tree; no ML, voice or anomaly-detection code |
| No payment execution, complaint submission or external contact | every response carries `complaint_submitted: false` and `payment_executed: false` |

## 8. Security and privacy summary

Verified by source review and offline tests: raw messages and screenshots are not stored; incident descriptions pass
`redact_text` and the original is never echoed; the complaint model receives language, category, draft kind and
placeholder names only; amounts, dates and method are inserted by Python; session ownership gives one identical 404
for missing, expired and foreign records; closed incidents reject mutations; logs carry identifiers and codes only;
rejection diagnostics carry allow-listed stage, field and reason values; Gemini and database errors are sanitised;
no failure path returns model output; AI drafting needs explicit consent; template drafting needs neither AI nor
consent.

Recorded limitations (none blocks the synthetic MVP):
- The backend connects as `postgres`, which bypasses RLS. RLS protects only against the Data API roles.
- `DB_SSL_MODE=require` encrypts but does not verify the server certificate identity.
- Supabase default privileges still grant to `anon` and `authenticated` for future tables in `public`. Every new table
  needs its own restriction, as `0003` and `0004` do.
- The public-schema backup was validated by listing and full decode, not by a restore.
- Session UUIDs give demonstration-level isolation, not authentication.
- Expired data is hidden at once but removed only by the manual `purge-expired` command.
- Redaction is pattern-based and can miss unusual formats.
- Rate and concurrency limits are per process and are not a spending cap.
- Hindi wording has not been reviewed by a native speaker.
- This is a review for a hackathon prototype, not an independent security certification.

Repository hygiene (checked without reading credential values): `.env`, `.env.*`, `backend/artifacts/` (reports,
session state, server logs), `*.log`, `.venv`, caches and, from this pass, `*.dump`, `*.dump.partial` and
`*.dump.manifest.json` are git-ignored. No such file is tracked. Backups live outside the repository in
`~/Documents/Paytm-Kavach-Backups/`. No artifact was deleted.

## 9. Intentional deviations and approved amendments

- Approved amendments are listed at the top of `design.md` (payment status, several concerns, retention, resources,
  guidance, drafting location, persistence, stale drafts, endpoints, response shape).
- Not amended in the spec text: the demo reference format (PI-10.1) and the registry field name `organisation`
  (PI-03.1). Both are documented behaviour, not defects.

## 10. Defects found and fixed during closure

| Defect | Fix | Test |
|---|---|---|
| The incident date check used the UTC date, so between 00:00 and 05:30 IST a customer's "today" was rejected as `incident_date_in_future` (found by the closure smoke test) | `customer_today()` uses India Standard Time (`app/services/incidents/facts.py`) | `tests/unit/test_incident_facts.py` (unit and API at 01:00 IST) |
| A `*.dump` backup inside the repository would not have been git-ignored | `.gitignore` patterns | manual check with `git check-ignore` |

## 11. Frontend integration readiness

Ready. `docs/frontend-handoff.md` section 9e summarises configurations, the journey, consent, allowance, failures,
staleness, review, closure, external submission and expiry, with the observed 30-second AI draft and the
recommended client timeout of at least 60 seconds. The Phase 2 and Phase 3 guides hold the details, TypeScript types
and drift-tested examples.

## 12. Task status

| Task | Status |
|---|---|
| 1 to 14, Checkpoints 3.2 to 3.4 | done |
| 15.1 hosted migration | done |
| 15.2 resource review | done |
| 15.3 live verification | done (v1 failure and v2 pass recorded) |
| 15.4 traceability, architecture and security review | done (this document) |
| 15 parent | done |
| Checkpoint 3.5 | done |
| 16 optional | deferred |

## 13. Performance observations for later deployment work (not benchmarks)

AI draft request 30182 ms (first attempt timed out at 23531 ms), template draft 2834 ms, incident creation 1078 ms,
retrieval 844 ms. Most non-AI time appears to be network time to the hosted database. Limits are per process. Future
measurements are listed in `docs/phase3-live-integration.md` section 9. Nothing was changed because of them.

## 14. Deployment readiness findings (Phase 5, not started)

No blocker in the backend code. Before deployment preparation, decide or provide: the hosting region relative to
Supabase (latency); `CORS_ORIGINS` for the real frontend origin; whether `AI_REQUEST_TIMEOUT_SECONDS=45` fits the
platform's request timeout; a schedule for `purge-expired`; that migrations run as an explicit deploy step; secret
storage in the platform's environment settings; and whether the privileged `postgres` role is acceptable for the
hosted demo or a restricted role should be created.
