# Requirements: Contextual Payment Verification (Phase 2)

Spec: `contextual-payment-verification`. Status: approved for implementation (review decisions Q1 to Q8 applied, see `design.md` section 24). Depends on the completed Phase 1 spec
`backend-ai-foundation`. Branch: `sujal-backend-branch`. Data: synthetic only.

## 1. Introduction

Phase 1 turns a message or screenshot into a stored, structured analysis (`analysis_id`). Phase 2 compares
that analysis with a **simulated payment** the customer says they are about to make, and explains any
difference. It is advisory. It never executes, authorises or blocks a payment.

Headline demonstration: the message says "Your electricity bill of INR 499 is pending. Please complete
payment before 20 December." and the customer is about to pay INR 4999. Kavach reports the exact INR
4500.00 difference, explains it, and recommends reviewing the payment. The logic is generic. No amount,
merchant or wording from this example appears in production comparison code.

## 2. Scope

In scope (P0): payment context from a stored analysis; expected-amount provenance; customer
confirmation of uncertain amounts; deterministic amount comparison; a small synthetic merchant
directory; recipient comparison; named signals and outcomes; template warnings; four endpoints;
persistence of confirmations and assessments; tests and handoff documentation.

Out of scope: real payments or gateways; balances; transaction history; behavioural anomaly detection
(Phase 4); grievances and complaints (Phase 3); trusted contacts; voice; external merchant lookups;
fuzzy or embedding matching; any new AI call; any frontend change; login or user accounts.

## 3. Glossary

| Term | Meaning |
|---|---|
| Analysis | The immutable Phase 1 record, identified by `analysis_id`, scoped to a demo session |
| Candidate | An amount in the analysis that a customer may confirm as the expected amount |
| Confirmation | A server-side record that the customer selected or typed the expected amount |
| Expected amount | The amount the original message or screenshot asks for, with a recorded source |
| Proposed payment | The amount and recipient the customer says they will pay (simulated) |
| Assessment | The deterministic comparison result for one proposed payment |
| Signal | A named, deterministic finding with a severity and structured details |
| Outcome | The single next-step label computed from the signals |
| Synthetic directory | A version-controlled list of fictional merchants for the demo |

Information provenance (used in every response that shows an amount or recipient):
`ai_extracted` (read by the model, not checked), `grounded_text` (found in the submitted text by
Phase 1 code), `customer_confirmed` (customer selected an extracted candidate), `customer_corrected`
(customer typed a different value), `unavailable`.

## 4. Priority legend
P0: required for the demonstration. P1: valuable, cut first if time is short. Each requirement ends
with its implementing tasks (see `tasks.md`).

## 5. Functional requirements

**PV-01 Payment context from an existing analysis** (P0)
1. THE system SHALL build the payment context only from a stored analysis identified by `analysis_id`,
   loaded through the existing `AnalysisRepository` with the caller's session key and `now`.
2. A missing, expired or other-session analysis SHALL produce the same `404 analysis_not_found` body for
   every Phase 2 endpoint.
3. THE system SHALL NOT accept an expected amount, expected recipient or any "confirmed" flag from the
   client, in any request, as a substitute for the stored analysis.
4. THE system SHALL NOT modify the analysis, and SHALL NOT call any AI provider while confirming or
   assessing.
5. The context SHALL use these existing fields: `input_type`, `status`, `financial_intent`,
   `requested_amount`, `requested_amount_grounding`, `amount_ambiguity`, `amounts` (value, currency,
   role, grounding), `claimed_recipient`, `claimed_organisation`, `deadlines`, `urgency_indicators`,
   `ambiguity_indicators`, `missing_information`.
Tasks: 3, 7, 11.

**PV-02 Expected-amount resolution and provenance** (P0)
1. THE system SHALL resolve the expected amount in this order: (a) the current customer confirmation;
   (b) the analysis `requested_amount` when `input_type` is `text`, its grounding is `grounded` and
   `amount_ambiguity` is false; (c) none.
2. An image-derived amount, an amount with grounding `not_checkable` or `not_grounded`, an ambiguous
   amount and a missing `requested_amount` SHALL NOT be used as the expected amount without a
   confirmation.
3. Every returned expected amount SHALL carry its `source` from the provenance list in section 3.
4. THE system SHALL describe which cases need confirmation (PV-03) and which cannot be compared at all
   (`insufficient_information`).
Tasks: 3.

**PV-03 Customer confirmation** (P0)
1. `POST /api/v1/analysis/{analysis_id}/confirm` SHALL let the customer either **confirm** one candidate
   (by `candidate_id`) or **correct** with a typed amount.
2. Candidates SHALL be computed by the server from the stored analysis: amounts with role `requested`
   or `unclear`. The client cannot supply or alter candidates.
3. Confirmation SHALL be allowed only when the analysis `status` is `completed`, `financial_intent` is
   `payment_request`, and at least one candidate exists. Otherwise the response SHALL be
   `422 confirmation_not_applicable`. No payment context SHALL be created from unrelated, informational,
   insufficient or amount-free analyses.
4. A candidate whose currency is `other` SHALL NOT be confirmable (`422 unsupported_currency`). Only
   `INR` is supported. A candidate with no stated currency may be confirmed as `INR`.
5. A typed correction SHALL be a positive amount, at most two decimal places, at most
   `MAX_MONEY_AMOUNT`, currency `INR`.
6. Repeating an identical confirmation SHALL be idempotent (same `confirmation_id`). A different value
   SHALL replace the current confirmation with a new `confirmation_id` and `revision + 1`. There is one
   current confirmation per analysis.
7. An unknown `candidate_id` SHALL return `422 invalid_candidate`. A pinned `confirmation_id` in an
   assessment request that is not the current one SHALL return `409 stale_confirmation`.
8. A confirmation SHALL be described only as `customer_confirmed` or `customer_corrected`. It SHALL
   never be described as merchant verification.
9. The assessment SHALL resolve the confirmation from server-side state. There SHALL be no request
   field that marks an amount as confirmed.
10. For competing requested amounts the system SHALL NOT select a candidate automatically.
Tasks: 7, 9, 10, 11, 12.

**PV-04 Deterministic amount comparison** (P0)
1. Comparison SHALL use `Decimal` only. No `float` SHALL touch a financial value.
2. THE system SHALL return expected, proposed, exact absolute difference, direction (`over`, `under`,
   `equal`) and, where the expected amount is greater than zero, the relative difference as a percent (display only, two decimals, half up, never used for a decision).
3. Difference and equality SHALL be exact to the paisa. No tolerance SHALL be applied to equality.
4. A proposed amount that is zero, negative, non-finite, has more than two decimals or exceeds
   `MAX_MONEY_AMOUNT` SHALL be rejected with `422 validation_error`.
5. An expected amount of zero SHALL NOT be compared (reason `invalid_expected_amount`). Division by zero
   SHALL be impossible by construction.
6. Comparison SHALL be performed in Python and independent of any model.
7. **Related amounts.** When expected and proposed differ, THE system SHALL report whether the proposed
   amount equals another amount stored in the analysis, using only structured analysis fields (never the
   raw message, never a model). Eligible amounts: roles `total_due`, `already_paid`, `minimum_due`,
   `late_fee`, `discount`, `reference`, and an alternative `requested` amount, with grounding other than
   `not_grounded`, and a currency compatible with the proposed payment. Roles `unclear` and `other` SHALL
   NOT be used. Amounts read from an image SHALL be reported as uncertain.
8. The expected amount SHALL never be replaced by a related amount. No outstanding balance SHALL be
   calculated. One matching role gives a specific reason code (`proposed_matches_total_due`,
   `proposed_matches_already_paid`, `proposed_matches_minimum_due`, `proposed_matches_late_fee`,
   `proposed_matches_discount`, `proposed_matches_reference`, `proposed_matches_other_requested`). Two or
   more distinct matching roles give `proposed_matches_multiple_amounts` and no unique explanation. A
   related amount is a detail of the amount comparison, not a signal, so it SHALL NOT raise the outcome.
   A paid amount SHALL be worded as something the message says, never as verified.
Tasks: 2, 4.

**PV-05 Severity thresholds** (P0)
1. A mismatch SHALL be **significant** when the relative difference is at least
   `PAYMENT_SIGNIFICANT_PERCENT` (default 10) **and** the absolute difference is at least
   `PAYMENT_SIGNIFICANT_MIN_AMOUNT` (default INR 10.00).
2. The threshold test SHALL avoid division: `abs_diff * 100 >= percent * expected`.
3. Both thresholds SHALL be settings listed in `.env.example`. No other threshold SHALL be configurable.
4. Documentation SHALL state that the thresholds are transparent prototype defaults and are not
   validated fraud indicators.
Tasks: 1, 2.

**PV-06 Synthetic merchant directory** (P0)
1. THE repository SHALL contain a version-controlled directory of eight fictional merchants (two
   electricity, two broadband, one each of gas, water, education and local retail), with `merchant_id`, `display_name`,
   `category`, `synthetic_payment_handle`, `aliases` and a document-level `directory_version`.
2. The directory and every response using it SHALL be labelled synthetic. The system SHALL NOT claim it
   represents Paytm or any real merchant verification.
3. Handles SHALL use the reserved synthetic domain `@kavachdemo`. The directory file SHALL be the single
   source of its own handles for the Phase 1 synthetic-handle allow-list (the allow-list is the union of
   its Phase 1 list and the directory), so they are stored as written and no two lists can contradict each
   other. No other handle SHALL be unmasked.
4. `GET /api/v1/demo/merchants` SHALL list the directory (no session header required).
5. Matching SHALL be exact on handle (case-insensitive) or exact on display name or alias after the
   existing `match_key` normalisation. There SHALL be no fuzzy, phonetic or embedding matching and no
   external lookup.
Tasks: 5, 11.

**PV-07 Recipient comparison** (P0)
1. THE system SHALL classify the expected recipient (from the stored `claimed_recipient` and
   `claimed_organisation`) as `missing`, `masked`, `ambiguous`, `unlisted`, `merchant_by_handle` or
   `merchant_by_name`, and the proposed recipient likewise.
2. The comparison status SHALL be one of `identifier_match`, `name_only_match`, `mismatch`, `unknown`,
   `not_comparable`, each with a reason code (decision table in `design.md` section 9).
3. A display name alone SHALL never establish an identity match stronger than `name_only_match`.
4. A masked stored handle SHALL never be unmasked or reconstructed, and SHALL be `not_comparable`. A missing or
   ambiguous recipient SHALL never be reported as matching.
5. A conflict between two explicit identifiers that both resolve in the synthetic directory SHALL be a
   strong `recipient_mismatch`. A
   conflict found only through display names SHALL be a review-level `recipient_mismatch`. An exact
   display-name match alone SHALL never establish recipient identity.
6. The proposed recipient SHALL be sent as `merchant_id` (from the directory), or a typed `handle`, or a
   `display_name`. Typed handles SHALL NOT be stored. Only the resolved `merchant_id` or the fact that
   the recipient was unlisted SHALL be persisted.
7. For an eligible payment with a resolved expected amount and a proposed payee, an unknown or
   not-comparable recipient (missing, masked, ambiguous or unlisted identifier, or a name-only match)
   SHALL be a review-level signal, so an amount match is never presented as a complete check. It SHALL stay
   informational when the analysis is insufficient or unrelated, the amount still needs confirmation, the
   context is a completed payment, or no payee was proposed. A strong conflict is always shown.
8. Even `identifier_match` SHALL be worded "Matches a synthetic demo directory entry." and SHALL NOT be
   described as verified, authenticated, genuine or safe (steering amended accordingly).
9. Matching SHALL be exact (design section 8). An alias that could match two merchants SHALL make the
   directory invalid at load time. A request SHALL NOT combine a merchant id with other recipient fields.
Tasks: 5, 6.

**PV-08 Signals, outcomes and precedence** (P0)
1. THE system SHALL emit these named signals: `amount_mismatch`, `significant_overpayment`,
   `significant_underpayment`, `recipient_mismatch`, `recipient_unknown`, `recipient_not_comparable`,
   `amount_confirmation_required`, `ambiguous_requested_amount`, `completed_payment_context`,
   `insufficient_payment_context`, `currency_mismatch`, `urgency_present`. Each has a severity
   (`info`, `review`, `strong`), a reason code and structured details.
2. THE outcome SHALL be one of `no_detected_mismatch`, `review_required`, `strong_warning`,
   `confirmation_required`, `insufficient_information`, computed by the precedence rule in `design.md`
   section 10. A strong signal SHALL never be hidden by a weaker one.
3. Signals SHALL be deduplicated by code (highest severity kept) and returned in a fixed order.
4. Urgency alone SHALL NOT raise the outcome above `no_detected_mismatch`. An amount match SHALL NOT
   imply safety. Missing information SHALL NOT be treated as evidence of safety.
5. Identical inputs SHALL always give identical outputs. No score, probability or confidence value
   SHALL be produced. No separate low, medium or high risk enum SHALL be added.
Tasks: 4.

**PV-09 Explainable warnings and actions** (P0; basic Hindi in Milestone 2.5)
1. THE response SHALL carry structured reason codes and numbers independent of text. Core text SHALL
   come from deterministic English templates with a `template_version`.
2. THE system SHALL NOT state or imply: the payment is safe; the merchant is verified; a scam is
   confirmed; fraud is confirmed; the payment was blocked or cancelled. A test SHALL scan every template
   for such phrases.
3. `recommended_actions` SHALL use `review_amount`, `review_recipient`, `confirm_amount`,
   `check_official_source`, `cancel_payment`. They are suggestions to the UI and SHALL NOT be described
   as actions already taken.
4. Every response SHALL include `limitations` codes (for example `recipient_not_verified`,
   `directory_is_synthetic`, `customer_corrected_amount`, `thresholds_not_validated`).
5. Basic Hindi templates for the main warnings (Milestone 2.5), selected by `language` in the request.
   English is the initial implementation. No translation API and no AI call SHALL be used.
Tasks: 4, 14.

**PV-10 API endpoints and contracts** (P0)
1. `POST /api/v1/analysis/{analysis_id}/confirm` (session header): 200 with the confirmation state.
2. `POST /api/v1/payments/assess` (session header): 201 with the assessment and a `Location` header.
3. `GET /api/v1/payments/assessments/{assessment_id}` (session header): 200, or the same 404 for
   missing, expired and other-session assessments.
4. `GET /api/v1/demo/merchants`: 200, static.
5. All errors SHALL use the Phase 1 envelope. New codes: `confirmation_not_applicable` (422),
   `invalid_candidate` (422), `unsupported_currency` (422), `stale_confirmation` (409),
   `assessment_not_found` (404). All money SHALL be a decimal string with an explicit `currency`.
6. All endpoints SHALL be in OpenAPI with examples and the "no payment is executed" statement.
Tasks: 1, 11, 12.

**PV-11 Persistence** (P0)
1. Existing `analysis_records` SHALL remain unchanged. Two new tables, `payment_confirmations` and
   `payment_assessments`, SHALL be created by one reversible Alembic migration `0002`.
2. Both tables SHALL reference `analysis_records(id)` with `ON DELETE CASCADE`. Their `expires_at` SHALL
   equal the analysis `expires_at`. A confirmation or assessment SHALL NOT receive a fresh lifetime and
   SHALL never outlive its analysis.
3. A new `PaymentRepository` contract SHALL have in-memory and PostgreSQL implementations that pass one
   shared contract suite. Each operation SHALL use a short session. No session SHALL be open during any
   other awaited work.
4. Money columns SHALL be `NUMERIC(12,2)`. Assessment detail is stored as JSONB containing decimal
   strings.
5. `purge-expired` SHALL remain correct: deleting expired analyses SHALL remove dependent rows.
6. A database failure SHALL return `503 database_unavailable`, with no silent fallback to memory.
7. The migration SHALL be created in Phase 2 implementation, run only on the disposable local test
   database for verification, and run on Supabase only by the developer.
Tasks: 9, 10.

**PV-12 Session isolation and expiry** (P0)
1. Every operation SHALL scope by the existing SHA-256 session key. Another session SHALL see the
   same response as for a missing or expired record.
2. A confirmation or assessment SHALL become inaccessible no later than its analysis.
3. A client SHALL NOT be able to learn whether an `analysis_id` exists in another session.
Tasks: 9, 11, 12.

**PV-13 No AI, no execution** (P0)
1. Payment code SHALL NOT import `app.ai`. A test SHALL enforce it.
2. THE system SHALL NOT call a payment, banking or merchant API, and SHALL NOT move or hold money.
3. Every assessment SHALL include `payment_executed: false`, `ai_used: false` and
   `verification_performed: false`.
Tasks: 11, 12, 13.

**PV-14 Privacy and logging** (P0)
1. Logs SHALL contain only identifiers, codes and enumerations (`assessment_id`, `outcome`,
   signal codes). No amounts, handles, names or session ids SHALL be logged.
2. Stored data SHALL contain no raw message, no image, no typed handle, no original session UUID.
3. Existing redaction SHALL NOT be weakened. No masked identifier SHALL be unmasked.
Tasks: 9, 12, 13.

**PV-15 Supabase security review** (P0, manual, before Phase 2 data is stored on Supabase)
1. A written checklist SHALL cover: Data API exposure, Row Level Security, role privileges,
   client-facing access to `analysis_records` and to the new tables, and the connection role.
2. Migration `0002` SHALL enable Row Level Security on the two new tables with no policies. A
   separate developer-run step SHALL review `analysis_records`.
3. The review is required before the new tables are created in the hosted database. Any confirmed
   unintended public access SHALL be remediated before public deployment.
4. The agent SHALL NOT connect to Supabase or change permissions. Results SHALL be recorded without
   claiming more than was checked.
Tasks: 15.

**PV-16 Testing and compatibility** (P0)
1. Tests SHALL cover the behaviours listed in `design.md` section 18 and demonstration scenarios A to J
   through the API in mock mode.
2. The shared `PaymentRepository` contract suite SHALL run for memory (default) and PostgreSQL (`db`).
3. All Phase 1 endpoints, schemas and tests SHALL keep passing. Targeted Phase 1 test amendments are
   listed in `design.md` section 19 and SHALL be minimal and documented.
Tasks: 12, 13, 14.

**PV-17 Documentation and handoff** (P0)
1. `docs/frontend-handoff.md` SHALL gain a Phase 2 section: flow, endpoints, schemas, errors, examples,
   wording rules and the confirmation UX.
2. Captured example JSON for scenarios A to J SHALL come from the running mock backend.
3. `backend/README.md`, `.env.example`, `docs/database-setup.md` and the fixture catalogue SHALL be
   updated. A `docs/phase2-completion-checklist.md` SHALL record the evidence.
Tasks: 14, 17.

**PV-18 Optional improvements** (P1)
1. A `sensitive_data_requested` info signal when `financial_intent` is `credential_or_otp_request`.
2. A cap on assessments per analysis.
3. RLS on `analysis_records` in a later migration.
(Hindi templates moved to Milestone 2.5 and related-amount matching moved to PV-04, both P0.)
Tasks: 18.

## 6. Non-functional requirements
- NFR-P2-01 Determinism: same stored analysis, confirmation, request and directory version give the
  same response body apart from ids, timestamps and `request_id`.
- NFR-P2-02 Latency: assessment makes no network call and one to three short database operations.
- NFR-P2-03 Simplicity: no new dependency, service, queue, cache or AI provider.
- NFR-P2-04 Phase 1 compatibility: no change to existing request or response shapes.

## 7. Assumptions
- INR is the only supported currency. Amounts have two decimals.
- A customer holds one demo session id. Confirmations and assessments are not shared across sessions.
- Retention equals the analysis retention (default 24 hours).
- Mock mode needs four new text fixtures for the demo messages (task 8). They are demonstration
  fixtures, not independent evaluation evidence, and the dataset notes say so.

## 8. Traceability

| Requirement | Priority | Tasks |
|---|---|---|
| PV-01 Context from analysis | P0 | 3, 7, 11 |
| PV-02 Expected amount | P0 | 3 |
| PV-03 Confirmation | P0 | 7, 9, 10, 11, 12 |
| PV-04 Comparison and related amounts | P0 | 2, 4 |
| PV-05 Thresholds | P0 | 1, 2 |
| PV-06 Directory | P0 | 5, 11 |
| PV-07 Recipient | P0 | 5, 6 |
| PV-08 Signals and outcomes | P0 | 4 |
| PV-09 Warnings | P0 | 4, 14 |
| PV-10 API | P0 | 1, 11, 12 |
| PV-11 Persistence | P0 | 9, 10 |
| PV-12 Isolation and expiry | P0 | 9, 11, 12 |
| PV-13 No AI, no execution | P0 | 11, 12, 13 |
| PV-14 Privacy | P0 | 9, 12, 13 |
| PV-15 Supabase review | P0 manual | 15 |
| PV-16 Testing | P0 | 12, 13, 14 |
| PV-17 Documentation | P0 | 14, 17 |
| PV-18 Optional | P1 | 18 |

## 9. Definition of done
1. All P0 requirements implemented and covered by tests or a recorded manual check.
2. Scenarios A to J behave as in `design.md` section 20 through the API in mock mode.
3. `uv sync --locked`, `ruff check`, `ruff format --check`, `pytest` pass. `pytest -m db` passes on the
   disposable local database.
4. Migration `0002` upgrades and downgrades on the local test database.
5. Phase 1 behaviour is unchanged apart from the listed test amendments.
6. Frontend handoff and examples are complete.
7. One manual run (tasks 15 and 16) on Supabase and Gemini is recorded, with the security review.
8. No payment execution, AI call in payment code, new dependency or Phase 3 or 4 feature exists.

## Amendments from Milestone 2.4
- PV-03.11 A candidate SHALL have role `requested` or `unclear` and grounding `grounded` or `not_checkable`. A
  `not_grounded` amount SHALL NOT be selectable, and a payment request with only such amounts SHALL be
  `insufficient` (`unsupported_amount_only`).
- PV-08.7 A significant difference (10 percent and INR 10.00, exact `Decimal`) between a customer correction and
  its unique original reading SHALL raise the review-level signal `significant_customer_correction`. It SHALL NOT
  change the comparison baseline or raise the outcome above `review_required`.
- PV-12.5 Replacing a confirmation SHALL NOT alter, delete or invalidate an earlier assessment. A saved
  assessment SHALL be returned as stored and SHALL NOT be recomputed.
- PV-12.6 Concurrent confirmation writes SHALL be serialised by compare-and-swap so that one current confirmation
  exists per analysis and no revision repeats.

## Amendments from Milestone 2.6 (security remediation)
- PV-15.5 A migration `0003` SHALL enable Row Level Security on `analysis_records`, `payment_confirmations` and
  `payment_assessments`, and SHALL revoke all privileges on those three tables from `PUBLIC`, `anon` and
  `authenticated` (the last two only when the role exists). It SHALL create no policy, grant nothing, change no
  other object and not change `service_role`, ownership or default privileges.
- PV-15.6 `0003` SHALL verify its result and fail, rolling the whole upgrade back, if RLS is off or a client role
  still holds any privilege, directly or by inheritance.
- PV-15.7 The hosted upgrade from `0001` SHALL be a single transaction covering `0002` and `0003`.
- PV-15.8 `0003` SHALL NOT claim to be reversible: its downgrade keeps the restrictions. Hosted restricted-role
  behaviour SHALL be reported as unverified until it is tested on the hosted database.
- PV-09.9 A warning SHALL NOT refer to "the payee you chose" when no payee was entered.

## Amendments recorded at closure (15 December 2026)
- PV-08.1 lists 12 signals. The implementation has 13 (`significant_customer_correction`, added in Milestone 2.4).
- PV-10.6 asks for OpenAPI examples. OpenAPI carries descriptions, error responses, the no-execution statement and
  a money example. Full response examples are in `docs/examples/payments/` and the integration guide, not inline.
- PV-11.1 asks for one reversible migration `0002`. Three migrations exist. `0003` is a security remediation whose
  downgrade intentionally keeps the restrictions.
- PV-18.3 (RLS on `analysis_records`) was satisfied by `0003`. PV-18.1 and PV-18.2 are deferred.
- Evidence for every requirement is in `docs/phase2-completion-checklist.md` section 5.

