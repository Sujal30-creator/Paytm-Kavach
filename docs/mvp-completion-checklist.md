# MVP completion checklist

The customer-facing hackathon MVP, mapped to implementation, tests and evidence (state at commit `16db0a3`, 17
December 2026). Synthetic data only. **Live** means the developer-run smoke test in
[final-live-integration-verification.md](final-live-integration-verification.md) or the earlier backend-only live
checks (`phase1-`, `phase2-`, `phase3-live-integration.md`). Most scenarios were tested with the mock provider only:
a blank live cell means **not tested against Gemini**.

Evidence keys: **U** backend unit/API tests (offline), **DB** `pytest -m db` on local `kavach_test`, **FU** frontend
unit tests, **MB** mock browser suites (`frontend/scripts/browser/`), **LB** live browser smoke test (developer),
**LK** earlier live backend checks (developer).

## PREVENT

| Capability | Implementation | Tests | Browser | Live | Remaining limitation |
|---|---|---|---|---|---|
| Text analysis | `backend/app/api/v1/analysis.py`, `services/analysis_service.py`, `ai/gemini.py`, prompts `v1`/`v2`; `components/payment/RequestStep.tsx` | U `test_analysis_text`, `test_text_input`, `test_provider_contract`, `test_live_text_fake` | MB journeys A, B, E | LB (₹499 electricity, 3.95 s); LK | Single synthetic message live; no accuracy claim |
| Screenshot analysis | `api/v1/analysis.py` (image), `ai/gemini.py`, image validation; `ScreenshotUploader` | U `test_analysis_image`, `test_image_input`, `test_live_image_fake` | MB C, D | LB (Hindi ₹1,200, 10.7 s); LK | `detected_language` and grounding of the live image response not observed |
| Grounding | `services/analysis` post-processing (`grounded`, `not_grounded`, `not_checkable`) | U `test_postprocess`, `test_amount_role_regressions` | MB A | LB (`grounded` for text) | Screenshot amounts are never `grounded`: confirmation required |
| Monetary role extraction | wire roles (`requested`, `total_due`, `already_paid`, …) | U `test_amount_role_regressions`, `test_eval_dataset` | MB E (total due), prevent (already paid) | LK | Mock and earlier backend evaluation only for multi-amount roles |
| Amount confirmation | `POST /analysis/{id}/confirm`, `ConfirmationPanel.tsx` | U `test_payment_confirmation`; FU `assessmentView.test` | MB C; double stale/invalid candidate | LB (Hindi ₹1,200 confirmed) | — |
| Customer correction | confirm with a corrected amount; provenance `customer_corrected` | U `test_payment_confirmation`, `test_payment_scenarios` | MB D (₹1,250 → ₹10,750) | not live | Not tested against Gemini |
| Recipient comparison | `services/payments/recipient.py`, synthetic directory `GET /demo/merchants` | U `test_payment_recipient`, `test_payment_recipient_wording`, `test_merchants` | MB B (₹799 conflict with zero difference) | LB (directory match; name-only match note in Hindi) | Directory is synthetic; never "verified" |
| Significant overpayment | `services/payments` comparison (Decimal), thresholds in settings | U `test_payment_compare`, `test_money`, `test_payment_consistency` | MB A, C, D | LB (₹4,500 and ₹10,800 strong warnings) | Demonstration thresholds, not validated fraud rules |
| Related-amount explanation | `related_amount_reason` and its wording | U `test_payment_templates`, `test_payment_templates_hi` | MB E, prevent | not live | Not tested against Gemini |
| Bilingual interface | `frontend/src/lib/copy.ts`, `incidentCopy.ts`; backend Hindi templates | FU (key parity); U `test_payment_templates_hi` | MB responsive (Hindi, 642 checks), C | LB (Hindi screenshot journey) | Hindi not reviewed by a native speaker |
| Voice input | `hooks/useVoiceInput.ts`, `useSpeech.ts` (browser Web Speech API, consent first) | FU (copy) | 6A browser checks with a speech test double (those scripts were not preserved) | not live | Depends on the browser's speech service (may be external); not tested on real devices or Safari |

## PROTECT

| Capability | Implementation | Tests | Browser | Live | Remaining limitation |
|---|---|---|---|---|---|
| Standalone and linked intake | `IncidentJourney.tsx`, `IntakeSteps.tsx`; plan with `analysis_id`/`assessment_id` | U `test_incident_plan`, `test_incident_contract`; FU `incidentFacts.test` | MB protect A, B; journeys F, G, H | LB (linked from the ₹4,999 warning) | Standalone not tested live |
| Payment status | status-dependent fields and clearing (`withPaymentStatus`) | FU `incidentFacts.test`; U `test_incident_facts` | MB protect C, D, G; journeys F | LB ("I made the payment") | — |
| Sensitive-information categories | kinds only (OTP, UPI PIN, card, password, other), no value fields | U `test_incident_privacy`, `test_redaction` | MB protect J; journeys H | not live | — |
| Personalised guidance | `services/incidents/plan.py`, `guidance.py`, `classify.py` | U `test_incident_plan`, `test_incident_classify`, `test_incident_walkthroughs` | MB protect, journeys F, H | LB (plan for the reported overpayment) | Guidance is general, not legal or financial advice |
| Official resources | `core/protection_resources.json`, `ProtectionPlanView.tsx` (https official hosts, noopener, tel:) | U `test_protection_resources` | MB protect I; journeys H | not opened live | Resource details last checked by the team (`protection-resource-review.md`); links not opened in tests |
| Customer-reported financial facts | strict parser (`lib/money.ts`), server discrepancy with `basis: customer_reported` | FU `money.test`, `incidentFacts.test`; U `test_incident_financial_regression` | MB protect E, F; journeys G | LB (₹4,500 reported) | Never bank-verified |

## RESOLVE

| Capability | Implementation | Tests | Browser | Live | Remaining limitation |
|---|---|---|---|---|---|
| Incident creation | `POST /incidents`, `IncidentReview.tsx` (confirmation box) | U `test_incidents`, `test_incident_contract`; DB `test_incident_repository` | MB protect N, T; journeys G, H | LB (201) | Not idempotent by design; timeout explained, not retried |
| Incident editing | `PATCH update_facts` (complete facts) | U `test_incident_lifecycle`, `test_incidents`; FU | MB protect-edit Q, R; resolve N | not live | Not tested against hosted DB |
| Persistence | `repositories` (memory, PostgreSQL), migration `0004` | DB 153; U `test_incident_app_postgres` | MB journeys on local PostgreSQL (48) | LB (same incident after restart) | Full browser reload not tested |
| Standard complaint | `services/incidents/draft_templates.py` | U `test_incident_draft`, `test_incident_draft_walkthroughs` | MB resolve F, G; journeys G | LB | — |
| AI-assisted complaint | `services/incidents/draft.py`, `ai/gemini.py`, complaint prompt `v2`, `draft_validation.py` | U `test_gemini_draft`, `test_complaint_prompt_v2`, `test_incidents_gemini` | MB resolve J, K (mock) | LB (English, correct amounts; `incident.draft_stored` `ai`); LK | Hindi AI complaint not tested live |
| Consent | per-request unticked box; `consent_external_ai: true` only after it | U `test_incidents` (422 without consent); FU `resolve.test` | MB resolve I, J | LB (live notice shown) | — |
| Allowance | `ai_drafts` (default 3), `409 draft_limit_reached` | U `test_incidents`, `test_incident_financial_regression`; FU | MB resolve Q | **Live decrement not checked** | Per incident only |
| Stale draft | server `draft_state: stale`, `stale_draft_notice` | U `test_incident_draft`, `test_incident_lifecycle`; FU | MB resolve N–P; journeys I | not live | — |
| Customer review | `PATCH mark_reviewed` | U `test_incident_lifecycle`, `test_incidents` | MB resolve M | LB | The customer's own check, not external verification |
| Reported external submission | `PATCH report_external_submission`, `verified: false` | U `test_incident_lifecycle`, `test_incidents`, `test_incident_schemas` | MB resolve T, U | LB | Not verified; Kavach sends nothing |
| Incident closure | `PATCH close`, read-only afterwards | U `test_incident_lifecycle` | MB resolve V, W | LB ("Closed by you") | No reopening |
| Copy complaint | exact `copy_text`, manual fallback (`DraftPreview.tsx`) | FU `resolve.test` | MB resolve H (capture double), clipboard denied (double) | LB (real macOS clipboard into TextEdit) | Safari not tested |
| Session isolation | `X-Demo-Session-Id`, identical 404 for other sessions | U `test_incidents`, `test_incident_contract`, `test_retrieval`; DB `test_incident_app_postgres`, `test_incident_security` (migration privileges) | MB protect-edit V; resolve Z | LB (direct API 404) | The session id is not authentication |

## Deferred (not part of this MVP)

Phase 4 items stay deferred: Isolation Forest anomaly detection, multilingual voice assistance beyond the browser's
speech input, trusted-contact assistance, RAG, an AI evaluation harness. Also out of scope: real payments, real
complaint submission or tracking, PDF export or sharing, editing a saved draft, an incident list or recovery after a
full reload, authentication.
