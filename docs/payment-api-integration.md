# Payment verification API: frontend integration guide (Phase 2)

For Developer 2. You can build the Phase 2 screens from this document and the files under
[`docs/examples/payments/`](examples/payments/) without reading the backend code. Phase 1 (text and
screenshot analysis, session header, CORS, errors) is described in
[`frontend-handoff.md`](frontend-handoff.md). This guide adds the payment endpoints.

**What Phase 2 does.** The customer is told something (a message or a screenshot). They then enter
a payment in a *simulated* payment screen. The backend compares what they were told with what they
entered and returns an assessment: amount difference, recipient comparison, reasons, a plain
language warning (English or Hindi) and suggested next steps.

**What it never does.**
- It does **not** execute, approve, block or cancel any payment. No money moves. The response says so
  (`meta.payment_executed: false`).
- It does **not** verify a merchant. Matching the synthetic demo directory only means the payee
  "matches a synthetic demo directory entry" (`meta.verification_performed: false`).
- No AI is called during confirmation or assessment (`meta.ai_used: false`). The result is computed
  by fixed rules and is reproducible.
- Do not claim a payment or recipient is "safe", "verified" or "genuine" anywhere in the UI.

All data is synthetic. Do not submit real personal or financial data.

## 1. Run the backend locally (mock and memory mode)

```bash
cd backend
uv sync --locked
CORS_ORIGINS='["http://localhost:3000"]' uv run uvicorn app.main:create_app --factory --reload
```

- Python 3.11 and [`uv`](https://docs.astral.sh/uv/) are the only requirements. No Gemini key, no
  database, no `.env` file.
- Defaults: `AI_PROVIDER=mock`, `PERSISTENCE_MODE=memory`. Check it:
  `curl http://127.0.0.1:8000/api/v1/health/ready` returns `"ai_execution_mode":"mock"`.
- In memory mode, **restarting the backend deletes all analyses, confirmations and assessments**.
  Expect `404` for old ids after a restart.
- Interactive documentation: `http://127.0.0.1:8000/docs` (the four Phase 2 endpoints are listed
  there with request and response schemas).
- Mock mode only recognises the sample messages and screenshots listed in
  [`mock-fixture-catalogue.md`](mock-fixture-catalogue.md). Any other text returns
  `status: "insufficient_input"`. The Phase 2 demonstration inputs are:

| Purpose | Input |
|---|---|
| Electricity INR 499 to a directory payee | text fixture `pay_electricity_499_pending` |
| Gas INR 799 to a different payee | text fixture `pay_gas_799_to_handle` |
| Two competing amounts | text fixture `multiple_amounts_ambiguous` |
| Bill total entered by mistake | text fixture `multiple_amounts_unambiguous` |
| Payment already received | text fixture `pay_confirmation_water` |
| Hindi screenshot, INR 1200 | `backend/tests/ai/eval/images/hi_electricity_1200.png` |

A scripted run of ten journeys against your local backend:
`cd backend && uv run python -m scripts.demo_payment_journey` (add `--language hi`).

## 2. Base URL, CORS and headers

```bash
# frontend/.env.local   (a public value: never put a secret in NEXT_PUBLIC_*)
NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8000
```

- Build URLs as `${NEXT_PUBLIC_API_BASE_URL}/api/v1/...`.
- The backend must be told your origin: `CORS_ORIGINS=["http://localhost:3000"]` (a JSON array, exact
  scheme, host and port).
- Allowed methods `GET`, `POST`, `OPTIONS`. Allowed request headers: `Content-Type`,
  `X-Demo-Session-Id`, `X-Request-ID`, `Accept`.
- Response headers your browser code can read: **`Location`**, **`X-Request-ID`**, `Retry-After`.
  `Location` on `POST /payments/assess` is the path of the saved assessment.
- No cookies. Do not send `credentials: "include"`.

## 3. The demo session id

Every endpoint except `GET /api/v1/demo/merchants` needs the header `X-Demo-Session-Id`.

- Generate one UUID per browser with `crypto.randomUUID()` and keep it in `sessionStorage` (cleared
  when the tab closes) or `localStorage` (kept across tabs). Send the **same** value on every call
  of one demonstration. A new value is a new, empty session: it cannot see earlier analyses,
  confirmations or assessments.
- It must be a canonical lowercase UUID. A missing or malformed value gives `422 invalid_session`.
- **It is a demonstration isolation mechanism, not authentication.** Anyone who knows the value can
  read that session's data. It does not identify a person and must be replaced by real
  authentication in a production product. Do not log it or put it in a URL.
- Everything saved for a session (analysis, confirmation, assessment) expires together, 24 hours after
  the analysis was created. Expired and other-session records give the same `404`.

## 4. Money rules

- **Send money as a decimal string**: `"4999.00"`, never the JSON number `4999` or `4999.0`. Numbers,
  booleans, signs, exponents (`"1e3"`) and more than two decimals are rejected with
  `422 validation_error`. At most `10000000.00` (a configurable maximum).
- Responses also return money as decimal strings with a separate `currency`. Only `"INR"` is
  supported. Display with a library for Indian grouping. Never parse amounts into floating point
  numbers for comparison or arithmetic. Use a decimal library, or just display the strings.
- **Do not calculate the risk outcome yourself.** `outcome`, `signals`, `difference`, `direction`
  and `warning` are decided by the server. Display them. Do not recompute differences, percentages
  or severities in the browser, and do not override the outcome.

## 5. Endpoints

| Method and path | Success | Needs session header |
|---|---|---|
| `GET /api/v1/demo/merchants` | 200 | no |
| `POST /api/v1/analysis/{analysis_id}/confirm` | 200 | yes |
| `POST /api/v1/payments/assess` | 201 and `Location` | yes |
| `GET /api/v1/payments/assessments/{assessment_id}` | 200 | yes |

Request bodies for `confirm` and `assess` are limited to **16 KiB**. A larger body returns
`413 payload_too_large`. Unknown request fields are rejected with `422` (there is no way to send an
"expected amount", a risk level or a "verified" flag).

### 5.1 `GET /api/v1/demo/merchants`

Returns the eight fictional merchants the demonstration recognises. Use it to populate the payee
picker. Example: [`merchant_directory.json`](examples/payments/merchant_directory.json).

```json
{ "directory_version": "1", "synthetic": true, "notice": "Fictional merchants ...",
  "merchants": [ { "merchant_id": "mch_sunrise_power", "display_name": "Sunrise Power Ltd",
                   "category": "electricity", "synthetic_payment_handle": "sunrise.power@kavachdemo" } ] }
```

Send `merchant_id` as the payee in `assess`. Show `notice` somewhere. Merchant names are shown as
stored and are never translated.

### 5.2 `POST /api/v1/analysis/{analysis_id}/confirm`

Records which amount the customer says the message asked for. Needed when an assessment returns
`confirmation_required`, and optional otherwise. It is the customer's own confirmation, not
verification by a merchant or Paytm (the response `notice` says so).

Confirm a candidate (the ids come from `confirmation.candidates` of an assessment):

```json
{ "action": "confirm", "candidate_id": "c1" }
```

Correct with a typed amount:

```json
{ "action": "correct", "amount": "1250.00", "currency": "INR" }
```

Response `200` ([`confirm_success.json`](examples/payments/confirm_success.json),
[`confirm_correction.json`](examples/payments/confirm_correction.json)):

| Field | Meaning |
|---|---|
| `confirmation_id` | Identifier of this confirmation. Keep it. A change gives a new one. |
| `analysis_id` | The analysis it belongs to. |
| `state` | `customer_confirmed` or `customer_corrected`. |
| `revision` | `1` for the first. A different choice gives `revision + 1`. |
| `candidate_id` | The chosen candidate, or `null` for a correction. |
| `expected_amount` | `{amount, currency, source, original_extracted_amount}`. For a correction, `original_extracted_amount` is the amount that was read, so the original stays visible. |
| `differs_from_extracted` | `true` when a correction equals none of the extracted amounts. |
| `created_at`, `expires_at` | ISO 8601 UTC. |
| `notice` | Display text: "Recorded as your confirmation. It is not verification by the merchant or Paytm." |
| `meta` | `request_id`, `payment_executed: false`, `verification_performed: false`. |

Repeating the **same** request returns the same `confirmation_id` and `revision` and changes
nothing. A **different** choice replaces the confirmation with a new `confirmation_id` and the next
`revision`. Earlier assessments are never changed.

### 5.3 `POST /api/v1/payments/assess`

```json
{
  "analysis_id": "<id from POST /analysis/text or /image>",
  "proposed_payment": {
    "amount": "4999.00",
    "currency": "INR",
    "recipient": { "merchant_id": "mch_sunrise_power" }
  },
  "confirmation_id": "<optional pin>",
  "language": "en"
}
```

- `recipient` is optional and holds **at most one** of `merchant_id` (from the directory), `handle`
  (a typed payment address, compared but never stored or returned) or `display_name`.
- `confirmation_id` is optional. Leave it out to use whatever confirmation is current. Send it to pin
  the assessment to the confirmation the customer just saw. If it is no longer the current one the
  server answers `409 stale_confirmation` (section 9).
- `language` is `"en"` (default) or `"hi"` (section 8).

Response `201` with a `Location` header. Fields (see
[`assess_significant_overpayment.json`](examples/payments/assess_significant_overpayment.json)):

| Field | Meaning |
|---|---|
| `assessment_id`, `analysis_id`, `created_at`, `expires_at` | Identifiers and times. |
| `outcome` | `no_detected_mismatch`, `review_required`, `strong_warning`, `confirmation_required` or `insufficient_information`. |
| `analysis` | `input_type`, `financial_intent`, `message_category`, `claimed_organisation`, `deadlines`. |
| `amounts.expected` | `{amount, currency, source, original_extracted_amount}` or `null`. `source` is `grounded_text`, `ai_extracted`, `customer_confirmed` or `customer_corrected`. |
| `amounts.proposed` | `{amount, currency}` as entered. |
| `amounts.comparison` | `null`, or `{difference, direction (over/under/equal), relative_percent, exact_match, significant, related_amount}`. `difference` is absolute. `relative_percent` is for display only. |
| `recipient` | `{status, reason, expected, proposed}`. `status`: `identifier_match`, `name_only_match`, `mismatch`, `unknown`, `not_comparable`. `expected` and `proposed` are `{kind, merchant_id, display_name}`. |
| `confirmation` | `{state, confirmation_id, revision, candidates[]}`. `state`: `not_needed`, `required`, `not_applicable`, `customer_confirmed`, `customer_corrected`. `candidates` is filled only when `state` is `required`. |
| `signals[]` | `{code, severity (info/review/strong), reason, details}`. Stable codes, safe to branch on. |
| `warning` | `{headline, body, language, template_version, limitation_notes[], action_labels[]}`. The text to show. |
| `recommended_actions[]` | Suggestions only, never actions that were performed: `review_amount`, `review_recipient`, `confirm_amount`, `check_official_source`, `cancel_payment`. |
| `limitations[]` | Codes of caveats that apply (section 11). |
| `meta` | `directory_version`, `directory_synthetic`, `thresholds`, `schema_version`, `ai_used`, `payment_executed`, `verification_performed` (all `false`), `request_id`. |

### 5.4 `GET /api/v1/payments/assessments/{assessment_id}`

Returns the assessment exactly as saved (same body as the `201`, with the current `request_id`). It is
never recomputed, so a later correction does not change it. Use it to reopen a result or to show a
history. A missing, expired or other-session id returns `404 assessment_not_found` with an identical
body, so nothing leaks about whether an id exists. Example:
[`get_saved_assessment.json`](examples/payments/get_saved_assessment.json).

## 6. The customer flow

1. **Analyse.** `POST /api/v1/analysis/text` (or `/image`, `multipart/form-data`). Keep `analysis_id`.
2. **Load merchants** once: `GET /api/v1/demo/merchants`.
3. **Enter payment.** The customer picks a payee and types an amount (your simulated payment screen).
4. **Assess.** `POST /api/v1/payments/assess`. Show the `warning` and the outcome state (section 10).
5. **If `outcome` is `confirmation_required`:** show `confirmation.candidates` (amount, `role`, and
   a "read from your screenshot" hint when `source` is `ai_extracted`), let the customer pick one or
   type the amount they meant, call `confirm`, then assess again **with** the new `confirmation_id`.
6. **Customer decides.** The customer, not the backend, continues or stops. Your simulated payment
   screen performs any "payment". The backend never does.

### Confirmation workflow

`confirm` with `candidate_id` when the customer agrees with an amount the system found. Show a clear
label that this is *their* confirmation. A screenshot amount is a reading, not a fact: say "We read
₹1,200 from your screenshot. Is that the amount you were asked to pay?".

### Correction workflow

Use `correct` when none of the candidates is right. The response keeps the original reading in
`expected_amount.original_extracted_amount`. If the corrected amount is very different from the
original (10 percent and at least 10 rupees), later assessments carry the review signal
`significant_customer_correction`. Show the explanation in `warning.body`. It is a prompt to
double-check, not an accusation.

### Assessment workflow

Assess every time the customer changes the amount or payee. Each call creates a new saved
assessment (a new `assessment_id`). Keep the latest `assessment_id` if you want to reopen it.

## 7. Assessment retrieval

Use the `Location` header or build `/api/v1/payments/assessments/{assessment_id}`. Pass the same
session header. After a restart in memory mode the id is gone (404). With `PERSISTENCE_MODE=postgres`
it survives restarts until it expires.

## 8. English and Hindi

Choose the language of the **warning text** with `language` on `POST /payments/assess`:
`"en"` (default) or `"hi"`. It is independent of the language of the original message: a Hindi
screenshot can be assessed with an English warning and the other way round.

- Only wording changes. `outcome`, `signals`, `reason` codes, `recommended_actions`, `limitations`,
  `confirmation`, every amount, currency code and identifier are **identical in both languages**.
  Branch UI logic on those codes, never on the text.
- Localised by the server: `warning.headline`, `warning.body`, `warning.limitation_notes[].text`
  and `warning.action_labels[].text`. `limitation_notes` and `action_labels` are lists of
  `{code, text}` in the same order as `limitations` and `recommended_actions`.
- **Codes the frontend must localise itself** (there is no server text for them): `signal.code`,
  `signal.reason`, `signal.details`, `outcome`, `recipient.status`, `confirmation.state`,
  `amounts.expected.source`, `candidates[].role`, `analysis.message_category`,
  `analysis.financial_intent`. Keep a small lookup table for any of these you display as a label.
- Digits stay ASCII (`₹4,999`) with Indian grouping in both languages. Merchant names are not translated.
- A saved assessment keeps the language it was created with. To show it in the other language, assess
  again with the other `language`. That creates a new assessment.
- The Hindi is a first draft written for this demonstration. It has **not** been reviewed by native
  speakers or user-tested. Treat wording as provisional.
- Hindi example: [`assess_hindi_overpayment.json`](examples/payments/assess_hindi_overpayment.json),
  [`assess_hindi_confirmation_required.json`](examples/payments/assess_hindi_confirmation_required.json).
  Unsupported values (for example `"fr"`) return `422 validation_error`.

## 9. Errors

Every error uses the Phase 1 envelope, with the same `request_id` as the `X-Request-ID` header:

```json
{ "error": { "code": "stale_confirmation", "message": "...", "details": null, "request_id": "..." } }
```

Branch on `error.code`. `message` is safe to show but is English only.

| HTTP | `error.code` | When | What to do |
|---|---|---|---|
| 422 | `invalid_session` | Header missing or not a UUID | Create a session id and retry |
| 422 | `validation_error` | Bad body (see `details.fields[].location` and `.reason`), unknown merchant id, bad amount | Fix the field, show a message at that input |
| 422 | `confirmation_not_applicable` | Analysis has no payable amount | Do not offer confirmation |
| 422 | `invalid_candidate` | `candidate_id` not in the analysis | Reload candidates from a fresh assessment |
| 422 | `unsupported_currency` | Not INR | Show "Only INR is supported" |
| 404 | `analysis_not_found` | Unknown, expired or another session's analysis | Start again from analysis |
| 404 | `assessment_not_found` | Unknown, expired or another session's assessment | Offer a new assessment |
| 409 | `stale_confirmation` | `confirmation_id` pin is no longer current | Section 9.1 |
| 413 | `payload_too_large` | Body over 16 KiB | Should not happen with normal input |
| 503 | `database_unavailable`, `service_busy` | Storage down or busy | Retry after `Retry-After` seconds |

Examples: [`error_stale_confirmation.json`](examples/payments/error_stale_confirmation.json),
[`error_invalid_candidate.json`](examples/payments/error_invalid_candidate.json),
[`error_unsupported_currency.json`](examples/payments/error_unsupported_currency.json),
[`error_assessment_not_found_other_session.json`](examples/payments/error_assessment_not_found_other_session.json).
A `validation_error` example is in [`examples/errors/`](examples/errors/validation_error.json).

### 9.1 Handling `409 stale_confirmation`

It means the confirmation the customer saw was replaced (for example from another tab or device that
shares the session) after the assessment screen was built. The assessment was **not** created. Do not
silently retry without the pin: that could assess a different amount than the customer reviewed.

Recommended behaviour:

1. **Tell the customer** the amount confirmation has changed ("The amount you confirmed has changed.
   Please review it again.").
2. **Discard** the stored `confirmation_id` and the assessment it was used for.
3. **Return to the confirmation step.** The server offers no read-only "get current confirmation"
   endpoint. Load the choices again from an assessment *without* a pin (the `confirmation` object shows
   the current `state`, `confirmation_id`, `revision` and the expected amount in `amounts.expected`)
   and show them, or show the candidates again. Note that an unpinned assessment is saved like any other.
   Do **not** present it as the final answer unless the customer has seen and agreed to the amount.
4. **Ask for explicit review.** The customer confirms or corrects the amount again
   (`POST .../confirm`). Repeating the choice they already made is safe and returns the current
   `confirmation_id`.
5. **Assess again with the new `confirmation_id`** from that response.

Known API gap (deliberately not added): there is no `GET` for the current confirmation. The flow above
works with the existing endpoints. If the demonstration needs a cheaper refresh, add a read-only
endpoint in a later milestone.

TypeScript sketch:

```ts
const res = await assess(body);                       // body includes confirmation_id
if (!res.ok && res.error.code === "stale_confirmation") {
  state.confirmationId = undefined;                    // discard the outdated pin
  state.step = "reconfirm";                            // customer reviews the amount again
  return;
}
```

## 10. Mapping outcomes to UI states

Show `warning.headline` and `warning.body` in every state. The wording rules below apply to your own
labels as well.

| `outcome` | Meaning | Suggested state |
|---|---|---|
| `no_detected_mismatch` | No difference found in the details provided (the amount matches and no recipient conflict) | Calm, neutral. Text: "No difference found". Never "safe", "verified" or "approved". Keep the recipient caveat visible |
| `review_required` | Something should be checked (small amount difference, recipient not fully comparable, completed-payment message, large correction) | Amber, ask the customer to review |
| `strong_warning` | A large amount difference or a recipient conflict | Prominent warning, review action first. The customer may still choose to continue |
| `confirmation_required` | The expected amount is not settled (screenshot or several amounts) | A step, not an error: show `confirmation.candidates` and the confirm or correct form |
| `insufficient_information` | The message or screenshot does not support a comparison | Neutral "could not compare" state with the reason in `warning.body` |

Per-signal severity (`info`, `review`, `strong`) can drive small badges. Useful `signals[].code`
values: `amount_mismatch`, `significant_overpayment`, `significant_underpayment`,
`significant_customer_correction`, `recipient_mismatch`, `recipient_unknown`,
`recipient_not_comparable`, `amount_confirmation_required`, `ambiguous_requested_amount`,
`completed_payment_context`, `insufficient_payment_context`, `currency_mismatch`, `urgency_present`.

`amounts.comparison.related_amount` (when present) says the typed amount equals another amount in the
message, for example `proposed_matches_total_due` or `proposed_matches_already_paid`. The `warning.body`
already explains it.

## 11. Recommended actions and limitations

- `recommended_actions` are **suggestions**: show them as buttons or hints using
  `warning.action_labels[].text`. `cancel_payment` means "consider cancelling". Your simulated screen
  decides what, if anything, happens.
- `limitations` lists caveats. Show `warning.limitation_notes[].text` in a "About this check" area:
  `recipient_not_verified`, `directory_is_synthetic`, `thresholds_not_validated`,
  `amount_read_from_image`, `customer_corrected_amount`, `paid_amount_not_verified`,
  `expected_currency_unstated`.

## 12. Privacy and demo restrictions

- Synthetic data only. Never ask for or send real names, account numbers, UPI ids, OTPs, PINs or
  card numbers.
- The backend stores the extracted result, the customer's confirmation and the assessment, tied to a
  hash of the session id, for 24 hours. It does not store the original message, the screenshot, a
  typed `handle` or the session id itself.
- Logs contain identifiers, codes and timings, never message text or payment details.
- In live AI mode (not used for Phase 2 assessment) message text and screenshots are sent to Google's
  Gemini service for **analysis** only. Assessment and confirmation never call any AI.
- The merchant directory and the thresholds (10 percent and INR 10) are demonstration data, not
  validated fraud indicators. Nothing here has an accuracy figure.

## 13. Known unsupported scenarios

- Currencies other than INR. A `USD` amount is rejected.
- Real merchants, real UPI handles, real KYC and real payment execution.
- A proposed payee that is not in the directory can only be reported as `unknown`.
- Messages and screenshots outside the mock fixtures, in mock mode, return `insufficient_input`.
- A screenshot amount is always a reading. It must be confirmed before it becomes the expected amount.
- No endpoint lists assessments or analyses, and none reads the current confirmation.
- Hindi text for warnings is supported. Other languages are not.
- Voice, trusted contacts, anomaly detection and grievances are later phases.

## 13a. Live mode (real Gemini) notes

Everything above also holds in live mode. What differs:

- **Extraction can vary.** With `AI_PROVIDER=gemini` the amount, grounding, language and recipient come from a
  model reading. The same message can in principle be read differently on another run. A recipient handle that the
  model does not extract gives `recipient.expected = null` and `not_comparable`, not a mismatch. Design the UI to
  handle every `recipient.status`, not only the demo ones.
- **Screenshots always need confirmation.** An amount read from a screenshot has grounding `not_checkable`, so the
  first assessment returns `confirmation_required` (section 10). This does not depend on the mode.
- **Latency.** One live run on hosted PostgreSQL observed about 6 seconds for an analysis (text or screenshot) and
  about 2.5 to 5 seconds for an assessment flow (network round trips to the database). Single observations only.
  Show progress indicators. The backend gives up an analysis after its AI budget (45 seconds by default) with
  `ai_timeout` or `ai_provider_unavailable` (section 9 of `frontend-handoff.md`).
- **Provider errors.** `ai_output_invalid`, `ai_provider_error`, `ai_timeout`, `ai_rate_limited` can occur on
  analysis. Assessment and confirmation never call a provider, so they cannot return them.
- **Expiry.** Everything saved for a session lasts 24 hours from the analysis. After that every id returns `404`.
- **Not a statement about accuracy.** The live run behind this guide covered three synthetic journeys. No accuracy,
  fraud-detection performance or production readiness is claimed.

## 14. TypeScript

These types match the implemented JSON. They are representative: your `fetch` layer can be tighter.

```ts
export type Language = "en" | "hi";
export type Outcome =
  | "no_detected_mismatch" | "review_required" | "strong_warning"
  | "confirmation_required" | "insufficient_information";
export type Severity = "info" | "review" | "strong";
export type AmountSource = "ai_extracted" | "grounded_text" | "customer_confirmed" | "customer_corrected";
export type ConfirmationState =
  | "not_needed" | "required" | "not_applicable" | "customer_confirmed" | "customer_corrected";
export type RecipientStatus =
  | "identifier_match" | "name_only_match" | "mismatch" | "unknown" | "not_comparable";
export type RecommendedAction =
  | "review_amount" | "review_recipient" | "confirm_amount" | "check_official_source" | "cancel_payment";

/** Money is always a decimal string such as "4999.00". Never a number. */
export type Money = string;

export interface DemoMerchant {
  merchant_id: string;
  display_name: string;
  category: string;
  synthetic_payment_handle: string;
}
export interface MerchantDirectory {
  directory_version: string;
  synthetic: true;
  notice: string;
  merchants: DemoMerchant[];
}

/** At most one of the three fields. */
export interface PaymentRecipient {
  merchant_id?: string;
  handle?: string;
  display_name?: string;
}
export interface ProposedPayment {
  amount: Money;
  currency: "INR";
  recipient?: PaymentRecipient | null;
}
export type ConfirmationRequest =
  | { action: "confirm"; candidate_id: string }
  | { action: "correct"; amount: Money; currency: "INR" };

export interface AssessmentRequest {
  analysis_id: string;
  proposed_payment: ProposedPayment;
  confirmation_id?: string;
  language?: Language;
}

export interface ExpectedAmount {
  amount: Money;
  currency: string | null;
  source: AmountSource;
  original_extracted_amount: Money | null;
}
export interface ConfirmationResponse {
  confirmation_id: string;
  analysis_id: string;
  state: "customer_confirmed" | "customer_corrected";
  revision: number;
  candidate_id: string | null;
  expected_amount: ExpectedAmount;
  differs_from_extracted: boolean;
  created_at: string;
  expires_at: string;
  notice: string;
  meta: { request_id: string; payment_executed: false; verification_performed: false };
}

export interface Candidate {
  candidate_id: string;
  amount: Money;
  currency: string | null;
  role: string;
  source: AmountSource;
}
export interface RelatedAmount {
  reason: string;
  roles: string[];
  amount: Money;
  currency: string | null;
  uncertain: boolean;
  paid_amount: Money | null;
}
export interface Comparison {
  difference: Money;                 // absolute
  direction: "over" | "under" | "equal";
  relative_percent: string | null;   // display only
  exact_match: boolean;
  significant: boolean;
  related_amount: RelatedAmount | null;
}
export interface RecipientSummary {
  kind: "merchant" | "unlisted" | "masked" | "ambiguous";
  merchant_id: string | null;
  display_name: string | null;
}
export interface PaymentSignal {
  code: string;
  severity: Severity;
  reason: string;
  details: Record<string, string | string[]>;
}
export interface LocalisedNote { code: string; text: string }
export interface PaymentWarning {
  headline: string;
  body: string;
  language: Language;
  template_version: string;
  limitation_notes: LocalisedNote[];
  action_labels: LocalisedNote[];
}
export interface AssessmentResponse {
  assessment_id: string;
  analysis_id: string;
  created_at: string;
  expires_at: string;
  outcome: Outcome;
  analysis: {
    input_type: "text" | "image";
    financial_intent: string;
    message_category: string;
    claimed_organisation: string | null;
    deadlines: string[];
  };
  amounts: {
    expected: ExpectedAmount | null;
    proposed: { amount: Money; currency: string };
    comparison: Comparison | null;
  };
  recipient: {
    status: RecipientStatus;
    reason: string;
    expected: RecipientSummary | null;
    proposed: RecipientSummary | null;
  };
  confirmation: {
    state: ConfirmationState;
    confirmation_id: string | null;
    revision: number | null;
    candidates: Candidate[];
  };
  signals: PaymentSignal[];
  warning: PaymentWarning;
  recommended_actions: RecommendedAction[];
  limitations: string[];
  meta: {
    directory_version: string;
    directory_synthetic: true;
    thresholds: { significant_percent: string; significant_min_amount: string };
    schema_version: string;
    ai_used: false;
    payment_executed: false;
    verification_performed: false;
    request_id: string;
  };
}

export interface ApiError {
  error: {
    code: string;
    message: string;
    details: { fields?: { location: string; reason: string }[] } | null;
    request_id: string;
  };
}
```

### 14.1 A small client

```ts
// lib/kavach.ts  (browser or server component; uses only NEXT_PUBLIC_ values)
const BASE = process.env.NEXT_PUBLIC_API_BASE_URL!;

/** One demo session per browser. Not authentication. */
export function demoSessionId(): string {
  let id = sessionStorage.getItem("kavach-demo-session");
  if (!id) {
    id = crypto.randomUUID();
    sessionStorage.setItem("kavach-demo-session", id);
  }
  return id;
}

export type Result<T> = { ok: true; data: T; location: string | null } | ({ ok: false; status: number } & ApiError);

async function call<T>(path: string, init: RequestInit = {}): Promise<Result<T>> {
  const headers = new Headers(init.headers);
  headers.set("X-Demo-Session-Id", demoSessionId());
  if (typeof init.body === "string") headers.set("Content-Type", "application/json");
  // For FormData, do NOT set Content-Type: the browser adds the multipart boundary.
  const res = await fetch(`${BASE}/api/v1${path}`, { ...init, headers });
  const body = await res.json();
  if (res.ok) return { ok: true, data: body as T, location: res.headers.get("Location") };
  return { ok: false, status: res.status, ...(body as ApiError) };
}

export const getMerchants = () => call<MerchantDirectory>("/demo/merchants");

export const submitText = (text: string) =>
  call<{ analysis_id: string }>("/analysis/text", { method: "POST", body: JSON.stringify({ text }) });

export const uploadScreenshot = (file: File) => {
  const form = new FormData();
  form.append("file", file);                       // the field must be named "file"
  return call<{ analysis_id: string }>("/analysis/image", { method: "POST", body: form });
};

export const confirmAmount = (analysisId: string, body: ConfirmationRequest) =>
  call<ConfirmationResponse>(`/analysis/${analysisId}/confirm`, {
    method: "POST",
    body: JSON.stringify(body),
  });

export const assessPayment = (body: AssessmentRequest) =>
  call<AssessmentResponse>("/payments/assess", { method: "POST", body: JSON.stringify(body) });

export const getAssessment = (assessmentId: string) =>
  call<AssessmentResponse>(`/payments/assessments/${assessmentId}`);
```

The `X-Demo-Session-Id` header triggers a CORS preflight. It works once your origin is in
`CORS_ORIGINS`. Do not put secrets in `NEXT_PUBLIC_*` variables: they are visible in the browser. The
backend needs none from the frontend.

### 14.2 Usage

```ts
// Hindi assessment of an electricity payment
const analysis = await submitText(
  "Your electricity bill of INR 499 is pending. Please complete payment to sunrise.power@kavachdemo before 20 December.",
);
if (!analysis.ok) throw new Error(analysis.error.code);

const result = await assessPayment({
  analysis_id: analysis.data.analysis_id,
  proposed_payment: {
    amount: "4999.00",                              // a string, never 4999
    currency: "INR",
    recipient: { merchant_id: "mch_sunrise_power" },
  },
  language: "hi",
});

if (!result.ok) {
  if (result.status === 422 && result.error.code === "validation_error") {
    for (const f of result.error.details?.fields ?? []) showFieldError(f.location, f.reason);
  } else if (result.error.code === "stale_confirmation") {
    restartConfirmation();                         // section 9.1
  } else {
    showGenericError(result.error.request_id);
  }
} else if (result.data.outcome === "confirmation_required") {
  showConfirmation(result.data.confirmation.candidates);   // then confirmAmount(...) and assess again
} else {
  render(result.data.warning, result.data.outcome);
}
```

Confirm a candidate, correct an amount, and reassess with the pin:

```ts
const confirmed = await confirmAmount(analysisId, { action: "confirm", candidate_id: "c1" });
// or: await confirmAmount(analysisId, { action: "correct", amount: "1250.00", currency: "INR" });
if (confirmed.ok) {
  const again = await assessPayment({
    analysis_id: analysisId,
    proposed_payment: { amount: "12000.00", currency: "INR", recipient: { merchant_id: "mch_ujala_vidyut" } },
    confirmation_id: confirmed.data.confirmation_id,   // pin the version the customer saw
  });
}
```

## 15. curl

```bash
S="X-Demo-Session-Id: $(uuidgen | tr 'A-Z' 'a-z')"; B=http://127.0.0.1:8000/api/v1
curl -s $B/demo/merchants
AID=$(curl -s -X POST $B/analysis/text -H "$S" -H 'Content-Type: application/json' \
  -d '{"text":"Your electricity bill of INR 499 is pending. Please complete payment to sunrise.power@kavachdemo before 20 December."}' \
  | python3 -c 'import sys,json;print(json.load(sys.stdin)["analysis_id"])')
curl -si -X POST $B/payments/assess -H "$S" -H 'Content-Type: application/json' \
  -d "{\"analysis_id\":\"$AID\",\"language\":\"hi\",\"proposed_payment\":{\"amount\":\"4999.00\",\"currency\":\"INR\",\"recipient\":{\"merchant_id\":\"mch_sunrise_power\"}}}"
```

## 16. Example files

All under [`docs/examples/payments/`](examples/payments/). Each file holds `description`,
`request` (`method`, `path`, `body`) and `response` (`status`, `location`, `body`). They were captured
from the running mock backend. Identifiers, times and `request_id` are normalised to fixed values so
the files do not change between runs. A test fails if they drift from the backend. Regenerate them with a
mock backend running:

```bash
cd backend
uv run python scripts/generate_handoff_docs.py --base-url http://127.0.0.1:8000 --payments
```

| File | Shows |
|---|---|
| `merchant_directory` | The eight synthetic merchants |
| `assess_exact_match` | Matching amount and payee |
| `assess_significant_overpayment` | INR 499 requested, 4999 entered (`strong_warning`) |
| `assess_underpayment` | 499 requested, 200 entered |
| `assess_recipient_mismatch` | Right amount, different payee |
| `assess_unknown_recipient` | A handle that is not in the directory |
| `assess_confirmation_required` | Screenshot amount awaiting confirmation |
| `confirm_success` | Confirming candidate `c1` |
| `confirm_correction` | Correcting the amount (original kept) |
| `assess_after_confirmation` | Reassessment with the confirmed amount |
| `assess_significant_correction` | Large correction as a review signal |
| `assess_ambiguous_candidates` | Two competing amounts |
| `assess_completed_payment` | Message says payment already received |
| `assess_combined_mismatch` | Wrong amount and wrong payee |
| `assess_insufficient_information` | Message with no payment request |
| `assess_hindi_overpayment` | Hindi warning (`language: "hi"`) |
| `assess_hindi_confirmation_required` | Hindi, confirmation needed |
| `get_saved_assessment` | Retrieval of a saved assessment |
| `error_stale_confirmation` | 409 |
| `error_invalid_candidate` | 422 |
| `error_unsupported_currency` | 422 |
| `error_assessment_not_found_other_session` | 404 |
