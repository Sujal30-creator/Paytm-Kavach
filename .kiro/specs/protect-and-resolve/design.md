# Phase 3 design: Protect and Resolve

Status: draft for review, 15 December 2026. Spec only. See `requirements.md` for the numbered requirements (PI-xx).

## Approved amendments (Milestone 3.2, 15 December 2026)
These supersede any conflicting text, tables and example JSON below. The code in `backend/app/schemas/incident.py` and
`backend/app/services/incidents/` is the reference.
- **Payment status.** `payment_made` (tri-state) is replaced by `payment_status`: `not_made`, `made_by_customer`,
  `made_without_customer_authorisation`, `unknown`. `loss_reported` is renamed `payment_reported`. A proposed payment is never
  offered as `reported_amount`.
- **Several concerns.** `category` is replaced by `primary_category` plus `additional_concerns[]`, each with a `basis`
  (`customer_reported`, `rule_inferred_from_customer_facts`, `rule_inferred_from_analysis`). The customer may select or correct
  the primary. Assessment signals are `observations` (`applies_to: proposed_payment_only`) and never change the concerns.
  An accidental payment error alone never triggers fraud-reporting guidance.
- **Retention.** `expires_at = min(created_at + 24 h, source_expires_at)`. A linked incident never outlives its source.
  A standalone incident gets 24 hours.
- **Resources.** Only fully `verified` resources are returned. `verified_excerpt`, `pending` and `superseded` entries stay
  internal and carry no phone or URL. The registry is the table in section 7 as amended.
- **Guidance.** Wording, order and resource ids live in `protection_guidance.json`. The *when* rules are Python predicates in
  `plan.py`. `know_liability_rules` and `rbi_complaint_channel` are removed. Hindi text is machine-authored and needs human
  review during frontend integration.
- **Details.** `details_collected` is dropped, so the initial status is `guidance_available`. `update_facts` replaces the
  complete fact set. Only `MAX_INCIDENT_DESCRIPTION_CHARS` is added in 3.2. `INCIDENT_MAX_AI_DRAFTS` (3 per incident) and
  `COMPLAINT_PROMPT_VERSION` arrive with Tasks 4 and 9. The model receives enums and placeholder names only, never free text,
  secrets, amounts, dates, handles or names. `PATCH` and CORS are added in the API milestone.

## 1. Principles

1. **Deterministic first.** The protection plan, category suggestion, discrepancy, lifecycle and draft assembly are
   Python. Gemini writes only short narrative strings for a complaint draft, from enumerated inputs, and Python validates
   every character it returns.
2. **Urgent guidance never waits for AI.** The plan is computed in the request, offline.
3. **Facts have provenance.** Extracted, customer-entered, proposed and reported-completed values are never merged.
   A proposed payment is never a completed payment.
4. **Small.** One table, five endpoints, one resource file, one guidance file, one new AI task. No workflow engine,
   no extra services, no new dependency.
5. **Honest.** Nothing is submitted, nobody is contacted, no merchant or outcome is verified, a demo reference is not a
   complaint number, mock output is never presented as live, and a failed AI call is never replaced silently.

## 2. Reuse inventory (nothing below is re-implemented)

| Need | Reused component |
|---|---|
| Session scoping | `X-Demo-Session-Id`, `get_session_key`, SHA-256 key, session-prefix log context |
| Source data | `AnalysisRepository.get(...)` and `PaymentRepository.get_assessment(...)` (both session and expiry scoped) |
| Money | `parse_payment_amount`, `compare_amounts` (exact `Decimal`), `format_inr`, `MoneyString` |
| Templates pattern | the `EN`/`HI` catalogue structure and parity tests of `services/payments/templates.py` |
| Redaction and input rules | `redact_text`, text normalisation, `MAX_MONEY_AMOUNT` |
| Errors, DI, config, logging | `AppError` registry, `AppContainer`, `Settings`, allow-listed `log_event` |
| Body limits and CORS | `BodyLimitMiddleware` pattern limits, `MAX_JSON_BODY_BYTES` |
| AI plumbing | `AIProvider` protocol (extended by one method), `GeminiProvider._generate` and error mapping, `call_with_budget`, `LiveAdmission`, `RetryPolicy`, nonce and structured-output validation, `MockProvider` |
| Persistence patterns | short-session repositories, compare-and-swap writes, `ParentRecordMissing`-style typed errors, `purge-expired` |
| Migration security | the `0003` DO-block pattern (RLS, guarded revokes, fail-closed check) |
| Tests | `payment_helpers`, `make_settings`, `make_client`, `session_headers`, the repository contract-suite pattern, the `AsgiHttp`/runner pattern |

## 3. Architecture

```
Next.js  ->  FastAPI  ->  IncidentService  ->  IncidentRepository (memory | PostgreSQL)
                              |                     ^
                              |-- services/incidents/* (pure: classify, plan, facts, draft assembler)
                              |-- AnalysisRepository / PaymentRepository (read-only, for prefill and ownership)
                              |-- AIProvider.draft_complaint (only on POST .../draft, mode "ai")
```

Layout (create only what a task needs):

```
app/schemas/incident.py                  enums, facts, requests, responses
app/services/incidents/                  pure modules: no app.ai, FastAPI, SQLAlchemy, httpx
    classify.py  facts.py  plan.py  guidance.py  resources.py  draft.py  draft_templates.py  lifecycle.py
app/services/incident_service.py         orchestration, ownership, repository, AI call with admission and retry
app/repositories/incidents.py            contract, record, in-memory implementation
app/repositories/postgres_incidents.py   PostgreSQL implementation
app/api/v1/protection.py  incidents.py   thin routes
app/core/protection_resources.json       verified resource registry (only place for numbers and URLs)
app/core/protection_guidance.json        reviewed action catalogue, English and Hindi
app/ai/prompts/complaint/v1/             system.md, draft_task.md (a separate namespace, released prompts untouched)
app/ai/wire.py                           + ModelDraft
app/ai/provider.py                       + DraftInput, AIProvider.draft_complaint
app/ai/gemini.py, app/ai/mock/provider.py   implement draft_complaint
alembic/versions/0004_create_incidents.py
```

Dependency direction is unchanged (`api -> services -> repositories | ai`). `services/incidents/*` import nothing from
`app.ai` (an AST test enforces it, like `services/payments`). `incident_service.py` may import `app.ai.provider` types
exactly as `analysis_service.py` does.

## 4. Domain model (`schemas/incident.py`)

Enums (all `StrEnum`):

| Enum | Values |
|---|---|
| `IncidentCategory` | `suspicious_payment_request`, `incorrect_amount`, `incorrect_recipient`, `impersonation`, `sensitive_information_shared`, `unauthorised_transaction`, `duplicate_payment`, `other` |
| `TriState` | `yes`, `no`, `unknown` |
| `PaymentMethod` | `upi`, `card`, `net_banking`, `wallet`, `cash_or_other`, `unknown` |
| `SharedInfoType` | `otp`, `upi_pin`, `card_details`, `password`, `other` (types only, never values) |
| `ReportedProblem` | `unrecognised_transaction`, `wrong_amount`, `wrong_recipient`, `duplicate_payment`, `impersonation`, `suspicious_request` |
| `IncidentStatus` | `guidance_available`, `draft_prepared`, `customer_reviewed`, `customer_reported_external_submission`, `closed_by_customer` |
| `Provenance` | `customer_entered`, `prefilled_from_analysis`, `prefilled_from_assessment` |
| `ActionPriority` | `immediate`, `follow_up` |
| `ActionBasis` | `official_guidance`, `general_practice` |
| `ExternalChannel` | `bank`, `payment_app`, `cybercrime_portal`, `police`, `rbi_complaint_portal`, `other` |

`IncidentFacts` (the customer-confirmed record, `extra="forbid"`, frozen):

| Field | Type | Rule |
|---|---|---|
| `category` | `IncidentCategory` | required for creation |
| `category_source` | `customer_selected` or `customer_accepted_suggestion` | set by the server |
| `payment_made` | `TriState` | required. `yes` only by the customer's own statement |
| `reported_amount` | `Decimal` or null | the amount the customer says was paid. Strict decimal string |
| `intended_amount` | `Decimal` or null | the amount the customer meant to pay |
| `intended_amount_provenance` | `Provenance` or null | server-set when prefilled |
| `currency` | `"INR"` | fixed |
| `payment_method` | `PaymentMethod` | default `unknown` |
| `incident_date` | `date` or null | not in the future, within 366 days |
| `sensitive_info_shared` | `TriState` | required |
| `shared_info_types` | list of `SharedInfoType` | at most 5, only if shared is `yes` |
| `reported_problems` | list of `ReportedProblem` | at most 6, no duplicates |
| `description` | text or null | at most `MAX_INCIDENT_DESCRIPTION_CHARS` (500), normalised, redacted |
| `analysis_id`, `assessment_id` | UUID or null | ownership checked, assessment must belong to the analysis |
| `language` | `en` or `hi` | default `en` |

Request models: `PlanRequest` (all fields optional except `language` default), `CreateIncidentRequest`
(`IncidentFacts` input plus `customer_confirmed: bool`, which must be `true`), `PatchRequest` (a tagged union on
`action`, section 9), `DraftRequest` (`mode`, `language`, `consent_external_ai`).

Derived (never client-supplied): `suggested_category`, `discrepancy`, `missing_information`, `warnings`,
`source` (`source_available`, `source_expires_at`), `plan`, `draft`, `timeline`.

## 5. Classification and discrepancy (`classify.py`, pure)

Suggestion by the first matching row, top to bottom. Inputs are the explicit customer answers and, if present, the
stored analysis `financial_intent` and `message_category`.

| # | Condition | Suggested category | Reason code |
|---|---|---|---|
| 1 | `sensitive_info_shared = yes` | `sensitive_information_shared` | `customer_shared_sensitive_info` |
| 2 | `payment_made = yes` and problem `unrecognised_transaction` | `unauthorised_transaction` | `customer_does_not_recognise_payment` |
| 3 | `payment_made = yes` and problem `wrong_recipient` | `incorrect_recipient` | `customer_reports_wrong_recipient` |
| 4 | `payment_made = yes` and problem `duplicate_payment` | `duplicate_payment` | `customer_reports_duplicate` |
| 5 | `payment_made = yes` and (problem `wrong_amount` or reported amount differs from intended amount) | `incorrect_amount` | `customer_reports_wrong_amount` / `reported_amounts_differ` |
| 6 | problem `impersonation` | `impersonation` | `customer_reports_impersonation` |
| 7 | problem `suspicious_request`, or analysis intent is `credential_or_otp_request`, `account_verification_request`, `refund_or_reward_offer`, or `payment_request` with an urgency indicator | `suspicious_payment_request` | `customer_reports_suspicious_request` / `analysis_request_type` |
| 8 | otherwise | `other` | `no_rule_matched` |

Rules that protect the customer from a wrong conclusion:

- A Phase 2 `strong_warning` or amount mismatch is **only** an observation (`assessment_observation`). It never moves a row
  up and never says a loss happened. Without `payment_made = yes`, rows 2 to 5 cannot match.
- Row 7 describes a *request* the customer is unsure about. It does not say the sender is a fraudster.
- `impersonation` needs the customer's own statement. A claimed organisation in a message does not suggest it.
- The customer confirms or corrects the category (`category_source`).

Discrepancy (`PI-07`): `payment_made = yes`, both amounts present, `compare_amounts(intended, reported)` gives the exact
difference and direction (`over` when reported is greater). Basis is always `customer_reported`. Reported 4999.00 against
intended 499.00 gives difference `4500.00`, `over`. Otherwise `null`, with `missing_information` listing
`reported_amount` and/or `intended_amount`.

`missing_information` codes: `payment_made_unknown`, `reported_amount`, `intended_amount`, `incident_date`,
`payment_method`, `sensitive_info_unknown`, `category_other`. They are advice to the customer, not errors.

Prefill (`context.prefill`, section 10): from an analysis the extraction labelled `prefilled_from_analysis` (requested
amount with its grounding, intent, category, claimed organisation as a name only); from an assessment the proposed amount
labelled `proposed` and the expected amount with its Phase 2 source, labelled `prefilled_from_assessment`. The proposed
amount is **never** offered as `reported_amount`.

## 6. Protection plan (`plan.py`, `guidance.py`)

`build_plan(facts_or_partial, context, language) -> ProtectionPlan`, pure. A plan holds: `situation` (headline and
summary), `actions[]`, `resources[]`, `needs_more_information[]`, `limitations[]`, `suggested_category`, versions.

Situation wording is chosen from the customer state, never from a model:

| State | Headline idea |
|---|---|
| payment not made | "Nothing has been paid. Here is how to stay protected." No loss wording |
| payment made | "You reported a payment. Act quickly." States the reported amount only if the customer gave it |
| payment unknown | "We do not know whether a payment was made." Asks first |
| sensitive information possibly shared | "You may have shared sensitive information." |
| unclear | "We need a little more information." Lists what |

Action selection is a table in `protection_guidance.json` (code, `priority`, `basis`, `when` conditions on the facts,
`resource_ids`, `text.en`, `text.hi`). Actions are ordered immediate first, then by a fixed `order` number. Catalogue
(initial, each reviewed before release; `official_guidance` means it cites a non-pending resource):

| Code | Priority | Applies when | Basis | Resources |
|---|---|---|---|---|
| `do_not_pay_until_checked` | immediate | `payment_made != yes` and a request is involved (category row 7, 6 or a proposed payment exists) | official_guidance | `rbi_awareness` |
| `never_share_secrets` | immediate | request involved, or `sensitive_info_shared = no` | official_guidance | `rbi_awareness` |
| `do_not_click_links` | immediate | request involved, or analysis category `kyc_or_account_update` | official_guidance | `rbi_awareness` |
| `recheck_amount_and_payee` | immediate | a proposed payment exists and `payment_made != yes` | general_practice | none |
| `contact_bank_or_app_now` | immediate | `payment_made = yes` or `sensitive_info_shared = yes` | general_practice | none |
| `notify_bank_unauthorised` | immediate | category `unauthorised_transaction` | official_guidance | `rbi_liability_circular_2017` |
| `report_cyber_fraud` | immediate | `payment_made = yes` and category in `unauthorised_transaction`, `impersonation`, `sensitive_information_shared`, `suspicious_payment_request` | official_guidance | `cybercrime_portal` |
| `reset_credentials_officially` | immediate | `sensitive_info_shared = yes` and types include `password`, `upi_pin` or `otp` | general_practice | none |
| `replace_card` | immediate | shared types include `card_details` | general_practice | none |
| `save_evidence` | follow_up | `payment_made = yes` or a request is involved | general_practice | none |
| `raise_provider_complaint` | follow_up | `payment_made = yes` and category in `incorrect_amount`, `incorrect_recipient`, `duplicate_payment`, `unauthorised_transaction` | general_practice | none |
| `report_suspicious_message` | follow_up | request involved | official_guidance | `sanchar_saathi_chakshu` (scope: reporting the message, not financial loss) |
| `know_liability_rules` | follow_up | category `unauthorised_transaction` and `payment_made = yes` | official_guidance | `rbi_liability_circular_2017` |
| `rbi_complaint_channel` | follow_up | `payment_made = yes` and a provider complaint is relevant | official_guidance | `rbi_cms` |
| `watch_account_alerts` | follow_up | `sensitive_info_shared = yes` | general_practice | none |
| `provide_more_details` | follow_up | `needs_more_information` is not empty | general_practice | none |

Fixed `limitations` codes on every plan: `guidance_is_general`, `not_legal_or_financial_advice`,
`demo_no_complaint_submitted`, and `official_channels_partly_pending` when any relevant resource is `pending`
(for example the UPI dispute channel and Paytm support). When a relevant official channel is `pending` the plan says
"use the official help in your payment app or your bank's official channel" and names no number. A `general_practice`
action carries the label "general safety practice" in the response (`basis`), so the UI can tell it from official guidance.

Not in the plan: scores, probabilities, legal conclusions, deadlines other than those quoted from a verified resource,
promises of refund or recovery, any claim about the sender or recipient.

## 7. Official resource registry and verification status (`protection_resources.json`)

Registry fields: `id`, `organisation` (en, hi), `kind`, `title` (en, hi), `url`, `phone`, `scope` (en, hi), `limitations`
(en, hi), `applies_to` (categories, payment statuses, payment methods), `source_url`, `supported_by` (claim and source URL),
`direct_page_readable`, `last_checked`, `verification` (`verified`, `verified_excerpt`, `pending`, `superseded`) and `notes`.
The loader fails fast on a phone or URL on a non-verified entry, a verified entry without a supporting claim, a non-https URL
or an unknown verification value.
Research read on 15 December 2026 (the project date), re-checked before the live run:
| Id | Claim used | Source | Status |
|---|---|---|---|
| `cybercrime_portal` | Money lost to financial fraud: report to helpline **1930** or `https://www.cybercrime.gov.in/`. Not for ordinary payment mistakes | DoT Sanchar Saathi page (fetched). The portal itself returned no readable text | `verified` |
| `sanchar_saathi_chakshu` | Report a suspected fraud call, SMS or WhatsApp. Not for reporting financial loss and no promise of action | `https://sancharsaathi.gov.in/` (fetched) | `verified` |
| `sanchar_saathi_trusted_contacts` | A Trusted Contact Details module lists verified contact details of banks and financial institutions | same page | `verified` |
| `paytm_app_upi_complaint` | In the Paytm app: Profile, Help & Support, choose the transaction and the issue. Covers a wrong UPI transfer and unauthorised or suspicious UPI transactions. No phone, no refund time | `https://paytm.com/support/upi/how-to-raise-upi-complaint-paytm` (fetched) | `verified` |
| `rbi_awareness` | Never share OTP, PIN or card details | RBI leaflets unreadable by the fetch tool. Search excerpts only | `verified_excerpt`, internal |
| `rbi_cms` | RBI complaint portal. Usage conditions unverified | `https://cms.rbi.org.in/` (fetched, short) | `pending`, internal, no phone stored |
| `npci_upi_dispute` | UPI dispute escalation | NPCI pages returned HTTP 403 | `pending`, internal |
| `rbi_liability_rules` | The 2017 customer-liability circular was consolidated into 2025 directions. Amendments apply to transactions from 1 January 2027 for commercial banks, and a draft exists for small finance banks from 1 July 2026 | `https://www.rbi.org.in/Scripts/BS_ViewMasDirections.aspx?id=13543` | `superseded`, internal. Never summarised as zero liability or timelines |
Rule: only `verified` entries are ever returned. Phone numbers appear only in the registry. A unit test scans every guidance
string for digits, URLs and phone numbers.
## 8. Complaint drafting (`draft.py`, `draft_templates.py`, `AIProvider.draft_complaint`)

### 8.1 Strategies considered

| Option | Facts safety | Quality | Cost and risk | Decision |
|---|---|---|---|---|
| A. Gemini writes the whole complaint from the facts | weak: it can alter an amount, invent a bank or a reference | high | high | rejected |
| B. Deterministic template only | perfect | plain | none | kept as an explicit mode |
| C. Gemini writes narrative sections with **placeholders**; Python substitutes values and assembles the document | high: it never sees or writes a value | good | low: small prompt, validators | **chosen for `mode = ai`** |
| D. C plus the customer's description sent to Gemini | adds an injection and privacy surface | slightly higher | higher | optional P1 (PI-16.2) |

### 8.2 What Gemini receives and returns

Input (`DraftInput`): `category` (enum value), `language`, `payment_made`, `shared_info` (tri-state), `problems`
(enum values), `placeholders_available` (the names it may use), `draft_kind` (`incident_summary` when `payment_made != yes`,
`payment_complaint` otherwise). **No amount, date, name, reference, handle, description or other customer text.** So
there is no customer free text in the prompt and prompt injection through customer input is not possible. The prompt
still follows the Phase 1 pattern (system instruction, task file, nonce) and states that its output is not a statement
of fact.

Output (`ModelDraft`, strict JSON schema): `summary` (at most 500 chars), `discrepancy_description` (at most 400 or null),
`requested_assistance` (at most 400). Allowed tokens: `[[reported_amount]]`, `[[intended_amount]]`, `[[difference]]`,
`[[incident_date]]`, `[[payment_method]]`, and only those listed as available.

### 8.3 Validation (all in Python, before anything is stored)

Rejected (becomes `ProviderOutputInvalid`, one retry under the existing budget, then `502 ai_output_invalid`):
schema errors; any decimal digit (ASCII or Devanagari); an unavailable or unknown `[[...]]` token or stray brackets; a URL,
email, handle (`@`) or phone-like text; forbidden phrases (guarantee, will be refunded, definitely a scam, you were
defrauded, has been submitted, was filed, acknowledged, official Paytm, English and Hindi lists in
`draft_templates.py`); a bank, authority or brand name from a small deny-list; length over the caps; wrong script (Hindi
needs mostly Devanagari letters, English almost none); a `discrepancy_description` when no discrepancy exists.

Residual risk, documented: the model may still produce a bland or slightly off sentence that passes these checks. The draft
is labelled an unreviewed draft and the customer reviews it. The validators protect facts, not style.

### 8.4 Assembly (deterministic)

`assemble_draft(facts, narrative, language, generation, now) -> DraftView`:

| Section | Source |
|---|---|
| `subject` | template from category and demo reference (no complaint number claim) |
| `summary`, `discrepancy_description`, `requested_assistance` | model strings (mode `ai`) or the template catalogue (mode `template`), with placeholders replaced by `format_inr` values, the ISO date, and the payment-method label |
| `customer_confirmed_details[]` | list of `{code, label, value, provenance}` built from the facts: category, payment status, reported amount, intended amount, difference (basis customer-reported), date, method, shared-information types, problems |
| `evidence_checklist[]` | fixed per category (screenshots, receipts, message text, alerts, the app's transaction reference **if the customer already has one**) |
| `customer_description` | the customer's redacted text verbatim, labelled "your own words", or null |
| `copy_text` | plain text assembly of the above for the clipboard |
| `status_notice` | fixed text: draft prepared by Kavach, not submitted, not an official acknowledgement, review before use |
| `limitations` | fixed codes |
| `generation` | `{mode, ai_used, provider, execution_mode, model, prompt_version}` truthfully filled |
| `facts_digest`, `generated_at`, `language`, `draft_kind` | server |

A draft contains **no** transaction reference unless the customer typed one into the description (it stays inside "your own
words"). A missing fact omits its row and adds the code to `missing_information`. Template mode uses the same assembler with
catalogue strings and is labelled `mode: "template"`, `ai_used: false`. With `AI_PROVIDER=mock`, mode `ai` returns
deterministic mock narrative labelled `execution_mode: "mock"`.

### 8.5 Safety and cost controls

- Drafting happens only on `POST .../draft`. `GET` and `PATCH` never call it. Changing facts marks the draft `stale` and the
  customer must request a new one.
- `consent_external_ai` must be `true` for mode `ai`, and the response states what was sent.
- At most `INCIDENT_MAX_AI_DRAFTS` (3) AI drafts per incident; template drafts are not counted.
- Live calls run under `LiveAdmission` and `call_with_budget` exactly like analysis. Mock calls use none.
- A provider failure returns the existing `ai_*` error and leaves the incident, plan and any earlier draft unchanged. The
  customer may retry or choose `template` explicitly. There is no automatic fallback.

## 9. Lifecycle and timeline (`lifecycle.py`)

```
(create) -> guidance_available -> draft_prepared -> customer_reviewed -> customer_reported_external_submission -> closed_by_customer
```

`details_collected` from the earlier idea is not a separate state: the plan is computed in the same request that stores the
details, so the incident is born in `guidance_available`. The creation event still records both facts in the timeline.

`PATCH` body is a tagged union on `action`:

| Action | Fields | Allowed from | Result |
|---|---|---|---|
| `update_facts` | any subset of editable facts, `customer_confirmed: true` | `guidance_available`, `draft_prepared`, `customer_reviewed` | recompute category suggestion, discrepancy and plan; mark an existing draft `stale`; status becomes `guidance_available` |
| `mark_reviewed` | none | `draft_prepared` with a draft that is not stale | `customer_reviewed` (the customer declares they reviewed the draft) |
| `report_external_submission` | `channel` (`ExternalChannel`), optional customer-typed `reference` (at most 40 chars, redacted, labelled "reported by you, not verified") | `guidance_available`, `draft_prepared`, `customer_reviewed` | `customer_reported_external_submission` |
| `close` | none | any state except `closed_by_customer` | `closed_by_customer` |

Draft creation (`POST .../draft`) moves `guidance_available` (and `customer_reviewed`, since the draft changed) to
`draft_prepared`; from `customer_reported_external_submission` it keeps the status. Any other combination is
`409 invalid_transition`. A closed incident answers every mutation with `409 incident_closed`. A hard cap of 40 revisions per
incident bounds writes (`409 invalid_transition`).

Timeline events `{code, at, actor}` (`actor` is `system` or `customer`; `at` from the injected clock): `incident_created`,
`guidance_generated`, `facts_updated`, `draft_generated` (with `mode`), `draft_marked_stale`, `draft_reviewed`,
`external_submission_reported` (with `channel`), `incident_closed`. The timeline never says an authority received,
investigated or resolved anything.

## 10. API contracts

All five endpoints need `X-Demo-Session-Id`, use the standard error envelope and the Phase 2 money rules, and are in OpenAPI
with the statement "Demo only. Nothing is submitted, no authority or bank is contacted, no payment is made."

| Method and path | Success | Body limit | Purpose |
|---|---|---|---|
| `POST /api/v1/protection/plan` | 200 | 16 KiB | stateless guidance and prefill. Stores nothing, no AI |
| `POST /api/v1/incidents` | 201 + `Location` | 16 KiB | create the incident from confirmed facts, compute the plan |
| `GET /api/v1/incidents/{incident_id}` | 200 | n/a | the saved incident with plan, draft and timeline. Never calls AI |
| `POST /api/v1/incidents/{incident_id}/draft` | 200 | 16 KiB | create or replace the complaint draft (`ai` or `template`) |
| `PATCH /api/v1/incidents/{incident_id}` | 200 | 16 KiB | `update_facts`, `mark_reviewed`, `report_external_submission`, `close` |

Why these five (the proposed list is kept): a stateless `plan` serves the "what happened" and "have you paid" screens and
scenarios A, E and F without creating a record or requiring a fake assessment; `GET` embeds plan, draft and timeline so no
sub-resource endpoints are needed; one `PATCH` with a tagged union covers all small state changes. No list, search, delete
or edit-draft endpoint. `PATCH` requires adding it to `ALLOWED_METHODS` (additive CORS change, section 19).

### 10.1 Errors and validation

| Status | Code | When |
|---|---|---|
| 422 | `invalid_session` | header missing or not a UUID (existing) |
| 422 | `validation_error` | unknown field, bad amount (number, three decimals, zero, too large), future or old date, description too long, `customer_confirmed` not true, `consent_external_ai` missing for mode `ai`, assessment not belonging to the analysis, bad enum, duplicate list items |
| 404 | `analysis_not_found`, `assessment_not_found` | referenced source missing, expired or another session's (existing, identical bodies) |
| 404 | `incident_not_found` | missing, expired or another session's (identical body) |
| 409 | `incident_closed` | any mutation of a closed incident |
| 409 | `invalid_transition` | action not allowed from the current status, or revision cap reached |
| 409 | `draft_limit_reached` | more than `INCIDENT_MAX_AI_DRAFTS` AI drafts |
| 413 | `payload_too_large` | body over 16 KiB (existing) |
| 429 / 502 / 503 / 504 | `ai_rate_limited`, `ai_output_invalid`, `ai_provider_unavailable`, `ai_timeout`, `ai_provider_error`, `ai_provider_misconfigured`, `ai_input_rejected` | drafting in `ai` mode only (existing codes) |
| 503 | `database_unavailable`, `service_busy` | storage down, repeated write conflict (existing) |

Ownership and expiry: every read and write filters by session key and `expires_at > now`. A missing, expired and
other-session record are indistinguishable. The incident expiry is fixed at creation (section 12).

### 10.2 Shared response objects

`meta` (every response): `{ "request_id": "...", "ai_used": false, "complaint_submitted": false, "payment_executed": false, "plan_version": "1", "resources_version": "1" }`
(`ai_used` is true only on a successful AI draft response).

`action`: `{ "code", "priority": "immediate|follow_up", "basis": "official_guidance|general_practice", "text", "resource_ids": [] }`.
`resource`: `{ "id", "title", "kind", "url", "phone", "scope", "verification": "verified|official_excerpt", "source_url", "last_checked" }`.
`incident` (below) always includes: `incident_id`, `demo_reference`, `reference_notice`, `status`, `revision`, `category`
(`{value, source, suggested, reasons[]}`), `facts`, `discrepancy`, `missing_information[]`, `warnings[]`, `plan`, `draft`
(or null), `timeline[]`, `source`, `created_at`, `updated_at`, `expires_at`, `meta`.

Abbreviation in the examples: `...` marks a block identical to an earlier example. Identifiers and times are illustrative.

### 10.3 Example 1: protection plan for an unpaid suspicious request (scenario A, no loss shown)

`POST /api/v1/protection/plan` with `analysis_id` and `assessment_id` of the Phase 2 electricity example.

```json
{ "analysis_id": "00000000-0000-4000-8000-000000000001",
  "assessment_id": "00000000-0000-4000-8000-000000000002",
  "payment_made": "no", "sensitive_info_shared": "no",
  "reported_problems": ["suspicious_request"], "language": "en" }
```

Response 200:

```json
{
  "language": "en",
  "suggested_category": { "value": "suspicious_payment_request", "reasons": ["customer_reports_suspicious_request"] },
  "situation": {
    "headline": "Nothing has been paid. Here is how to stay protected.",
    "summary": "You have not paid anything. Check the request before you pay.",
    "payment_status": "not_made", "loss_reported": false },
  "context": {
    "analysis": { "financial_intent": "payment_request", "message_category": "utility_bill",
                  "requested_amount": { "amount": "499.00", "currency": "INR", "provenance": "prefilled_from_analysis", "grounding": "grounded" } },
    "assessment": { "outcome": "strong_warning",
                    "proposed_amount": { "amount": "4999.00", "currency": "INR", "provenance": "proposed" },
                    "expected_amount": { "amount": "499.00", "currency": "INR", "provenance": "prefilled_from_assessment", "source": "grounded_text" } },
    "observations": [ { "code": "proposed_amount_differs_from_message", "difference": "4500.00", "applies_to": "proposed_payment_only" } ],
    "prefill": { "intended_amount": { "amount": "499.00", "currency": "INR", "provenance": "prefilled_from_assessment" } } },
  "actions": [
    { "code": "do_not_pay_until_checked", "priority": "immediate", "basis": "official_guidance", "resource_ids": ["rbi_awareness"],
      "text": "Do not pay or reply yet. Check the request through an official channel you already trust, such as your provider's own app or website." },
    { "code": "never_share_secrets", "priority": "immediate", "basis": "official_guidance", "resource_ids": ["rbi_awareness"],
      "text": "Never share an OTP, UPI PIN, card PIN, CVV or password with anyone, even someone who says they are from your bank." },
    { "code": "recheck_amount_and_payee", "priority": "immediate", "basis": "general_practice", "resource_ids": [],
      "text": "Compare the amount and the payee with your original bill before paying." },
    { "code": "save_evidence", "priority": "follow_up", "basis": "general_practice", "resource_ids": [],
      "text": "Keep the message, screenshots and any receipts. Do not delete them." },
    { "code": "report_suspicious_message", "priority": "follow_up", "basis": "official_guidance", "resource_ids": ["sanchar_saathi_chakshu"],
      "text": "You can report a suspicious call, SMS or WhatsApp message on the Sanchar Saathi portal (Chakshu). It is not for reporting money already lost." } ],
  "resources": [
    { "id": "rbi_awareness", "title": "RBI Kehta Hai: staying safe from financial fraud", "kind": "guidance", "url": "https://www.rbi.org.in", "phone": null,
      "scope": "General guidance from the Reserve Bank of India", "verification": "official_excerpt",
      "source_url": "https://www.rbi.org.in/CommonPerson/images/RBI%20Kehta%20Hai%20-%20Social%20media%20posts/English/english.pdf", "last_checked": "2026-12-15" },
    { "id": "sanchar_saathi_chakshu", "title": "Sanchar Saathi: Chakshu", "kind": "portal", "url": "https://sancharsaathi.gov.in", "phone": null,
      "scope": "Reporting suspected fraud communication. Not for reporting a financial loss.", "verification": "verified",
      "source_url": "https://sancharsaathi.gov.in/", "last_checked": "2026-12-15" } ],
  "needs_more_information": [],
  "limitations": ["guidance_is_general", "not_legal_or_financial_advice", "demo_no_complaint_submitted"],
  "meta": { "request_id": "0123456789abcdef", "ai_used": false, "complaint_submitted": false, "payment_executed": false,
            "plan_version": "1", "resources_version": "1" }
}
```

The 4500.00 appears only as an observation about a **proposed** payment. No loss, fraud or victim wording is produced.

### 10.4 Example 2: incident created from an existing assessment (payment not made)

`POST /api/v1/incidents`

```json
{ "category": "suspicious_payment_request", "payment_made": "no", "sensitive_info_shared": "no",
  "intended_amount": "499.00", "currency": "INR",
  "analysis_id": "00000000-0000-4000-8000-000000000001", "assessment_id": "00000000-0000-4000-8000-000000000002",
  "reported_problems": ["suspicious_request"], "language": "en", "customer_confirmed": true }
```

Response 201, `Location: /api/v1/incidents/00000000-0000-4000-8000-000000000010`:

```json
{
  "incident_id": "00000000-0000-4000-8000-000000000010",
  "demo_reference": "KAV-DEMO-7F2A91",
  "reference_notice": "This is a Kavach demo reference. It is not a complaint number and nothing has been submitted.",
  "status": "guidance_available", "revision": 1,
  "category": { "value": "suspicious_payment_request", "source": "customer_accepted_suggestion",
                "suggested": "suspicious_payment_request", "reasons": ["customer_reports_suspicious_request"] },
  "facts": { "payment_made": "no", "sensitive_info_shared": "no", "reported_amount": null,
             "intended_amount": { "amount": "499.00", "currency": "INR", "provenance": "prefilled_from_assessment" },
             "payment_method": "unknown", "incident_date": null, "shared_info_types": [],
             "reported_problems": ["suspicious_request"], "description": null, "language": "en" },
  "discrepancy": null,
  "missing_information": ["incident_date"],
  "warnings": [],
  "plan": { "...": "same object as the Example 1 response, without context" },
  "draft": null,
  "timeline": [ { "code": "incident_created", "at": "2026-12-15T10:00:00Z", "actor": "customer" },
                { "code": "guidance_generated", "at": "2026-12-15T10:00:00Z", "actor": "system" } ],
  "source": { "analysis_id": "00000000-0000-4000-8000-000000000001", "assessment_id": "00000000-0000-4000-8000-000000000002",
              "source_expires_at": "2026-12-16T09:30:00Z", "source_available": true },
  "created_at": "2026-12-15T10:00:00Z", "updated_at": "2026-12-15T10:00:00Z", "expires_at": "2026-12-16T10:00:00Z",
  "meta": { "request_id": "0123456789abcdef", "ai_used": false, "complaint_submitted": false, "payment_executed": false,
            "plan_version": "1", "resources_version": "1" }
}
```

### 10.5 Example 3: independently reported incident (no analysis, no assessment)

```json
{ "category": "impersonation", "payment_made": "yes", "reported_amount": "2000.00", "currency": "INR",
  "payment_method": "upi", "incident_date": "2026-12-14", "sensitive_info_shared": "no",
  "reported_problems": ["impersonation"], "language": "en", "customer_confirmed": true }
```

Response 201 (abridged): `status: "guidance_available"`, `category.value: "impersonation"`, `discrepancy: null`,
`missing_information: ["intended_amount"]`, `source: { "analysis_id": null, "assessment_id": null, "source_expires_at": null, "source_available": false }`,
plan actions: `contact_bank_or_app_now` (immediate), `report_cyber_fraud` (immediate, resource `cybercrime_portal`:
`phone: "1930"`, `url: "https://cybercrime.gov.in"`, `verification: "official_excerpt"`), `save_evidence`, `rbi_complaint_channel`,
`raise_provider_complaint`? (not for impersonation), and the limitation `official_channels_partly_pending`.
The UPI dispute channel and Paytm support are `pending`, so the plan says "use the official help in your payment app or your
bank's official channel" without a number.

### 10.6 Example 4: incorrect payment amount (scenario B)

```json
{ "category": "incorrect_amount", "payment_made": "yes", "reported_amount": "4999.00", "intended_amount": "499.00",
  "currency": "INR", "payment_method": "upi", "incident_date": "2026-12-15", "sensitive_info_shared": "no",
  "reported_problems": ["wrong_amount"], "analysis_id": "00000000-0000-4000-8000-000000000001",
  "language": "en", "customer_confirmed": true }
```

Response 201 (abridged):

```json
{ "status": "guidance_available",
  "category": { "value": "incorrect_amount", "source": "customer_accepted_suggestion", "suggested": "incorrect_amount", "reasons": ["customer_reports_wrong_amount"] },
  "facts": { "payment_made": "yes", "reported_amount": { "amount": "4999.00", "currency": "INR", "provenance": "customer_entered" },
             "intended_amount": { "amount": "499.00", "currency": "INR", "provenance": "customer_entered" } },
  "discrepancy": { "reported_amount": "4999.00", "intended_amount": "499.00", "difference": "4500.00",
                   "direction": "over", "basis": "customer_reported" },
  "missing_information": [],
  "plan": { "situation": { "headline": "You reported a payment. Act quickly.",
                           "summary": "You reported paying ₹4,999 when you intended ₹499. The difference you reported is ₹4,500.",
                           "payment_status": "made", "loss_reported": true },
            "actions": ["contact_bank_or_app_now", "raise_provider_complaint", "save_evidence", "rbi_complaint_channel"] } }
```

The amounts in the summary are inserted by Python from the stored facts. No cyber-fraud report is suggested because the
customer did not report unauthorised access or impersonation (they may add it with `update_facts`).

### 10.7 Example 5: wrong recipient (scenario C, no recipient details invented)

```json
{ "category": "incorrect_recipient", "payment_made": "yes", "reported_amount": "799.00", "intended_amount": "799.00",
  "currency": "INR", "payment_method": "upi", "incident_date": "2026-12-15", "sensitive_info_shared": "no",
  "reported_problems": ["wrong_recipient"],
  "description": "I paid the water board instead of the gas company by mistake.",
  "language": "en", "customer_confirmed": true }
```

Response 201 (abridged): `category.value: "incorrect_recipient"`,
`discrepancy: { "difference": "0.00", "direction": "equal", "basis": "customer_reported", ... }`,
`facts.description` as typed (redacted), no recipient identity field, plan actions `contact_bank_or_app_now`,
`raise_provider_complaint`, `save_evidence`, `rbi_complaint_channel`. The incident has no recipient name, handle or account.
The customer's own sentence is carried verbatim into the draft under "your own words". The model never sees it.

### 10.8 Example 6: successful complaint draft (scenario B, English, Gemini narrative)

`POST /api/v1/incidents/00000000-0000-4000-8000-000000000011/draft`

```json
{ "mode": "ai", "language": "en", "consent_external_ai": true }
```

Response 200 (the incident, with `status: "draft_prepared"`, `meta.ai_used: true`):

```json
{ "status": "draft_prepared",
  "draft": {
    "language": "en", "draft_kind": "payment_complaint", "stale": false, "generated_at": "2026-12-15T10:05:00Z",
    "generation": { "mode": "ai", "ai_used": true, "provider": "gemini", "execution_mode": "live",
                    "model": "gemini-3.1-flash-lite", "prompt_version": "complaint-v1" },
    "subject": "Request for review of a payment made in a different amount (Kavach demo reference KAV-DEMO-3C81D0)",
    "sections": {
      "summary": "I am writing about a payment I made. I intended to pay ₹499 but I paid ₹4,999. I made the payment by UPI on 2026-12-15.",
      "customer_confirmed_details": [
        { "code": "category", "label": "Type of incident", "value": "Incorrect amount", "provenance": "customer_entered" },
        { "code": "reported_amount", "label": "Amount paid (as reported by you)", "value": "₹4,999", "provenance": "customer_entered" },
        { "code": "intended_amount", "label": "Amount you intended to pay", "value": "₹499", "provenance": "customer_entered" },
        { "code": "difference", "label": "Difference (calculated from your two amounts)", "value": "₹4,500", "provenance": "customer_reported" },
        { "code": "incident_date", "label": "Date", "value": "2026-12-15", "provenance": "customer_entered" },
        { "code": "payment_method", "label": "Payment method", "value": "UPI", "provenance": "customer_entered" } ],
      "discrepancy": "The amount I paid is higher than the amount I intended by ₹4,500.",
      "requested_assistance": "Please review this payment and tell me what options are available to correct it. I understand this letter does not guarantee any outcome.",
      "evidence_checklist": [ { "code": "payment_receipt", "text": "The payment receipt or confirmation screen" },
                              { "code": "original_message", "text": "The original message or bill showing the intended amount" },
                              { "code": "bank_alert", "text": "The bank or app alert for this payment" } ],
      "customer_description": null },
    "copy_text": "Subject: ...\n\nI am writing about a payment I made. ...",
    "status_notice": "This is a draft prepared by Kavach. It has not been submitted anywhere and is not an official acknowledgement. Please review it before using it.",
    "limitations": ["draft_not_submitted", "not_an_official_document", "ai_wording_unreviewed"],
    "missing_information": [] },
  "timeline": [ "...", { "code": "draft_generated", "at": "2026-12-15T10:05:00Z", "actor": "system", "mode": "ai" } ],
  "meta": { "request_id": "0123456789abcdef", "ai_used": true, "complaint_submitted": false, "payment_executed": false,
            "plan_version": "1", "resources_version": "1" } }
```

No transaction reference, bank name or merchant appears. Every number comes from the facts through Python. The narrative
sentences came from Gemini with `[[reported_amount]]`, `[[intended_amount]]`, `[[difference]]`, `[[incident_date]]` and
`[[payment_method]]` placeholders. A mock-provider draft has `provider: "mock"`, `execution_mode: "mock"`, `ai_used: true` and
is labelled as mock in `generation`. Template mode has `mode: "template"`, `ai_used: false`.

### 10.9 Example 7: Hindi protection guidance (scenario D, sensitive information possibly shared)

`POST /api/v1/protection/plan`: `{ "payment_made": "no", "sensitive_info_shared": "yes", "shared_info_types": ["otp"], "language": "hi" }`

```json
{ "language": "hi",
  "suggested_category": { "value": "sensitive_information_shared", "reasons": ["customer_shared_sensitive_info"] },
  "situation": { "headline": "आपने संवेदनशील जानकारी साझा की हो सकती है",
                 "summary": "आपके अनुसार अभी तक कोई भुगतान नहीं हुआ है। नीचे दिए कदम तुरंत उठाएँ।",
                 "payment_status": "not_made", "loss_reported": false },
  "actions": [
    { "code": "contact_bank_or_app_now", "priority": "immediate", "basis": "general_practice", "resource_ids": [],
      "text": "अपने बैंक या पेमेंट ऐप के आधिकारिक ऐप या वेबसाइट से तुरंत संपर्क करें और बताएँ कि क्या हुआ।" },
    { "code": "reset_credentials_officially", "priority": "immediate", "basis": "general_practice", "resource_ids": [],
      "text": "अगर आपने ओटीपी, यूपीआई पिन या पासवर्ड साझा किया है, तो उसे बैंक या ऐप के आधिकारिक ऐप या वेबसाइट से बदलें। किसी मिले हुए लिंक का उपयोग न करें।" },
    { "code": "never_share_secrets", "priority": "immediate", "basis": "official_guidance", "resource_ids": ["rbi_awareness"],
      "text": "ओटीपी, यूपीआई पिन, कार्ड पिन, सीवीवी या पासवर्ड किसी के साथ साझा न करें, चाहे वह खुद को बैंक का कर्मचारी ही क्यों न बताए।" },
    { "code": "watch_account_alerts", "priority": "follow_up", "basis": "general_practice", "resource_ids": [],
      "text": "अगले कुछ दिनों तक अपने खाते के अलर्ट और लेन-देन ध्यान से देखें।" },
    { "code": "save_evidence", "priority": "follow_up", "basis": "general_practice", "resource_ids": [],
      "text": "संदेश, स्क्रीनशॉट और रसीदें संभालकर रखें। उन्हें मिटाएँ नहीं।" } ],
  "resources": [ { "id": "rbi_awareness", "...": "same as Example 1" } ],
  "needs_more_information": [], "limitations": ["guidance_is_general", "not_legal_or_financial_advice", "demo_no_complaint_submitted"],
  "meta": { "...": "same as Example 1" } }
```

The API never asks for the OTP or PIN itself, only for the *types* shared. Codes, enums and numbers are identical to the
English response. The Hindi is a first draft with no native-speaker review.

### 10.10 Example 8: missing information (scenario F)

`POST /api/v1/protection/plan` with `{ "language": "en" }` only. Response 200:

```json
{ "language": "en",
  "suggested_category": { "value": "other", "reasons": ["no_rule_matched"] },
  "situation": { "headline": "We need a little more information.",
                 "summary": "We do not know whether a payment was made or whether you shared anything sensitive.",
                 "payment_status": "unknown", "loss_reported": false },
  "context": null,
  "actions": [
    { "code": "never_share_secrets", "priority": "immediate", "basis": "official_guidance", "resource_ids": ["rbi_awareness"], "text": "Never share an OTP, UPI PIN, card PIN, CVV or password with anyone, even someone who says they are from your bank." },
    { "code": "provide_more_details", "priority": "follow_up", "basis": "general_practice", "resource_ids": [], "text": "Tell us whether you have already paid and whether you shared anything sensitive so we can give more specific guidance." } ],
  "resources": [ { "id": "rbi_awareness", "...": "..." } ],
  "needs_more_information": [ { "field": "payment_made", "reason": "needed_to_tailor_guidance" },
                              { "field": "sensitive_info_shared", "reason": "needed_to_tailor_guidance" } ],
  "limitations": ["guidance_is_general", "not_legal_or_financial_advice", "demo_no_complaint_submitted"],
  "meta": { "...": "..." } }
```

No amount, date or loss is invented. The same call on `POST /incidents` with missing optional facts returns 201 with
`missing_information` and `discrepancy: null`.

### 10.11 Example 9: another session requests the incident (scenario I)

`GET /api/v1/incidents/00000000-0000-4000-8000-000000000010` with a different `X-Demo-Session-Id`. Response 404:

```json
{ "error": { "code": "incident_not_found", "message": "No incident was found with this identifier.", "details": null, "request_id": "0123456789abcdef" } }
```

The body is identical for an unknown identifier and for an expired incident.

### 10.12 Example 10: AI provider unavailable during drafting (scenario J)

`POST .../draft` with `{ "mode": "ai", "language": "en", "consent_external_ai": true }` while Gemini is unreachable.
Response 503 with `Retry-After: 5`:

```json
{ "error": { "code": "ai_provider_unavailable", "message": "The AI service is temporarily unavailable. Please try again.", "details": null, "request_id": "0123456789abcdef" } }
```

The incident is unchanged (`revision`, `status`, any earlier draft, timeline). `GET /incidents/{id}` still returns the full
plan. The customer may retry or send `{ "mode": "template", "language": "en" }` (no consent needed, `ai_used: false`). The
service never switches mode by itself.

### 10.13 `PATCH` examples

`{ "action": "report_external_submission", "channel": "cybercrime_portal", "reference": "my own note" }` returns the incident with
`status: "customer_reported_external_submission"` and the timeline event `external_submission_reported` (`channel` shown). The response
labels the reference "reported by you, not verified".
`{ "action": "mark_reviewed" }` on an incident with no draft returns `409 invalid_transition`.

## 11. Persistence (migration `0004`, table `incidents`)

One table. No timeline or draft table (both are bounded JSON documents).

| Column | Type | Notes |
|---|---|---|
| `id` | uuid PK | the incident id |
| `demo_reference` | varchar(16) NOT NULL UNIQUE | `KAV-DEMO-XXXXXX`, check `~ '^KAV-DEMO-[0-9A-F]{6}$'` |
| `session_key` | varchar(64) NOT NULL | check `char_length = 64` |
| `category` | varchar(32) NOT NULL | check in the eight values |
| `status` | varchar(40) NOT NULL | check in the five values |
| `language` | varchar(2) NOT NULL | check in `en`, `hi` |
| `analysis_id`, `assessment_id` | uuid NULL | **no foreign key** |
| `source_expires_at` | timestamptz NULL | copied at creation, for `source_available` |
| `facts` | jsonb NOT NULL | the validated `IncidentFacts` (money as decimal strings) |
| `plan` | jsonb NOT NULL | the plan snapshot of the latest facts, with versions |
| `draft` | jsonb NULL | the draft snapshot with `facts_digest` and `generation` |
| `ai_draft_count` | smallint NOT NULL DEFAULT 0 | check between 0 and 10 |
| `timeline` | jsonb NOT NULL | array, check `jsonb_array_length <= 60` |
| `revision` | smallint NOT NULL DEFAULT 1 | check between 1 and 40. Compare-and-swap on update |
| `created_at`, `updated_at`, `expires_at` | timestamptz NOT NULL | check `expires_at > created_at` |

Indexes: primary key, unique `demo_reference`, `ix_incidents_expires_at`. No list index (no list endpoint).

Why one table and snapshots: the incident must stay consistent after a restart (scenario H) and after its sources expire, the
plan is small, the draft is one document, and a snapshot avoids recomputing guidance if the catalogue changes. Updates replace
the row by compare-and-swap on `revision`; a conflict re-reads and retries at most three times, then `service_busy`.

Money in `facts` is decimal strings (no float, same as the Phase 2 snapshots). The raw message, images, the typed handle,
secrets and the session UUID are never stored.

Migration `0004` (written in task 8, not now): `CREATE TABLE incidents`, then the `0003` pattern for this one table:
`ENABLE ROW LEVEL SECURITY`; `REVOKE ALL PRIVILEGES ... FROM PUBLIC`; the same revoke from `anon` and `authenticated` only if
those roles exist; a verification block that raises (rolling the upgrade back) if RLS is off or a client role keeps any
privilege; **no `GRANT`, no `FORCE`, no change to default privileges, no other table**. Downgrade drops the table (it holds only
24-hour demo data; documented). The migration is verified on the disposable local database only. Applying it to Supabase is the
developer's step after a backup, and the privileged backend role (`postgres`, owner, `BYPASSRLS`) and `service_role` still
bypass RLS exactly as documented for the earlier tables. That limitation is unchanged and is stated in the handoff.

Repository (`IncidentRepository` protocol): `add(record)`, `get(incident_id, session_key, now)`,
`replace(record, expected_revision)` (compare-and-swap, `RevisionConflict`), `delete_expired(now, limit)`, `aclose()`.
A shared contract suite runs for `InMemoryIncidentRepository` (bounded by `MEMORY_MAX_RECORDS`) and the PostgreSQL one.
Unique-reference collisions retry up to three times in the service.

## 12. Retention, expiry and purge

- `expires_at = created_at + ANALYSIS_RETENTION_HOURS` (default 24 hours), fixed at creation. Updates, drafts and `PATCH` never
  extend it. Reads filter `expires_at > now`.
- `expires_at = min(created_at + 24 h, source_expires_at)`. A linked incident never extends and never outlives its
  source. A standalone incident gets 24 hours. The response still says `source_available`.
- Deleting or purging an analysis never deletes an incident (no foreign key). `python -m app.maintenance purge-expired` is
  extended to delete expired incidents too, in bounded batches (`CLEANUP_BATCH_SIZE`), memory mode excluded as before.
- A longer incident retention is a possible later setting and is not in the MVP (open question 1).

## 13. Security and privacy

| Topic | Decision |
|---|---|
| Secrets | never requested or stored. Only the *types* of information shared are collected. Unknown fields rejected. The description passes `redact_text`; a removed value yields `sensitive_value_removed` and the original is never echoed or logged |
| Data minimisation | no raw message or screenshot, no account number, no recipient identity, no typed handle, no identity documents. Facts are the customer-confirmed set only |
| AI | draft prompt contains only enums and placeholder names. Explicit consent per request. Live admission, retry budget and error mapping reused. Mock labelled. No automatic regeneration. Cap per incident |
| Logging | allow-list gains `incident_id`, `incident_category`, `incident_status`, `draft_mode`. No amount, date, description, reference text or session id. Tests scan logs with sentinels |
| Database | RLS on, no PUBLIC or client-role privileges, fail-closed migration check, no policies, no grants. The backend role bypasses RLS and `service_role` stays privileged (accepted, as before). Future-table default privileges remain a project-level risk that the migration neutralises for its own table only |
| Honesty | `complaint_submitted` and `payment_executed` are always false. A demo reference is not a complaint number. `customer_reported_external_submission` is never "confirmed" |
| Session | the demo session id is isolation, not authentication |

## 14. Localisation

`protection_guidance.json` and `draft_templates.py` hold one catalogue per language (`en`, `hi`) with identical keys and
placeholders (a test enforces it). The server localises guidance text, situation text, evidence checklist labels, detail labels,
template drafts and the status notice. The frontend localises enum and code labels, as in Phase 2. AI drafts in Hindi are
validated for script and for the same placeholder and digit rules. Digits in server-inserted values are ASCII with the rupee sign and
Indian grouping. Merchant names, if any, are never translated. The Hindi text is a first draft without native-speaker review.

## 15. Settings (`.env.example`)

| Setting | Default | Notes |
|---|---|---|
| `MAX_INCIDENT_DESCRIPTION_CHARS` | 500 | 100 to 1000 |
| `INCIDENT_MAX_AI_DRAFTS` | 3 | 1 to 10. Added with Task 9 |
| `COMPLAINT_PROMPT_VERSION` | `v1` | Added with Task 4. The complaint prompt namespace, separate from `PROMPT_VERSION` |
| existing | | `ANALYSIS_RETENTION_HOURS`, `MEMORY_MAX_RECORDS`, `CLEANUP_BATCH_SIZE`, `MAX_JSON_BODY_BYTES`, `MAX_MONEY_AMOUNT`, `AI_*` |

No other setting. The model name stays `GEMINI_MODEL`.

## 16. Frontend handoff (backend contracts per screen)

| # | Screen | Backend call | State change in the client |
|---|---|---|---|
| 1 | What happened? | optional `POST /protection/plan` with `analysis_id` (and `assessment_id`) and `reported_problems` | learns `suggested_category`, `context.prefill`, `needs_more_information`. Nothing stored |
| 2 | Have you already paid? | `POST /protection/plan` with `payment_made`, `sensitive_info_shared` | the tailored plan can be shown immediately as "Immediate protection plan" (no incident needed) |
| 3 | Incident details | none (local form). Prefill from step 1 shown with provenance, customer edits | on submit with the confirmation checkbox: `POST /incidents` (201) and keep `incident_id` |
| 4 | Immediate protection plan | `GET /incidents/{id}` (or the stateless plan) | render `plan.actions` grouped by priority, `resources`, `limitations`; show the `basis` label |
| 5 | Complaint draft | `POST /incidents/{id}/draft` (`ai` with consent, or `template`) | show a loading state (about 6 s was seen for a live analysis). On `ai_*` errors keep the plan visible and offer "use a template draft" |
| 6 | Review and copy | edit locally in the browser, `PATCH mark_reviewed`, copy `copy_text` | edits are not saved on the server (P1 PI-16.3). If facts change (`update_facts`) the draft shows `stale` and must be regenerated |
| 7 | Reference and timeline | `GET /incidents/{id}`; `PATCH report_external_submission` or `close` | show `demo_reference` with its notice, `timeline`, `status` labels. Never say submitted or resolved unless the customer reported it |

Navigation rules: the plan is reachable from screen 2 onward without waiting for AI; after a restart the client can call `GET`
with the stored `incident_id` (scenario H); a 404 `incident_not_found` means expired or not yours. The handoff document
(`docs/incident-api-integration.md`, task 13) will follow the structure of `payment-api-integration.md` with TypeScript types.

## 17. Testing strategy (small, behavioural)

| Area | Tests |
|---|---|
| Unit: classification | the priority table, one case per row plus "assessment mismatch never changes it" |
| Unit: facts and validation | strict amounts, dates, tri-states, forbidden fields, description limit, secret redaction and warning, proposed never becomes paid |
| Unit: discrepancy | 4999 vs 499 gives 4500.00 over, equal, under, missing |
| Unit: plan and catalogue | every action present in both languages, parity of keys and placeholders, `official_guidance` cites only non-pending resources, no phone or URL outside the registry, no loss wording without a reported payment |
| Unit: draft validators | digits, tokens, URLs, forbidden phrases, brand deny-list, script, length, "model may not alter values" (substitution by Python only) |
| Unit: assembler | values equal the facts, no invented reference, mock labelled, template labelled, copy_text consistent, English and Hindi carry identical numbers |
| Unit: lifecycle | every allowed and disallowed transition, closed read-only, revision cap |
| Provider | draft task with the mock and fake Gemini: schema validation, malformed output retried once then `ai_output_invalid`, no mock fallback in live mode, prompt contains no value or customer text |
| Contract | `IncidentRepository` suite for memory and PostgreSQL: session scope, expiry boundary, compare-and-swap, concurrent updates, bounded purge |
| API | the five endpoints for scenarios A to J, error mapping, body limit, OpenAPI, CORS `PATCH`, existing nine endpoints unchanged |
| Privacy | log sentinels (description, amounts, session), nothing secret stored, error bodies |
| DB (`-m db`) | migration up and down, RLS flag, no PUBLIC or client privileges (catalogue check), fail-closed verification, persistence after restart, purge of incidents, source expiry independence |
| Regression | the full Phase 1 and Phase 2 suites |

Reuse `payment_helpers`, `make_settings`, `make_client`, the contract-suite pattern, the `AsgiHttp` double and the Phase 2 runner
pattern. No test duplicates a Phase 2 behaviour.

## 18. Required scenarios mapped to the API

| Scenario | Calls and expected result |
|---|---|
| A. Unpaid proposed payment of 4999 for a 499 request | `POST /protection/plan` (example 1): guidance, 4500.00 only as an observation, no loss |
| B. Paid 4999, intended 499 | `POST /incidents` (example 4) then `POST /draft`: discrepancy 4500.00, draft from confirmed facts only |
| C. Unintended recipient | example 5: no recipient identity invented, own words carried verbatim |
| D. Sensitive information possibly shared | example 7: protective guidance, only types collected |
| E. Suspicious message, nothing paid or shared | plan with `suspicious_payment_request`, preventive actions |
| F. Insufficient information | example 8, and incident creation with `missing_information` |
| G. Hindi guidance and complaint | `language: "hi"` on plan, incident and draft (`template` or `ai`), identical numbers |
| H. Retrieval after restart | `GET /incidents/{id}` after restart: same status, plan, draft, timeline (memory mode loses it, PostgreSQL keeps it) |
| I. Another session | example 9: identical 404 |
| J. Gemini unavailable | example 10: error, plan still available, explicit `template` retry works |

## 19. Steering conflicts and required minimum amendments

| File | Conflict | Minimum amendment (task 1) |
|---|---|---|
| `ai-guidelines.md` | "Provider abstraction": the interface covers text and image analysis with a target schema. A third task (complaint drafting) changes the interface | add one sentence: the interface also exposes a complaint-drafting task whose input contains enumerated values and no customer free text, and whose output is validated by Python before storage |
| `ai-guidelines.md` | "Every AI task has a Pydantic output model in `app/ai/schemas`" while the code uses `app/ai/wire.py` | note that wire models live in `app/ai/wire.py` (documentation fix) |
| `product.md` | the roadmap describes Phase 3 as "grievance management and frontend integration" | one line stating Phase 3 is Protect and Resolve (incident assistance, complaint drafting, demo reference), with real submission and tracking out of scope |
| `structure.md` | resource naming says later phases use plural nouns | none: `/incidents` is plural, `/protection/plan` is an action like `/payments/assess` |

Code amendments (additive): `ALLOWED_METHODS` gains `PATCH` (`main.py`, one CORS test and the handoff statement of allowed methods);
`AIProvider` gains `draft_complaint` (the test fakes in `tests/ai/fakes.py` and `StubRepository`-style doubles implement it);
`AppContainer` and `create_app` gain `incident_repository`; the logging allow-list gains four fields; the error registry gains
four codes; `test_architecture.py` allow-lists `postgres_incidents.py` and `0004`; `maintenance.py` purges incidents;
`.env.example` gains three settings; `test_openapi.py`, `test_retrieval.py`-style path lists and the handoff test are extended
additively. No Phase 1 or Phase 2 behaviour changes.

## 20. Open questions for the reviewer

1. Incident retention: keep 24 hours (chosen) or a longer demo window such as 72 hours for a more convincing restart story?
2. Is it acceptable that `mode: "ai"` never sees the customer's description (safest, plainer wording), with PI-16.2 as the later opt-in?
3. Drop `details_collected` as a stored status (chosen) or keep it for the frontend?
4. Add `PATCH` to CORS (chosen) or move to `POST /incidents/{id}/actions` to avoid touching CORS?
5. Which `pending` resources (NPCI UPI dispute page, Paytm official support) will the developer verify before the live demo?
6. Should `report_cyber_fraud` also be shown for `incorrect_amount` made by the customer's own mistake? (Chosen: no, only with `unauthorised_transaction`, `impersonation` or sensitive-information cases.)
7. Should Hindi guidance and drafts be reviewed by a native speaker before the hackathon demo?
8. Cap of three AI drafts per incident: acceptable?

## 21. Overengineering watch

Avoided on purpose: a workflow engine, a drafts or timeline table, incident history or list, evidence upload, PDF, edited-draft
storage, a resource database, a prompt registry, translation calls, per-field provenance beyond the three labels, client-visible
revision negotiation, a second AI framework. Watch during build: the guidance catalogue growing past about 16 actions; adding fields
to the questionnaire; letting the model see the description; adding statuses; re-implementing Phase 2 comparison code.

## 22. Complexity and milestones

| Milestone | Tasks | Size |
|---|---|---|
| 3.2 Guidance, schemas, deterministic classification | 1, 2, 3 | M |
| 3.3 Gemini drafting, validation, fact preservation, mock | 4, 5, 6 | M |
| 3.4 Repository, migration `0004`, service and APIs | 7, 8, 9, 10, 11 | L |
| 3.5 Consolidated tests, handoff, demo, live verification | 12, 13, 14, 15 | M |
| P1 optional | 16 | S to M |

Overall complexity is M to L, smaller than Phase 2 because there is one table, no new comparison engine and one AI task that sends no
values.
