# Design: Contextual Payment Verification (Phase 2)

Spec: `contextual-payment-verification`. Requirements: `requirements.md` (PV-01 to PV-18). Review decisions Q1 to Q8: section 24. Phase 1 design:
`.kiro/specs/backend-ai-foundation/design.md`. All paths under `app/` and `tests/` are in `backend/`.

## 1. Principles
1. Python decides. No model call happens in Phase 2. Everything here is deterministic.
2. The server owns the context. The client sends a proposed payment and picks among server-made
   candidates. It never supplies "expected" values or a "confirmed" flag.
3. Say what is known and what is not. Never "safe", "verified", "scam confirmed" or "blocked".
4. Smallest complete build: reuse Phase 1 schemas, repository pattern, session key, errors, logging.

## 2. Reuse inventory (Phase 1 components used as they are)
| Need | Existing component |
|---|---|
| Stored context | `AnalysisRepository.get(analysis_id, session_key, now)`, `AnalysisRecord`, `AnalysisResult` |
| Money | `Money`, `ExtractedAmount`, `AmountRole`, `Grounding`, `Currency`, `TWO_PLACES`, `MAX_MONEY_AMOUNT`, `Settings.max_money_amount` |
| Session | `get_session_key` dependency, `session_key()` SHA-256 |
| Errors | `AppError`, `ERROR_SPECS`, standard envelope, handlers |
| Text matching | `core.textutil.match_key` |
| Handle privacy | `core.redaction` and `core/synthetic_handles.json` (allow-list) |
| Persistence pattern | repository protocol, memory and PostgreSQL implementations, `db/engine.py`, Alembic, `tests/repository_contract.py` style |
| Wiring | `AppContainer`, `create_app(repository=...)`, `AnalysisServiceDep` style dependencies |
| Logging | `log_event` allow-list (extended by three field names) |
| Tests | `make_settings`, `make_client`, `session_headers`, mock provider fixtures, the `db` guard in `tests/db/conftest.py` |

## 3. Architecture and layout
Flow: route, `PaymentService`, (`AnalysisRepository` | `PaymentRepository`), pure functions. No AI, no
provider.

```
app/
  schemas/payment.py            enums, request and response models
  services/payments/
    __init__.py
    compare.py                  pure Decimal comparison and significance
    context.py                  analysis -> PaymentContext (candidates, expected amount, state)
    recipient.py                recipient classification and comparison (uses merchants)
    merchants.py                synthetic directory loader and lookups (data: app/core/synthetic_merchants.json)
    assess.py                   signals, precedence, outcome
    templates.py                English (and later Hindi) warning templates
    confirmation.py             confirm and correct rules, idempotency
    service.py                  PaymentService: orchestration over repositories
  repositories/payments.py      PaymentRepository protocol + InMemoryPaymentRepository
  repositories/postgres_payments.py   PostgresPaymentRepository
  db/models.py                  + PaymentConfirmationRow, PaymentAssessmentRow
  api/v1/payments.py            POST /payments/assess, GET /payments/assessments/{id}
  api/v1/demo.py                GET /demo/merchants
  api/v1/analysis.py            + POST /analysis/{analysis_id}/confirm
alembic/versions/0002_create_payment_tables.py
```
Dependency direction is unchanged: `api -> services -> repositories`. `services/payments` imports no
`app.ai`, no FastAPI. Only `db/*`, `repositories/postgres.py` and `repositories/postgres_payments.py`
import SQLAlchemy.

## 4. Domain model (`schemas/payment.py`)
Enums (all `StrEnum`, lower snake_case values):
- `AssessmentOutcome`: `no_detected_mismatch`, `review_required`, `strong_warning`,
  `confirmation_required`, `insufficient_information`.
- `SignalCode`: the twelve codes in PV-08.1. `SignalSeverity`: `info`, `review`, `strong`.
- `AmountSource`: `ai_extracted`, `grounded_text`, `customer_confirmed`, `customer_corrected`.
- `Direction`: `over`, `under`, `equal`.
- `RecipientStatus`: `identifier_match`, `name_only_match`, `mismatch`, `unknown`, `not_comparable`.
- `RecommendedAction`: `review_amount`, `review_recipient`, `confirm_amount`, `check_official_source`,
  `cancel_payment`.
- `ConfirmationState`: `not_needed`, `required`, `not_applicable`, `customer_confirmed`,
  `customer_corrected`.

A separate low, medium or high risk enum is **not** added. It would restate the outcome and invite a
score. The outcome plus per-signal severity is the whole model.

Money fields are `Decimal` internally and decimal strings with exactly two places in JSON. Phase 1 rules
are reused (`float` rejected, at most two decimals, `MAX_MONEY_AMOUNT`). Proposed amounts additionally
reject booleans, exponent notation, signs and excess precision (nothing is rounded for the customer) and
must be greater than zero. Currency is explicit, `INR` only. There is no conversion and no assumption
that an unsupported currency is INR.

## 5. Payment context and expected amount (`context.py`)
`build_context(analysis: AnalysisRecord, confirmation: ConfirmationRecord | None) -> PaymentContext`.

Classification, first match wins:
1. `analysis.status == insufficient_input` -> context `insufficient` (reason `unreadable_or_insufficient`).
2. No amount with role `requested`/`unclear` **and** an `already_paid` amount exists **and**
   `financial_intent != payment_request` -> `completed_payment` (signal `completed_payment_context`).
3. `financial_intent != payment_request` or no candidate (amount with role `requested` or `unclear`)
   -> `insufficient` (reason `no_payment_request` or `no_amount_stated`).
4. Otherwise `payable`.

Candidates (for `payable`): amounts with role `requested` or `unclear`, in stored order, ids `c1`, `c2`...
(stable because analyses are immutable). Each shows amount, currency, role, `source=ai_extracted`
(or `grounded_text` for a grounded text amount).

Expected amount (only for `payable`):
| Condition | Expected amount | Confirmation state |
|---|---|---|
| Current confirmation exists | its amount, source `customer_confirmed` / `customer_corrected` | that state |
| No confirmation, `input_type=text`, `requested_amount` present, grounding `grounded`, `amount_ambiguity=false` | `requested_amount`, source `grounded_text` | `not_needed` |
| No confirmation and any of: `input_type=image`; grounding `not_checkable` (words only) or `not_grounded`; `amount_ambiguity=true`; no `requested_amount` | none | `required` (candidates listed) |
| Not `payable` | none | `not_applicable` |

A confirmation therefore also lets a customer correct a grounded amount, and always wins over the
extracted value. Existing analyses are never changed. The confirmation is a separate record.

Currency: expected currency `INR` or unstated (treated as `INR`, limitation `expected_currency_unstated`)
is comparable. Currency `other` and no confirmation -> signal `currency_mismatch`, no amount comparison.

## 6. Customer confirmation workflow (`confirmation.py`)
`POST /api/v1/analysis/{analysis_id}/confirm`. Body (`extra=forbid`, so a stray `confirmed: true` is a
422):
```json
{ "action": "confirm", "candidate_id": "c1" }
{ "action": "correct", "amount": "1250.00", "currency": "INR" }
```
Rules:
| Case | Behaviour |
|---|---|
| Analysis missing, expired, other session | `404 analysis_not_found` (same body as Phase 1) |
| Analysis not `payable` (unrelated, informational, completed-payment, insufficient, no candidate) | `422 confirmation_not_applicable`. No context is manufactured |
| `confirm` with unknown `candidate_id` | `422 invalid_candidate` |
| `confirm` of a candidate with currency `other` | `422 unsupported_currency` |
| `correct` | requires amount > 0, at most 2 decimals, at most `MAX_MONEY_AMOUNT`, currency `INR`, and at least one candidate with currency `INR` or none. Otherwise `422 validation_error` or `unsupported_currency` |
| Repeat identical confirmation | 200, same `confirmation_id`, same `revision` (idempotent) |
| Different value later | 200, new `confirmation_id`, `revision + 1`, replaces the current one |
| Assess with a pinned old `confirmation_id` | `409 stale_confirmation` |
| Competing requested amounts | no automatic choice. Both listed. Customer confirms one, or corrects |
| Confirmation after the analysis expires | 404 (analysis lookup comes first) |

Response (200):
```json
{
  "confirmation_id": "7d1c...", "analysis_id": "5b0e...", "state": "customer_confirmed", "revision": 1,
  "expected_amount": { "amount": "1200.00", "currency": "INR", "source": "customer_confirmed" },
  "differs_from_extracted": false,
  "created_at": "2026-12-14T10:00:00Z", "expires_at": "2026-12-15T09:40:00Z",
  "notice": "Recorded as your confirmation. It is not verification by the merchant or Paytm.",
  "meta": { "verification_performed": false, "request_id": "..." }
}
```
`differs_from_extracted` is true when a correction's value is not equal to any candidate. A corrected
amount adds the limitation `customer_corrected_amount` to later assessments. The stored analysis is not
touched, so the three provenance classes stay distinguishable in every response.

## 7. Amount comparison (`compare.py`)
Inputs: `expected: Decimal` (> 0), `proposed: Decimal` (> 0), both two-place. Pure function.

```
diff_signed = proposed - expected                    # exact: two-place inputs
abs_diff    = abs(diff_signed)
direction   = over | under | equal
exact_match = (diff_signed == 0)
relative_percent = (abs_diff * 100 / expected).quantize(0.01, ROUND_HALF_UP)  # display only, expected > 0
significant = (abs_diff * 100 >= percent_threshold * expected) and (abs_diff >= min_amount)
```
- Decimal context: default precision (28) is sufficient for amounts below 10^8 with two decimals.
- Zero division is impossible: an expected amount of zero is rejected before comparison
  (`invalid_expected_amount`), and a proposed amount of zero is rejected by validation.
- Rounding: only the displayed `relative_percent` is rounded (two decimals, half up, refined after the
  Milestone 2.2 review so that 9.99 is not shown as 10.0). It never decides anything, and no sentence cites
  it, so a value that still displays as 10.00 while the exact value is just below 10 cannot be read as the
  reason for the outcome (exactly 10.00 percent versus 9.999 percent can only differ in a hidden digit). Differences and the
  significance test use unrounded values.
- Relative difference is relative to the **expected** amount.
- Thresholds (settings): `PAYMENT_SIGNIFICANT_PERCENT=10`, `PAYMENT_SIGNIFICANT_MIN_AMOUNT=10.00`.
  Rationale: below 10 percent or below INR 10 the gap looks like rounding, a fee or a typing slip, so it
  is reported (`amount_mismatch`) without a significance flag. They are simple demo defaults chosen for
  explainability. They are **not** validated fraud indicators and the documentation says so.

### Related amounts (`compare.find_related_amounts`)
Runs only when expected and proposed differ. Input is structured only: the analysis `amounts` list, the
resolved expected amount and the proposed amount with its currency. The raw message is never read.
1. Eligible secondary amounts: role in `total_due`, `already_paid`, `minimum_due`, `late_fee`, `discount`,
   `reference`, or `requested` (an alternative to the expected one), grounding not `not_grounded`, and
   currency equal to the proposed currency or unstated. Roles `unclear` and `other` are never used.
2. A secondary amount equal to the proposed amount (exact `Decimal` equality) is a match. The same role
   appearing twice counts once.
3. One matching role gives reason `proposed_matches_<role>` (`other_requested` for an alternative
   requested amount). Two or more distinct roles give `proposed_matches_multiple_amounts` with the sorted
   role list and no unique explanation.
4. `uncertain` is true when any matching amount has grounding `not_checkable` (image or words-only).
5. For a `total_due` match the details also carry the single stated `already_paid` amount when exactly one
   eligible one exists. This only quotes the message. No balance is calculated and the stated total, paid
   and requested amounts are not reconciled.
6. The result sits in `comparison.related_amount`. It is not a signal, adds no severity and never changes
   the expected amount, the difference or the outcome. A paid amount is worded as "the message says".

Boundary table (expected 1000.00):
| Proposed | Diff | Percent | Min 10 | Result |
|---|---|---|---|---|
| 1000.00 | 0.00 | 0.00 | | equal, no mismatch |
| 1000.01 | 0.01 | 0.00 | no | `amount_mismatch` only |
| 1099.99 | 99.99 | shown 10.00 (exact 9.999) | yes | not significant: the test uses the exact value, only the displayed percent is rounded |
| 1100.00 | 100.00 | 10.00 | yes | significant over |
| 900.00 | 100.00 | 10.00 | yes | significant under |
| 1005.00 | 5.00 | 0.5 | no | `amount_mismatch` only |

(Expected 50.00, proposed 55.00 is 10 percent but INR 5, so not significant.)

## 8. Synthetic merchant directory (`app/core/synthetic_merchants.json`)
```json
{ "directory_version": "1", "synthetic": true,
  "notice": "Fictional merchants for the Kavach demo. Not Paytm data. Not merchant verification.",
  "merchants": [ { "merchant_id": "mch_sunrise_power", "display_name": "Sunrise Power Ltd",
    "category": "electricity", "synthetic_payment_handle": "sunrise.power@kavachdemo",
    "aliases": ["Sunrise Power"] } ] }
```
| merchant_id | display_name | category | handle | aliases |
|---|---|---|---|---|
| mch_sunrise_power | Sunrise Power Ltd | electricity | sunrise.power@kavachdemo | Sunrise Power |
| mch_ujala_vidyut | उजाला विद्युत निगम | electricity | ujala.vidyut@kavachdemo | Ujala Vidyut Nigam |
| mch_skyline_broadband | Skyline Broadband | broadband | skyline.broadband@kavachdemo | Skyline Net |
| mch_nilgiri_gas | Nilgiri Gas Services | gas | nilgiri.gas@kavachdemo | Nilgiri Gas |
| mch_greenfield_water | Greenfield Water Board | water | greenfield.water@kavachdemo | Greenfield Water |
| mch_lakeview_academy | Lakeview Academy | education | lakeview.academy@kavachdemo | Lakeview School |
| mch_corner_kirana | Corner Kirana Store | local_retail | corner.kirana@kavachdemo | Corner Kirana |
| mch_harbour_mobile | Harbour Mobile | broadband | harbour.mobile@kavachdemo | Harbour |

Rules: loaded once and validated at import by `build_directory` (supported `directory_version` only,
`synthetic: true`, 6 to 10 merchants, unique ids, handles and normalised names, handles lowercase and ending
in `@kavachdemo`, known categories, no empty names, no unexpected fields, no alias repeated or shared
between merchants, so an ambiguous alias is rejected at load time instead of resolved by picking the
first). The result is an immutable in-memory structure. `directory_version` is a single document field
returned in every response and in `GET /demo/merchants`.

Normalisation, exactly: a **handle** is compared after `strip().lower()`. A **name** or alias is compared
after `match_key` (Unicode NFC, case-folded, whitespace collapsed, trimmed). Punctuation is kept, so
"Sunrise Power Ltd." does not match "Sunrise Power Ltd". There is no substring, prefix, phonetic or fuzzy
matching. The display names deliberately match the fictional organisations in the Phase 1 screenshot
fixtures (Metro Fitness Club is the only one left out) so the demo recognises them.

One source of synthetic handles: the directory file is the single source for its own handles. Phase 1
`core/redaction.synthetic_handles()` now returns the union of the Phase 1 fixture list
(`synthetic_handles.json`, unchanged) and the directory handles read from `synthetic_merchants.json`. The
data file lives in `core/` (not `services/payments/`) so that `core` never imports `services`. Tests assert
that the two sources do not overlap and that real-looking handles are still masked.

## 9. Recipient comparison (`recipient.py`)
Expected recipient comes only from the stored analysis. Classification, first match wins:
1. `claimed_recipient.handle` present: contains `*` (Phase 1 mask) -> `masked`. Else
   `recipient_unclear` in `ambiguity_indicators` -> `ambiguous`. Else a directory handle ->
   `merchant_by_handle(M)` (but `ambiguous` if a stored name resolves to a different merchant), otherwise
   `unlisted_handle`.
2. Else names from `claimed_recipient.name`, then `claimed_organisation`: a recipient name with
   `recipient_unclear`, or an organisation-only name with `organisation_unclear`, -> `ambiguous`. Names that
   resolve to two different merchants -> `ambiguous` (never the first). One merchant -> `merchant_by_name(M)`.
   A name that matches nothing -> `unlisted_name`.
3. Else `missing`.
(`recipient_unclear` on a screenshot that only names an organisation does not make the organisation
ambiguous: it says the payee is unclear, and an organisation name alone is already name-only.)

Proposed recipient (request): `merchant_id` -> `merchant(N)` (an unknown id is a 422 `validation_error`);
`handle` -> `merchant(N)` if in the directory, `masked` if it contains `*`, else `unlisted_handle`;
`display_name` -> `merchant_by_name(N)` or `unlisted_name`; none -> `missing`. At most one of the three
fields is accepted, so a request cannot carry a merchant id and a contradicting name or handle (422). The
server always shows directory names and ids. A client-typed name or handle is used to resolve and is never
echoed, stored or treated as verification.

Decision table (first match wins):
| Expected | Proposed | Status | Reason | Signal and severity |
|---|---|---|---|---|
| missing | any | `not_comparable` | `expected_missing` | `recipient_not_comparable` |
| masked | any | `not_comparable` | `expected_masked` | `recipient_not_comparable` |
| ambiguous | any | `not_comparable` | `expected_ambiguous` | `recipient_not_comparable` |
| any resolved | missing | `not_comparable` | `proposed_missing` | `recipient_not_comparable` |
| any resolved | masked | `not_comparable` | `proposed_masked` | `recipient_not_comparable` |
| by_handle(M) | merchant by id or handle (M) | `identifier_match` | `directory_identifier_match` | none |
| by_handle(M) | merchant by id or handle (N), N != M | `mismatch` | `identifier_conflict` | `recipient_mismatch` **strong** |
| by_handle(M) | by_name(M) | `name_only_match` | `name_only_match` | `recipient_not_comparable` |
| by_handle(M) | by_name(N), N != M | `mismatch` | `name_conflict` | `recipient_mismatch` review |
| by_handle(M) | unlisted handle or name | `unknown` | `proposed_unlisted` | `recipient_unknown` |
| by_name(M) | any merchant (M) | `name_only_match` | `name_only_match` | `recipient_not_comparable` |
| by_name(M) | any merchant (N), N != M | `mismatch` | `name_conflict` | `recipient_mismatch` review |
| by_name(M) | unlisted handle or name | `unknown` | `proposed_unlisted` | `recipient_unknown` |
| unlisted_handle(h) | the same handle | `unknown` | `unlisted_identifier_match` | `recipient_unknown` |
| unlisted_handle(h) or unlisted_name | anything else | `unknown` | `expected_unlisted` | `recipient_unknown` |

Strong needs two explicit identifiers that **both** resolve in the synthetic directory (decision Q3 as
refined in Milestone 2.3). A typed handle that is not in the directory against a directory handle is
`unknown`, not a conflict. Severity of `recipient_unknown` and `recipient_not_comparable`: **info**, except
**review** when the context is an eligible payment with a resolved expected amount **and** a payee was
actually proposed (the check is incomplete). They stay info when the analysis is insufficient or unrelated,
when the amount still needs confirmation, for a completed-payment message, or when no payee was proposed.
A strong `recipient_mismatch` is independent of all of this and is always shown.

Never produced: a "verified" status. `identifier_match` is described as "matches a synthetic demo
directory entry". Masked handles are never matched or unmasked (Phase 1 stores them as `ab***@domain`,
and the original is not recoverable). Where the stored analysis cannot support a comparison (most
Phase 1 text messages have no recipient) the result is `not_comparable`, which is the intended honest
outcome. Persisted form: the response stores merchant ids and statuses only. A typed handle is
discarded after resolution.

## 10. Signals, outcome and precedence (`assess.py`)
Signal table:
| Code | Trigger | Severity | Contributes to outcome |
|---|---|---|---|
| `amount_mismatch` | expected and proposed differ at all | review | review_required |
| `significant_overpayment` | mismatch, direction over, significant | strong | strong_warning |
| `significant_underpayment` | mismatch, direction under, significant | review | review_required |
| `recipient_mismatch` | table above | strong (identifier) or review (name) | strong_warning or review_required |
| `recipient_unknown` | table above | info, or review when the recipient check is incomplete for an eligible payment (section 9) | review_required |
| `recipient_not_comparable` | table above | info, or review as above | review_required |
| `amount_confirmation_required` | context `payable`, state `required`, no ambiguity | review | confirmation_required |
| `ambiguous_requested_amount` | `amount_ambiguity=true` and no confirmation | review | confirmation_required |
| `completed_payment_context` | context `completed_payment` | review | review_required |
| `insufficient_payment_context` | context `insufficient` | info | insufficient_information |
| `currency_mismatch` | expected currency `other` or proposed currency not `INR` and not confirmed | review | review_required |
| `urgency_present` | `urgency_indicators` non-empty or `deadlines` non-empty with urgency words in indicators | info | none |

Precedence for the outcome (highest wins), computed over the deduplicated signals:
1. any `strong` signal -> `strong_warning`
2. else `amount_confirmation_required` or `ambiguous_requested_amount` -> `confirmation_required`
3. else any `review` signal -> `review_required`
4. else `insufficient_payment_context` -> `insufficient_information`
5. else `no_detected_mismatch`

Rules:
- **Related amounts** are details of the amount comparison, not signals, so they cannot escalate an
  outcome or duplicate `amount_mismatch`.
- **Dedup:** one entry per code, highest severity kept, details merged. `amount_mismatch` is always
  emitted with its significance signal (two signals, one story). Signals are returned sorted by severity (strong, review, info), then by the table order above.
- **No hiding:** a strong signal always sets the outcome. Weaker signals are still listed.
- **Missing information:** never lowers an outcome and never produces a match. An unknown or
  not-comparable recipient is `review` for an eligible payment with a proposed payee (so an amount match
  cannot read as an all-clear), and `info` otherwise. Its text always separates the two facts: "The amount
  you entered (₹499) matches the amount mentioned, but the recipient check is incomplete."
- **Contradictions:** confirmation wins over the extracted amount (customer-resolved). A confirmed amount
  that differs from the message adds limitation `customer_corrected_amount`. If the analysis is
  ambiguous and a confirmation exists, `ambiguous_requested_amount` is not emitted.
- **Urgency alone:** `urgency_present` is `info` only. It changes wording, never the outcome.
- **Amount match:** emits no signal. The outcome `no_detected_mismatch` always carries the text "no
  difference was found in the details provided" and the limitations list. It never says safe.
- **Completed payment:** outcome `review_required`, no amount comparison, actions `check_official_source`
  and `review_amount`. It does not suggest paying again.
- Outcome with no payable context and no recipient mismatch is `insufficient_information`.

## 11. Warnings (`templates.py`)
A warning is `{headline, body, language, template_version}` built from templates keyed by signal code
(one sentence each) plus a closing limitation sentence. Order: signals by priority (strong first, then
the table order). Money is formatted as `₹4,999` (whole rupees without decimals, otherwise two decimals,
Indian digit grouping). The numbers in text come from the structured fields, never the reverse.

English examples (version `1`):
- `significant_overpayment`: "Your {source} mentions {expected}, but you are about to pay {proposed}. You
  may be paying {difference} extra. Review the amount before continuing." (`{source}` is "message" or
  "screenshot", from `input_type`. After a confirmation the expected amount is described as "the amount you
  confirmed".)
- Related amount sentences (appended after the main amount sentence, wording hedged with "appears to"
  when `uncertain`): `proposed_matches_total_due`: "The {source} lists a total of {matched}{paid_clause}. It
  requests {expected}. You appear to have entered the total amount." where `{paid_clause}` is ", and says
  {paid} has already been paid" and is omitted when no single paid amount is stated.
  `proposed_matches_already_paid`: "The amount you entered matches an amount the {source} says was
  already paid. It requests {expected}. You may be repeating an earlier payment."
  `proposed_matches_minimum_due`, `_late_fee`, `_discount`, `_reference`: "The amount you entered matches
  the {role_label} listed in the {source}. It requests {expected}."
  `proposed_matches_other_requested`: "The amount you entered matches another amount the {source} asks for.
  Confirm which amount you meant to pay."
  `proposed_matches_multiple_amounts`: "The amount you entered matches more than one amount in the
  {source} ({role_labels}), so the reason for the difference cannot be determined."
- `significant_underpayment`: "Your {source} mentions {expected}, but you are about to pay {proposed}.
  That is {difference} less than the amount mentioned."
- amounts equal: "The amount you entered ({proposed}) matches the amount mentioned."
- `amount_mismatch` (not significant): "The amount you entered ({proposed}) is different from the amount
  mentioned ({expected})."
- `recipient_mismatch`: "The message points to {expected_name}, but the payee you chose is
  {proposed_name}. Check who you are paying."
- `amount_confirmation_required` / `ambiguous_requested_amount`: "Please confirm which amount you were
  asked to pay before we compare it."
- `completed_payment_context`: "This message says a payment was already received. Check before paying
  again."
- `recipient_not_comparable` / `recipient_unknown`: "The recipient could not be confirmed from the
  message." 
- Closing: "This check uses only the details provided. It does not verify the recipient or approve or block
  any payment."
- `no_detected_mismatch` headline: "No difference found in the details provided".

Forbidden phrases (tested over every template): safe, verified, guaranteed, scam, fraud, blocked,
cancelled, approved, legitimate, trusted. The words appear only in negations in the closing sentence
("does not verify ... approve or block"), which the test whitelists exactly.

Recommended actions (`review_recipient` is added for a mismatch, an unknown recipient, or a not-comparable
recipient only when the reason is `proposed_missing` or `name_only_match`, because the customer can act on
those; `expected_missing`, `expected_masked` and `expected_ambiguous` only add `check_official_source`) are chosen by signal: amount signals -> `review_amount`; recipient signals ->
`review_recipient`; confirmation signals -> `confirm_amount`; strong outcome adds `cancel_payment`
(a suggestion, "consider cancelling this payment"); every non-trivial outcome adds
`check_official_source`. They are labels for the UI and the text never says they were done.
Hindi (Milestone 2.5, task 14): basic translations of the main sentences, selected by request `language: "hi"`, default `en`. English is the first implementation. No translation service and no AI call.

## 12. API contracts
| Method and path | Auth | Success | Notes |
|---|---|---|---|
| `POST /api/v1/analysis/{analysis_id}/confirm` | session header | 200 `ConfirmationResponse` | idempotent upsert |
| `POST /api/v1/payments/assess` | session header | 201 `AssessmentResponse`, `Location: /api/v1/payments/assessments/{id}` | stores the assessment |
| `GET /api/v1/payments/assessments/{assessment_id}` | session header | 200 `AssessmentResponse` | P0 (Q1) |
| `GET /api/v1/demo/merchants` | none | 200 `MerchantDirectoryResponse` | static, synthetic |

Alternatives considered. `POST /payments/{id}/review` (structure.md style) was not needed: assessment is
a create, not an action on an existing payment. Putting assess under `/analysis/{id}/assess` removes
`analysis_id` from the body, but a payment resource is clearer for the later Phase 3 and 4 work, and the
user-supplied paths are kept. `confirm` stays under the analysis because it is an action on one analysis.

`AssessRequest` (`extra=forbid`):
```json
{ "analysis_id": "uuid", "language": "en",
  "proposed_payment": { "amount": "4999.00", "currency": "INR",
    "recipient": { "merchant_id": "mch_sunrise_power" } },
  "confirmation_id": null }
```
`recipient` is optional or null. It has at most one of `merchant_id`, `handle` (max 120) and
`display_name` (max 120). `confirmation_id` is optional and only pins a version (`409` if stale). It
cannot create or replace a confirmation. `language` is `en` (P0) or `hi` (P1).

`AssessmentResponse`:
```
assessment_id, analysis_id, outcome,
analysis: { input_type, financial_intent, message_category, claimed_organisation, deadlines[] },
amounts: { expected: {amount,currency,source}|null,
           proposed: {amount,currency},
           comparison: {difference, direction, relative_percent|null, exact_match, significant,
                         related_amount: {reason, roles[], amount, currency, uncertain, paid_amount|null}|null}|null },
recipient: { status, reason, expected: {kind, merchant_id|null, display_name|null}|null,
             proposed: {kind, merchant_id|null, display_name|null}|null },
confirmation: { state, confirmation_id|null, revision|null, candidates:[{candidate_id,amount,currency,role,source}] },
signals: [ {code, severity, reason, details{}} ],
warning: { headline, body, language, template_version },
recommended_actions: [..], limitations: [..],
created_at, expires_at,
meta: { directory_version, directory_synthetic:true, thresholds:{significant_percent,significant_min_amount},
        schema_version:"1", ai_used:false, payment_executed:false, verification_performed:false, request_id }
```
`difference` is the absolute value, `direction` gives the sign. `candidates` is non-empty only when
`confirmation.state` is `required`.

Validation (422 `validation_error` with field locations, no echo of input): amount decimal string, > 0,
at most two decimals, at most `MAX_MONEY_AMOUNT`, no float; currency must be `INR` (`unsupported_currency`
otherwise); `analysis_id` UUID; `merchant_id` must exist; unknown fields rejected.

Errors (envelope, existing `request_id`): `404 analysis_not_found`, `404 assessment_not_found`,
`409 stale_confirmation`, `422 confirmation_not_applicable | invalid_candidate | unsupported_currency |
validation_error | invalid_session`, `503 database_unavailable` (`Retry-After: 5`), `500 internal_error`.
No AI or rate-limit codes. Payment endpoints are not rate-limited by `LiveAdmission` because they make no
AI call.

## 13. Examples (mock mode, abbreviated: `analysis`, `created_at`, `expires_at`, `meta` shown once in
example 2 and unchanged elsewhere)

**1. Matching amount, recipient not comparable** (broadband 1950, proposed 1950, merchant chosen; revised in Milestone 2.3: the incomplete recipient check is now review level):
```json
{ "outcome": "review_required",
  "amounts": { "expected": {"amount":"1950.00","currency":"INR","source":"grounded_text"},
               "proposed": {"amount":"1950.00","currency":"INR"},
               "comparison": {"difference":"0.00","direction":"equal","relative_percent":"0.00","exact_match":true,"significant":false} },
  "recipient": {"status":"not_comparable","reason":"expected_missing","expected":null,
                "proposed":{"kind":"merchant","merchant_id":"mch_skyline_broadband","display_name":"Skyline Broadband"}},
  "confirmation": {"state":"not_needed","confirmation_id":null,"revision":null,"candidates":[]},
  "signals": [ {"code":"recipient_not_comparable","severity":"review","reason":"expected_missing","details":{}} ],
  "warning": {"headline":"The recipient could not be fully compared",
    "body":"The amount you entered (₹1,950) matches the amount mentioned, but the recipient check is incomplete. The message does not name a recipient, so the payee you chose could not be compared. Review who you are paying. This check uses only the details provided. It does not verify the recipient or approve or block any payment.",
    "language":"en","template_version":"1"},
  "recommended_actions": ["review_recipient","check_official_source"],
  "limitations": ["recipient_not_verified","directory_is_synthetic","thresholds_not_validated"] }
```
**2. INR 499 versus INR 4999** (full):
```json
{ "assessment_id": "0b8f2f1e-3c55-4c8e-9d3a-6a1f0c2b7a10", "analysis_id": "5b0e8d3a-1d6f-4f6b-8a45-2c9d7e1f3b22",
  "outcome": "strong_warning",
  "analysis": {"input_type":"text","financial_intent":"payment_request","message_category":"utility_bill",
               "claimed_organisation":null,"deadlines":["before 20 December"]},
  "amounts": { "expected": {"amount":"499.00","currency":"INR","source":"grounded_text"},
               "proposed": {"amount":"4999.00","currency":"INR"},
               "comparison": {"difference":"4500.00","direction":"over","relative_percent":"901.80","exact_match":false,"significant":true} },
  "recipient": {"status":"not_comparable","reason":"expected_missing","expected":null,
                "proposed":{"kind":"merchant","merchant_id":"mch_sunrise_power","display_name":"Sunrise Power Ltd"}},
  "confirmation": {"state":"not_needed","confirmation_id":null,"revision":null,"candidates":[]},
  "signals": [
    {"code":"significant_overpayment","severity":"strong","reason":"over_threshold","details":{"difference":"4500.00","relative_percent":"901.80"}},
    {"code":"amount_mismatch","severity":"review","reason":"amounts_differ","details":{"expected":"499.00","proposed":"4999.00"}},
    {"code":"recipient_not_comparable","severity":"review","reason":"expected_missing","details":{}} ],
  "warning": {"headline":"The amount is different from the one in your message",
    "body":"Your message mentions ₹499, but you are about to pay ₹4,999. You may be paying ₹4,500 extra. Review the amount before continuing. The message does not name a recipient, so the payee you chose could not be compared. Review who you are paying. This check uses only the details provided. It does not verify the recipient or approve or block any payment.",
    "language":"en","template_version":"1"},
  "recommended_actions": ["review_amount","review_recipient","check_official_source","cancel_payment"],
  "limitations": ["recipient_not_verified","directory_is_synthetic","thresholds_not_validated"],
  "created_at": "2026-12-14T10:05:00Z", "expires_at": "2026-12-15T10:00:00Z",
  "meta": {"directory_version":"1","directory_synthetic":true,
           "thresholds":{"significant_percent":"10","significant_min_amount":"10.00"},
           "schema_version":"1","ai_used":false,"payment_executed":false,"verification_performed":false,
           "request_id":"f3a9c2d41b7e8a05"} }
```
**3. Underpayment** (expected 1950, proposed 1500): `outcome: review_required`; comparison
`{"difference":"450.00","direction":"under","relative_percent":"23.08","exact_match":false,"significant":true}`;
signals `significant_underpayment` (review), `amount_mismatch` (review); body "Your message mentions
₹1,950, but you are about to pay ₹1,500. That is ₹450 less than the amount mentioned."

**4. Recipient mismatch** (message 799 to `sunrise.power@kavachdemo`, proposed 799 to Greenfield Water):
`outcome: strong_warning`; `comparison.exact_match: true`; recipient
`{"status":"mismatch","reason":"identifier_conflict","expected":{"kind":"merchant","merchant_id":"mch_sunrise_power","display_name":"Sunrise Power Ltd"},"proposed":{"kind":"merchant","merchant_id":"mch_greenfield_water","display_name":"Greenfield Water Board"}}`;
signal `recipient_mismatch` (strong, details expected and proposed merchant ids); actions
`review_recipient`, `check_official_source`, `cancel_payment`.

**5. Image confirmation required** (Hindi bill screenshot, proposed 12000):
```json
{ "outcome": "confirmation_required",
  "amounts": {"expected": null, "proposed": {"amount":"12000.00","currency":"INR"}, "comparison": null},
  "recipient": {"status":"name_only_match","reason":"name_only_match",
    "expected":{"kind":"merchant","merchant_id":"mch_ujala_vidyut","display_name":"उजाला विद्युत निगम"},
    "proposed":{"kind":"merchant","merchant_id":"mch_ujala_vidyut","display_name":"उजाला विद्युत निगम"}},
  "confirmation": {"state":"required","confirmation_id":null,"revision":null,
    "candidates":[{"candidate_id":"c1","amount":"1200.00","currency":"INR","role":"requested","source":"ai_extracted"}]},
  "signals": [ {"code":"amount_confirmation_required","severity":"review","reason":"image_amount","details":{}},
               {"code":"recipient_not_comparable","severity":"info","reason":"name_only_match","details":{}} ],
  "recommended_actions": ["confirm_amount"] }
```
**6. Confirmed image amount.** `POST /analysis/{id}/confirm {"action":"confirm","candidate_id":"c1"}` ->
200 `{"state":"customer_confirmed","revision":1,"expected_amount":{"amount":"1200.00","currency":"INR","source":"customer_confirmed"},"differs_from_extracted":false,...}`.
Re-assess with 12000: `outcome: strong_warning`, comparison
`{"difference":"10800.00","direction":"over","relative_percent":"900.00","exact_match":false,"significant":true}`,
`expected.source: "customer_confirmed"`, `confirmation.state: "customer_confirmed"`.

**7. Multiple ambiguous amounts** (either 500 or 1000): `outcome: confirmation_required`; candidates
`c1` 500.00 and `c2` 1000.00 (both `requested`, `ai_extracted`/`grounded_text`); signal
`ambiguous_requested_amount` (review, reason `competing_requested_amounts`); `comparison: null`; nothing
selected.

**8. Missing recipient** (message 799 to `sunrise.power@kavachdemo`, proposed 799, no recipient):
`outcome: no_detected_mismatch`; recipient `{"status":"not_comparable","reason":"proposed_missing",...}`;
signal `recipient_not_comparable` (info); actions `review_recipient`, `check_official_source`.

**9. Completed payment context** (receipt for 1250): `outcome: review_required`;
`amounts.expected: null`, `comparison: null`; signal `completed_payment_context` (review, reason
`payment_already_received`); body "This message says a payment was already received. Check before paying
again."; actions `check_official_source`, `review_amount`. No instruction to pay.

**10. Inaccessible analysis** (expired, absent or other session): HTTP 404
```json
{ "error": { "code": "analysis_not_found", "message": "No analysis was found with this identifier.",
             "details": null, "request_id": "f3a9c2d41b7e8a05" } }
```

## 14. Persistence
No change to `analysis_records`. Migration `0002_create_payment_tables` (reversible):

`payment_confirmations`
| Column | Type | Notes |
|---|---|---|
| `id` | uuid PK | the `confirmation_id` |
| `analysis_id` | uuid NOT NULL UNIQUE, FK `analysis_records(id)` ON DELETE CASCADE | one current row per analysis |
| `session_key` | varchar(64) NOT NULL | SHA-256 hex, checked length 64 |
| `kind` | varchar(16) NOT NULL | check `confirmed` or `corrected` |
| `candidate_id` | varchar(8) NULL | for `confirmed` |
| `amount` | numeric(12,2) NOT NULL | check `amount > 0` |
| `currency` | varchar(8) NOT NULL | check `INR` |
| `differs_from_extracted` | boolean NOT NULL | |
| `revision` | smallint NOT NULL | check `>= 1` |
| `created_at`, `updated_at`, `expires_at` | timestamptz NOT NULL | `expires_at` = analysis `expires_at` |

`payment_assessments`
| Column | Type | Notes |
|---|---|---|
| `id` | uuid PK | |
| `analysis_id` | uuid NOT NULL, FK ON DELETE CASCADE | index |
| `session_key` | varchar(64) NOT NULL | |
| `confirmation_id` | uuid NULL | plain reference, no FK (the row is replaced on revision) |
| `outcome` | varchar(32) NOT NULL | check against the five values |
| `proposed_amount` | numeric(12,2) NOT NULL | |
| `result` | jsonb NOT NULL | the response body without `meta.request_id`, amounts as decimal strings |
| `created_at`, `expires_at` | timestamptz NOT NULL | `expires_at` = analysis `expires_at` |

Indexes: `expires_at` on both tables, `analysis_id` on assessments. Both new tables run
`ENABLE ROW LEVEL SECURITY` with no policies (PV-15). Downgrade drops assessments, then confirmations.

Repository contract (`PaymentRepository`, `durability`):
`save_confirmation(record) -> record` (replace per analysis, raises `ParentRecordMissing` if the analysis
row is gone), `get_confirmation(analysis_id, session_key, now)`, `add_assessment(record)`,
`get_assessment(id, session_key, now)`, `delete_expired(now, limit) -> int`. Memory: bounded dicts
(`MEMORY_MAX_RECORDS`), logical expiry. PostgreSQL: one short session per call, `INSERT ... ON CONFLICT
(analysis_id) DO UPDATE` for the confirmation, `expires_at > now` and session key in every read. Errors map
as in Phase 1 (`RepositoryUnavailable`, `RepositoryError`).

Service order (no session spans two awaits): load analysis, load confirmation, pure computation, write.
There is no transaction across the analysis and the dependent write. A concurrent purge is handled by the
foreign key: the write fails with `ParentRecordMissing`, which the service reports as `analysis_not_found`.

Retention and purge: dependent `expires_at` equals the analysis `expires_at`, so they never outlive it.
`purge-expired` deletes analyses, and `ON DELETE CASCADE` removes dependents in the same statement, so the
command is unchanged. `PaymentRepository.delete_expired` exists for symmetry and for memory mode. Deletion
order is therefore dependents (by cascade) then analysis.

Minimised data: no typed handle, no message text, no image, no session UUID. A recipient is stored as a
merchant id, a kind and a status. Amounts are the confirmed or proposed values the customer typed.

## 15. Supabase security review (task 15, manual)
Not executed by the agent. The developer runs read-only checks in the Supabase SQL editor and records the
outcome in `docs/supabase-security-review.md`, claiming only what was seen.
1. **Data API exposure:** is the `public` schema exposed? Can the anon or authenticated role `select` from
   `analysis_records`, `payment_confirmations`, `payment_assessments`? (Dashboard API settings, and
   `select grantee, privilege_type from information_schema.role_table_grants where table_name in (...)`.)
2. **RLS:** `select relname, relrowsecurity from pg_class where relname in (...)` expects true for all
   three after the review step.
3. **Privileges:** revoke `anon` and `authenticated` access on the three tables if present, or disable the
   Data API for them.
4. **Connection role:** confirm the pooler role used by the backend, that it owns the tables, and that
   nothing client-side holds its credentials.
5. **Existing exposure:** treat `analysis_records` as possibly exposed until checked. It holds structured
   results with masked identifiers, but also amounts and organisations.
6. Decide whether to enable RLS on `analysis_records` in a separate migration `0003` (open question 4).
Migration `0002` enables RLS on the two new tables only.

## 16. Privacy and logging
`log_event` allow-list gains `assessment_id`, `outcome`, `confirmation_state`. Events:
`payment.assessed` (assessment id, outcome, input type), `payment.confirmed` (confirmation state). No
amounts, merchants, handles, names or session ids. Errors log type and code only, as in Phase 1.
Responses repeat only what the analysis already returned plus merchant display names from the synthetic
directory.

## 17. Settings (`.env.example`)
`PAYMENT_SIGNIFICANT_PERCENT` (Decimal, default 10, 0 < x <= 1000) and
`PAYMENT_SIGNIFICANT_MIN_AMOUNT` (Decimal, default 10.00, >= 0). Everything else is reused.

## 18. Testing strategy (focused, no padding)
| Area | Tests |
|---|---|
| Comparison | `Decimal` exactness, no float, boundary table section 7, direction, zero and invalid inputs, relative percent rounding, threshold at the exact edge |
| Context | scenario matrix on real mock analyses: text grounded, image, words-only, ambiguous, missing amount, completed payment, unreadable |
| Confirmation | confirm, correct, repeat, replace, stale pin, unknown candidate, wrong currency, not applicable, boolean bypass rejected (`extra=forbid`), cross-session, expired |
| Directory | schema, uniqueness, handles on the allow-list, no fuzzy match, exact alias match |
| Recipient | every row of the section 9 table, masked never matched |
| Signals | precedence matrix, dedupe, strong never hidden, urgency alone, match never "safe" |
| Templates | forbidden-phrase scan, numbers from structure, formatting `₹4,999`, determinism |
| Repository | `PaymentRepository` contract run for memory and PostgreSQL (`db`): replace, isolation, expiry, bounded purge, cascade, FK failure, Decimal round trip |
| API | scenarios A to J through the app in mock mode, error envelopes, Location header, 404 indistinguishability, OpenAPI |
| Safety | no `app.ai` import (AST), provider call counter stays zero, `payment_executed` always false, no sensitive value in logs or storage |
| Compatibility | Phase 1 suite unchanged apart from section 19 |

## 19. Phase 1 compatibility, required test amendments and steering notes
Targeted amendments (to be made during implementation, each documented in the task):
1. `tests/api/test_retrieval.py::test_there_is_no_endpoint_that_lists_or_searches_analyses` compares the
   analysis-related paths for equality. Add `/api/v1/analysis/{analysis_id}/confirm` (or make it a
   superset check).
2. `tests/unit/test_errors.py` asserts the exact registry of nineteen codes. Add the five new codes.
3. `tests/unit/test_architecture.py::test_only_database_modules_import_sqlalchemy_and_asyncpg` lists
   allowed importers. Add `app/repositories/postgres_payments.py`. Add an AST test that
   `app/services/payments` imports no `app.ai`.
4. `tests/ai/test_eval_dataset.py` and `tests/ai/eval/README.md` fix the case count (37) and the 25 to 40
   bound. Four new mock text fixtures need dataset cases (41 total). Raise the upper bound to 45.
5. `tests/api/test_handoff_examples.py` and the catalogue test require captured examples for every
   fixture. Regenerate with `scripts/generate_handoff_docs.py`.
6. `core/synthetic_handles.json` gains the directory handles. `tests/ai/test_mock_provider.py` and
   `tests/unit/test_redaction.py` still pass, and a new test checks directory and allow-list agree.
7. `.env.example` gains the two settings (`test_config.py` enforces completeness).

Steering conflicts and the minimum amendment (applied after approval, Q5):
- `ai-guidelines.md` ("Never state that a recipient is verified unless a deterministic check against
  trusted (synthetic) data established it") conflicts with `product.md` non-goals ("Declaring a payment or
  recipient 'verified'"). Phase 2 follows the stricter rule. Applied amendment (one line in `ai-guidelines.md`): "Never state that a
  recipient is verified, authenticated, genuine or safe. A deterministic match against the synthetic demo
  directory may only be described as 'Matches a synthetic demo directory entry.' Otherwise say
  'unconfirmed'."
- `structure.md` lists the planned layout without `services/payments/`. No amendment is needed beyond
  recording the subpackage.
- `tech.md` says money is `NUMERIC`. Phase 1 stored analysis money as JSONB strings. Phase 2 uses
  `NUMERIC(12,2)` for its own columns and keeps JSONB strings inside `result`. No conflict.

## 20. Demonstration scenarios (mock mode, via the API)
Mock fixtures used: existing ones plus four demonstration fixtures (task 8, built in Milestone 2.3). They
are demonstration data, not evaluation evidence, and the mock matches them by exact text only:
- `pay_electricity_499_pending`: "Your electricity bill of INR 499 is pending. Please complete payment to
  sunrise.power@kavachdemo before 20 December." (the headline example with an explicit synthetic payee, so
  the recipient can be compared. The sentence without a payee is a live-mode example only.)
- `pay_broadband_1950`: "Your broadband bill of INR 1950 is due. Please pay before 20 December."
- `pay_gas_799_to_handle`: "Your gas bill of INR 799 is due. Please pay nilgiri.gas@kavachdemo before 20
  December." (renamed from `pay_electricity_799_to_handle` so the wrong-payee demo crosses categories)
- `pay_confirmation_water`: "We have received your payment of INR 1250 for the water bill. Thank you."

| | Analysis | Proposed | Expected result |
|---|---|---|---|
| A | `pay_electricity_499_pending` | 4999, Sunrise Power | `strong_warning`, difference 4500.00, over, 901.80 percent, recipient `identifier_match` |
| A0 | `pay_electricity_499_pending` | 499, Sunrise Power | `no_detected_mismatch`, `identifier_match`, no signals, wording "matches a synthetic demo directory entry", never "verified" |
| B | `pay_broadband_1950` | 1950, Skyline Broadband | `review_required`: the amount matches, but the message names no recipient (`recipient_not_comparable`, review) |
| C | `hi_electricity_1200.png` | 12000 | first `confirmation_required`. After `confirm c1`, `strong_warning`, difference 10800.00 |
| D | `multiple_amounts_unambiguous` | 1500 | expected 500.00 (requested), `strong_warning`, difference 1000.00, over, 200.00 percent |
| E | `multiple_amounts_ambiguous` | 500 | `confirmation_required`, candidates 500.00 and 1000.00, no selection |
| F | `pay_gas_799_to_handle` | 799, Greenfield Water | `strong_warning`, `recipient_mismatch` (identifier conflict), no amount signal |
| G | `pay_confirmation_water` | 1250 | `review_required`, `completed_payment_context`, no pay-again advice, no fabricated requested amount |
| H | `unreadable_obscured.png` | any | `insufficient_information`, `insufficient_payment_context`, no expected amount |
| I | `pay_electricity_499_pending` | 499, unlisted handle | `review_required`, `recipient_unknown` (review), no "verified" or "safe" wording |
| J | any | other session | 404 `analysis_not_found`, body identical to a missing id |

Scenario D (P0): proposed 1500 equals the stated `total_due`, so `comparison.related_amount` is
`{"reason":"proposed_matches_total_due","roles":["total_due"],"amount":"1500.00","currency":"INR","uncertain":false,"paid_amount":"1000.00"}`
and the body adds (as implemented in Milestone 2.2): "The message lists a total due of ₹1,500, and says
₹1,000 has already been paid. It requests ₹500. You appear to have entered the total due." The words
"remaining" and "bill" are not stored fields and the raw message is never re-read, so they are not used.
No subtraction is performed.

## 21. Overengineering watch and cut line
Kept simple: no ML, no scoring, no fuzzy matching, no new service, one repository protocol, one migration,
one confirmation row per analysis, English templates first.
Deferred without weakening the demo (in this order): `sensitive_data_requested`, per-analysis assessment
cap, RLS on `analysis_records` (after the Supabase review). Approved as P0 by review: persisted
assessments with the GET endpoint, related-amount matching, basic Hindi templates (Milestone 2.5).
Not deferred: confirmation, the directory and the recipient table. Without them scenarios C, E and F fail.

## 22. Open questions
None remain from the first review. See section 24 for the decisions.

## 23. Estimated complexity
| Milestone | Complexity | Rough effort |
|---|---|---|
| 2.2 Schemas, comparison, assessment engine | M | 3 to 4 hours |
| 2.3 Confirmation and directory | M | 3 hours |
| 2.4 API, repositories, persistence | L | 4 to 5 hours |
| 2.5 Tests, docs, handoff | S to M | 2 to 3 hours |
| 2.6 Live verification | S (manual) | 1 to 2 hours, developer |
Total about 13 to 17 hours of focused work, achievable in one intensive day with the cut line.

## 24. Review decisions applied (Q1 to Q8)
| | Decision | Where applied |
|---|---|---|
| Q1 | Assessment persistence, the two tables and the GET endpoint are P0. Built in Milestone 2.4 | section 12, 14, tasks 10, 11 |
| Q2 | A confirmation or assessment never gets a fresh lifetime. `expires_at` equals the analysis `expires_at` | section 14, PV-11.2 |
| Q3 | A display-name conflict alone is review level. A conflict between comparable, explicit synthetic identifiers may be strong. An exact name match never establishes identity | section 9, PV-07.5 |
| Q4 | The manual Supabase review is required before the new tables are created in the hosted database. Confirmed unintended public access is fixed before public deployment. No migration or Supabase access in Milestone 2.2 | section 15, task 15 |
| Q5 | `ai-guidelines.md` amended with the minimum change: a synthetic directory match is worded "Matches a synthetic demo directory entry." and never verified, authenticated, genuine or safe | steering, section 19 |
| Q6 | Demonstration fixtures are not independent evaluation evidence and are disclosed as such | PV assumptions, task 8 |
| Q7 | Basic Hindi templates move to Milestone 2.5 (task 14.5). English first. No translation API, no AI | section 11, task 14 |
| Q8 | Eight synthetic merchants approved, built in Milestone 2.3 (task 5) | section 8 |
| + | Related-amount matching promoted to P0: pure comparison in task 2, wording in task 4 | section 7, section 11, PV-04.7 to PV-04.8 |

Thresholds approved: significant means at least 10 percent **and** at least INR 10.00, both exact. They are
demonstration heuristics, not validated fraud thresholds.

## 25. Milestone 2.2 implementation notes
- Pure engine modules: `schemas/payment.py`, `services/payments/{compare,context,assess,templates}.py`.
  `assess_payment(context, proposed_amount, proposed_currency, recipient, config)` is the single entry point.
  It takes a `RecipientView` (built by Milestone 2.3) and a `TrustedConfirmation` (built by the server-side
  confirmation service in Milestone 2.4), so it has no dependency on storage or the web layer.
- Recipient not yet evaluated is reported as `not_comparable` with reason `not_evaluated`, never as a match.
- `AssessRequest.language` accepts only `en` until the Hindi templates (task 14.5) exist.
- `ConfirmRequest.currency` is required when correcting, so a correction states its currency explicitly.
- Decimal arithmetic runs in a fixed local context (precision 34), so results do not depend on global state.

## 26. Milestone 2.3 implementation notes
- New modules: `services/payments/{merchants,recipient,confirmation}.py` and `core/synthetic_merchants.json`.
- Refinements applied from the Milestone 2.2 review: (A) an incomplete recipient comparison is `review` for an
  eligible payment with a proposed payee (section 9, 10); (B) the displayed relative percent has two decimals
  and never decides anything (section 7).
- Deviations from the earlier text: the directory file is `core/synthetic_merchants.json` (single handle
  source, no `core` to `services` import); eight merchants are two electricity, two broadband (Skyline
  Broadband and Harbour Mobile), gas, water, education and local retail; fixture F is `pay_gas_799_to_handle`;
  fixture A names a synthetic payee; a typed handle that is not in the directory is `unknown`, not a strong
  conflict; `ExpectedAmountView.original_extracted_amount` carries the original reading of a correction.
- `ConfirmationRecord` (pure, in `confirmation.py`) is the shape that task 9 will store. `apply_confirmation`
  takes `now`, the analysis expiry, `max_amount` and an id factory, so it is deterministic and testable
  without storage. `trusted_confirmation` is the only conversion from a stored record to engine input.
- A correction that explains away a mismatch (for example the customer corrects 1200 to 12000 and pays
  12000) is kept visible by the sentence "You corrected the amount from ₹1,200 (as read from the screenshot)
  to ₹12,000." plus the `customer_corrected_amount` limitation and the structured
  `original_extracted_amount`. It does not add a new signal. Treating large corrections as a review reason
  was an open question. It was resolved in Milestone 2.4 (section 27).

## 27. Milestone 2.4 implementation notes
- **Thirteenth signal, `significant_customer_correction`** (review severity, reason `correction_over_threshold`).
  Raised when the expected amount is `customer_corrected`, a unique original reading exists
  (`original_extracted_amount`), and `compare_amounts(original, corrected)` is significant under the same
  thresholds (10 percent and INR 10.00, both required). The corrected amount stays the baseline. The signal
  never lifts the outcome above `review_required` and never hides a stronger signal. It adds `review_amount`.
  Competing candidates give no unique original, so no signal.
- **Candidate eligibility (`context.is_selectable`).** A candidate has role `requested` or `unclear` and grounding
  `grounded` or `not_checkable` (image reading, words-only). `not_grounded` amounts are never candidates, so a
  customer cannot confirm or correct onto an unsupported amount. When only `not_grounded` requested or unclear
  amounts exist for a payment request, the context is `insufficient` with reason `unsupported_amount_only`.
- **Storage.** `repositories/payments.py` holds `ConfirmationRecord`, `AssessmentRecord`, `AssessmentSnapshot`, the
  `PaymentRepository` protocol, typed `ParentRecordMissing` and `ConfirmationConflict`, and the in-memory
  implementation. `postgres_payments.py` is the PostgreSQL implementation. `ConfirmationRecord` moved out of
  `confirmation.py` (a repository cannot import a service) and gained `session_key`.
- **Concurrency.** `save_confirmation(record, expected_current_id=...)` is compare-and-swap. Create is an `INSERT`
  (unique `analysis_id` gives SQLSTATE 23505). Replace is `UPDATE ... WHERE id = <expected> AND session_key = <key>`
  (zero rows means a conflict). The service re-reads and decides again, at most three times, then `service_busy`.
  No locks, Redis or distributed state. Two identical concurrent first confirmations both return the same
  record. A repeat never writes.
- **Historical consistency.** An assessment row stores the complete snapshot (`result` JSONB with the detail,
  thresholds, directory version and schema version) plus `confirmation_id` and `confirmation_revision` as plain
  columns with no foreign key to the confirmation. Replacing a confirmation never touches an assessment.
  Retrieval rebuilds the response from the snapshot and never recomputes. Both tables cascade from
  `analysis_records`, and every row inherits the analysis expiry.
- **Migration `0002`.** `payment_confirmations`: `id` (the confirmation id), `analysis_id` unique with
  `ON DELETE CASCADE`, `session_key` (hash only), `kind`, `candidate_id`, `amount` and `extracted_amount`
  `NUMERIC(12,2)`, `currency` fixed to `INR`, `differs_from_extracted`, `revision >= 1`, timestamps and an
  `expires_at` index. `payment_assessments`: `id`, `analysis_id` (cascade, indexed), `session_key`,
  `confirmation_id` and `confirmation_revision` (nullable, no FK), `outcome` (five values), `proposed_amount`
  `NUMERIC(12,2)`, `result` JSONB, timestamps and an `expires_at` index. Row level security is enabled on both
  tables with no policy. Local tests check only the flag and the absence of policies, which proves nothing
  about hosted behaviour: the table owner bypasses RLS. Restricted-role behaviour is for task 15.
- **Service and API.** `services/payment_service.py` (`PaymentService.confirm`, `assess`, `get_assessment`,
  `merchants`). `POST /analysis/{id}/confirm` 200, `POST /payments/assess` 201 with `Location`,
  `GET /payments/assessments/{id}` 200, `GET /demo/merchants` 200 with no session header. An unknown
  `merchant_id` is `422 validation_error` with `details.fields[0].location`. A proposed currency other than
  INR is `422 unsupported_currency`. A stale pin is checked before any computation.

## 28. Milestone 2.5 implementation notes
- **Languages.** `templates.py` holds one catalogue per language (`EN`, `HI`) with identical keys and placeholders (a
  test enforces it). `render_warning(..., language=, limitations=, actions=)` picks the catalogue. Wording is the only
  thing that changes: signals, outcome, reasons, amounts and actions are identical. Digits stay ASCII, the rupee sign
  and Indian grouping are shared. Merchant names are never translated. The language is requested per assessment and
  stored with it. It is independent of the language of the analysed message.
- **Additive contract change.** `AssessRequest.language` accepts `en` or `hi`. `WarningMessage.language` accepts the
  same. `WarningMessage` gains `limitation_notes` and `action_labels` (lists of `{code, text}`, empty on snapshots saved
  before this change). The codes remain the keys for frontend logic.
- **Frontend localises:** `signal.code`, `signal.reason`, `signal.details`, `outcome`, `recipient.status`,
  `confirmation.state`, `amounts.expected.source`, `candidates[].role` and the analysis category and intent.
- **Body limits.** `MAX_JSON_BODY_BYTES` (default 16384, from 1024 to 1048576). `BodyLimitMiddleware` accepts exact
  `(method, path)` limits and now also `(method, compiled full-match pattern, bytes)` for routes with a path
  parameter. The largest legitimate body is under 1 KiB, so 16 KiB leaves wide margin.
- **Stale pin.** The optional-pin contract is unchanged. Because there is no read-only endpoint for the current
  confirmation, the guide has the customer review and confirm again, then assess with the new id. A read-only
  endpoint is a possible later addition and was not added speculatively.
- **OpenAPI money.** Request amounts are documented as decimal strings (`WithJsonSchema`).
- **Hindi quality.** Not reviewed by native speakers. The tests check structure, numbers, wording rules and Unicode
  normalisation, not naturalness.

## 29. Milestone 2.6 notes: privilege remediation and wording
- **Evidence.** The developer-reported review (`docs/supabase-security-review.md` section 16) shows that default
  privileges grant every table privilege to `anon` and `authenticated` for objects created by `postgres` and
  `supabase_admin`, so the payment tables created by `0002` would inherit them (RLS hides rows but the grants stay).
  The existing tables showed no client privileges, which the evidence cannot explain.
- **`0003`.** One anonymous `DO` block (`build_restrict_sql`) acts on exactly three tables: enable RLS, `REVOKE ALL
  PRIVILEGES ... FROM PUBLIC`, and the same for `anon` and `authenticated` when they exist in `pg_roles`. `ALL
  PRIVILEGES` avoids hardcoding PostgreSQL 17 names. It then checks the table ACL and `has_table_privilege` for
  the seven privileges that exist in every version, and raises on any leftover. No policy, no `FORCE` (the backend
  is the owner with `BYPASSRLS`), no change to `service_role`.
- **Downgrade.** No-op by design (section 17.3 of the review document). Not a full reversal.
- **One transaction.** `env.py` runs the whole upgrade in one transaction and no migration commits. Shown with a
  copied migration directory containing a failing `0004` (committed files untouched).
- **Remaining.** `service_role` and `postgres` keep all privileges. Default privileges and the dashboard are
  unchanged. A new future table must restrict itself.
- **Wording.** `recipient_*_no_payee` sentences (English and Hindi) are used when the response has no proposed
  recipient and the expected one is missing, masked or ambiguous. Reason codes and outcomes did not change.

## 30. Live verification runner (Milestone 2.6)
- `scripts/verify_live_payment_journey.py` is a separate script (the mock demo script is unchanged). It talks to a
  running local server over HTTP only. It refuses non-loopback targets, never follows redirects, ignores proxy
  environment variables, and has a 90 s per-request timeout (the backend's AI budget is 45 s).
- **Modes:** `--dry-run` (default, no network), `--live`, `--verify-restart`. `--live` requires readiness `ready`,
  provider `gemini`, mode `live`, persistence `postgres`, and database and analysis store `operational`. Mock output
  is never accepted: a mock response in a live run stops the run.
- **Requests:** three analysis requests (electricity text, Hindi screenshot, gas text), up to six provider attempts
  under the default retry setting. The runner never repeats a failed analysis.
- **Classification:** failures are `configuration`, `provider_failure`, `http_error`, `model_extraction`,
  `deterministic_comparison`, `safety`, `persistence` or `session_isolation`. A missing extracted recipient is a
  model extraction failure, not a comparison failure, and the expectation is never weakened.
- **Files (git-ignored, mode 0600):** a sanitised report (no session id, messages, keys, URLs or model responses) and a
  separate session-state file (the reusable session id plus digests of the stored results). The report is never
  overwritten. The state is removed after a passing restart verification.
- **Restart verification** re-reads, never re-submits: no analysis request is sent, so no AI call can happen.

## 31. Closure notes (Milestone 2.6)
- Phase 2 closed on 15 December 2026 for the synthetic hackathon MVP. Evidence and the requirements traceability are
  in `docs/phase2-completion-checklist.md`. The live run is in `docs/phase2-live-integration.md`.
- Known non-blocking items: `payment_service.py` reaches `app.ai` transitively through `analysis_service.AnalysisNotFound`
  (no AI object is used, and a move to `app/core` is a future cleanup); OpenAPI has no inline response examples; no
  read-only current-confirmation endpoint; Hindi text unreviewed.
- Deferred: optional Task 18 (18.3, 18.4) and Task 15.5.

