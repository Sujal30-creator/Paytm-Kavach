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
- **Milestone 3.3 (drafting).** The narrative validator is `app/ai/draft_validation.py`, not `services`, so the provider can reject output in `_parse` (section 8.3). The orchestration is `app/services/incident_drafting.py`. The AI input is an allow-list (`DraftInput`) and the customer description is omitted from drafts. The per-incident cap of three AI drafts and live admission are applied by the incident service in Milestone 3.4.
- **Milestone 3.4 (persistence, service, API).** `incidents` is one table with JSONB documents (`facts`, `plan`, `draft`, `timeline`), plain source ids (no foreign key), `demo_reference` (unique, display only), `draft_stale`, `ai_draft_count` and `revision`. The incident is the unit of ownership: `get`, `replace`, `reserve_ai_draft` and `release_ai_draft` are keyed by incident id and hashed session key, and `replace` is compare-and-swap on `revision`.
  - **AI allowance.** `ai_draft_count` counts *admitted AI drafting operations*, not provider attempts (retries inside one operation are not counted) and not successful drafts. It is reserved atomically **before** the provider call and after live admission control (rate limit and concurrency) accepts the request, so rejected admission never consumes it. A failed provider call keeps the operation counted, except `ai_provider_misconfigured`, which gives it back. Template drafts never use it. An ordinary edit never resets it and `replace` never writes it. The cap applies to mode `ai` for the mock provider too, so the frontend sees one behaviour.
  - **Facts changing during generation.** After the provider returns, the incident is re-read. A closed or expired incident discards the draft (`incident_closed` or `incident_not_found`). If the facts digest no longer matches the facts the draft was built from, the draft is discarded with `409 invalid_transition` (`details.reason = facts_changed_during_generation`). No second provider call is made and the allowance is not refunded. A revision conflict that leaves the digest unchanged re-checks and stores, with no provider call.
  - **Stale drafts.** `update_facts` recomputes the digest for the draft's language. If it differs, `draft_stale` is set and the response shows `draft_state: "stale"`, `draft: null` and `stale_draft_notice`. A stale draft is never returned, cannot be marked reviewed and is never regenerated automatically. If the digest is unchanged (for example only the description changed) the draft stays `current` and the status is unchanged.
  - **Source and expiry.** `expires_at = min(created_at + ANALYSIS_RETENTION_HOURS, source expiries)`. A later `update_facts` can shorten it, never extend it. An expired incident is `incident_not_found`. `source.source_state` is `not_linked`, `available` or `removed_early` (the source record vanished before its expiry, for example memory eviction). A draft and plan use the context snapshot stored in the plan, never a re-read of an expired source.
  - **Endpoints.** `POST /protection/plan` (200), `POST /incidents` (201 and `Location`), `GET /incidents/{id}` (200), `POST /incidents/{id}/draft` (200), `PATCH /incidents/{id}` (200). `X-Demo-Session-Id` is required. `PATCH` is in the CORS methods and the four JSON routes share the 16 KiB body limit. Every response carries the demo-only notice (`meta.demo_only`, `meta.complaint_submitted: false`, `meta.payment_executed: false`).
  - **Response shape.** `IncidentResponse`: `incident_id`, `demo_reference`, `status`, `revision`, `language`, `facts` (description already redacted), `intended_amount_provenance`, `plan`, `draft_state`, `draft`, `stale_draft_notice`, `ai_drafts {used, limit, remaining}`, `external_submission` (customer-reported, `verified: false`), `timeline`, `source`, `warnings`, `created_at`, `updated_at`, `expires_at`, `meta`. Generated examples are in `docs/examples/incidents/incident_*.json`.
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
The implemented schemas are the reference. Principal types (all `StrEnum` unless stated):
| Type | Values or fields |
|---|---|
| `IncidentCategory` (declaration order is the priority order) | `sensitive_information_shared`, `unauthorised_transaction`, `incorrect_recipient`, `duplicate_payment`, `incorrect_amount`, `impersonation`, `suspicious_payment_request`, `other` |
| `PaymentStatus` | `not_made`, `made_by_customer`, `made_without_customer_authorisation`, `unknown` |
| `SensitiveSharing` | `yes`, `no`, `unsure` |
| `SharedInfoType` | `otp`, `upi_pin`, `card_details`, `password`, `other` (types only, never values) |
| `CustomerProblem` | `unrecognised_transaction`, `wrong_amount`, `wrong_recipient`, `duplicate_payment`, `impersonation`, `suspicious_request` |
| `PaymentMethod` | `upi`, `card`, `net_banking`, `wallet`, `cash_or_other`, `unknown` |
| `Provenance` | `customer_entered`, `prefilled_from_analysis`, `prefilled_from_assessment`, `proposed_payment` |
| `IncidentStatus` | `guidance_available`, `draft_prepared`, `customer_reviewed`, `customer_reported_external_submission`, `closed_by_customer` |
| `DraftMode`, `DraftExecution`, `DraftKind` | `ai`/`template`; `template`/`mock`/`live`; `payment_complaint`/`request_enquiry`/`incident_summary` |
`CustomerFacts` (`extra="forbid"`, frozen) holds `primary_category`, `payment_status`, `sensitive_info_shared`,
`shared_info_types` (at most 5), `reported_problems` (at most 6), `reported_amount`, `intended_amount` (strict two-place
decimal strings, INR), `payment_method`, `incident_date`, `description` (hard cap 1000, further limited by
`MAX_INCIDENT_DESCRIPTION_CHARS`), `analysis_id`, `assessment_id`, `language`. Contradictions are rejected: a reported amount
needs a made payment, `wrong_amount`, `wrong_recipient` and `duplicate_payment` need `made_by_customer`,
`unrecognised_transaction` needs `made_without_customer_authorisation`, shared types need `sensitive_info_shared = yes`,
`assessment_id` needs `analysis_id`. `PlanRequest` reuses `CustomerFacts`. `CreateIncidentRequest` makes
`primary_category`, `payment_status` and `sensitive_info_shared` required and adds `customer_confirmed: true`. `PatchRequest` is a
union tagged on `action`, and `update_facts` carries the complete fact set (replace, not merge). `DraftRequest` is `mode`,
`language` and `consent_external_ai` (required `true` for `ai`). Derived and never client-supplied: classification, discrepancy,
`needs_more_information`, plan, draft, timeline, source expiry. `IncidentResponse` arrives with Task 9.
## 5. Classification and discrepancy (`classify.py`, pure)
All applicable concerns are computed, not the first match, in the priority order above. Each carries a `basis`
(`customer_reported`, `rule_inferred_from_customer_facts`, `rule_inferred_from_analysis`) and a reason code. The suggested
primary is the first applicable concern, otherwise `other` with `insufficient_information` or `no_rule_matched`. The customer's
choice wins (`customer_selected` or `customer_accepted_suggestion`) and every other concern, including the suggestion, stays in
`additional_concerns`. Phase 2 signals are `observations` (`applies_to: proposed_payment_only`) and never change the
concerns. An ordinary discrepancy is never classified as confirmed fraud. A concern comes from: a `yes` answer
(sensitive), a `made_without_customer_authorisation` status or the `unrecognised_transaction` problem (unauthorised), the
matching customer problem (recipient, duplicate, impersonation, suspicious), the `wrong_amount` problem or a made payment
whose reported and intended amounts differ (amount), and an analysis intent of `credential_or_otp_request`,
`account_verification_request`, `refund_or_reward_offer` or a `payment_request` with urgency (suspicious).
Discrepancy (`PI-07`): only when a payment was made and both amounts exist. `compare_amounts(intended, reported)` gives the
exact `Decimal` difference and direction (`over` means reported is higher), labelled `customer_reported`. Incomplete when the
payment status or sensitive-information answer is unknown or an amount is missing.
## 6. Protection plan (`plan.py`, `guidance.py`)
`build_plan(facts, context, language)` is pure and calls no AI. Wording, order, priority, basis and resource ids live in
`protection_guidance.json` (English and Hindi). The *when* rules are Python predicates in `plan.py`. Sixteen actions:
`do_not_pay_until_checked`, `never_share_secrets`, `do_not_click_links`, `recheck_amount_and_payee`, `contact_provider_now`,
`find_official_contact`, `report_cyber_fraud`, `do_not_send_more_money`, `reset_credentials_officially`, `replace_card`
(immediate) and `save_evidence`, `raise_provider_complaint`, `raise_upi_complaint_in_app`, `report_suspicious_message`,
`watch_account_alerts`, `provide_more_details` (follow up). An `official_guidance` action is returned only when a fully
verified resource whose scope matches the situation exists. `report_cyber_fraud` and `do_not_send_more_money` need a made
payment and an unauthorised, impersonation, sensitive or suspicious concern, so an accidental payment error alone never
triggers them. Fixed limitation codes: `guidance_is_general`, `not_legal_or_financial_advice`, `demo_no_complaint_submitted`
and, after a made payment, `some_official_channels_not_verified`. No scores, probabilities, legal conclusions or refund promises.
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
| `rbi_awareness` | Never share OTP, PIN, CVV or password; screen-sharing and QR cautions (general awareness) | The full RBI BE(A)WARE booklet (PDF) was read on 15 December 2026 (Task 15.2) | `verified`. Not cited by any guidance action yet, so customers see no change |
| `rbi_cms` | RBI complaint portal. Usage conditions unverified | RBI Complaints page, BE(A)WARE booklet and the 2021 press release confirm the portal and the 30-day condition. The current scheme text and the portal page returned a human-verification page | `pending`, internal, no phone stored (re-checked in Task 15.2) |
| `npci_upi_dispute` | UPI dispute escalation | Every NPCI page tried returned HTTP 403, again in Task 15.2 | `pending`, internal |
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
Input (`DraftInput`, an explicit allow-list built by `build_draft_input`): `language`, `category` (the primary category),
`draft_kind`, `placeholders_available` (names only) and `prompt_version`. **No amount, date, name, reference, handle, description,
payment status, identifier or other customer text.** The payment occurrence is carried only by `draft_kind`
(`payment_complaint` for a made payment, `request_enquiry` when none was made, `incident_summary` when unknown). The prompt lives in
`app/ai/prompts/complaint/v1/{system,draft_task}.md` with its own loader and the `COMPLAINT_PROMPT_VERSION` setting, so analysis
prompts v1 and v2 are untouched. There is no nonce because no untrusted text is in the prompt.
Output (`ModelDraft`, three short strings): `summary`, `discrepancy_description` (null unless a discrepancy exists) and
`requested_assistance`. Allowed tokens are `[[reported_amount]]`, `[[intended_amount]]`, `[[difference]]`, `[[incident_date]]`,
`[[payment_method]]`, only those available, with per-field rules: `summary` may use `reported_amount`, `incident_date` and
`payment_method` once each, `discrepancy_description` must use `intended_amount`, `reported_amount` and `difference` exactly once
each, `requested_assistance` uses none.
### 8.3 Validation (`app/ai/draft_validation.py`, all in Python, before anything is used)
The module lives in `app.ai` so the provider can reject output inside its own `_parse` and the existing single invalid-output
retry applies (the `ai` layer cannot import services). Layers, so that it does not rest on a deny-list alone:
1. Structure: exactly the three keys, bounded lengths, no blank values, no control, bidi or non-ASCII space characters.
2. A character allow-list (letters, combining marks, spaces and `. , ; ' - ( ) ? ! |`). This removes digits in every script,
   currency symbols, URLs, emails, handles, markdown, HTML, braces and every placeholder syntax except `[[name]]`.
3. Placeholders: exact `[[name]]` for an available name only. No attribute access, indexing, format specifier or expression is
   possible, and substitution is a plain token lookup (no `eval`, `exec` or `format`).
4. Sentence shape: at most three sentences, and each must start with an approved request form (`I am writing to`, `Please`,
   `कृपया` ...). A reporting sentence such as "I already contacted my bank" has no approved opener.
5. Vocabulary: number words (English and Hindi), currency and date or time words, past and perfect tense, organisation and
   proper nouns, submission or response claims, legal and liability words, outcome promises, accusation words, secret-related
   words, category-gated words (for example "unauthorised" only for an unauthorised transaction) and payment-event words when no
   payment is confirmed.
6. Script match (Hindi has no Latin letters other than `UPI`) and discrepancy wording rejected when no discrepancy exists.
Any failure rejects the whole narrative as `ProviderOutputInvalid` (one retry under the existing budget, then
`502 ai_output_invalid`). Nothing is stripped or repaired.
Known limits: this proves a narrative is a bounded, request-form text with no values or claimed events. It cannot prove a
sentence is true or well written. A bland, slightly off request can still pass, and the Hindi vocabulary lists are machine-authored
and unreviewed by a human. The draft is shown as an unreviewed draft and every fact is written by Python.
### 8.4 Assembly (deterministic, `draft.py` and `draft_templates.py`)
`assemble_draft(basis, narrative, generation, now) -> DraftView`:
| Section | Source |
|---|---|
| `subject` | catalogue, by narrative group (no complaint number) |
| `summary`, `discrepancy.text`, `requested_assistance` | model strings (mode `ai`) or the catalogue (mode `template`), placeholders replaced from an explicit table using `format_inr`, the ISO date and the method label |
| `confirmed_details[]` | rows `{code, label, value, amount, currency, provenance, provenance_note}` built from the facts and the Phase 3 resolver. Extracted or expected amounts carry "not independently verified" |
| `discrepancy` | exact `Decimal` difference, direction and a fixed direction sentence, only when both amounts exist and differ |
| `evidence_checklist[]`, `missing_information[]` | catalogue by draft kind and concern, and the resolver's missing list |
| `copy_text` | plain text assembled from the above. No markdown or HTML |
| `review_notice`, `generation_notice`, `limitations` | fixed text per language and execution (`template`, `mock`, `live`) |
| `generation` | `{mode, execution, ai_used, provider, model, prompt_version, template_version, consent_external_ai}` |
| `facts_digest`, `generated_at`, `language`, `draft_kind` | server |
The customer's free-text description is not included in a draft in the MVP, and it is never sent to a model. If a later version
includes it, it must be the redacted text in a clearly labelled "provided by you" section, as plain text. A draft contains no
transaction reference. A missing fact omits its row and appears in `missing_information`. A proposed (unexecuted) payment is
never a payment or a loss. The facts digest is a SHA-256 over a canonical form of the relevant facts (category, concerns, status,
sharing answers, problem list, normalised amounts, intended-amount provenance, method, date and the draft language) and excludes
the description, identifiers and request metadata. The incident service compares it to mark a stored draft stale.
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

### 10.3 Examples (generated from the implemented schemas)
The example JSON lives in `docs/examples/incidents/` and is regenerated from the real code by
`uv run python -m tests.incident_examples`. `tests/unit/test_incident_examples.py` fails if a file differs from what the code
produces, if it does not validate against `ProtectionPlan`, `DraftView` or `CreateIncidentRequest`, or if it uses a superseded
field name (`payment_made`, `loss_reported`, `suggested_category`). Response objects for incidents (`IncidentResponse`) are defined
with Task 9 and will embed the plan, draft and timeline shown here.
| File | What it shows |
|---|---|
| `plan_payment_not_made_en.json` | a proposed payment of 4999 for a 499 request, nothing paid: preventive plan, observations only, no loss |
| `plan_suspicious_unpaid_en.json` | suspicious request, nothing paid or shared |
| `plan_sensitive_information_hi.json` | Hindi guidance, sensitive information possibly shared (types only) |
| `plan_missing_information_en.json` | payment status unknown: a short plan and the questions to answer |
| `create_request_incorrect_amount.json`, `create_request_wrong_recipient.json` | valid `POST /incidents` bodies |
| `draft_incorrect_amount_template_en.json`, `..._template_hi.json`, `..._mock_en.json` | the same facts in three outputs, labelled by `generation.execution` |
| `draft_wrong_recipient_template_en.json`, `draft_suspicious_unpaid_template_en.json`, `draft_unrecognised_template_en.json`, `draft_missing_information_template_en.json` | other drafts |
Other responses keep the Phase 2 shapes: a missing or other-session incident is `404 incident_not_found` with the standard envelope, a
provider failure while drafting is the existing `ai_*` error with the plan and any earlier draft unchanged, and changing a fact
marks the stored draft stale (the digest no longer matches).
### 10.4 `PATCH` examples
`{"action": "update_facts", "customer_confirmed": true, "facts": { ...the complete fact set... }}`,
`{"action": "mark_reviewed"}`, `{"action": "report_external_submission", "channel": "bank"}`, `{"action": "close"}`. A closed incident
answers every mutation with `409 incident_closed`.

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
| 1 | What happened? | optional `POST /protection/plan` with `analysis_id` (and `assessment_id`) and `reported_problems` | learns the classification, `context.prefilled_intended_amount`, `needs_more_information`. Nothing stored |
| 2 | Have you already paid? | `POST /protection/plan` with `payment_status`, `sensitive_info_shared` | the tailored plan can be shown immediately as "Immediate protection plan" (no incident needed) |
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
| A. Unpaid proposed payment of 4999 for a 499 request | `POST /protection/plan` (`plan_payment_not_made_en.json`): guidance, 4500.00 only as an observation, no loss |
| B. Paid 4999, intended 499 | `POST /incidents` (`create_request_incorrect_amount.json`) then `POST /draft`: discrepancy 4500.00, draft from confirmed facts only |
| C. Unintended recipient | `draft_wrong_recipient_template_en.json`: no recipient identity invented, the free-text description is omitted |
| D. Sensitive information possibly shared | `plan_sensitive_information_hi.json`: protective guidance, only types collected |
| E. Suspicious message, nothing paid or shared | plan with `suspicious_payment_request`, preventive actions |
| F. Insufficient information | `plan_missing_information_en.json`, and incident creation with `missing_information` |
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
