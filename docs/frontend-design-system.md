# Frontend design system (Prompt 6A.2)

Applies to `frontend/` on branch `feature/kavach-frontend-redesign`. All styling is in `src/app/globals.css` with the class prefix `k-`. There is no UI library and no animation dependency. `@import "tailwindcss"` supplies Tailwind's base reset (preflight), which the `k-` styles build on. No Tailwind utility classes are used.

## Tokens (CSS custom properties in `:root`)

| Group | Tokens |
| --- | --- |
| Brand | `--color-navy-900` #071D3B, `--color-navy-700` #002970, `--color-navy-600`, `--color-blue-500` #00BAF2 (decorative and on dark only), `--color-blue-100` |
| Surface and text | `--color-bg` #F4F7FB, `--color-surface`, `--color-surface-muted`, `--color-text` #10233F, `--color-text-muted` #52647A, `--color-text-on-dark(-muted)` |
| Borders | `--color-border`, `--color-border-strong` |
| Actions | `--color-action-primary(-hover)`, `--color-action-secondary-border`, `--color-action-link`, `--color-disabled-bg/text` |
| Focus | `--color-focus` (light surfaces), `--color-focus-on-dark` |
| State | `info`, `warning`, `critical`, `positive`, each with `-text`, `-bg`, `-border` |
| Type | `--font-sans` (system stack with Noto Sans Devanagari), `--text-xs`..`--text-3xl`, `--leading-tight/normal/hindi` |
| Space | `--space-1`..`--space-12` (4 px base), `--target` 2.75rem (44 px) |
| Shape | `--radius-sm/md/lg/full`, `--shadow-sm/md`, `--duration-fast/base`, `--ease` |
| Layout | `--container` 70rem, `--container-narrow` 45rem |

Light cyan is never used as text on white. Body text on white uses `--color-text` or `--color-text-muted`. State text uses the darker `-text` variants.

## Typography

System and local fonts only. Hindi uses `--leading-hindi` (1.7) so matras are not clipped. Amounts use `font-variant-numeric: tabular-nums lining-nums` and `white-space: nowrap`, so a figure never splits across lines.

## Layout

- Mobile first, one column. Home becomes two columns at 60rem (left: intro, check card, privacy; right: help card, coverage).
- Comparison cells stack below 26rem so seven-digit amounts fit at 320 px.
- Header: brand button, EN | हिन्दी segmented control, overflow menu (sound switch, New session). The "paytm" prefix is hidden below 26rem.
- The demo strip sits under the header. Backend mode sits in the footer.

## Components

| Path | Role |
| --- | --- |
| `components/KavachApp.tsx` | Shell. Owns language, sound, the view (`home`, `payment`, `help`), the payment and help journeys, the current incident (memory only), dirty flags, readiness. |
| `components/shell/AppHeader.tsx`, `BackendMode.tsx` | Header, overflow menu, backend mode text. |
| `components/home/HomeScreen.tsx` | Home: actions, samples, the active Get help entry, Resume current incident (only while one is held in memory), coverage, privacy. |
| `components/payment/PaymentJourney.tsx` | Journey state and API calls. Remounted by `key` to reset. |
| `components/payment/{RequestStep,AnalysisStep,CheckoutStep,ResultStep,JourneyProgress}.tsx` | The four steps (Request, Analysis, Payment, Result) and contextual progress (`aria-current="step"`). |
| `components/payment/request/{MessageComposer,SamplePicker,ScreenshotUploader}.tsx` | Message field with counter, clear, explicit clipboard paste and voice; collapsed sample list; drop zone, preview, replace, remove, enlarged view. |
| `components/payment/AnalysisLoading.tsx` | Loading state for an analysis: spinner, plain status text, Cancel. No progress figures. |
| `components/payment/checkout/{RequestSummary,AmountField,RecipientPicker}.tsx` | "Review your payment": what the request said, the rupee amount field (strict parser, live non-destructive preview), and the recipient choice (nobody, a directory merchant, or a typed demo handle). |
| `components/payment/result/{AmountComparison,RecipientComparison,RelatedAmountNote,ResultReasons,ConfirmationPanel}.tsx` | The assessment: baseline, entered amount and difference; who the request named and who was selected; related-amount explanation; "Also check" and "Why did Kavach show this result?"; the confirmation and correction form. |
| `hooks/useSpeech.ts` | Read the backend warning aloud on request, with Stop. Cancelled on new screens, new results and unmount. |
| `components/payment/analysis/{AmountSummary,RequestDetails,InsightLists,DisclosurePanels}.tsx` | The "Here's what Kavach understood" sections: amount and source, request details, amount breakdown, explanation, facts and concerns, next steps, evidence, transparency. |
| `components/ui/{Button,Alert,ConfirmDialog,Amount,Spinner}.tsx` | Primitives. `ConfirmDialog` uses native `<dialog>`, cancel focused first. |
| `hooks/{useVoiceInput,useScreenshotPreview,useCooldown}.ts` | Voice with consent, blob-URL lifecycle, Retry-After countdown. |
| `lib/copy.ts` | Typed EN and HI strings. Hindi is machine-authored and not reviewed by a native speaker. |
| `lib/money.ts` | Strict amount parser (below). |
| `lib/samples.ts` | The synthetic samples. Texts are copied exactly from `docs/mock-fixture-catalogue.md`, and a test checks that. |
| `lib/requestInput.ts` | Message and screenshot limits (4,000 code points, PNG/JPEG/WebP up to 5 MiB), counter state, mock sample match key. |
| `lib/analysisView.ts` | Turns an `AnalysisResponse` into what the analysis screen shows. Never picks, adds or compares amounts. |
| `lib/assessmentView.ts` | Turns an `AssessmentResponse` into what the result screen shows: focus, tone, difference, baseline, recipient panel, ordered reasons, limitations. Never computes an amount or a severity. |
| `lib/paymentBaseline.ts` | The comparison amount known before an assessment: a confirmation's `expected_amount`, or a grounded text amount. Never a screenshot reading or one of competing amounts. |
| `lib/paymentErrors.ts` | What a failed confirm or assess does: message, screen change, Retry-After wait. Never retries. |
| `lib/requestRun.ts` | "Latest request" tracker so cancelled or late answers are ignored. |
| `lib/kavach.ts` | API client: per-request timeout, abort, error kinds, readiness. |
| `lib/alerts.ts`, `lib/labels.ts`, `lib/types.ts` | Error-to-copy mapping, sample labels, types. |

## Money input rules

`parseMoney` validates grouping before removing any comma and returns `{ok:false, reason}` on failure. Reasons: `empty`, `format`, `grouping`, `decimals`, `leading_zero`, `zero`, `too_large`.

- Accepted: `499`, `499.00`, `499.5`, `₹499`, `₹ 499.00`, `1,500`, `12,345.67`, `1,00,000`, `12,34,567.89`.
- Rejected: `499,00`, `4,99`, `49,99`, `1,,000`, `1,2,3`, `1.234`, `-499`, `+499`, `1e3`, `0`, `NaN`, `Infinity`, blank, `499.`, `.5`, leading zeros.
- Cap 10,000,000.00 (equals the backend default; hard-coded in the frontend).
- The payment amount and the customer correction use the same parser. Invalid input sends no request. Amounts are decimal strings, never numbers.

## API client

`requestApi` takes `timeoutMs` and an optional `signal`. Defaults: 15 s for quick calls, 75 s for AI analysis. Failures carry a `kind`: timeout, unavailable, validation, expired, rate_limit, provider, unexpected. `Retry-After` is honoured with a disabled button during the wait. Mutations are never retried automatically. `GET /api/v1/health/ready` is read once on load, and again only after an unavailable failure. It reports the mode only and does not claim a live model will succeed.

## Voice

Speech recognition starts only after the user presses Speak and accepts a notice that the browser may use an external speech service. Acceptance is remembered in memory for that journey. Final results only, non-continuous, `en-IN` or `hi-IN`. With an empty message box the transcript is inserted. Otherwise a review panel offers Add, Replace or Discard. New session aborts recognition.

## Financial wording

The backend is authoritative: the result screen shows `warning.headline` and `warning.body` when the language matches. The UI never says safe, verified, fraud-confirmed, money transferred, refund guaranteed or complaint submitted. Amount provenance is shown: Found in the message text, Confirmed by you, Corrected by you (with the original reading). No mismatch is shown in a neutral tone, not green.

## Accessibility

Skip link, one `h1` per screen that receives focus on screen change, labelled controls, `aria-pressed` on toggles, `role="switch"` for sound, `role="alert"` for critical results and errors, 44 px targets, visible 3 px focus ring, `prefers-reduced-motion` and `forced-colors` rules, and the document `lang` follows the language switch.

## Tests

`npm test` runs Node's built-in runner (`node --test "src/**/*.test.ts"`): money parser, API client, request input rules, sample catalogue match, analysis presentation and the request tracker. It needs Node 24 type stripping, hence `allowImportingTsExtensions` in `tsconfig.json`. Browser checks used throwaway scripts in `/tmp` and are not part of the repository.

## Request and analysis screens (6A.3)

- The request screen has one primary action, "Analyse request", with "Analysing only reads the request" under it. Nothing is analysed while typing or after choosing a sample, and the clipboard is read only on the explicit button.
- Text over 4,000 characters is refused, never truncated. The counter counts Unicode code points like the backend.
- In mock mode the screen says whether the text is a documented sample (same match key as the backend: NFC, whitespace collapsed, case-folded).
- A refused screenshot (type, size, empty) is reported inline and the previously chosen screenshot stays. The original `File` is sent through `FormData`.
- The analysis screen shows exactly `result.requested_amount`. Its source label comes from `requested_amount_grounding` and `input_type`: found in the message, read from the screenshot (confirm), written in words (confirm), not matched (confirm), more than one amount (confirmation needed), or none found. With `amount_ambiguity` no amount is chosen and the candidates are labelled "Possible amount".
- The breakdown lists `result.amounts` in backend order with the backend role. "Already paid" carries "The message says this was paid. Kavach cannot confirm it." Nothing is summed or subtracted.
- Receipts (`informational` with an already-paid amount and no requested amount), unrelated messages, sensitive requests (OTP, verification, reward), unclear and insufficient results each get their own neutral notice. None is described as fraud.
- Evidence states "Found in your message" only when `found_in_input` is true. The transparency panel uses `meta` only (mock or live, external processing, persistence) and the created/expires timestamps.
- A new analysis clears the previous confirmation, assessment and the amount and recipient typed at checkout. Changing the interface language changes no data and sends no request.

## Payment review, confirmation and results (6A.4)

### Who decides what

The backend decides the outcome, the expected amount and its source, the difference and its direction, significance, the recipient status, every signal and its severity, and the warning text. The frontend only orders these facts, labels the codes in English and Hindi, and handles navigation. It never computes an amount, a percentage or an outcome, and never picks a candidate.

### State transitions

```
request ──analyse──▶ analysis ──continue──▶ payment ──check──▶ result
                                              ▲                 │
                                              │   confirmation_required: amount choices (shown as step 3)
                                              │                 │ confirm / correct (one call) ──▶ one pinned assess
                                              └── edit amount, review recipient, use baseline, back to payment
```

- A new analysis (new text, new screenshot, new sample, a voice transcript that replaces text) clears the confirmation, the assessment, the typed amount, the recipient and the remembered candidates.
- Editing only the payment keeps the analysis and the current confirmation. Each check sends the last confirmation id, so the backend refuses (409) rather than comparing against an amount the customer has not seen.
- One request at a time (ref lock plus a run tracker). Leaving the journey aborts it and ignores a late answer.
- Changing the interface language changes labels only. The backend's warning stays in the language it was assessed in, with a note and an explicit "Check again in …" button that sends one new assessment.

### Payment entry

- Heading "Review your payment", demo note, and a summary of the request beside the form (stacked on mobile).
- The amount field shows a `₹` prefix, uses `inputMode="decimal"`, never reformats while typing, and shows "Will be checked as ₹4,999" when the strict parser accepts the text. Submission sends the canonical decimal string.
- "Use the requested amount (₹499)", "Use the amount you confirmed" or "Use your corrected amount" appears only for a settled baseline and only fills the field.
- The synthetic demo suggestion is labelled as such and is never applied without its button.
- Recipients come from `GET /demo/merchants` as radio rows (name, category, synthetic handle). "No recipient" is the default, nothing else is preselected, and there are no verification badges. A typed handle stays in memory and is shown back as "You typed", never stored.

### Result hierarchy

1. Badge (the backend outcome) and a headline built from the backend's figures, for example "You may be paying ₹4,500 extra", "The selected recipient is different", "Check the amount and the recipient", "You are about to pay ₹299 less than requested", "No mismatch detected".
2. The backend's warning body.
3. Amount comparison: baseline with its source, the original reading for a correction (always visible), the amount entered, and the difference. A zero difference reads "No amount difference". No comparison means no figure at all.
4. Recipient comparison: named in the request versus selected, the backend status, and a sentence for the backend reason. It comes first when the recipient is the main problem.
5. Related amount: "The amount you entered (₹1,500) matches the total due in the message. The message asks you to pay ₹500." Paid amounts are quoted, never computed.
6. "Also check": review or strong signals not already covered.
7. Actions: the first button addresses the main problem. Nothing pays, approves or blocks.
8. "Why did Kavach show this result?": every reason with severity, the relative percent (display only), provenance, recipient reason, limitations, and "fixed rules, not AI".

Tone follows the outcome only: strong warning red edge on a white panel, review amber, confirmation blue, no mismatch and insufficient neutral (never green).

### Confirmation workflow

- Shown when the outcome is `confirmation_required`. The reason comes from the backend signal reason (screenshot reading, competing amounts, words only, not grounded).
- Candidates are the backend's, with the backend ids. None is preselected. "None of these. Enter the correct amount" reveals a strict amount field. The screenshot can be reviewed from memory.
- Confirming sends `confirm` once, then one assessment pinned to the new `confirmation_id`.
- `409 stale_confirmation`: the confirmation id is discarded and the remembered candidates are shown again with "The amount you confirmed has changed". Nothing is retried without the pin.

### Errors

| Code or kind | What happens |
|---|---|
| `stale_confirmation` | Back to the amount choices, notice shown |
| `invalid_candidate` | Back to the payment form to load fresh choices |
| `unsupported_currency`, `confirmation_not_applicable` | Message, stay |
| `analysis_not_found`, `invalid_session`, other 404 | Back to the request, text kept |
| `assessment_not_found` | Message, stay |
| timeout on assess or confirm | "Kavach cannot tell whether it finished… nothing was repeated" |
| `service_busy`, `database_unavailable`, 503, 429 | Message, button disabled for `Retry-After` |
| network | "Kavach is not reachable", everything typed kept |

### Speech

"Listen to warning" (or "Listen to summary") reads the backend headline and body in the warning's language, only on request. Stop is offered while it plays. A new screen, a new result, a new session or leaving the journey cancels it.

### Phase 3 hook

`PaymentJourney` reports `{ analysisId, assessmentId, outcome }` through `onPaymentContextChange`. `KavachApp` keeps it in memory for a future "Get help" journey. Nothing is put in a URL or browser storage, and it does not mean a payment was made.

## Protect and resolve: help journey and incident record (6B.1, 6B.2)

### Components

| Path | Role |
|---|---|
| `components/incident/IncidentJourney.tsx` | Owns the help state and every Phase 3 request. Screens: four questions, the plan, review, the incident overview, editing, and "no longer available". |
| `components/incident/IntakeSteps.tsx` | Payment status, category (plus optional problems), private details (kind only), optional details (amounts, method, India date, note). |
| `components/incident/ChoiceGroup.tsx` | Large radio and checkbox rows in fieldsets with legends (44 px rows, arrow keys). |
| `components/incident/ProtectionPlanView.tsx` | The server's plan: situation, reported difference, "Do this now" and "Then" actions, official resources (`OfficialResourceCard`), open questions, limitations. |
| `components/incident/FactRows.tsx` | The customer's answers as rows, with "Change" links on review. |
| `components/incident/IncidentReview.tsx` | Review before create or save, the confirmation box, the record language. |
| `components/incident/IncidentOverview.tsx` | "Your incident": demo reference, status, times, reported facts, progress derived from server fields, recorded events, actions, the plan. |
| `lib/incidentTypes.ts` | Phase 3 contract types (from `backend/app/schemas/incident.py`). |
| `lib/incidentFacts.ts` | Intake form state, status-dependent clearing, building facts with the strict money parser, India dates, safe resource links, error plans. |
| `lib/incidentCopy.ts` | English and Hindi copy for the help screens (same keys, enforced by type and test). |

### Client operations (`lib/kavach.ts`)

All five use the shared client (base URL, `X-Demo-Session-Id`, error envelope, cancellation, `Retry-After`). None is retried automatically.

| Function | Endpoint | Timeout | Notes |
|---|---|---|---|
| `getProtectionPlan` | `POST /protection/plan` | 15 s | Stateless, never calls AI. |
| `createIncident` | `POST /incidents` | 15 s | Not idempotent. After an unknown outcome the UI says so and does not repeat it. |
| `getIncident` | `GET /incidents/{id}` | 15 s | Refresh and resume. |
| `patchIncident` | `PATCH /incidents/{id}` | 15 s | `update_facts` (complete facts), `mark_reviewed`, `report_external_submission`, `close` (6B.3). |
| `draftIncident` | `POST /incidents/{id}/draft` | 15 s template, 75 s AI | Called only when the customer presses a draft button (6B.3). |

### Entry points

- **Standalone:** Home, "Get help". No analysis or assessment is needed, and nothing is requested until the plan.
- **Linked:** a payment result (any outcome except "confirmation needed") shows "Already paid, or something feels wrong? Get help". The journey sends the result's `analysis_id` and `assessment_id`. One plan request with only those identifiers reads the context (prefilled intended amount and its provenance, proposed amount). Nothing is preselected: a warning is not a payment, and the proposed amount is shown as "a proposed payment, not money that moved". The payment journey stays mounted, so "Back to your payment review" returns to the same result. If the earlier check is gone (`analysis_not_found` or `assessment_not_found`), the answers are kept and "Continue without the earlier check" switches to standalone only when pressed.

### Questions and facts

- The order is payment status, what happened, private details, then optional details. Nothing is preselected, and choosing creates nothing.
- Paid amount only for a made payment. Intended amount only for "I made the payment". Changing the status clears inapplicable amounts and problems, so they never reach a payload. Problems offered follow the schema's contradiction rules.
- "Not sure which category" is sent as no category, so the server suggests one. Before saving, the customer picks it (the suggestion is labelled).
- Private details: yes, no or not sure, and for yes only the kind (OTP, UPI PIN, card details, password, other). There is no field that can hold a value.
- Amounts use the strict parser (`499,00` refused) and are sent as decimal strings. The date is limited to the India calendar (today in IST, back 366 days). The note is refused above 500 characters rather than cut. The server redacts it and the overview shows the server's copy and its `warnings`.
- A linked prefill is a labelled suggestion with a button. The server, not the browser, decides `intended_amount_provenance`.

### Plan, review, record

- The plan screen is shown only for the exact facts it was requested for (a key of the facts). Changed answers request a new plan. A plan in another language shows a note and an explicit "Show these steps in …" button.
- Actions keep the server's order, grouped by `priority`, each labelled by `basis`. Resources are only those in the response. Links open on click only, over https, to official hosts (`gov.in`, `rbi.org.in`, `paytm.com`), in a new tab with `noopener noreferrer`. Phones are `tel:` links for digit-only numbers.
- Review lists every answer with "Change", the record language, what saving does and does not do, and the confirmation box, which is never pre-ticked. Create sends `customer_confirmed: true` once.
- The overview shows the server's `demo_reference` ("for this demo only, not a complaint number"), status, revision, created, updated and expiry times (Asia/Kolkata), facts, the server's difference, progress and the timeline (see RESOLVE below for the 6B.3 layout). Closed incidents are read-only. The server's `meta.notice` is English only, so the overview shows the same demo-only statement from the frontend copy in the interface language.
- Editing reuses the questions, starts from the server's facts, keeps the link, and sends `update_facts` with the complete facts. Unchanged facts are not sent. A stale draft shows `stale_draft_notice` and no draft text.

### State, privacy and recovery

- The current incident lives in `KavachApp` memory only. "Resume current incident" appears on Home while it exists and re-reads it with `GET`. Nothing is put in a URL or browser storage. After a full reload the incident is not recoverable (no list endpoint).
- Reads ignore late answers. Changes are one at a time. Leaving with unsaved answers asks first. Leaving a saved incident does not.
- New session rotates the session id and clears all memory. Since 6B.3 it asks first whenever something would be lost (see RESOLVE below).
- "Check another request" and "Cancel demo payment" now return home without rotating the session, so an open incident stays reachable. Only New session rotates it.
- `incident_not_found` (missing, expired or another session's, indistinguishable) forgets the incident and offers Start again. A timed-out create says the outcome is unknown and that starting again could make a second record. A timed-out or uncertain edit re-reads the incident instead of repeating it.

## RESOLVE: complaint drafts, review, submission and closure (6B.3)

### Architecture

| Path | Role |
|---|---|
| `lib/resolve.ts` | Pure rules read from the server record: what may be offered (`capabilities`), the next step, progress stages with server timestamps only, the exact draft request body, error plans for drafts and lifecycle changes, and the clipboard write. Nothing here writes complaint text, decides staleness or computes money. |
| `components/incident/ComplaintPanel.tsx` | "Prepare your complaint": draft language, the two options, AI consent, loading, stale notice, preview, review, external submission, replacement dialog. |
| `components/incident/DraftPreview.tsx` | The draft as a document, Copy complaint, and the exact text for manual copying. |
| `components/incident/IncidentOverview.tsx` | Incident page layout and the close dialog. |
| `components/incident/Expandable.tsx` | Button-driven expand and collapse for secondary sections. |
| `IncidentJourney.tsx` (`runResolve`) | Sends every RESOLVE change: one at a time (ref lock and run tracker), never repeated, the answer applied only for the incident on screen, and a `GET` after any failure whose effect on the server may have changed. |

### Incident page order

Reference and status (and a record-language chip when the record language differs from the screen), the next step
(one action from `status`, `draft_state` and `external_submission`), the customer-reported difference when the server
returns `plan.discrepancy` ("₹4,500 difference reported. You reported paying ₹4,999 when you intended to pay ₹499."
from the server's facts and difference; nothing for unpaid, unknown or equal), complaint preparation, then protection
steps. The situation and every "Do this now" step stay visible; follow-up steps, official contacts, open questions and
limits are behind "Show all steps and official contacts". Progress, recorded events, the reported details and record
management are in a side column on wide screens (64rem and up) and below on phones.

### Drafts

- Two options with equal weight: "Create a standard draft" (`mode: "template"`, no AI, no consent, no allowance) and
  "Prepare with AI" (`mode: "ai"`). Neither is called more accurate or official. Nothing is requested on load or after
  creating the incident.
- Draft language defaults to the record language. A saved draft keeps its language; switching the screen language
  sends nothing.
- AI consent: an unticked box per request, inside the AI option. Without it no request is built (`draftRequest` returns
  null). With it the body is exactly `{ "mode": "ai", "language": …, "consent_external_ai": true }`. Consent is cleared
  after each request, when the customer declines a replacement, and it never carries to another incident.
- Disclosure depends on readiness (`modes.ai_execution_mode`): mock says an offline demo generator is used and nothing
  is sent externally; live says only the language, the type of concern and the kind of draft go to Google's Gemini
  service, never amounts, dates, names or description; unknown gives the live wording conservatively. This matches
  `docs/incident-api-integration.md` section 4.4.
- The allowance is the server's `ai_drafts.remaining` of `limit`, re-read after every AI attempt (a failed attempt may
  count). At zero the AI button is replaced by an explanation; the standard draft stays.
- Replacing a current draft asks first ("Replace the current draft?", focus on "Keep current draft"). A stale draft
  has no text, so preparing again does not ask.
- Loading: a live region says "Preparing your complaint draft…" and, for AI, that it may take longer and is not sent
  again. Buttons are disabled and the language switch is locked. No percentages or fake stages.
- Failures follow `planDraftError`: allowance used up, provider unavailable or error, invalid output, provider
  timeout, rate limit (with `Retry-After`), facts changed during generation, closed, busy. Each says that no AI draft
  was saved and the earlier draft is unchanged, re-reads the incident, and offers "Create a standard draft instead" as
  a button. Nothing switches to a template by itself and nothing is retried. When the browser stops waiting (75 s)
  the message says the server may still have saved a draft or counted an attempt, and the incident is read back.

### Preview, copy and review

- The preview shows the server's draft only: type, how it was made (`generation.execution`: "Kavach standard
  template", "Demo AI generator (offline, simulated)", "AI-assisted wording"), language, time, state, subject,
  summary, confirmed details with provenance notes, the discrepancy text, the request, missing information, evidence
  checklist, review notice, limitations and `generation_notice`. All of it is rendered as text with `lang` set to the
  draft language. No HTML is rendered and nothing is added.
- "Copy complaint" writes exactly `copy_text` on press. Success is shown only after the write resolves. If the
  clipboard is missing or refused, the exact text opens in a read-only text area, selected, with "Select all the text".
  Copying never marks the draft reviewed or sent. Complaint text is never stored in browser storage, URLs or logs.
- Review ("I have reviewed this draft") is offered only for a current draft in `draft_prepared`, after a checklist.
  The reviewed state is read from the timeline (a review after the latest draft) and says it is the customer's own
  check. A stale draft cannot be reviewed or copied.
- Staleness is the server's (`draft_state`). An amount edit makes the draft stale and the page shows
  `stale_draft_notice`; a description-only edit keeps it current, as the backend decides.

### External submission and closure

- "Have you submitted your complaint elsewhere?" offers the six `channel` values and "Record that I submitted it".
  It explains the customer sends it themselves and Kavach neither contacts nor checks anyone. The recorded state shows
  the server's `external_submission.note`, the channel and time, and "Reported by you · Not verified by Kavach"
  (`verified: false`). Nothing else is asked and nothing is recorded automatically.
- "Close incident" opens a dialog ("Close this incident?") saying closing is not a refund or a resolution, with focus on
  "Keep incident open". After `close` the page is read-only: no edits, drafts, review, submission or close; a current
  draft stays readable and copyable.
- Progress shows six stages from server state and events (recorded, guidance, draft, reviewed by you, sent by you
  elsewhere, closed), not as a strict sequence. Pending stages have no time. The events list shows each event with its
  draft mode or channel.

### New session and leaving

- New session asks first when an incident is held in memory ("You will lose access to the current incident (KVC-DEMO-…)
  from this session. Starting a new session does not delete records already saved on the server."), when answers or
  results are on screen, or when a request is still running. Otherwise it resets at once. "Keep current session" has
  focus, Escape cancels and focus returns to the menu button. Confirming rotates the session id once, unmounts both
  journeys (cancelling their requests, so a late answer cannot restore old state) and focuses the home heading.
- Home navigation never resets the session. It asks only when unsaved answers or a running request would be lost; a
  running request is not cancelled on the server, and Resume reads the result.

### Other 6B.3 corrections

- The plan's `meta.translation_note` is a backend developer note ("Hindi text is machine-authored and needs human
  review during frontend integration"). The frontend no longer shows it; its presence shows the customer-facing
  "Hindi guidance is a machine-authored first draft." in the interface language. The backend contract is unchanged.
- The plan screen has "On this page" buttons (Do this now, Then, Official contacts, Create a record) that scroll and
  focus without changing the URL, and "Back to top".
- Headings no longer hyphenate automatically (`hyphens: manual`); long words still break when they do not fit.
- Incident amounts are checked by the strict parser when the field loses focus, as well as on Next.
- Copy no longer promises complete redaction ("tries to remove … cannot catch everything") or deletion at expiry
  ("can no longer be opened").

### Browser regression suites

`frontend/scripts/browser/` (see its README): `prevent`, `protect`, `protect-edit`, `resolve` and `responsive`, run
with `KAVACH_START_BACKEND=1 npm run test:browser`. Output goes to the system temp directory.

## Final refinement (6C)

### Incident page sections

- A compact header (demo reference, status, available until, record-language chip when it differs from the screen)
  and three sections as WAI-ARIA tabs: **Overview**, **Protection**, **Complaint** (`role=tablist`, roving `tabindex`,
  arrow keys wrap, Home and End). The selected section is kept in `IncidentJourney` state, never in the URL.
- All three panels stay mounted and are hidden with `hidden`, so switching keeps answers, consent boxes and open
  sections, and never sends or reloads anything. Saving an edit returns to Overview.
- Overview: next step, the customer-reported difference, "Do this now" (with "Review protection steps", which opens
  Protection and focuses its heading), what you reported and Edit, progress and recorded events, record management
  (Refresh, Return home, Close incident).
- Protection: the server's plan in full, in the server's order (situation, Do this now, Then, official resources,
  open questions, limits). Complaint: preparation, preview, copy, review, external submission. Both end with
  "Back to overview". "Go to complaint preparation" and "Go to your draft" open Complaint and focus its heading.
- A failure from a complaint action is also shown above the tabs when another section is visible.

### Complaint document

- A document title ("Your complaint draft"), status chips (draft for review; current or reviewed; out of date for a
  stale draft), "Made with", Copy complaint and "Larger text" above the paper. The paper has a warm surface, a
  prominent subject, comfortable spacing, a two-column detail grid on wider panels, and Hindi line height.
- The server's wording and `copy_text` are unchanged and rendered as text.
- Once a current draft exists, the generation choices are behind "Prepare another draft" (the AI allowance stays
  visible). Replacement confirmation and fresh consent are unchanged. After a new draft its title takes focus.
- The repeated disclaimers in the complaint section are one sentence ("Kavach does not send complaints. A draft has no
  complaint number and cannot guarantee that money is returned."); the external-submission lead says Kavach neither
  contacts the organisation nor checks receipt. Backend notices and limitations are shown unchanged.

### Dialogs

`.k-dialog` now centres in the visible viewport (`position: fixed; inset: 0; margin: auto`), is as tall as its
content up to the screen height minus 2rem, scrolls inside itself, and the page does not scroll behind it
(`html:has(dialog[open])`). Native `showModal` keeps focus inside and the page inert; Escape cancels; the safe action
has focus; focus returns to the opener. The global margin reset had pinned every dialog to the top left.

### Other

`invalid_image` (422) now shows the image-type message. Browser suites refuse a non-loopback address or a backend that
is not in mock AI mode. `journeys.mjs` runs the A–J customer journeys and, with `KAVACH_REVIEW_DIR`, writes a curated
set of viewport screenshots. See `docs/full-product-integration-audit.md`.

## Known limits

Backend explanations, evidence and next steps are shown in the language the backend wrote them in, so an English interface can show a Hindi explanation for a Hindi request (a note says so). Hindi copy, including the payment and help labels, needs native review. Backend guidance follows the record's language, not the interface language. The "Check again in …" note assumes only English and Hindi exist. The no-mismatch "Finish demonstration" step is local: nothing is recorded. There is no list endpoint, so an incident cannot be reopened after a full page reload. Edits to a draft are not saved (the backend has no draft editing). Server strings such as `meta.notice` are English only; `stale_draft_notice`, `external_submission.note` and draft text follow the record or draft language.
