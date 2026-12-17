# Final live integration verification (Prompt 6D.1, recorded in 6D.2)

A **developer-run synthetic smoke test** of the complete frontend against live Gemini and hosted Supabase
PostgreSQL, on 17 December 2026. It shows that the core hackathon MVP journeys work end to end with the live services.
It is not a measure of AI accuracy, production reliability, security or real fraud detection, and no payment network
was involved. **No deployment platform was used:** the frontend and backend ran on the developer's Mac.

The agent did not run, repeat or observe any live request. Everything in the "live" sections below is evidence the
developer reported. No credential, connection string, project reference, session id, request id, analysis,
assessment or incident id, or demo reference is recorded here.

## Evidence attribution

| Label | Source |
|---|---|
| **[DEV-BROWSER]** | What the developer saw in Chrome |
| **[DEV-LOG]** | Backend request logs and events the developer supplied (status, duration, event fields) |
| **[DEV-API]** | A direct HTTP call the developer made |
| **[MOCK-AUTO]** | Earlier automated browser suites against the production build and the mock backend (898 checks, `docs/full-product-integration-audit.md`) |
| **[DB-AUTO]** | Earlier and current `pytest -m db` runs on the local disposable `kavach_test` database (153) |
| **[LIVE-BACKEND]** | Earlier developer-run backend-only live checks (`docs/phase1-live-integration.md`, `phase2-live-integration.md`, `phase3-live-integration.md`) |

## Baseline and architecture

- Commit `16db0a3` ("feat(integration): finalise Kavach product experience and end-to-end verification") on
  `feature/kavach-frontend-redesign`, pushed, working tree clean (developer-reported; the agent confirmed the commit and
  a clean tree on 17 Dec 2026).
- Browser: Google Chrome on macOS. Frontend: Next.js production build served at `http://localhost:3000`.
- Backend: FastAPI at `http://127.0.0.1:8000`, run locally.
- Hosted services: Gemini (`gemini-3.1-flash-lite`) and Supabase PostgreSQL through the Session Pooler.

| Setting | Value |
|---|---|
| `AI_PROVIDER` | `gemini` |
| `GEMINI_MODEL` | `gemini-3.1-flash-lite` |
| `PROMPT_VERSION` / `COMPLAINT_PROMPT_VERSION` | `v2` / `v2` |
| `PERSISTENCE_MODE` / `DB_SSL_MODE` | `postgres` / `require` |
| `AI_MAX_RETRIES` | `1` |
| Alembic current / heads | `0004 (head)` / `0004 (head)` |

## Infrastructure [DEV-API]

| Check | Result |
|---|---|
| `GET /health` | 200, `status: ok`, `version: 0.1.0` |
| `GET /api/v1/health/ready` | 200, `ready`; modes `gemini` / `live` / `postgres`; dependencies: AI provider `configured`, database `operational`, analysis store `operational` |
| CORS preflight `OPTIONS /api/v1/analysis/text` | 200; allowed origin `http://localhost:3000`; methods included GET, POST, PATCH, OPTIONS |
| Frontend root | 200 |

## PREVENT, English text

| Step | Evidence | Result |
|---|---|---|
| Text analysis of the synthetic ₹499 electricity request (Sunrise Power) | [DEV-LOG] `POST /api/v1/analysis/text` 201, 3953.94 ms, provider Gemini, prompt `v2`, input `text` | Pass |
| Extracted fields | [DEV-BROWSER] requested ₹499.00 INR, grounding `grounded`, amount ambiguity false, intent `payment_request`, category `utility_bill` | Pass |
| ₹4,999 to Sunrise Power Ltd (synthetic directory match) | [DEV-LOG] `POST /api/v1/payments/assess` 201, 2965.79 ms, `strong_warning`, confirmation `not_needed` | Pass |
| Warning | [DEV-BROWSER] "You may be paying ₹4,500 extra"; the page said a synthetic directory match does not verify the recipient or approve or block a payment. No payment was executed | Pass |

## PROTECT and RESOLVE, linked journey

| Step | Evidence | Result |
|---|---|---|
| Get help from the warning; the customer reported ₹499 intended, ₹4,999 paid | [DEV-BROWSER] | Pass |
| Protection plan | [DEV-LOG] two `POST /api/v1/protection/plan` 200 (1832.32 ms, 1680.81 ms). See "Two plan requests" | Pass |
| Incident creation | [DEV-LOG] `POST /api/v1/incidents` 201, 4906.24 ms. [DEV-BROWSER] demo reference, "Guidance available", expiry, ₹4,500 reported difference, customer-reported payment distinguished from bank-verified information | Pass |
| Standard complaint | [DEV-BROWSER] generated | Pass |
| Live AI consent notice | [DEV-BROWSER] appeared before the AI request | Pass |
| AI-assisted complaint | [DEV-BROWSER] generated with the correct amounts. [DEV-LOG] event `incident.draft_stored`, `draft_mode: ai`; complaint prompt `v2` configured | Pass |
| Draft requests | [DEV-LOG] two `POST /api/v1/incidents/{id}/draft` 200 (4496.13 ms, 6631.03 ms). Which request was the template and which the AI draft is not attributed here | Pass |
| Copy complaint | [DEV-BROWSER] copied with the real macOS clipboard and pasted into TextEdit | Pass |
| Customer review, reported external submission, closure | [DEV-BROWSER] all three recorded; "Closed by you" shown. [DEV-LOG] three `PATCH /api/v1/incidents/{id}` 200 (3362.66, 3517.73, 3548.05 ms). Durations are not attributed to individual actions | Pass |
| AI allowance 3 → 2 | not checked | **Unverified (live)** |

No external organisation received a complaint: the external submission is the customer's own report, unverified by
Kavach. The incident was not independently verified, financially resolved or refunded.

## Persistence and isolation

| Step | Evidence | Result |
|---|---|---|
| Backend restart, readiness | [DEV-API] 200, Gemini configured, PostgreSQL operational | Pass |
| Same session reads the incident | [DEV-LOG] `GET /api/v1/incidents/{id}` 200, 3068.72 ms. [DEV-BROWSER] the same incident and complaint appeared | Pass |
| Another random session | [DEV-API] 404 `incident_not_found`, 838.92 ms | Pass |
| New session confirmation | [DEV-BROWSER] worked as designed | Pass |
| Full browser reload | not tested: the original tab stayed open during the restart | **Not tested** |

## PREVENT, Hindi screenshot

| Step | Evidence | Result |
|---|---|---|
| Upload `backend/tests/ai/eval/images/hi_electricity_1200.png`, Hindi interface | [DEV-LOG] `POST /api/v1/analysis/image` 201, 10718.41 ms; event `analysis.created`, provider Gemini, prompt `v2`, input `image`. [DEV-BROWSER] reading ₹1,200 shown | Pass |
| ₹12,000 proposed | [DEV-LOG] `POST /api/v1/payments/assess` 201, 3088.69 ms, `confirmation_required`, confirmation `required` | Pass |
| Customer confirms ₹1,200 | [DEV-LOG] `POST /api/v1/analysis/{id}/confirm` 200, 2852.34 ms; event `payment.confirmed`, `customer_confirmed` | Pass |
| Final assessment | [DEV-LOG] `POST /api/v1/payments/assess` 201, 2630.32 ms, `strong_warning`, `customer_confirmed` | Pass |
| Warning | [DEV-BROWSER] "आप ₹10,800 अतिरिक्त भुगतान कर सकते हैं"; confirmed ₹1,200, proposed ₹12,000, ₹10,800; a name-only recipient-match limitation was shown | Pass |
| `detected_language`, `requested_amount_grounding` of the image response | not in the supplied evidence. Expected by design: screenshot amounts are `not_checkable` until the customer confirms | **Not observed** |

The screenshot reading was confirmed by the customer before the final comparison. It was not verified by any bank,
merchant or payment network.

## Observed durations [DEV-LOG]

| Request | Duration |
|---|---|
| Text analysis (Gemini) | 3953.94 ms |
| Image analysis (Gemini) | 10718.41 ms |
| Assessments | 2965.79, 3088.69, 2630.32 ms |
| Confirmation | 2852.34 ms |
| Protection plans | 1832.32, 1680.81 ms |
| Incident creation | 4906.24 ms |
| Drafts (template and AI, not attributed) | 4496.13, 6631.03 ms |
| Incident changes (review, submission, close, not attributed) | 3362.66, 3517.73, 3548.05 ms |
| Incident read after restart | 3068.72 ms |
| Other-session read (404) | 838.92 ms |

Non-AI requests took 1.7–4.9 s, likely dominated by round trips to the hosted database from a local backend (not
measured separately). All were within the frontend's 15 s limit; AI requests were within the 75 s browser limit and the
backend's 45 s AI budget. Durations are single observations, not performance measurements.

## Two plan requests

The frontend (read-only review of `frontend/src/components/incident/IncidentJourney.tsx`) sends
`POST /api/v1/protection/plan` from three places:

1. **Linked entry, once on opening Get help from a payment result** (`useEffect` on `analysis_id`/`assessment_id`):
   a context read with only the two identifiers and the language. It returns the labelled intended-amount suggestion
   ("Use ₹499") and the proposed-payment note. This is designed behaviour (6B.1) and the mock suite asserts exactly one
   such read [MOCK-AUTO].
2. **Next on the details step**, when the answers differ from the plan already shown: the plan for the customer's facts.
3. **Explicit customer actions only:** "Show these steps in …" after a language change, and "Try again" after an error.

A linked journey therefore normally sends **two** plan requests. That matches the two observed. Without the request
bodies it cannot be proven which path each came from, but the observation is consistent with expected navigation, not
a redundant request. Plans are stateless and never call AI, so a repeat would cost only latency. Incidents were created
once (one `POST /api/v1/incidents`). No change was made.

## Unverified or not observed

- Live AI allowance decrement 3 → 2 (covered by the mock browser suites and backend allowance tests, not observed live).
- Which draft request was the template and which the AI draft; which PATCH was which action.
- Provider attempt counts, tokens and raw model responses (not supplied; none are claimed).
- Image response `detected_language` and `requested_amount_grounding`.
- A full browser reload after restart; Safari, other browsers, mobile devices, screen readers.
- A Hindi AI complaint against Gemini (not run; optional by design).
- Hosted deployment on Render or Vercel.

## Known limitations

- Synthetic data and a single smoke run: no accuracy, robustness or load claim.
- The session id is not authentication; the API is open to anyone who can reach it.
- Rate and concurrency limits are per process, not a spending cap.
- Hindi copy is machine-written and not reviewed by a native speaker.
- No list endpoint: an incident cannot be reopened after a full reload or a new session.
- Physical deletion of expired records is manual (`purge-expired`).

## Assessment

For the synthetic hackathon MVP, the core PREVENT, PROTECT and RESOLVE journeys are **verified end to end against live
Gemini and hosted PostgreSQL, developer-reported**, with the gaps above. The release-readiness view is in
[release-readiness.md](release-readiness.md) and the capability matrix in
[mvp-completion-checklist.md](mvp-completion-checklist.md).
