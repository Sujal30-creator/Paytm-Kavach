# Phase 3 requirements: Protect and Resolve (contextual financial incident assistance)

Status: approved with amendments, 15 December 2026 (see `design.md`, Approved amendments). Spec only: no code, migration or live call has been made.
Branch `sujal-backend-branch`. Related: `design.md` (how), `tasks.md` (plan). Phase 1
(`backend-ai-foundation`) and Phase 2 (`contextual-payment-verification`) are complete and unchanged by this spec
except for the additive amendments listed in `design.md` section 19.

## 1. Purpose

Phase 1 and 2 are PREVENT and PROTECT-before-paying: they read a message, then compare it with a proposed payment.
Phase 3 completes the journey for a customer who asks one of four questions:

1. I received a suspicious financial request. What should I do?
2. I may have shared sensitive information. What should I do next?
3. I already made an incorrect or suspicious payment. How do I prepare a complaint?
4. How do I organise the details of my incident?

It is a **synthetic hackathon demonstration**. It submits no complaint, contacts no bank or authority, moves no
money and does not verify any merchant, transaction or outcome.

## 2. Scope

In scope (P0): a deterministic protection plan; a typed incident category; a guided, minimal incident record that can
start from an existing analysis or assessment or from nothing; an editable complaint draft written either by Gemini
(narrative only) or by deterministic templates; a demo incident reference, lifecycle and timeline; English and Hindi;
five endpoints; one table (migration `0004`).

Out of scope: real complaint submission, contact with any external party, evidence file upload, voice input, PDF
export, extra languages, new ML models, incident lists or search, notifications, accounts, new AI frameworks, RAG,
embeddings, Redis, queues. These are optional P1 items or deferred (section 6).

## 3. Definitions

| Term | Meaning |
|---|---|
| Fact | a value in the incident the customer reviewed and confirmed (or left unknown) |
| Provenance | where a value came from: `customer_entered`, `prefilled_from_analysis` (an extraction), `prefilled_from_assessment` (a proposed or expected amount) |
| Proposed payment | a Phase 2 simulated payment. It is **never** a completed payment |
| Reported payment | a payment the customer explicitly states was made (`payment_status` is `made_by_customer` or `made_without_customer_authorisation`) |
| Reported discrepancy | exact difference between the reported payment and the intended amount, both customer-confirmed |
| Demo reference | `KAV-DEMO-XXXXXX`. Not a complaint number |
| Official resource | an entry of the verified resource registry (section PI-03) |

## 4. Priority legend

P0: required for the demonstration. P1: optional, cut first. Each requirement ends with its implementing tasks.

## 5. Requirements

**PI-01 Entry paths and ownership** (P0)
1. THE system SHALL support two entry paths: (A) continue from an existing `analysis_id` and optionally an
   `assessment_id`; (B) start with neither. Path B SHALL NOT require a fake analysis or assessment.
2. Every Phase 3 endpoint SHALL require the existing `X-Demo-Session-Id` header and scope every read and write by the
   existing SHA-256 session key.
3. A referenced analysis or assessment that is missing, expired or owned by another session SHALL return the existing
   `404 analysis_not_found` or `404 assessment_not_found` (identical body for the three cases).
4. A referenced assessment SHALL belong to the referenced analysis, otherwise `422 validation_error`.
5. A missing, expired or other-session incident SHALL return the same `404 incident_not_found`.
Tasks: 1, 7, 9, 10.

**PI-02 Protection plan** (P0)
1. `POST /api/v1/protection/plan` SHALL return deterministic guidance without persisting anything, without any AI
   call and without delay behind any AI work.
2. Inputs: optional `analysis_id` and `assessment_id`, `payment_status`, `sensitive_info_shared`
   (`yes`/`no`/`unsure`), optional customer `primary_category`, optional `reported_problems`, `language`.
3. The plan SHALL contain: a short situation summary, actions each marked `immediate` or `follow_up` and ordered by
   priority, relevant official resources, `needs_more_information`, `limitations`, a classification (`primary_category`, `additional_concerns`, observations) and (when
   references were given) a `context` with provenance-labelled prefill.
4. The plan SHALL cover these customer states: payment not made; payment made; status unknown; sensitive information
   possibly shared; unrecognised transaction; incorrect amount; incorrect recipient; duplicate payment; unclear.
5. Guidance text SHALL come only from the reviewed guidance catalogue (design section 6). No model SHALL write an
   action, a phone number, a web address, a deadline or legal advice.
6. THE plan SHALL NOT describe a loss, a fraud or a victim unless the customer reported a payment or a sensitive
   disclosure. A Phase 2 assessment mismatch alone SHALL NOT produce a loss statement.
7. Identical inputs SHALL give identical output. No score or probability SHALL be produced.
Tasks: 3, 10.

**PI-03 Official resources and verification** (P0)
1. Every phone number, web address and named official channel SHALL live only in `app/core/protection_resources.json`
   with `id`, `authority`, `kind`, `scope`, `source_url`, `verification` (`verified`, `verified_excerpt`,
   `pending`, `superseded`) and `last_checked`. No such value SHALL appear in code, templates or a model prompt.
2. THE API SHALL return only resources whose `verification` is `verified`. A `pending`
   resource SHALL never be returned with a number or address.
3. An action SHALL carry `basis`: `official_guidance` (it cites at least one verified resource whose scope matches the situation) or
   `general_practice` (no specific number, address or deadline, labelled as general safety practice).
4. A test SHALL fail if a pending resource is referenced by an `official_guidance` action, or if a phone number or
   URL appears in any guidance string outside the registry.
5. The sources and their verification status SHALL be recorded in `design.md` section 7 and re-checked before the live
   run. Unverifiable items remain `pending`. Contact information SHALL NOT be invented.
Tasks: 2, 3.

**PI-04 Incident classification** (P0)
1. THE category SHALL be one of `suspicious_payment_request`, `incorrect_amount`, `incorrect_recipient`,
   `impersonation`, `sensitive_information_shared`, `unauthorised_transaction`, `duplicate_payment`, `other`.
2. A suggestion SHALL be computed by the fixed priority table in `design.md` section 5 from explicit customer answers
   and from stored analysis fields. It SHALL return the suggested category and reason codes.
3. THE customer SHALL confirm or correct the category. The stored category records its source
   (`customer_selected` or `customer_accepted_suggestion`).
4. An amount difference between a message and a proposed payment SHALL NOT by itself suggest fraud, an unauthorised
   transaction or a loss.
5. Classification SHALL use no model.
Tasks: 3.

**PI-05 Facts, provenance and proposed versus completed** (P0)
1. THE incident SHALL keep these apart, each with a provenance label: values extracted from a message; values
   entered by the customer; proposed payment details; a customer-reported completed payment; unavailable information
   (`null`, listed in `missing_information`).
2. A Phase 2 proposed payment SHALL NEVER become a completed payment. `payment_status` SHALL only be `made_by_customer` or
   `made_without_customer_authorisation` if the customer states it in the request body.
3. A prefilled value SHALL be returned as a suggestion with provenance. It becomes a fact only when the customer
   submits it with `customer_confirmed = true`.
4. AI-extracted amounts SHALL NOT be treated as financial loss. A loss figure exists only as the customer-reported
   payment amount.
Tasks: 1, 3, 9.

**PI-06 Guided intake and validation** (P0)
1. THE incident fields SHALL be limited to: primary category, `payment_status`, reported payment amount, intended amount,
   currency (`INR` only), payment method, incident date, `sensitive_info_shared`, types of information shared (types
   only, never values), `reported_problems`, a short optional description (default 500 characters), optional analysis
   and assessment references, language.
2. THE system SHALL NOT ask for or store OTPs, UPI PINs, passwords, CVVs, full card numbers, banking credentials,
   government identity documents or bank account numbers. Unknown request fields SHALL be rejected (`extra="forbid"`).
3. Amounts SHALL use the Phase 2 strict decimal-string rules (positive, at most two decimals, at most
   `MAX_MONEY_AMOUNT`, never a JSON number). The date SHALL be a calendar date not in the future and not older than 366 days.
4. The description SHALL be normalised, length-limited and passed through the existing `redact_text`. If a sensitive
   value was removed the response SHALL carry the warning code `sensitive_value_removed` and SHALL NOT echo the original.
5. Creating an incident SHALL require `customer_confirmed = true` (the customer reviewed all submitted values).
6. Missing optional information SHALL be accepted and reported in `missing_information`, never invented.
Tasks: 1, 9.

**PI-07 Reported discrepancy** (P0)
1. When a payment was made (`payment_status`) and both amounts are present, THE system SHALL compute the exact difference with
   `Decimal` (reuse `compare_amounts`) and its direction (`over`, `under`, `equal`) and label it
   `basis = customer_reported`. Example: reported 4999.00, intended 499.00, difference 4500.00, over.
2. THE difference SHALL be computed only in Python. No model SHALL compute, restate or alter a monetary value.
3. If either amount is missing the discrepancy SHALL be `null` and the missing field SHALL be listed.
Tasks: 3.

**PI-08 Complaint draft** (P0)
1. `POST /api/v1/incidents/{incident_id}/draft` SHALL create or replace the draft only on an explicit request.
   `GET` and `PATCH` SHALL never create or regenerate a draft.
2. Two modes: `ai` (Gemini writes narrative sections) and `template` (deterministic, no AI). The response SHALL state
   which was used (`generation.mode`, `generation.ai_used`, provider, model, prompt version). `ai` with the mock
   provider SHALL be labelled `mock` and SHALL never be presented as live.
3. `ai` SHALL require `consent_external_ai = true` in the request. A missing consent SHALL be `422 validation_error`.
4. THE draft SHALL contain: subject, short summary, customer-confirmed details (label, value, provenance), description of
   the discrepancy (only when computed), requested assistance, evidence checklist, a `copy_text` and the status notice and limitations. The assembler SHALL be
   deterministic Python.
5. Gemini SHALL write only the narrative strings and SHALL receive only enumerated values and placeholder names. It SHALL
   NOT receive amounts, dates, names, references, the customer description or any customer free text. The customer's free-text
   description is omitted from automatically generated drafts in the MVP. If a later version includes it, only the approved
   redacted text may be used, in a labelled plain-text section, and never any value that redaction removed.
6. If the provider fails, the endpoint SHALL return the existing `ai_*` error. THE system SHALL NOT substitute mock or
   template output silently. The customer may request `template` mode explicitly.
7. AI drafts per incident SHALL be capped (`INCIDENT_MAX_AI_DRAFTS`, default 3). `409 draft_limit_reached` after that.
Tasks: 4, 5, 6, 9, 10.

**PI-09 Draft safety and fact preservation** (P0)
1. Critical values (amounts, difference, date, payment method, category, payment status, references, resources) SHALL be
   inserted by Python. Model text may use only the placeholders `[[reported_amount]]`, `[[intended_amount]]`,
   `[[difference]]`, `[[incident_date]]`, `[[payment_method]]`, and only those available for the incident.
2. Python SHALL reject model output that contains any digit, an unknown or unavailable placeholder, a URL, an email, a
   handle, a phone-like number, a forbidden phrase (guarantees, refund promises, fraud stated as established fact,
   claims of submission or acknowledgement, official-status claims), a bank, authority or brand name, text beyond its
   length cap, or text in the wrong script for the language. Rejection is a provider output error (one retry under the
   existing budget, then `502 ai_output_invalid`).
3. THE draft SHALL NOT invent a transaction reference, bank, merchant, date or amount. It SHALL NOT claim that a
   complaint was submitted or acknowledged, SHALL NOT promise a refund and SHALL NOT present itself as a Paytm or
   authority document.
4. A draft SHALL record a digest of the facts used. If facts change later, `GET` SHALL return `stale = true`. The draft
   SHALL NOT be regenerated automatically.
5. Hindi and English drafts SHALL contain identical values (checked by test).
Tasks: 4, 5, 6.

**PI-10 Reference, lifecycle and timeline** (P0)
1. Each incident SHALL get a demo reference `KAV-DEMO-` plus six uppercase hexadecimal characters, unique, with the
   notice that it is not a complaint number.
2. Status values: `guidance_available`, `draft_prepared`, `customer_reviewed`, `customer_reported_external_submission`,
   `closed_by_customer`. Transitions are fixed by `design.md` section 9 and occur only through an application action or
   an explicit customer declaration.
3. `customer_reported_external_submission` SHALL be labelled as customer-reported. THE system SHALL NOT claim an authority
   received, investigated or resolved anything.
4. THE timeline SHALL hold server-clock events (`code`, `at`, `actor`) from the injected clock and SHALL be bounded.
5. A closed incident SHALL be read-only (`409 incident_closed`).
Tasks: 7, 9.

**PI-11 API endpoints and contracts** (P0)
1. Five endpoints: `POST /api/v1/protection/plan` (200), `POST /api/v1/incidents` (201 and `Location`),
   `GET /api/v1/incidents/{incident_id}` (200), `POST /api/v1/incidents/{incident_id}/draft` (200),
   `PATCH /api/v1/incidents/{incident_id}` (200).
2. All errors SHALL use the Phase 1 envelope. New codes: `incident_not_found` (404), `incident_closed` (409),
   `invalid_transition` (409), `draft_limit_reached` (409). Existing codes are reused otherwise.
3. All money SHALL be a decimal string with a currency. Every response SHALL carry `ai_used`, `complaint_submitted: false`
   and `payment_executed: false` in `meta`.
4. The nine existing endpoints, schemas and tests SHALL stay backward compatible. `PATCH` SHALL be added to the CORS
   allowed methods (an additive change).
5. Request bodies SHALL be limited (16 KiB) by the existing body-limit mechanism for every new `POST` and `PATCH` route.
6. All endpoints SHALL be in OpenAPI with the "demo only, nothing is submitted" statement.
Tasks: 1, 9, 10, 11.

**PI-12 Persistence, retention and security** (P0)
1. One new table `incidents` SHALL be created by one reversible Alembic migration `0004`, with a memory and a PostgreSQL
   repository passing one shared contract suite.
2. Retention SHALL follow the existing policy: `expires_at = min(created_at + 24 hours, source_expires_at)`, fixed at
   creation, never extended by an update or a draft. Reads SHALL hide expired incidents. `purge-expired` SHALL
   delete expired incidents.
3. References to an analysis or assessment SHALL be plain identifiers without a foreign key, plus the source expiry. An
   incident SHALL NOT extend the retention of its source and SHALL NOT outlive it. Deleting a source SHALL NOT delete an
   incident.
4. Migration `0004` SHALL enable RLS on `incidents`, revoke all privileges from `PUBLIC`, and from `anon` and
   `authenticated` only if they exist, verify the result and fail closed (as `0003`). It SHALL grant nothing, touch no
   other table and change no default privilege.
5. A database failure SHALL return `503 database_unavailable` with no silent fallback to memory.
6. The migration SHALL be verified only on the disposable local database. The hosted run is the developer's.
Tasks: 7, 8.

**PI-13 Privacy, logging and AI controls** (P0)
1. Logs SHALL contain only identifiers, codes and enumerations (`incident_id`, category, status, draft mode). No amount,
   date, description, reference text or session id SHALL be logged.
2. THE incident SHALL store no raw message, image, OTP, PIN, password, card number, identity document or account number.
3. AI drafts SHALL reuse the existing live admission control, retry budget and `ai_*` error mapping. Mock mode SHALL use
   no live quota.
4. THE notice for AI drafting SHALL state what is sent (enumerated values only) and that it goes to Google in live mode.
Tasks: 5, 6, 9, 12.

**PI-14 Localisation** (P0)
1. Guidance, summaries, labels and template drafts SHALL exist in English and Hindi, selected by `language`
   (`en` default). Codes, enums, amounts, dates and identifiers SHALL be identical in both languages.
2. A test SHALL check key parity, placeholder parity and identical numbers between the two languages, and the same
   forbidden-claim rules in both.
3. Hindi text is a first draft with no native-speaker review. Documentation SHALL say so.
Tasks: 3, 5.

**PI-15 Testing, compatibility and handoff** (P0)
1. Tests SHALL cover the behaviours of `design.md` section 17 and scenarios A to J through the API in mock mode and with
   a failing provider.
2. The incident repository contract suite SHALL run for memory and PostgreSQL (`db`).
3. Phase 1 and Phase 2 tests SHALL keep passing. Amendments SHALL be minimal and listed in `design.md` section 19.
4. THE frontend handoff SHALL describe the screens, navigation, state changes, examples and errors (section 16 of the
   design) and SHALL be drift-tested like the Phase 2 examples.
5. A demonstration script and a live runner SHALL exist. The agent SHALL NOT run live Gemini or touch Supabase. The
   developer runs the live verification.
Tasks: 11, 12, 13, 14, 15.

## 6. Optional P1 enhancements (separate from the MVP)

| Id | Item |
|---|---|
| PI-16.1 | PDF or downloadable complaint summary |
| PI-16.2 | Send the redacted customer description to Gemini (explicit second consent, nonce-delimited, untrusted) |
| PI-16.3 | Store the customer's edited draft text |
| PI-16.4 | Additional languages, voice input, advanced incident history |
| PI-16.5 | Resolve `pending` resources (NPCI dispute, Paytm support) after verification |

## 7. Non-functional requirements

Deterministic plan and assembler; no new dependency; Python 3.11, FastAPI, existing stack only; money is `Decimal` and
decimal strings; the app starts with no credentials and no database; plan latency is a local computation; a draft is
bounded by the existing 45-second AI budget; the code must stay small (no workflow engine, no extra tables).

## 8. Traceability

| Requirement | Priority | Tasks |
|---|---|---|
| PI-01 Entry and ownership | P0 | 1, 7, 9, 10 |
| PI-02 Protection plan | P0 | 3, 10 |
| PI-03 Official resources | P0 | 2, 3 |
| PI-04 Classification | P0 | 3 |
| PI-05 Facts and provenance | P0 | 1, 3, 9 |
| PI-06 Intake and validation | P0 | 1, 9 |
| PI-07 Reported discrepancy | P0 | 3 |
| PI-08 Complaint draft | P0 | 4, 5, 6, 9, 10 |
| PI-09 Draft safety | P0 | 4, 5, 6 |
| PI-10 Lifecycle and timeline | P0 | 7, 9 |
| PI-11 API | P0 | 1, 9, 10, 11 |
| PI-12 Persistence and security | P0 | 7, 8 |
| PI-13 Privacy and AI controls | P0 | 5, 6, 9, 12 |
| PI-14 Localisation | P0 | 3, 5 |
| PI-15 Testing and handoff | P0 | 11, 12, 13, 14, 15 |
| PI-16 Optional | P1 | 16 |

## 9. Definition of done

1. All P0 requirements implemented and covered by tests or a recorded manual check.
2. Scenarios A to J behave as in `design.md` section 18 through the API in mock mode, and J with a failing provider.
3. `uv sync --locked`, `ruff check`, `ruff format --check`, `pytest` pass. `pytest -m db` passes on the disposable local
   database.
4. Migration `0004` upgrades and downgrades locally, with RLS enabled and no client privileges.
5. Phase 1 and 2 behaviour is unchanged apart from the listed amendments.
6. Frontend handoff and examples are complete.
7. One developer-run live verification (Gemini and PostgreSQL) is recorded without accuracy claims.
8. No payment execution, complaint submission, external contact, new dependency or Phase 4 feature exists.
