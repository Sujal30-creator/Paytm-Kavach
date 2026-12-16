# Frontend and backend integration audit

Audit date: 16 December 2026. Audit only: no application code was changed. The only repository change from this task is
this document.

**Evidence types.** Every statement is tagged: **[SRC]** source inspection, **[API]** direct HTTP or OpenAPI check,
**[BROWSER]** an actual Chrome interaction (real mouse clicks, typed text, file chooser) driven over the DevTools
Protocol with a temporary profile, **[SIM]** a browser test with a synthetic double (voice only), **[NOT TESTED]**.
Nothing marked PASS was left untested.

## 1. Verdict

**The payment-verification journey (Phases 1 and 2) is integrated, works end to end in a real browser against the
mock backend, and is ready to demonstrate. The Phase 3 PROTECT and RESOLVE journey is not integrated at all: the
frontend has no client function, type, screen or control for the five Phase 3 operations.**

| Area | Verdict |
|---|---|
| Phase 1 and 2 journey (text, screenshot, confirmation, assessment, English and Hindi) | Ready |
| Phase 3 incident journey (plan, incident, drafts, review, closure) | Not started in the frontend |
| P0 defects found | **None** in the implemented flows |
| Quality gates (frontend and backend) | All pass |
| Deployment | No code blocker for the implemented flows. See section 14 |

Total of the browser scenario scripts: 3 genuine UI failures (all P1 or P2, listed in sections 5 and 12). Several
first runs failed because of mistakes in my test scripts (a missing session, a Hindi button label, an Enter key
without text, a deletion prompt). They were fixed and rerun. Only the corrected results are reported.

## 2. Git state [SRC]

| Item | Value |
|---|---|
| Integration branch | `testing-branch` |
| HEAD | `bf49f9c` fix(frontend): resolve ESLint compatibility, screenshot lifecycle and clean type checking |
| Backend ancestry | `sujal-backend-branch` (`0936612`, also `origin/sujal-backend-branch`) is an ancestor of HEAD |
| Frontend ancestry | `origin/feature/frontend` (`bde35bd`) is an ancestor of HEAD. There is no local `feature/frontend` branch |
| Working tree | clean before the audit. Git was used read-only |

First-parent history: `bf49f9c` on `bde35bd` (frontend merged with the backend) on `c7ae2c5` (the frontend commit).

## 3. Frontend architecture [SRC]

Next.js 16.5.1 App Router, React 19.3.1, TypeScript strict, Tailwind 4 plus hand-written CSS (`globals.css`, two
generations of `kv-*` rules). One route (`/`). One client component, `KavachWorkbench.tsx` (49 lines, about 27 KB,
minified style with one-letter state setters), renders a five-step flow: Home, Payment request, Understand, Checkout,
Protection (the payment result).

| File | Role |
|---|---|
| `src/app/layout.tsx`, `page.tsx` | shell. `<html lang="en">` is fixed |
| `src/components/KavachWorkbench.tsx` | the whole flow, state, voice, preview, errors, both languages |
| `src/lib/kavach.ts` | fetch client, session UUID, error mapping (6 operations) |
| `src/lib/types.ts` | response and request types (match OpenAPI, section 4) |
| `src/lib/money.ts` | BigInt-based amount parsing and Indian digit grouping (no floats) |
| `src/lib/labels.ts` | sample messages (match backend fixtures exactly) and some labels |
| `AnalysisSummary.tsx` (271 lines), `AssessmentResult.tsx` (539), `Icons.tsx` (116) | **unused**: nothing imports them |

State is React component state only. Raw text is not stored outside memory. The session UUID is the only browser
storage (section 9).

**What is real and what is not** [SRC, BROWSER]

| Item | Classification |
|---|---|
| Analysis, confirmation, assessment, merchant list, amounts, differences, outcomes, recipient comparison, warning body | real backend data |
| Sample message buttons | hard-coded text identical to backend fixture samples (checked programmatically for all six). They also prefill merchant and amount (for example the electricity sample prefills 4999.00) |
| Headline per outcome ("Stop and review your payment"), the one-line summary ("Amount difference: ₹4,500"), outcome icons | frontend wording derived deterministically from backend fields. No result is invented. The backend `warning.headline` is not used |
| Backend `signals`, `limitations`, `recommended_actions`, `warning.limitation_notes`, `analysis.result.explanation`, `observed_facts` | received and typed but **not displayed** (only `warning.body` appears, inside "Why this result?") |
| "Resolve · planned" card on Home | honest label, no functionality |
| Sound, vibration on a strong warning | frontend only. Sound is on by default and starts after the first Check click |

## 4. API contract audit

Method: OpenAPI 3 from the running mock backend (14 operations) compared with `frontend/src/lib/types.ts` and
`kavach.ts`, plus the captured browser network log. [API] [SRC] [BROWSER]

**Type compatibility.** For `AnalysisResponse`, `AnalysisResult`, `AnalysisMeta`, `ExtractedAmount`,
`ClaimedRecipient`, `MerchantDirectory`, `ProposedPayment`, `ConfirmationResponse`, `ExpectedAmount`, `Candidate`,
`Comparison`, `RecipientSummary` and `AssessmentResponse` the property sets are identical to OpenAPI (no missing and
no extra property). The enums `Outcome`, `RecipientStatus`, `AmountSource`, `ConfirmationState`, `Severity`,
`RecommendedAction` and `Grounding` are identical. Several nested interfaces have different names from the OpenAPI
schemas, so they were not compared by name.

**Request rules observed in the browser** [BROWSER]: JSON bodies carry `Content-Type: application/json`; the image
upload is multipart with the browser's own boundary (no manual content type); `X-Demo-Session-Id` is a UUID on every
session-scoped call and identical across a journey; money is always a decimal **string** (`"4999.00"`); `currency`
is `"INR"`; `recipient` is `null` when nothing is chosen (accepted); `language` is `en` or `hi`; `confirmation_id` is
sent after a confirmation. Cross-origin calls work: the backend exposes `X-Request-ID`, `Location` and `Retry-After`
and allows `GET, POST, PATCH, OPTIONS` and the session header for the configured origin only. [API]

| # | Operation | Frontend status | Evidence |
|---|---|---|---|
| 1 | `GET /health` | intentionally backend-only (platform liveness). No client call | [API] |
| 2 | `GET /api/v1/health/ready` | **missing** (no readiness or mode banner in the UI). P2 | [SRC] |
| 3 | `POST /api/v1/analysis/text` | integrated, browser-tested | scenarios A to D, H, I, K, M |
| 4 | `POST /api/v1/analysis/image` | integrated, browser-tested | scenarios E to G |
| 5 | `GET /api/v1/analysis/{analysis_id}` | client function present but unused (`kavach.ts:173`) | session isolation checked through API calls from the browser, not a UI control |
| 6 | `POST /api/v1/analysis/{analysis_id}/confirm` | integrated, browser-tested | E, F, G |
| 7 | `POST /api/v1/payments/assess` | integrated, browser-tested | all payment scenarios |
| 8 | `GET /api/v1/payments/assessments/{assessment_id}` | client function present but unused (`kavach.ts:190`) | [SRC] |
| 9 | `GET /api/v1/demo/merchants` | integrated, browser-tested | recipient list, retry control (M) |
| 10 | `POST /api/v1/protection/plan` | **missing** | no client, type or UI |
| 11 | `POST /api/v1/incidents` | **missing** | same |
| 12 | `GET /api/v1/incidents/{incident_id}` | **missing** | same |
| 13 | `PATCH /api/v1/incidents/{incident_id}` | **missing** | same |
| 14 | `POST /api/v1/incidents/{incident_id}/draft` | **missing** | same |

**Errors, timeouts, retries** [SRC] [BROWSER]
- Error envelope parsed (`code`, `message`, `details`, `request_id`). Status mapping in `failure()`
  (`KavachWorkbench.tsx:26`): 404 expired (and returns to step 1), 409 stale confirmation (returns to Checkout), 413
  too large, 422 invalid, 0, 429 and 503 unavailable, everything else (including 502 and 504) a generic "Something
  went wrong".
- `Retry-After` is parsed (`kavach.ts:60`) but never shown.
- **No client-side timeout** (`fetch` has no `AbortController`). Fine for mock mode. Live AI analysis, and the Phase 3
  AI draft (about 30 s observed), will need one (section 11).
- No automatic retry. The Analyse and Check buttons are disabled while a request runs, and a ref lock prevents a double
  click from sending two requests (verified, scenario M).
- Frontend caps amounts at 10,000,000.00, equal to the backend default `MAX_MONEY_AMOUNT` (the backend accepts
  10000000.00 and rejects 10000000.01 [API]). The cap is hard-coded in `money.ts`, so it drifts if the backend setting
  changes. P2.

## 5. Browser scenarios A to N

Environment: isolated mock backend (`AI_PROVIDER=mock`, `PERSISTENCE_MODE=memory`, prompts v1) on a free port,
readiness checked first; production frontend (`next build` plus `next start`) from a clean copy of HEAD; a fresh
browser context per session; no live AI, no database. Controls were clicked with real mouse events and typed with real
text input. Native `<select>` values were set through the value setter plus a change event (no picker in headless
Chrome).

| Scenario | Result | Observed |
|---|---|---|
| A Overpayment (499 vs 4999, Sunrise Power) | **PASS** | Request amount `"4999.00"` string with `merchant_id`. `strong_warning`, expected 499.00, difference 4500.00 `over`, recipient identifier match. UI: "Stop and review your payment", requested ₹499, entered ₹4,999, extra ₹4,500, an alert-role section. "Why this result?" shows the backend body, which says the recipient matches a synthetic demo directory entry and the check does not verify the recipient |
| B Matching payment | **PASS** | `no_detected_mismatch`. UI: "No mismatch detected" plus "does not verify identity or guarantee payment safety. No money is transferred". After Proceed, "Demo review completed". No claim of payment made, merchant verified or safe |
| C Recipient mismatch (gas bill, Greenfield) | **PASS** | Equal amounts, recipient `mismatch`, `strong_warning`. UI shows requested recipient Nilgiri Gas Services and entered Greenfield Water Board, "Recipient does not match the request." |
| D Total due vs balance (500 requested, 1500 entered) | **PASS** | Difference 1000.00, related amount `proposed_matches_total_due`, paid 1000.00. The explanation (inside "Why this result?") names the total due of ₹1,500 and the ₹1,000 already paid and the ₹500 request |
| E Hindi screenshot (12,000 entered) | **PASS with finding** | First assessment `confirmation_required`, candidate 1200.00, no comparison, no radio preselected. Confirm posts `{action:confirm, candidate_id}`, the reassessment sends the returned `confirmation_id`, result `strong_warning` with 10800.00 difference. **Finding:** the main result card labels the baseline "Requested amount ₹1,200" and does not say it was confirmed by the customer. That appears only in the collapsed "Why this result?" (P1, section 12) |
| F Customer correction (1200 to 1250) | **PASS with finding** | Request `{action:correct, amount:"1250.00", currency:"INR"}`. Backend: expected 1250.00 `customer_corrected`, original extracted 1200.00, difference 10750.00. Warning remains. **Finding:** the main card shows "Requested amount ₹1,250" with no "corrected" label and no original ₹1,200. Both appear only in "Why this result?" ("You corrected the amount from ₹1,200 (as read from the screenshot) to ₹1,250"). The unused `AssessmentResult.tsx` already renders this provenance |
| G Competing amounts (image 500 or 1000) | **PASS** | `amount_ambiguity` true, no requested amount. Both candidates listed, none preselected. Choosing ₹1,000 then reassessing gives expected 1000.00 `customer_confirmed`, difference 500.00 `under`, "Potential short payment" |
| H Completed payment receipt | **PASS** | Backend extracts no requested amount (`null`, intent `informational`). UI shows "Unknown". Assessment `review_required`, no expected amount, "Amount could not be compared". Nothing suggests paying again. The receipt nature is explained only in "Why this result?" |
| I Unknown mock input | **PASS with one UI failure** | Backend `insufficient_input`, no amounts, explanation "This is mock mode. It only recognises the documented sample messages...". UI shows "Unknown" and "The intended amount is unclear", no numbers. After a payment is entered, "More information needed". **Failure:** the UI never shows the backend's mock-mode explanation, so a person testing arbitrary text is not told the mock only knows the samples (P2) |
| J Invalid amounts | **PASS** with findings | Rejected in the browser with no request: empty, 0, 0.00, -5, 499.999, 1e3, 1E3, 10000000.01, 999999999999, "abc", "₹499", ".5", "499.". Accepted and sent as decimal strings: 10000000, "1,23,456.50" (as 123456.50), " 499 ", 499.5, 0.01. **Finding:** every comma is removed, so "4,99,9" becomes 4999.00 and a decimal comma "499,00" becomes 49900.00 (shown as ₹49,900 with a strong warning). The result screen shows the amount, so the user can notice, but the input silently reinterprets it (P1). A pasted "₹499" is rejected rather than accepted (P2) |
| K State invalidation | **PASS with findings** | Changing the amount or recipient on Checkout clears the previous result, so an outdated warning cannot be reached. Editing the message forces a new analysis. "New session" and "Cancel demo payment" create a new session UUID and clear the form. **Findings:** the amount and recipient typed earlier stay in the Checkout form after the message is edited (visible, editable, but easy to miss, P2). The "No mismatch detected" screen has only "Proceed to demo payment": no Back, Edit or Cancel, so the user must use the header's New session (P2). "New session" does not reset the Text or Screenshot mode choice (P2) |
| L Session isolation | **PASS** (cross-session reads by API call) | Two browser contexts get different UUIDs. Each reads its own analysis (200). The other session gets 404 `analysis_not_found` for a read and for an assessment. The UUID is identical on every call of a journey (one distinct value over 4 calls). It is first created at the first session-scoped request, and New session replaces it at once. Only `kavach-demo-session` is in sessionStorage; localStorage and cookies are empty; the URL has no data. After New session the old analysis is 404 under the new UUID. The cross-session reads were **API calls from the browser context, not UI controls**, because the frontend has no screen that fetches an analysis |
| M Backend unavailable | **PASS** | Backend stopped: a clear message ("Service unavailable. Your draft is retained; try again."), text and amount retained, one failed request, nothing created, buttons usable again. After recovery a rapid double-click sent one request. The recipient list failure shows "Retry loading recipients", which works. After a backend restart that lost memory, assessment returned 404 and the UI says "Session record expired. Analyse again." and returns to the request step; analysing again works |
| N Language | **PASS** | Hindi labels, buttons, errors (empty input, amount, choose amount), the confirmation dialogue and the backend warning (`language: "hi"` sent, Hindi body shown) all verified. Indian digit grouping (₹4,999, ₹10,800) in both languages. Switching to English after a Hindi result relabels the UI and the explanation falls back to English. `<html lang>` stays `en`, but the app container gets `lang="hi"` |

## 6. Voice features [SRC] [SIM]

No microphone, audio or real speech service was used. A synthetic `SpeechRecognition` and `speechSynthesis` double was
injected. These tests show the frontend's behaviour with a browser API. They do **not** show that real Chrome speech
recognition works.

- **API use.** `SpeechRecognition` or `webkitSpeechRecognition`, non-continuous, `interimResults=false` (only a final
  transcript is delivered), language `en-IN` or `hi-IN` from the UI language. Synthesis speaks the warning headline
  plus the one-line summary in `en-IN` or `hi-IN` (`KavachWorkbench.tsx:23`, `:35`).
- **PASS (simulated):** unsupported browser shows a clear message and typing keeps working; start, stop and
  end states; the Analyse button and language switch are disabled while listening; the error handler shows a
  localised message; **New session while listening aborts recognition and cancels speech**; the spoken warning has
  the right language and no safety or verification claim; a browser with no speech synthesis keeps the warning
  readable.
- **P1 finding.** A transcript **replaces** whatever the user had typed (`T(...)` in the result handler, with no
  append and no confirmation). Typed text "my typed message" became "pay the water bill".
- **P2 findings.** The error handler ignores the error code, so "permission denied" and "service failed" give the same
  message. The message for missing speech synthesis says "Voice input is unavailable" although it is audio output.
- **Privacy notice.** Chrome's speech recognition can send audio to an external speech service. The only notice is a
  small static line under the text box in Text mode ("Voice may use your browser speech service. Review the text
  before submitting."). There is no notice before the microphone starts and none next to the Speak button. P1.
- Text entry stays available in every voice failure case (simulated).
- **Not verified:** real microphone permission prompts, real recognition quality, Hindi recognition accuracy.

## 7. Privacy and security [SRC] [BROWSER]

| Check | Result |
|---|---|
| Browser storage | `sessionStorage` holds only `kavach-demo-session`. No localStorage, no cookies, no IndexedDB use in source. The UUID is a demonstration header, not authentication |
| URL and history | no query string, no hash, no route per step. No payment data in the URL |
| Raw messages | held in React state only, sent only to the backend. Cleared by New session |
| Screenshots | the original `File` is sent unchanged. The preview is a `blob:` object URL, revoked on replacement, removal, reset and unmount (19 checks in the previous task). After New session no object URL stays alive |
| Network destinations | the production bundle contains one URL: the configured backend. No Supabase, Gemini or other third-party string in the client bundle. No external script, font or iframe in source. The browser fetch log shows only backend calls. A runtime enumeration of every resource origin was not performed |
| `NEXT_PUBLIC` variables | one: `NEXT_PUBLIC_API_BASE_URL`. No key or database URL is exposed. `.env.local` was not read; only its key name was listed earlier |
| Rendering of backend text | React text nodes only. No `dangerouslySetInnerHTML`, no `innerHTML` |
| Console | no errors or warnings in the successful journeys. The only console entries are the expected failed fetches when the backend was stopped |
| UI wording | searched for verified, guarantee, fraud, refund, submitted, complaint, payment made, transferred, safe. The only matches are negations: "not independently verified", "does not verify identity or guarantee payment safety. No money is transferred", "Matching details do not prove identity or payment safety". No claim of money moved, merchant verified, guaranteed safety, fraud detected, complaint submitted or refund |
| Demonstration framing | persistent "DEMO ONLY · Synthetic data · No money moves" banner and footer "Never enter real OTPs or PINs · No payment is executed" in both languages |

Open points: no Content Security Policy or security headers are configured (the frontend host will set these, P2);
the voice notice gap above (P1).

## 8. Responsive and accessibility [BROWSER]

Viewports 360x800, 390x844, 768x1024 and 1440x900, twelve states each (landing, message input, screenshot upload,
analysis, payment input, strong warning, warning with explanation expanded, recipient mismatch, confirmation, Hindi
warning, insufficient input, error).

| Check | Result |
|---|---|
| Horizontal overflow of the page | none in any of the 48 captures. No element extends past the viewport outside the progress strip, which is designed to scroll |
| Text clipping | automatic detection found only the decorative corner circle of the three Home feature cards (intended). I looked at the 360 strong-warning and 360 Hindi-warning screenshots and the 1440 landing screenshot: text wraps cleanly, Hindi text is not clipped or overlapping. **The other screenshots were measured but not individually viewed** |
| Amount readability | amounts use large tabular numerals and wrap correctly at 360 px |
| Touch targets | header buttons (language, sound, new session) are 31 px high on mobile, below 44 px. Radio-button rows in the confirmation are 24 px high. All other controls are 44 px or more. No target under 24 px (P1 for the 31 px header buttons that include "New session" and the language switch, P2 for the radios) |
| Smallest text | 11 px (progress labels on mobile, footers) |
| Warning prominence and colour independence | the strong warning has an exclamation icon, the words "Stop and review your payment" and the amounts, not only red colour. The result outcome icons differ (`!`, `?`, check) |
| Keyboard | Tab order is the header buttons then Start. Every focused control has a 3 px solid outline. Enter on Start advances and moves focus to the new step heading. On first load the heading receives focus, so the first Tab lands on Start and the header buttons are reached with Shift+Tab (P2) |
| Semantics | `nav` with an aria-label, labelled inputs, `role="alert"` for errors and strong warnings, `aria-expanded` on the explanation toggle, `aria-pressed` on sound. The progress strip does not use `aria-current` for the current step (P2). `<html lang>` is fixed to `en` (P2) |
| Loading state | the Analyse button reads "Analysing…", is disabled and the input is disabled while a request is in flight (tested with 1.8 s latency) |
| Error states | alerts shown in the page, localised, retained input |

## 9. Phase 3 gap analysis [SRC]

Compared with `docs/incident-api-integration.md` (seven-screen journey). The frontend contains **none** of the
following. Priorities assume the final submission claims the PROTECT and RESOLVE pillar. If only the payment
verification differentiator is demonstrated, all of these become P2.

| Component | Task | API operation | Suggested location | Priority | Depends on | Acceptance |
|---|---|---|---|---|---|---|
| Client functions and types for the 5 operations | add `planProtection`, `createIncident`, `getIncident`, `patchIncident`, `draftIncident`, and the Phase 3 interfaces and error codes | 10 to 14 | `src/lib/kavach.ts`, `src/lib/types.ts` | P1 | none | types match OpenAPI field for field (as in section 4), decimal strings, no `float` |
| Linked entry from an assessment | "Get help" button on the result screens (strong warning, mismatch) that passes `analysis_id` and `assessment_id` | 10, 11 | Protection step | P1 | client functions | plan shows the linked context. A proposed payment is never shown as a completed one |
| Standalone help entry | Home button "I need help after a payment problem" | 10, 11 | Home | P1 | client functions | works with no analysis |
| Intake: payment status, shared-information types, category, amounts, date, method, description | form screen with customer confirmation checkbox | 10, 11 | new screen | P1 | above | `customer_confirmed: true` required, no OTP or PIN field, warnings such as `sensitive_value_removed` displayed |
| Protection plan, actions, resources | list actions by priority, official resources with their limitations | 10 | new screen | P1 | above | only returned resources shown, no invented numbers, never says money is lost unless the customer reported it |
| Incident overview, retrieval, timeline | screen from `GET /incidents/{id}` | 12 | new screen | P1 | create | works after reload only if the id is kept, shows the demo reference with "not a complaint number" |
| Template draft | button, preview, copy text | 14 | draft screen | P1 | create | labelled template, no AI used |
| AI draft with explicit consent, allowance, failures | consent notice, loading state of up to about a minute, 3-draft allowance, error codes `ai_output_invalid`, `ai_timeout`, `draft_limit_reached`, option to fall back to a template | 14 | draft screen | P1 | template draft | `consent_external_ai: true` only after consent, client timeout of at least 60 s, a template is never labelled AI |
| Stale draft, fact editing | edit facts, show `draft_state: stale` with no draft text | 13 | overview | P1 | create | no stale text displayed |
| Review, closure, customer-reported external submission | `mark_reviewed`, `close`, `report_external_submission` | 13 | overview | P1 | draft | "You told us...", `verified: false` wording, closed incident is read-only |
| Expiry and error handling | 404 `incident_not_found` means expired or foreign, 409 codes | 11 to 14 | all screens | P1 | all | new journey offered, no automatic retry of writes |
| Resolve card on Home | change "Resolve · planned" to a live entry | none | Home | P2 | all | label updated |

Recommended order: client and types, then plan, intake and incident creation, then drafts, then review and closure.

## 10. Quality gates

**Frontend** (clean copy of HEAD, `package-lock.json` identical to the repository's, not modified)
- `npm ci`: 373 packages added, 0 vulnerabilities, no ERESOLVE. Only an npm notice that ESLint 9.39.5 is deprecated.
- `npm run lint`: pass. `npm run typecheck`: pass without a prior build. `npm run build`: pass (`/` and `/_not-found`).
- `npm ls eslint`: no invalid entries. The production server started and served the app, which reached the mock
  backend in the browser tests.

**Backend** (`backend/`)
- `uv sync --locked`: unchanged. `ruff check` and `ruff format --check`: pass (234 files).
- `uv run pytest`: **3047 passed**, 163 deselected (153 `db`, 10 `live_ai`), 0 warnings.
- Database-marked and `live_ai` tests were not run. Supabase was not contacted.

## 11. Backend and frontend responsibilities

**Backend developer (Sujal)**
- Decide whether `analysis.result.explanation` and the signal texts should be shown, and expose a stable list of
  user-facing strings if the frontend should not compose its own (the backend already returns `warning.headline`,
  `limitation_notes`, `action_labels`).
- Keep `MAX_MONEY_AMOUNT` and the frontend's 10,000,000 cap in step, or publish the limit in the readiness response.
- Document the actual end-to-end live latency (AI draft about 30 s with one retry) for the frontend timeout.
- Prepare CORS for the deployed frontend origin and a purge schedule.

**Frontend developer (Developer 2)**
- Wire the Phase 3 journey (section 9). Use `docs/incident-api-integration.md` and the 21 captured API examples.
- Fix the P1 items in section 12.
- Remove or wire the three unused components. `AssessmentResult.tsx` already shows provenance, the original extracted
  amount, signals and limitations, which closes the E and F findings.
- Add a client request timeout and a readiness or mode indicator.

## 12. Findings

**P0: none.** No implemented flow gives an incorrect financial result, blocks a core demonstration or leaks private
data. [BROWSER]

**P1: important before final submission**
1. Phase 3 PROTECT and RESOLVE has no frontend (operations 10 to 14, section 9).
2. Provenance is hidden. The result card labels a customer-confirmed or customer-corrected baseline "Requested
   amount" and omits the original extracted amount. Provenance is only inside the collapsed "Why this result?"
   (`KavachWorkbench.tsx:47`). Scenarios E and F. Fix: show "Confirmed by you" or "Corrected by you (read as ₹1,200)".
3. Amount input removes every comma (`money.ts:21`). "499,00" becomes ₹49,900 and "4,99,9" becomes ₹4,999. Fix:
   accept commas only in valid Indian or international grouping, reject or confirm anything else.
4. Voice transcript replaces typed text (`KavachWorkbench.tsx:23`). Fix: append, or ask before replacing.
5. No notice before the microphone starts that the browser may send audio to an external speech service.
6. Header buttons are 31 px high on mobile (language, sound, new session). Raise to 44 px.
7. No client-side request timeout (needed before live AI or the Phase 3 AI draft).

**P2: polish and maintenance**
1. The backend's mock-mode explanation for unrecognised input is never shown (scenario I).
2. Backend `signals`, `limitations`, `recommended_actions` and `Retry-After` are received but not shown.
3. The "No mismatch detected" screen has no Back, Edit or Cancel, and "New session" keeps the Text or Screenshot mode.
4. Earlier amount and recipient stay in the form after the message is edited.
5. Sample buttons prefill the merchant and amount, which shows the demo outcome without the user entering the amount.
6. A pasted "₹499" is rejected.
7. `<html lang>` is fixed to `en`. No `aria-current` on the progress strip. Initial focus goes to the heading.
8. Radio rows in the confirmation are 24 px high.
9. About 930 lines of unused components. A hard-coded 10,000,000 cap. The voice error handler ignores the error code
   and the missing-synthesis message says "voice input".
10. `KavachWorkbench.tsx` is minified in style (one-letter state setters), which makes review and the Phase 3 additions
    harder. ESLint 9.39.5 is flagged end-of-life by npm.
11. No readiness or "mock mode" indicator in the UI, no CSP headers.

## 13. Evidence and artifacts

Everything below is outside the repository, in a temporary directory, and is not committed.

| Item | Path |
|---|---|
| 48 responsive captures (`{WxH}_{state}.png`) | `/tmp/kv-audit/shots/` |
| Scenario captures | `/tmp/kv-audit/shots/A_strong_warning.png`, `B_match.png`, `C_recipient_mismatch.png`, `D_total_due.png`, `E_confirmation_required.png`, `E_after_confirmation.png`, `F_corrected.png`, `G_competing.png`, `H_receipt_result.png`, `I_insufficient_result.png`, `M_backend_unavailable.png`, `N_hindi_warning.png`, `loading_state.png` |
| Landing, message input, upload, analysis, payment input, strong warning, mismatch, confirmation, Hindi warning, error | `/tmp/kv-audit/shots/1440x900_01_landing.png` through `1440x900_10b_error_state.png`, and the same names with `360x800`, `390x844`, `768x1024` |
| Per-check results (JSON) and layout metrics | `/tmp/kv-audit/results/` |
| Test scripts (Chrome DevTools Protocol, no project dependency) | `/tmp/kv-audit/*.mjs` |

## 14. Deployment readiness

No code blocker for the implemented flows. Before deployment:
- Set `NEXT_PUBLIC_API_BASE_URL` at **build** time (it is inlined) and add the frontend origin to the backend
  `CORS_ORIGINS`.
- Decide the live configuration (backend README lists the recommended Gemini, PostgreSQL and prompt v2 settings) and
  set a client timeout of at least 60 s if drafts are added.
- Hosted frontend security headers, and the backend items already listed in `docs/phase3-completion-checklist.md`
  section 14.
- The Phase 3 frontend (section 9) if the demonstration includes PROTECT and RESOLVE.

## 15. Recommended next steps

1. Developer 2: implement the Phase 3 journey (section 9), starting with the client functions and types.
2. Developer 2: fix the P1 findings 2 to 7 (about a day of work, all local to `KavachWorkbench.tsx`, `money.ts` and CSS).
3. Both: agree who owns the user-facing strings (backend `warning` fields or frontend composition).
4. Sujal: confirm the production frontend origin so CORS and the build variable can be set.
5. Re-run this audit's browser scripts after the Phase 3 UI exists (they are kept in `/tmp/kv-audit` only until the
   machine is cleaned, so copy them if they should be kept).
