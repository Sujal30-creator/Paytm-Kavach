# Full product integration audit (6B.4) and final refinement (6C)

Scope: the complete Kavach demo (PREVENT, PROTECT, RESOLVE) as a customer uses it, against the backend's 14 API
operations. Synthetic data only. No live AI, no hosted database, no deployment.

## Evidence labels

| Label | Meaning |
|---|---|
| **[UI]** | Real clicks in headless Chrome against the production Next.js build and a local backend |
| **[API]** | Direct HTTP calls to the backend, not customer UI coverage |
| **[PG]** | Backend running on the local disposable `kavach_test` PostgreSQL database |
| **[double]** | A controlled test double injected into the page (named in each case) |
| **[measured]** | Automated layout measurement |
| **[visual]** | A person looked at the screenshot |
| **[unit]** | Node unit test with committed API examples |
| **[unverified]** | Not exercised in this audit |

## Environment

- Branch `feature/kavach-frontend-redesign`, baseline commit `9e37560` (RESOLVE). The changes in this audit are uncommitted.
- macOS, Node 24, Chrome headless (DevTools protocol), Python 3.11 with `uv`.
- Frontend: `next build` and `next start` (production), `NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:54672`.
- Backend memory runs: `AI_PROVIDER=mock`, `PERSISTENCE_MODE=memory`, started from a temporary directory with a minimal
  environment, so no `.env` was read.
- Backend PostgreSQL run: the same, with `PERSISTENCE_MODE=postgres`, `DB_SSL_MODE=disable` and `DATABASE_URL` set to
  `TEST_DATABASE_URL` after checking it is loopback, named `kavach_test`, driver `postgresql+asyncpg`. Migration revision
  of the test database: `0004 (head)`. No URL or credential was printed.
- OpenAPI generated offline from `create_app()` in mock mode: 14 operations, 115 schemas.

## The 14 API operations

**Counts (corrected in 6C.1).** Earlier summaries said "12 integrated, 3 unused", which adds up to 15. The accurate
counts, from the frontend imports, the client module and the browser network records:

| Category | Count | Operations |
|---|---|---|
| Backend operations available (OpenAPI) | **14** | 1–14 below |
| Operations with a typed frontend client function | **13** | all except `GET /health` |
| Operations invoked by the active customer UI | **11** | 2, 3, 4, 6, 7, 9, 10, 11, 12, 13, 14 |
| Client functions with no active UI use | **2** | 5 `getAnalysis`, 8 `getAssessment` |
| Deliberately backend-only (no client) | **1** | 1 `GET /health` |

11 + 2 + 1 = 14. A client function existing is not counted as UI use: `getAnalysis` and `getAssessment` are imported by
no component (source search) and never appear in the recorded browser traffic. `getReadiness` is used (request counted
once per load in `protect.mjs`).

All calls go through `requestApi` in `frontend/src/lib/kavach.ts`: base URL from `NEXT_PUBLIC_API_BASE_URL`, the
`X-Demo-Session-Id` header (a UUID in `sessionStorage`, the only value kept in browser storage) unless noted, the
standard error envelope, `Retry-After`, cancellation, and a timeout (15 s, or 75 s for AI work). **No mutation is
retried automatically.** After an uncertain outcome the UI reads the record back instead.

| # | Operation | Client | UI location | Session | Timeout | Retry | Status | Evidence |
|---|---|---|---|---|---|---|---|---|
| 1 | `GET /health` | none | none | no | | | **Backend-only** (platform liveness) | [API] |
| 2 | `GET /api/v1/health/ready` | `getReadiness` | App open, after a connection failure; footer mode; AI disclosure | no | 15 s | none (no timer) | Required, integrated | [UI] [unit] |
| 3 | `POST /analysis/text` | `analyseText` | Request screen, Analyse | yes | 75 s | none | Required | [UI] journeys A, B, E, J |
| 4 | `POST /analysis/image` | `analyseImage` | Request screen, screenshot | yes | 75 s | none | Required | [UI] C, D; [PG] |
| 5 | `GET /analysis/{id}` | `getAnalysis` | none | yes | 15 s | | **Optional, not used.** The analysis stays in memory; there is no reload recovery. Client kept and typed | [API] [PG] |
| 6 | `POST /analysis/{id}/confirm` | `confirmAmount` | Result, "Please confirm the amount" | yes | 15 s | none | Required | [UI] C, D; [double] stale |
| 7 | `POST /payments/assess` | `assessPayment` | Checkout, "Check payment" | yes | 15 s | none | Required | [UI] A–E |
| 8 | `GET /payments/assessments/{id}` | `getAssessment` | none | yes | 15 s | | **Optional, not used**, same reason as 5 | [API] [PG] |
| 9 | `GET /demo/merchants` | `getMerchants` | Checkout recipient list | no (public demo data) | 15 s | customer "Try again" | Required | [UI] |
| 10 | `POST /protection/plan` | `getProtectionPlan` | Help: linked context read, plan screen | yes | 15 s | none (customer Try again) | Required | [UI] F, G, H |
| 11 | `POST /incidents` | `createIncident` | Review, "Create incident record" | yes | 15 s | never (create timeout explained) | Required | [UI] G, H, I |
| 12 | `GET /incidents/{id}` | `getIncident` | Resume, Refresh, after any uncertain change | yes | 15 s | customer only | Required | [UI] J, Z |
| 13 | `PATCH /incidents/{id}` | `patchIncident` | Edit (`update_facts`), review, external submission, close | yes | 15 s | never | Required | [UI] G, I; [PG] |
| 14 | `POST /incidents/{id}/draft` | `draftIncident` | Complaint tab | yes | 15 s template, 75 s AI | never | Required | [UI] G, I, Hindi; [PG] |

Contract checks [unit] [API]:
- Every backend enum used by the UI has a TypeScript literal or a label in both languages (compared against the
  generated OpenAPI). Fields the UI only displays (for example `AmountRole`, `SignalCode`) are typed as `string` and
  mapped to labels, so an unknown future value degrades to a generic label rather than breaking.
- Every backend error code is branched on by code, or by status class, except `internal_error` and
  `method_not_allowed` (generic message is correct) and, before this audit, `invalid_image` (fixed, see F-03).
- Nullable amounts stay `null` (never `0`): `buildFacts` sends `null` for empty or inapplicable amounts [unit].
- The frontend AI timeout (75 s) is longer than the backend's total AI budget (`AI_REQUEST_TIMEOUT_SECONDS=45`), so the
  browser does not stop before the server would.

## Customer journeys

All [UI] against the production build and the mock memory backend, `frontend/scripts/browser/journeys.mjs` (51 checks)
unless a different suite is named.

| Journey | Result | Notes |
|---|---|---|
| A. Overpayment prevention: ₹499 request, ₹4,999 to Sunrise Power | PASS | Strong warning "You may be paying ₹4,500 extra"; "Use the requested amount" fills 499.00; reassessed once: no detected mismatch; Finish says no payment was made |
| B. Recipient discrepancy: ₹799 gas, wrong merchant | PASS | "The selected recipient is different" with a zero amount difference; not "No mismatch"; corrected to Nilgiri Gas: no mismatch |
| C. Hindi screenshot ₹1,200, ₹12,000 | PASS | Confirmation first; one confirm; reassessment ₹10,800; completed in Hindi |
| D. Corrected screenshot ₹1,250 | PASS | ₹10,750; customer-corrected provenance and the original ₹1,200 reading visible |
| E. Multiple amounts (1,500 total, 1,000 paid, 500 requested), enter ₹1,500 | PASS | ₹1,000 difference and the total-due explanation |
| F. Unpaid protection from the warning | PASS | Nothing preselected; `not_made`, no amounts sent, no discrepancy, no loss/refund/transfer wording |
| G. Complete resolution from the warning | PASS | Linked plan ₹4,500 (customer-reported); create; template; mock AI with fresh consent (one request); copy exact `copy_text` [double clipboard capture]; review; submission `verified:false`; close read-only; no ids/amounts/complaint text in storage, cookies or URL; only the configured backend contacted |
| H. Standalone unauthorised payment | PASS | Immediate steps, official resources with https/noopener links and `tel:1930`; incident created; no fraud finding |
| I. Regeneration | PASS | Amount edit makes the server mark the draft stale; no copy or review; regenerated ₹5,999/₹5,500; AI needs new consent |
| J. Failures | PASS | Rate limit with Retry-After [double 429]; stale confirmation [double 409]; invalid candidate [double 422]; expired analysis (backend restart); duplicate clicks (one request); late answer after new session [double delayed]; plus the cases below |

Failure cases covered in the other suites [UI]: backend unavailable and recovery, create timeout [double hang], other
session and expired incident (`protect-edit.mjs`); AI provider failure [double 503], AI timeout and read-back [double
hang], exhausted allowance (real: three mock AI drafts, then the UI and a 409 [API]), clipboard denied [double], lost
PATCH answer [double], leaving while a draft is pending [double delay] (`resolve.mjs`).

## Local PostgreSQL

- `uv run pytest -m db`: **153 passed** against `kavach_test` [PG].
- Direct API run with the backend on PostgreSQL (`/tmp`, not committed): **23/23** [PG][API]. Text analysis, screenshot
  analysis, confirmation, reassessment (₹10,800), assessment (₹4,500 strong warning), plan, incident (`durable`),
  template draft, mock AI draft (allowance 2 of 3), review, external submission (`verified:false`), close. After a
  backend restart, the same session reads the analysis, assessment and incident unchanged (same revision and
  `copy_text`) and the closed incident still refuses changes (409). Another session gets 404 on all three. Readiness
  reported `ai_provider: mock` throughout: no real AI.
- Browser journeys A–J against the PostgreSQL backend: **48/48** [UI][PG] (the three restart-based checks need the suite to control the backend and are covered by the API run above).

## Financial correctness

- Every difference shown comes from the server (`amounts.comparison`, `plan.discrepancy`, `draft.discrepancy`). The UI
  never computes one [unit][UI].
- Proposed amounts are never treated as paid: from a warning, help starts with nothing selected, the proposed ₹4,999
  is described as "a proposed payment, not money that moved", and an unpaid answer sends no amounts [UI F].
- Strict parser: `4999,00` refused on blur and on Next; `4,999` becomes `4999.00`; empty stays `null` [unit][UI].
- The intended-amount suggestion from a linked check fills only on click and keeps its provenance [UI G].
- Customer-corrected screenshot amounts are labelled as such [UI D].

## Privacy

- Browser storage: only `kavach-demo-session` (a random UUID). No ids, amounts, descriptions, handles, complaint text or
  submission details in storage, cookies or the URL [UI G, protect].
- Network: the browser contacts only the configured backend; no AI provider, Supabase or external URL [UI G]. Official
  resource links open only when pressed, in a new tab with `noopener noreferrer` [UI H].
- Client bundle: no API keys, database URLs, Supabase hosts or AI endpoints (pattern scan of `.next/static`). The only
  backend address is the build-time public API URL [measured].
- Console: no `console.log` in application code; suites assert no console errors in the main journeys. Deliberate 409
  API probes are the only logged failures [UI].
- No `dangerouslySetInnerHTML` or `innerHTML`; complaint text is rendered as text [source].
- AI consent: an unticked box for each AI request; the body carries `consent_external_ai: true` only after it is ticked;
  consent is cleared after every request [UI][unit]. The disclosure follows readiness (mock, live or unknown) and
  matches the backend design: only language, concern type and draft kind are sent to Gemini in live mode.
- Wording reviewed: redaction is described as best effort, expiry as "can no longer be opened" (physical cleanup is
  manual), New session as "does not delete records on the server". No security certification is claimed.

## Accessibility

- Incident sections use the WAI-ARIA tabs pattern: `tablist`, `tab` with `aria-selected`/`aria-controls`, roving
  `tabindex`, arrow keys with wrap, Home and End, `tabpanel` labelled by its tab [UI keyboard][unit].
- Dialogs: native `<dialog>` with `showModal` (focus contained, background inert), Escape cancels, safe action focused,
  focus returned to the opener [UI].
- Keyboard-only: intake to creation, sections, draft, copy, review, submission and close [UI].
- 44 px targets, no sideways scroll, no clipped text, amounts not wrapped, buttons not overlapping, dialogs inside the
  viewport with side margins, at 10 sizes × English and Hindi × 100% and 200% text, plus reduced motion [measured].
- Not tested: screen readers, Safari or WebKit (not installed; no new dependency added) [unverified].

## Findings

| Id | Severity | Finding | Status |
|---|---|---|---|
| F-01 | P1 | Shared dialog pinned to the top left on every screen size: the global margin reset removed the native `<dialog>` centring (measured `x=0, y=0`, computed `margin: 0`) | **Fixed**: `inset: 0; margin: auto; height: fit-content; max-height: 100dvh − 2rem; overflow-y: auto`; page scroll locked while open. Measured centred (390: x 19, y 275) |
| F-02 | P1 | Incident page too long on mobile: complaint, guidance, progress and management in one column | **Fixed**: header plus Overview, Protection and Complaint sections (tabs); draft options collapsed behind "Prepare another draft" once a draft exists |
| F-03 | P2 | `invalid_image` (422) showed the generic "input could not be processed" message | **Fixed**: mapped to "Choose a PNG, JPEG or WebP image under 5 MiB" [unit] |
| F-04 | P2 (backend, tests only) | 4 offline tests in `tests/unit/test_demo_incident.py` failed once the real date passed 16 Dec 2026: `scripts/demo_incident_journey.py` sent `incident_date` = real UTC yesterday, while the test application's clock is fixed at `2026-12-15T10:00Z`, so the server correctly refused the date as in the future (`422`) | **Fixed in 6C.1** (see below) |
| F-05 | P2 | Home with a linked payment check still open asks "Leave this screen?" even after the incident is closed | Expected: the payment check on screen would be cleared. Kept |
| F-06 | P2 | `GET /analysis/{id}` and `GET /payments/assessments/{id}` are not used, so a full page reload loses the journey | Known limitation (no identifiers in storage by design) |
| F-07 | P2 | Hindi copy is machine-written | Needs native review |
| F-08 | P2 | Backend `meta.notice` is English only, `plan.meta.translation_note` is a developer note | Frontend shows localised equivalents; contract unchanged |

No P0 findings.

## Quality gates (final)

| Gate | Result |
|---|---|
| Frontend `npm ci` (clean copy of Git-visible files, 273 files) | 0 vulnerabilities |
| `npm run lint`, `npm run typecheck`, `npm run build` (real tree and clean copy) | pass |
| `npm test` | 237/237 |
| `KAVACH_START_BACKEND=1 npm run test:browser` against the clean-copy production build | 898/898: prevent 15, protect 50, protect-edit 48, resolve 92, journeys 51, responsive 642 |
| Backend `uv sync --locked`, `ruff check`, `ruff format --check` | pass |
| Backend `uv run pytest` (offline) | 6C: 3043 passed, 4 failed (F-04). **6C.1: 3056 passed, twice** |
| Backend `uv run pytest -m db` on `kavach_test` | 153/153 |

## F-04 correction (6C.1)

- **Reproduced** on 17 Dec 2026: `uv run pytest tests/unit/test_demo_incident.py` → 4 failed, 16 passed (the hero, both
  "all scenarios" runs and the wrong-answer test; each creates an incident with yesterday's date).
- **Root cause:** two clocks. The demo script computed `(datetime.now(UTC) - 1 day).date()` from the system calendar;
  the application under test checks `incident_date <= customer_today(now)` with its injected fixed clock. As the real
  calendar moved past the fixed clock, the script's "yesterday" became the server's future. The script also used the
  UTC calendar rather than the server's India calendar.
- **Fix (`backend/scripts/demo_incident_journey.py`):** `Api` carries a `clock` (real UTC time by default); `run()`
  takes an optional `clock` and gives it to every scenario's `Api`; `yesterday(now)` returns the previous **India
  calendar** day using the application's own `customer_today` (no second copy of the timezone rule); `facts()` takes the
  `Api` so every incident date comes from that clock. Standalone runs need no new argument.
- **Tests (`backend/tests/unit/test_demo_incident.py`):** the fixture shares the application's `Clock` with
  `demo.run(..., clock=...)`. New tests: `yesterday` at the fixed clock, a month boundary (1 Mar 2027 → 28 Feb), a leap
  year (1 Mar 2028 → 29 Feb), a year boundary (1 Jan 2027 → 31 Dec 2026), India just after midnight while UTC is still
  the previous day (19:00Z → India 17 Dec → 16 Dec) and just before midnight; a full scenario against clocks 400 days
  later, 30 days earlier and at the fixed clock, checking the exact date sent; a standalone run using real aware time;
  and a genuinely future date still refused with `incident_date_in_future`. Production validation is unchanged.
- **Other scripts checked:** `verify_live_incident_journey.py` and `verify_live_payment_journey.py` already take an
  injected `today`, and their tests pin it to the same fixed clock; the backup and migration utilities do not send
  incident dates. Not affected, not changed.
- **Results:** affected file 29/29; full offline suite **3056 passed** on two consecutive runs; `ruff check`, `ruff format
  --check` and `uv sync --locked` pass; `pytest -m db` on the verified local `kavach_test` **153 passed**.

## Test categories and safety

| Category | What | External calls | Data |
|---|---|---|---|
| Safe offline | `uv run pytest` (default markers exclude `db` and `live_ai`), `npm test`, lint, typecheck | none | in-process |
| Local PostgreSQL | `uv run pytest -m db` (refuses anything but loopback `kavach_test`); a backend started by the developer on `kavach_test` with mock AI | none | local disposable database |
| Mock browser | `npm run test:browser` with `KAVACH_START_BACKEND=1` (backend started by the suite: mock AI, memory, minimal environment, no `.env`) | none | in-memory |
| Mock browser on local PostgreSQL | the suites against a developer-started mock backend on `kavach_test`, only with `KAVACH_ALLOW_LOCAL_POSTGRES=1` | none | local disposable database |
| Developer-authorised live | `docs/live-verification-checklist.md`, run by hand | Gemini (billable), hosted Supabase | synthetic data in hosted storage |

Browser suite guards (`frontend/scripts/browser/lib.mjs`, verified in 6C.1): both addresses must be loopback (a hosted
frontend or API URL is refused); the API must answer readiness like a Kavach backend (an unrelated server is refused);
`ai_provider` and `ai_execution_mode` must both be `mock` (a live backend is refused); a PostgreSQL backend is refused
unless `KAVACH_ALLOW_LOCAL_POSTGRES=1` (readiness cannot show which database it is, so the developer confirms it is
`kavach_test`); and inside the page, any fetch to an origin other than the configured frontend and API is blocked, so a
frontend built with a different `NEXT_PUBLIC_API_BASE_URL` cannot reach it. The suites never consume Gemini requests.

## Known limitations

- Live Gemini text, image and complaint drafting not exercised here (mock only).
- Safari/WebKit, real mobile devices and screen readers not tested.
- The real system clipboard is not written in headless Chrome; copy is verified with a capture double.
- Complaint edits are not saved (no backend support). No PDF or sharing.
- No list endpoint: an incident cannot be reopened after a full reload or a new session.

## Remaining live verification

The developer ran [live-verification-checklist.md](live-verification-checklist.md) on 17 December 2026 (commit
`16db0a3`); results and the unverified items are in
[final-live-integration-verification.md](final-live-integration-verification.md). Capability mapping:
[mvp-completion-checklist.md](mvp-completion-checklist.md). Deployment review:
[release-readiness.md](release-readiness.md).
