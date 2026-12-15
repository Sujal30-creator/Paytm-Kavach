# Protect and Resolve API: frontend integration guide (Phase 3)

Everything the Next.js app needs to build the incident screens **without reading the backend source**.
Five endpoints are added to the nine of Phases 1 and 2 (fourteen operations in total). The backend
runs offline in **mock mode** with no Gemini key and no Supabase project. All data is synthetic.

> **Demo only.** Kavach does not submit complaints, contact banks, companies or authorities, verify
> anyone, start investigations, execute payments or move money. Every incident response says so in
> `meta` (`demo_only: true`, `complaint_submitted: false`, `payment_executed: false`).

Related guides: [`frontend-handoff.md`](frontend-handoff.md) (Phase 1 and the overview),
[`payment-api-integration.md`](payment-api-integration.md) (Phase 2). Hosted setup:
[`database-setup.md`](database-setup.md).

Contents: 1 Run it · 2 Headers and session · 3 Rules for money, language and privacy · 4 Endpoints ·
5 The seven screens · 6 Lifecycle · 7 UI states and errors · 8 Retry rules · 9 What the UI must never say ·
10 Generation modes · 11 TypeScript · 12 curl · 13 Example files

---

## 1. Run the backend locally

From `backend/`:

```bash
cp .env.example .env            # defaults are already mock + memory
uv run uvicorn app.main:create_app --factory --reload
```

Mock AI and memory storage are the defaults (`AI_PROVIDER=mock`, `PERSISTENCE_MODE=memory`). Records
live in the server process, so **restarting the server deletes every incident**. With
`PERSISTENCE_MODE=postgres` incidents survive a restart. The response shapes are identical.
`COMPLAINT_PROMPT_VERSION=v1` and `INCIDENT_MAX_AI_DRAFTS=3` are the defaults.

A scripted tour of the whole journey (English or Hindi, mock mode only, loopback only):

```bash
uv run python -m scripts.demo_incident_journey --language en
uv run python -m scripts.demo_incident_journey --language hi
```

## 2. Headers and session

| Item | Value |
|---|---|
| Base URL | `http://127.0.0.1:8000` (set `NEXT_PUBLIC_API_BASE_URL`). Paths below start with `/api/v1` |
| `X-Demo-Session-Id` | **Required on all five endpoints.** A lowercase UUID the browser generates once (`crypto.randomUUID()`) and keeps in `sessionStorage` |
| `Content-Type` | `application/json` on `POST` and `PATCH` |
| `X-Request-ID` | Optional. The response always carries one, and the same value is in `error.request_id` |
| CORS | The origin must be in `CORS_ORIGINS`. Allowed methods: `GET`, `POST`, `PATCH`, `OPTIONS`. `Location`, `Retry-After` and `X-Request-ID` are readable from the browser |

**Use one session id for everything.** The same `X-Demo-Session-Id` that you used for
`/analysis/*` and `/payments/*` (Phases 1 and 2) must be sent to `/protection/plan` and
`/incidents*`. An analysis or assessment from another session is `404 analysis_not_found` or
`404 assessment_not_found`. An incident from another session is `404 incident_not_found`, with a body
identical to a missing incident. The session id is never stored in plain form by the server and is
not a login: anyone who has it can read that session's records. Do not log it.

## 3. Rules for money, language and privacy

* **Money is a string** at the API boundary: `"4999.00"`, never a JSON number. Requests accept `"4999"`
  or `"4999.00"` (at most two decimals, greater than zero) and return two decimals. Compare and format
  with a decimal library or as strings. Never use `Number` arithmetic for amounts. Currency is always `INR`.
* **The server owns every number.** The discrepancy (`plan.discrepancy.difference`) is computed on the
  server from what the customer reported. Never calculate it in the browser.
* **Language.** `language` is `"en"` or `"hi"` on the plan request, the incident facts and the draft
  request. Plan and draft wording follow it. Amounts and meaning are identical in both. The Hindi text
  is machine-authored and has **not had independent human review**: label it as a draft and plan a review
  before any public release.
* **Redaction.** The optional `facts.description` (at most 500 characters by default) is normalised and
  redacted on the server (OTP, PIN, CVV, card and account numbers, payment handles). If anything was removed,
  `warnings` contains `"sensitive_value_removed"` (and `"description_truncated"` when it was cut). Show the
  returned (redacted) text, never your own copy. The description is **never sent to an AI model and is not
  part of any generated draft**.
* **Never** ask the customer to type an OTP, PIN, CVV or password. `shared_info_types` records only *what
  kind* of information was shared, never the value.
* **Secrets.** The browser never holds a Gemini key, a Supabase credential or a database URL, and never
  talks to Supabase. Everything goes through this API.

---

## 4. Endpoints

All five return the standard error envelope on failure (section 7). `incident_id` is a UUID.

### 4.1 `POST /api/v1/protection/plan`  (stateless guidance)

* **Call it** on screens 1 and 2, as soon as you know a little (even `{}`), and whenever the answers change.
  It stores nothing and never calls AI, so it is cheap and safe to repeat.
* **Do not call it** to save an incident, and do not treat its output as a decision about a payment.
* **Success:** `200` with a `ProtectionPlan`. **Side effects:** none.

Request (`PlanRequest`, every field optional, unknown fields rejected with `422`):

| Field | Type | Notes |
|---|---|---|
| `payment_status` | `"not_made"` \| `"made_by_customer"` \| `"made_without_customer_authorisation"` \| `"unknown"` | default `unknown`. Only the customer's own statement may set a made status |
| `sensitive_info_shared` | `"yes"` \| `"no"` \| `"unsure"` | default `unsure` |
| `shared_info_types` | `("otp"\|"upi_pin"\|"card_details"\|"password"\|"other")[]` | at most 5, unique, only with `sensitive_info_shared: "yes"` |
| `reported_problems` | `("unrecognised_transaction"\|"wrong_amount"\|"wrong_recipient"\|"duplicate_payment"\|"impersonation"\|"suspicious_request")[]` | at most 6, unique |
| `primary_category` | `IncidentCategory` or `null` | the customer's own choice, if any |
| `reported_amount`, `intended_amount` | decimal string or `null` | `reported_amount` needs a made payment |
| `payment_method` | `"upi"` `"card"` `"net_banking"` `"wallet"` `"cash_or_other"` `"unknown"` | default `unknown` |
| `incident_date` | `YYYY-MM-DD` or `null` | not in the future (the India Standard Time calendar date), within 366 days |
| `analysis_id`, `assessment_id` | UUID or `null` | must belong to this session. An assessment needs its analysis, and must belong to it |
| `language` | `"en"` \| `"hi"` | default `en` |
| `description` | string or `null` | accepted and ignored by the plan (it is never echoed) |

Validation that returns `422 validation_error` (with `details.fields[]` locations): a reported amount when
the payment was not made or is unknown; `wrong_amount`, `wrong_recipient` or `duplicate_payment` without
`made_by_customer`; `unrecognised_transaction` without `made_without_customer_authorisation`; shared types
without `yes`; `assessment_id` without `analysis_id`; a future or older-than-366-days date; a number where a
decimal string is required.

Response (abridged, see `docs/examples/incidents/api/plan_unpaid_linked.json`):

```json
{
  "language": "en",
  "classification": { "primary_category": "other", "primary_source": "suggested", "suggested_primary": "other",
    "other_reason": "no_rule_matched", "additional_concerns": [], "concerns": [],
    "observations": [{ "code": "significant_overpayment", "applies_to": "proposed_payment_only" }], "complete": true },
  "situation": { "key": "not_made_with_proposal", "headline": "You have not paid yet.",
    "summary": "The payment screen shows ₹4,999. The amount on record for this request is ₹499. Please check the amount and the recipient before you go ahead.", "note": null },
  "discrepancy": null,
  "context": { "analysis_available": true, "assessment_available": true,
    "proposed_amount": { "amount": "4999.00", "currency": "INR", "provenance": "proposed_payment" },
    "prefilled_intended_amount": { "amount": "499.00", "currency": "INR", "provenance": "prefilled_from_assessment", "source": "grounded_text" } },
  "actions": [{ "code": "do_not_pay_until_checked", "priority": "immediate", "basis": "general_practice", "text": "...", "resource_ids": [] }],
  "resources": [],
  "needs_more_information": [],
  "next_steps": ["create_incident"],
  "limitations": [{ "code": "demo_no_complaint_submitted", "text": "This is a demo. No complaint has been submitted..." }],
  "meta": { "guidance_version": "...", "resources_version": "...", "schema_version": "1", "ai_used": false, "language": "en", "translation_note": null }
}
```

Notes: `actions` are ordered (immediate first). `basis: "official_guidance"` actions cite `resource_ids` that appear
in `resources` (only fully verified entries are ever returned, with `url`, `phone`, `scope`, `limitations`).
`needs_more_information` lists what to ask next. `next_steps` may contain `provide_more_information`,
`create_incident` and `prepare_complaint_draft`. A proposed payment appears only as `context.proposed_amount` and
`observations`. It never produces a discrepancy or a loss. `meta.translation_note` is set for Hindi.

### 4.2 `POST /api/v1/incidents`  (create)

* **Call it** once, on screen 3, after the customer reviews their answers and ticks the confirmation box.
* **Do not call it** to preview (use the plan), and do not call it again after a timeout without checking
  first (section 8): it is not idempotent.
* **Success:** `201` with an `IncidentResponse` and `Location: /api/v1/incidents/{incident_id}`.
* **Side effects:** stores one incident (status `guidance_available`, revision 1). No AI call. Nothing is
  submitted anywhere.

Request (`CreateIncidentRequest`): all `PlanRequest` fields plus:

| Field | Required | Notes |
|---|---|---|
| `primary_category` | **yes** | `sensitive_information_shared`, `unauthorised_transaction`, `incorrect_recipient`, `duplicate_payment`, `incorrect_amount`, `impersonation`, `suspicious_payment_request` or `other` |
| `payment_status` | **yes** | as above |
| `sensitive_info_shared` | **yes** | as above |
| `customer_confirmed` | **yes** | must be the JSON boolean `true`. A string such as `"yes"` is rejected |

```json
{ "primary_category": "incorrect_amount", "payment_status": "made_by_customer", "sensitive_info_shared": "no",
  "reported_amount": "4999.00", "intended_amount": "499.00", "payment_method": "upi",
  "incident_date": "2026-12-14", "reported_problems": ["wrong_amount"], "language": "en",
  "customer_confirmed": true }
```

Extra rules: a linked incident (`analysis_id`, `assessment_id`) is validated on the server, and the client's
view of the source is never trusted. `404 analysis_not_found` or `404 assessment_not_found` for a missing,
expired or another session's record, and `422` if the assessment belongs to a different analysis. The incident
**expires no later than its source** and otherwise 24 hours after creation (`expires_at`).

Response `IncidentResponse` (also returned by `GET`, `draft` and `PATCH`):

| Field | Meaning |
|---|---|
| `incident_id`, `demo_reference` | `demo_reference` (`KVC-DEMO-XXXXXXXX`) is a **display label for the demo**. It is not a complaint number and cannot be used to fetch the incident |
| `status` | `guidance_available`, `draft_prepared`, `customer_reviewed`, `customer_reported_external_submission`, `closed_by_customer` |
| `revision` | increases with every accepted change |
| `facts` | the confirmed facts (description already redacted). `intended_amount_provenance` says where the intended amount came from: `customer_entered`, `prefilled_from_analysis` (an unverified reading of a message or screenshot) or `prefilled_from_assessment` |
| `plan` | the same `ProtectionPlan` as section 4.1, recomputed on every change. `plan.discrepancy` is `{difference, direction: "over"\|"under"\|"equal", basis: "customer_reported", currency}` or `null` |
| `draft_state` | `none`, `current` or `stale`. **Show `draft` only when it is `current`** |
| `draft` | a `DraftView` or `null` (always `null` when stale) |
| `stale_draft_notice` | text to show when `draft_state` is `stale` |
| `ai_drafts` | `{ used, limit, remaining }` AI draft operations (template drafts are not counted) |
| `external_submission` | `null`, or `{ channel, reported_at, reported_by: "customer", verified: false, note }` |
| `timeline` | `{ code, at, actor: "system"\|"customer", channel, mode }[]`, oldest first. `at` is the server clock |
| `source` | `{ source_state: "not_linked"\|"available"\|"removed_early", source_available, source_expires_at }` |
| `warnings` | for example `["sensitive_value_removed"]`. Only on the response to the request that produced them |
| `created_at`, `updated_at`, `expires_at` | server times |
| `meta` | `{ request_id, persistence: "ephemeral"\|"durable", demo_only: true, notice, complaint_submitted: false, payment_executed: false }` |

### 4.3 `GET /api/v1/incidents/{incident_id}`  (read)

* **Call it** on screens 4 and 7, after a page reload or restart, and **whenever you are unsure what the
  server did** (section 8).
* **Do not call it** in a tight loop. There is nothing to poll: the server never changes an incident on its
  own.
* **Success:** `200` `IncidentResponse`. **Side effects:** none. It never regenerates a plan or a draft and never
  calls AI. Failure: `404 incident_not_found` (missing, **expired** or another session's, all identical).

### 4.4 `POST /api/v1/incidents/{incident_id}/draft`  (complaint draft)

* **Call it** only when the customer presses a button on screen 5. Never automatically, never on page load.
* **Success:** `200` `IncidentResponse` with `draft_state: "current"`. Status moves to `draft_prepared`
  (an incident already marked `customer_reported_external_submission` keeps that status).
* **Side effects:** replaces the stored draft and adds a `draft_generated` timeline event. `ai` mode also uses
  one of the incident's AI draft operations.

| Field | Type | Notes |
|---|---|---|
| `mode` | `"template"` \| `"ai"` | default `template` |
| `language` | `"en"` \| `"hi"` | default `en` |
| `consent_external_ai` | boolean | **must be the JSON `true` when `mode` is `"ai"`**. Show a consent notice first, and send `true` only after the customer agrees |

* `template`: deterministic wording, no AI, no consent, no allowance used. Always available while the incident
  is open.
* `ai`: the narrative sentences come from the AI provider and are validated strictly. The provider receives
  only the language, the incident category, the kind of draft and the names of the placeholders. It receives
  **no amounts, dates, names, descriptions or identifiers**. Kavach inserts every fact itself. At most
  `ai_drafts.limit` (default 3) AI operations per incident: the next request is `409 draft_limit_reached`
  *before* any provider call. A provider failure still counts as a used operation (cost protection), except a
  server misconfiguration. There is **no automatic fallback**: if AI fails the customer chooses
  "use a template draft" and you send `mode: "template"`.
* The `draft` (`DraftView`): `language`, `draft_kind` (`payment_complaint`, `request_enquiry`,
  `incident_summary`), `subject`, `summary`, `confirmed_details[]` (`code`, `label`, `value`, `amount`,
  `currency`, `provenance`, `provenance_note`), `discrepancy` (or `null`), `requested_assistance`,
  `evidence_checklist[]`, `missing_information[]` and `missing_information_text[]`, `copy_text` (plain text, safe to
  copy), `review_notice`, `generation_notice`, `limitations[]`, `generation`, `facts_digest`, `generated_at`.
* `generation` tells the truth about how the wording was made: `{ mode, execution, ai_used, provider, model,
  prompt_version, template_version, consent_external_ai }`. See section 10.
* Failures: `404`, `409 incident_closed`, `409 invalid_transition`, `409 draft_limit_reached`,
  `422 validation_error` (missing consent), `413`, and the AI errors `429`, `502`, `503`, `504` (section 7).
  After any failure the incident, its plan and any earlier draft are **unchanged**.

### 4.5 `PATCH /api/v1/incidents/{incident_id}`  (change)

* **Success:** `200` `IncidentResponse`. The body is one of four actions, chosen by `action`. Extra fields are
  rejected. The client can never send a timestamp, a status or a timeline: the server sets them.
* **Never calls AI.**

| `action` | Body | Allowed from | Effect |
|---|---|---|---|
| `update_facts` | `{ "action": "update_facts", "customer_confirmed": true, "facts": { ...the COMPLETE set... } }` | `guidance_available`, `draft_prepared`, `customer_reviewed` | **Replaces** all facts (it is not a partial merge: send every field again). Recomputes the plan. If the facts a draft depends on changed, the draft becomes `stale` and the status returns to `guidance_available` |
| `mark_reviewed` | `{ "action": "mark_reviewed" }` | `draft_prepared` with a **current** draft | status `customer_reviewed`. The customer is declaring that *they* reviewed the draft |
| `report_external_submission` | `{ "action": "report_external_submission", "channel": "bank" }` | `guidance_available`, `draft_prepared`, `customer_reviewed` | status `customer_reported_external_submission`. `channel` is `bank`, `payment_app`, `cybercrime_portal`, `police`, `rbi_complaint_portal` or `other`. Records what the customer says they did. **Kavach does not verify it** |
| `close` | `{ "action": "close" }` | any status except closed | status `closed_by_customer`. Still readable until it expires |

Only changing a fact the draft depends on (category or concerns, payment status, sharing answers, problems,
amounts and their provenance, payment method, date, or the draft's language) makes the draft stale. Changing only
the description does not. Editing is limited to 40 revisions (`409 invalid_transition`,
`details.reason: "revision_limit_reached"`), and `close` still works after that.

---

## 5. The seven screens

```mermaid
flowchart TD
    A[Phase 2 result: warning or review needed] -->|"Entry 1: carry analysis_id + assessment_id"| S1
    B[Home or help: I need help with a payment] -->|"Entry 2: standalone"| S1
    S1["1 What happened?<br/>POST /protection/plan"] --> S2["2 Have you already paid?<br/>POST /protection/plan"]
    S2 -->|"nothing paid, nothing shared"| P[Show plan only<br/>no incident needed]
    S2 -->|"paid, shared, or wants a record"| S3["3 Confirm the facts<br/>POST /incidents (201)"]
    S3 --> S4["4 Incident overview and plan<br/>GET /incidents/{id}"]
    S4 --> S5["5 Complaint draft<br/>POST /incidents/{id}/draft"]
    S5 -->|"AI error: keep plan, offer template"| S5
    S5 --> S6["6 Review and copy<br/>PATCH mark_reviewed / report_external_submission"]
    S6 -->|"facts change: PATCH update_facts, draft stale"| S5
    S6 --> S7["7 Timeline and closure<br/>GET + PATCH close"]
```

| # | Screen | Calls | What the client does |
|---|---|---|---|
| 1 | **Protection guidance**: what happened? | `POST /protection/plan` with what is known (`reported_problems`, optional `analysis_id` and `assessment_id`) | Shows the situation, `actions` and `resources`. Reads `classification.primary_category` as a *suggestion* and `context.prefilled_intended_amount` as a labelled prefill. Nothing is stored |
| 2 | **Incident reporting**: have you already paid? shared anything? | `POST /protection/plan` again with `payment_status`, `sensitive_info_shared`, `shared_info_types` | The tailored plan appears at once. **A proposed payment never turns into "paid".** `payment_status` becomes `made_*` only when the customer says so. Ask for amounts only if they paid |
| 3 | **Customer confirmation of facts** | none while editing. Then `POST /incidents` | Shows every value with its source label (`customer_entered` or the unverified prefill). The customer must tick "These details are correct" (`customer_confirmed: true`). Keep `incident_id` from the response |
| 4 | **Incident overview** | `GET /incidents/{id}` | Renders `plan.actions` grouped by `priority`, `resources` (show `scope` and `limitations`), `discrepancy`, `needs_more_information` and `status`. Show the `basis` label so the customer can tell official guidance from general practice |
| 5 | **Complaint generation and preview** | `POST /incidents/{id}/draft` | Template button, and an AI button behind a consent notice. Shows a loading state. Shows `generation` (template, mock or live), then the preview of `subject`, `summary`, `confirmed_details`, `discrepancy`, `requested_assistance`, `evidence_checklist` and `missing_information_text` |
| 6 | **Customer review and external submission** | `PATCH mark_reviewed`, `PATCH report_external_submission` | "Copy" uses `copy_text`. The customer sends it themselves, outside Kavach. Afterwards they may record where, which is shown as *reported by you, not verified*. Edits to the text are not saved on the server |
| 7 | **Timeline and closure** | `GET /incidents/{id}`, `PATCH close` | Shows `demo_reference` with its notice, the `timeline`, `status` labels and `expires_at`. Closing keeps the page readable |

**Entry path 1: from a Phase 2 assessment.** The customer was warned about a payment and has *not* paid. Send
`analysis_id` and `assessment_id` (the same session) to the plan. You will see `situation.key:
"not_made_with_proposal"`, the amounts as a note about the **proposed** payment, and no loss. Only if the customer
later says they did pay do you create the incident with `payment_status: "made_by_customer"` and their
`reported_amount`. The intended amount can be offered from `context.prefilled_intended_amount` with its label, and
the customer submits it. The linked incident then ends no later than the assessment.

**Entry path 2: standalone.** Nothing from Phase 1 or 2 is needed. Omit `analysis_id` and `assessment_id`.
`source.source_state` is `not_linked`.

Navigation rules: the plan is available from screen 1 without waiting for AI. After a reload, call
`GET /incidents/{id}` with the stored `incident_id`. A `404 incident_not_found` means the incident expired (or is not
this session's): start again from screen 1.

---

## 6. Lifecycle

```mermaid
stateDiagram-v2
    [*] --> guidance_available: POST /incidents
    guidance_available --> draft_prepared: draft (template or ai)
    draft_prepared --> customer_reviewed: mark_reviewed (current draft)
    customer_reviewed --> draft_prepared: draft again
    draft_prepared --> guidance_available: update_facts made the draft stale
    customer_reviewed --> guidance_available: update_facts made the draft stale
    guidance_available --> customer_reported_external_submission: report_external_submission
    draft_prepared --> customer_reported_external_submission: report_external_submission
    customer_reviewed --> customer_reported_external_submission: report_external_submission
    customer_reported_external_submission --> customer_reported_external_submission: draft again (status kept)
    guidance_available --> closed_by_customer: close
    draft_prepared --> closed_by_customer: close
    customer_reviewed --> closed_by_customer: close
    customer_reported_external_submission --> closed_by_customer: close
    closed_by_customer --> [*]: expires_at
```

An incident is deleted from view at `expires_at` (24 hours after creation, or earlier when its source ends).
There is no other deletion. The timeline never says that an authority received, investigated or resolved anything:
the only external event is `external_submission_reported`, which is the customer's own statement.

**Staleness in the UI.** `draft_state` has three values. `none`: show the "Prepare a draft" buttons. `current`:
show the draft. `stale`: **do not show any draft text**. Show `stale_draft_notice` and the buttons again, because the
facts changed after the draft was made. Nothing regenerates a draft automatically. A stale draft cannot be marked
reviewed (`409 invalid_transition`).

**A draft finishing after the facts changed.** If the customer edits facts while an AI draft is being made, the
server discards the finished draft and answers `409 invalid_transition` with `details.reason:
"facts_changed_during_generation"`. Tell the customer their details changed and offer to prepare a new draft. The AI
operation stays counted, and the server does not call the provider again by itself.

---

## 7. UI states and errors

### 7.1 Error envelope

```json
{ "error": { "code": "incident_not_found", "message": "No incident was found with this identifier.",
             "details": null, "request_id": "0123456789abcdef" } }
```

Branch on `error.code`, never on `message`. `details.fields[]` (validation) holds `location` and `reason`.
`details.reason` is set on `invalid_transition`. `details.limit` is set on `draft_limit_reached`.

| Status | `error.code` | When | What to show |
|---|---|---|---|
| 404 | `incident_not_found` | missing, expired or another session's | "This incident is no longer available." Offer to start again. Expired and foreign look the same on purpose |
| 404 | `analysis_not_found`, `assessment_not_found` | a referenced source is missing, expired or another session's | "The earlier check is no longer available." Offer the standalone path |
| 409 | `incident_closed` | any change to a closed incident | Show it read-only |
| 409 | `invalid_transition` | action not allowed now, a stale draft reviewed, the revision limit, or facts changed during generation | Re-`GET`, then show the buttons that are valid in the returned `status`. `details.reason` is for logs, not for customers |
| 409 | `draft_limit_reached` | AI allowance used up | "AI drafts used up. You can still prepare a template draft." |
| 413 | `payload_too_large` | JSON body over 16 KiB | A bug: do not send long values |
| 422 | `invalid_session` | header missing or not a UUID | Fix the client. Not a customer error |
| 422 | `validation_error` | any invalid field, `customer_confirmed` not `true`, missing consent, unknown field, a date out of range | Show field messages from `details.fields[]` |
| 429 | `rate_limit_exceeded`, `ai_rate_limited` | live AI drafting only | "Please try again shortly." Honour `Retry-After` |
| 502 | `ai_output_invalid`, `ai_provider_error` | the AI answer was unusable | Keep the plan visible. Offer "Use a template draft" or "Try AI again" (it uses another operation) |
| 503 | `ai_provider_unavailable`, `ai_provider_misconfigured`, `ai_input_rejected`* | AI drafting only | same as above |
| 503 | `database_unavailable`, `service_busy` | storage down, or too many writes or live requests | "Please try again." `Retry-After` is set |
| 504 | `ai_timeout` | AI drafting only | same as the 502 row |

\* `ai_input_rejected` is `422`. The fixed message texts and example bodies are in
`docs/examples/errors/illustrative/`.

### 7.2 States

| State | What the UI does |
|---|---|
| **Loading** | Plan and `GET`: a short skeleton. **AI drafts can take several seconds** (a live analysis took about 6 s, and a draft is similar). Disable the button, show progress, and let the request run for up to about 60 seconds. Template drafts and the plan are fast |
| **Empty** | `needs_more_information` non-empty: show the questions it names (`payment_status`, `sensitive_info_shared`, `reported_amount`, `intended_amount`, `incident_date`, `payment_method`) and still show the general steps. No draft yet: `draft_state: "none"` |
| **Expired record** | `404 incident_not_found` on `GET`, `PATCH` or `draft`: clear the stored id and explain it ended. The same for a linked source |
| **Session mismatch** | `404`, identical to expired. Never tell the user "this belongs to someone else" |
| **Missing consent** | The AI button stays disabled until the notice is accepted. If a `422` comes back anyway, show the notice again |
| **AI failure** | The plan, facts and any earlier draft are still there. Offer the template. Do not retry AI automatically |
| **AI allowance exhausted** | `ai_drafts.remaining == 0` or `409 draft_limit_reached`: hide the AI button, keep the template button |
| **Stale draft** | See section 6 |
| **Invalid transition** | Re-fetch and re-render the buttons from `status` |
| **Closed incident** | Read-only page. Hide every action. Keep "Copy" if the draft was current |
| **Storage failure** | `503 database_unavailable`: tell the customer nothing was lost *as far as they can see*, and reload via `GET` before offering a retry |
| **Rate limit** | `Retry-After` seconds, then let the customer press the button again |
| **Customer-reported external submission** | Show `external_submission` as "You told us you sent this to *channel* on *date*. Kavach has not checked this." |
| **Redaction warning** | `warnings` contains `sensitive_value_removed`: "We removed what looked like a private number or code from your note." |
| **Source removed early** | `source.source_state: "removed_early"`: the earlier analysis or assessment is no longer stored (for example the demo server's memory filled up). The incident still works. Show a small note, and do not offer to re-link |
| **Hindi** | Send `language: "hi"` on the plan, on the facts and on each draft request. The incident `language` and the draft `language` can differ. Use a font with Devanagari support. Keep amounts as the server returns them (`₹4,999`) |

---

## 8. Retry rules

Only repeat a request automatically when it is **safe**:

| Request | Automatic retry? |
|---|---|
| `GET` anything | Yes, with a short back-off |
| `POST /protection/plan` | Yes (stateless) |
| `POST /incidents` | **No.** A retry after a timeout can create a second incident |
| `PATCH` (any action) | **No.** After an unknown outcome, `GET` first and compare `revision` and `status` |
| `POST .../draft` with `mode: "template"` | **No.** It would add another timeline event. Ask the customer to press again after a `GET` |
| `POST .../draft` with `mode: "ai"` | **Never.** Every admitted request uses one of the incident's AI operations |

**When you cannot tell whether a request succeeded** (network error, timeout, tab closed, a `503`): do not send it
again. Call `GET /incidents/{id}` and compare `revision`, `status`, `draft_state`, `ai_drafts.used` and the last
timeline event with what you expected. If it applied, continue. If it did not, show the result and let the
customer decide. For `POST /incidents`, if you still hold no `incident_id`, tell the customer that the incident may
exist and that starting again could create a second one: there is no list endpoint in this phase.

Server-side facts that make a retry *safe to offer*: a `429`, and a `503 service_busy` or `ai_*` error on a draft,
leave the incident unchanged (except that an admitted AI operation may count, see `ai_drafts.used`). `Retry-After`
says when to try.

---

## 9. What the UI must never say

The backend is a demonstration. Never write copy that implies any of this:

| Never imply | Say instead (suggested copy) |
|---|---|
| Kavach made or executed a payment | "Kavach never moves money. This is a demonstration." |
| Kavach submitted a complaint | "This is a draft for you to review. Nothing has been sent to anyone." |
| A merchant or recipient was verified (by Paytm or anyone) | "This matches a synthetic demo directory entry. Kavach cannot confirm who the recipient is." |
| A refund started or is guaranteed | "Kavach cannot say whether any money will be returned." |
| An investigation is under way, or someone is acting | "Nothing has been reported by Kavach. You can contact your bank or app using the steps shown." |
| `demo_reference` is a complaint number | "Demo reference (for this demo only): KVC-DEMO-XXXXXXXX. It is not a complaint number." |
| A proposed payment is a loss | "You have not paid yet" (`situation.key: not_made_with_proposal`) |
| A recorded external submission is confirmed | "You told us you sent this to your bank. Kavach has not checked this." |
| The AI wrote the facts | "The introductory wording may come from AI. Kavach added every fact from your answers." |
| The Hindi was professionally reviewed | "Hindi text is a first draft and may need review." |

Prefer the `situation`, `generation_notice`, `review_notice` and `limitations` strings the API returns. They
already follow these rules. Do not add words like *safe*, *verified*, *guaranteed*, *scam* or *stolen*.

---

## 10. Generation modes

`draft.generation` has three truthful forms. Show a small label so the customer knows which one they have:

| `generation.execution` | `mode` | `ai_used` | Meaning | Label suggestion |
|---|---|---|---|---|
| `template` | `template` | `false` | Fixed Kavach wording. No AI at all | "Kavach template" |
| `mock` | `ai` | `true` | The offline mock generator (development and demos). No external AI | "Demo generator (offline)" |
| `live` | `ai` | `true` | A real model (`provider: "gemini"`, `model`, `prompt_version`). It received only the language, the category, the draft kind and placeholder names. `consent_external_ai` is `true` | "AI-assisted wording" |

The three carry the same facts and the same numbers. They differ only in a few sentences of wording. A mock draft
must never be presented as live, and live must never be presented as template. `generation_notice` is the sentence to
show next to it. In mock mode a customer-facing AI consent notice still makes sense for the demo, but the server
makes no external request.

**Consent notice to show before an AI draft** (requirement PI-13.4; the server's `generation_notice` repeats it after
generation). Suggested copy, Hindi machine-authored and unreviewed:
- English: "To suggest the introductory wording, Kavach sends only the language, the type of concern and the kind of
  draft to Google's Gemini service. Your amounts, dates, names and description are not sent. Kavach adds every fact
  itself. Continue?"
- Hindi: "प्रारंभिक शब्दावली सुझाने के लिए Kavach केवल भाषा, चिंता का प्रकार और मसौदे का प्रकार Google की Gemini सेवा
  को भेजता है। आपकी राशि, तारीख, नाम और विवरण नहीं भेजे जाते। हर तथ्य Kavach स्वयं जोड़ता है। जारी रखें?"

---

## 11. TypeScript

Copy these types. They match the implemented schemas. Money is `string`.

```ts
export type Language = "en" | "hi";
export type Money = string; // "4999.00", never a number
export type PaymentStatus = "not_made" | "made_by_customer" | "made_without_customer_authorisation" | "unknown";
export type SensitiveSharing = "yes" | "no" | "unsure";
export type SharedInfoType = "otp" | "upi_pin" | "card_details" | "password" | "other";
export type CustomerProblem = "unrecognised_transaction" | "wrong_amount" | "wrong_recipient"
  | "duplicate_payment" | "impersonation" | "suspicious_request";
export type PaymentMethod = "upi" | "card" | "net_banking" | "wallet" | "cash_or_other" | "unknown";
export type IncidentCategory = "sensitive_information_shared" | "unauthorised_transaction" | "incorrect_recipient"
  | "duplicate_payment" | "incorrect_amount" | "impersonation" | "suspicious_payment_request" | "other";
export type IncidentStatus = "guidance_available" | "draft_prepared" | "customer_reviewed"
  | "customer_reported_external_submission" | "closed_by_customer";
export type Provenance = "customer_entered" | "prefilled_from_analysis" | "prefilled_from_assessment" | "proposed_payment";
export type NeedsInfo = "payment_status" | "sensitive_info_shared" | "reported_amount" | "intended_amount"
  | "incident_date" | "payment_method";
export type ExternalChannel = "bank" | "payment_app" | "cybercrime_portal" | "police" | "rbi_complaint_portal" | "other";

export interface CustomerFacts {
  primary_category?: IncidentCategory | null;
  payment_status?: PaymentStatus;
  sensitive_info_shared?: SensitiveSharing;
  shared_info_types?: SharedInfoType[];
  reported_problems?: CustomerProblem[];
  reported_amount?: Money | null;
  intended_amount?: Money | null;
  currency?: "INR";
  payment_method?: PaymentMethod;
  incident_date?: string | null; // YYYY-MM-DD
  description?: string | null;   // optional, redacted by the server, never sent to AI
  analysis_id?: string | null;
  assessment_id?: string | null;
  language?: Language;
}
export type PlanRequest = CustomerFacts;
export interface CreateIncidentRequest extends CustomerFacts {
  primary_category: IncidentCategory;
  payment_status: PaymentStatus;
  sensitive_info_shared: SensitiveSharing;
  customer_confirmed: true;
}
export type PatchRequest =
  | { action: "update_facts"; customer_confirmed: true; facts: CustomerFacts } // the COMPLETE set
  | { action: "mark_reviewed" }
  | { action: "report_external_submission"; channel: ExternalChannel }
  | { action: "close" };
export interface DraftRequest {
  mode?: "template" | "ai";
  language?: Language;
  consent_external_ai?: boolean; // must be true when mode is "ai"
}

export interface ActionView { code: string; priority: "immediate" | "follow_up";
  basis: "official_guidance" | "general_practice"; text: string; resource_ids: string[]; }
export interface ResourceView { id: string; organisation: string; kind: string; title: string;
  url: string | null; phone: string | null; scope: string; limitations: string;
  verification: "verified"; source_url: string; last_checked: string; }
export interface Discrepancy { difference: Money; direction: "over" | "under" | "equal";
  basis: "customer_reported"; currency: "INR"; }
export interface Concern { category: IncidentCategory; reason_code: string;
  basis: "customer_reported" | "rule_inferred_from_customer_facts" | "rule_inferred_from_analysis"; }
export interface ProtectionPlan {
  language: Language;
  classification: { primary_category: IncidentCategory;
    primary_source: "customer_selected" | "customer_accepted_suggestion" | "suggested";
    suggested_primary: IncidentCategory; other_reason: "insufficient_information" | "no_rule_matched" | null;
    additional_concerns: Concern[]; concerns: Concern[];
    observations: { code: string; applies_to: "proposed_payment_only" }[]; complete: boolean };
  situation: { key: string; headline: string; summary: string; note: string | null };
  discrepancy: Discrepancy | null;
  context: { analysis_available: boolean; assessment_available: boolean; financial_intent: string | null;
    message_category: string | null; urgency_present: boolean;
    prefilled_intended_amount: { amount: Money; currency: "INR"; provenance: Provenance; source: string | null } | null;
    proposed_amount: { amount: Money; currency: "INR"; provenance: Provenance; source: string | null } | null;
    assessment_outcome: string | null; assessment_signals: string[]; recipient_signal: string | null };
  actions: ActionView[];
  resources: ResourceView[];
  needs_more_information: NeedsInfo[];
  next_steps: ("provide_more_information" | "create_incident" | "prepare_complaint_draft")[];
  limitations: { code: string; text: string }[];
  meta: { guidance_version: string; resources_version: string; schema_version: string; ai_used: false;
    language: Language; translation_note: string | null };
}

export interface DraftView {
  language: Language;
  draft_kind: "payment_complaint" | "request_enquiry" | "incident_summary";
  subject: string; summary: string;
  confirmed_details: { code: string; label: string; value: string; amount: Money | null;
    currency: "INR" | null; provenance: Provenance | null; provenance_note: string | null }[];
  discrepancy: { intended_amount: Money; reported_amount: Money; difference: Money;
    direction: "over" | "under"; currency: "INR"; basis: "customer_reported";
    direction_text: string; text: string } | null;
  requested_assistance: string;
  evidence_checklist: string[];
  missing_information: NeedsInfo[]; missing_information_text: string[];
  copy_text: string; review_notice: string; generation_notice: string;
  limitations: { code: string; text: string }[];
  generation: { mode: "template" | "ai"; execution: "template" | "mock" | "live"; ai_used: boolean;
    provider: string | null; model: string | null; prompt_version: string | null;
    template_version: string | null; consent_external_ai: boolean };
  facts_digest: string; generated_at: string;
}

export interface IncidentResponse {
  incident_id: string; demo_reference: string; status: IncidentStatus; revision: number; language: Language;
  facts: CustomerFacts; intended_amount_provenance: Provenance | null;
  plan: ProtectionPlan;
  draft_state: "none" | "current" | "stale"; draft: DraftView | null; stale_draft_notice: string | null;
  ai_drafts: { used: number; limit: number; remaining: number };
  external_submission: { channel: string; reported_at: string; reported_by: "customer"; verified: false; note: string } | null;
  timeline: { code: "incident_created" | "facts_updated" | "draft_generated" | "draft_reviewed"
    | "external_submission_reported" | "incident_closed"; at: string; actor: "system" | "customer";
    channel: string | null; mode: "ai" | "template" | null }[];
  source: { source_state: "not_linked" | "available" | "removed_early"; source_available: boolean; source_expires_at: string | null };
  warnings: string[];
  created_at: string; updated_at: string; expires_at: string;
  meta: { request_id: string; persistence: "ephemeral" | "durable"; schema_version: string; demo_only: true;
    notice: string; complaint_submitted: false; payment_executed: false };
}

export interface ApiErrorBody { error: { code: string; message: string; details: unknown; request_id: string } }
```

### 11.1 A small client

```ts
const BASE = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://127.0.0.1:8000";
const API = `${BASE}/api/v1`;

export class ApiError extends Error {
  constructor(public status: number, public body: ApiErrorBody, public retryAfter: number | null) {
    super(body.error.code);
  }
}

// ONE id for Phases 1, 2 and 3. Created once, kept in sessionStorage. Never log it.
export function sessionId(): string {
  let id = sessionStorage.getItem("kavach-session");
  if (!id) { id = crypto.randomUUID(); sessionStorage.setItem("kavach-session", id); }
  return id;
}

async function call<T>(method: string, path: string, body?: unknown): Promise<{ data: T; headers: Headers }> {
  const response = await fetch(`${API}${path}`, {
    method,
    headers: { "X-Demo-Session-Id": sessionId(), ...(body !== undefined ? { "Content-Type": "application/json" } : {}) },
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  const data = await response.json();
  if (!response.ok) {
    const retry = response.headers.get("Retry-After");
    throw new ApiError(response.status, data, retry ? Number(retry) : null);
  }
  return { data: data as T, headers: response.headers };
}

export const incidents = {
  plan: (req: PlanRequest) => call<ProtectionPlan>("POST", "/protection/plan", req).then((r) => r.data),
  create: async (req: CreateIncidentRequest) => {
    const { data, headers } = await call<IncidentResponse>("POST", "/incidents", req);
    return { incident: data, location: headers.get("Location") };
  },
  get: (id: string) => call<IncidentResponse>("GET", `/incidents/${id}`).then((r) => r.data),
  patch: (id: string, req: PatchRequest) => call<IncidentResponse>("PATCH", `/incidents/${id}`, req).then((r) => r.data),
  draft: (id: string, req: DraftRequest) => call<IncidentResponse>("POST", `/incidents/${id}/draft`, req).then((r) => r.data),
};
```

### 11.2 Usage

```ts
// Screen 2: guidance for an unpaid proposed payment (entry path 1). Nothing is stored.
const plan = await incidents.plan({
  analysis_id, assessment_id, payment_status: "not_made", sensitive_info_shared: "no", language: "en",
});

// Screen 3: the customer says they paid 4999 instead of 499 and ticks the box. Money stays a string.
const { incident } = await incidents.create({
  primary_category: "incorrect_amount", payment_status: "made_by_customer", sensitive_info_shared: "no",
  reported_amount: "4999.00", intended_amount: "499.00", payment_method: "upi",
  reported_problems: ["wrong_amount"], language: "en", customer_confirmed: true,
});
console.log(incident.plan.discrepancy?.difference); // "4500.00", computed by the server

// Screen 4: after a reload
const saved = await incidents.get(incident.incident_id);

// Screen 5: template draft (no consent, no AI), then an AI draft with explicit consent
await incidents.draft(incident.incident_id, { mode: "template", language: "en" });
try {
  await incidents.draft(incident.incident_id, { mode: "ai", language: "hi", consent_external_ai: true });
} catch (e) {
  if (e instanceof ApiError && e.body.error.code.startsWith("ai_")) { /* keep the plan, offer the template */ }
  // never retry the AI call automatically (section 8)
}

// Edit facts (send the COMPLETE set): a stale draft comes back as draft_state "stale" and draft null
const edited = await incidents.patch(incident.incident_id, {
  action: "update_facts", customer_confirmed: true, facts: { ...saved.facts, reported_amount: "5999.00" },
});
if (edited.draft_state === "stale") { /* show edited.stale_draft_notice, no draft text */ }

await incidents.draft(incident.incident_id, { mode: "template", language: "en" }); // explicit new draft
await incidents.patch(incident.incident_id, { action: "mark_reviewed" });
await incidents.patch(incident.incident_id, { action: "report_external_submission", channel: "bank" });
await incidents.patch(incident.incident_id, { action: "close" });
```

## 12. curl

```bash
S=$(python3 -c 'import uuid;print(uuid.uuid4())'); B=http://127.0.0.1:8000/api/v1
curl -s $B/protection/plan -H "X-Demo-Session-Id: $S" -H 'content-type: application/json' \
  -d '{"payment_status":"not_made","sensitive_info_shared":"no"}'
curl -si $B/incidents -H "X-Demo-Session-Id: $S" -H 'content-type: application/json' -d '{
  "primary_category":"incorrect_amount","payment_status":"made_by_customer","sensitive_info_shared":"no",
  "reported_amount":"4999.00","intended_amount":"499.00","reported_problems":["wrong_amount"],"customer_confirmed":true}'
curl -s $B/incidents/<incident_id>/draft -H "X-Demo-Session-Id: $S" -H 'content-type: application/json' \
  -d '{"mode":"ai","language":"hi","consent_external_ai":true}'
```

## 13. Example files

* **API captures (request and response, status, location):** `docs/examples/incidents/api/*.json`. Twenty-one
  files, generated from a running mock backend by `uv run python scripts/generate_handoff_docs.py --base-url
  http://127.0.0.1:8000 --incidents` with fixed identifiers (`00000000-0000-4000-8000-00000000000N`), a fixed
  request id, the demo reference `KVC-DEMO-ABCDEFGH` and timestamps that keep their order
  (`2026-12-15T10:00:00Z`, `10:01`, ...). A test regenerates them and fails if one drifted.
* **Response bodies and request bodies** (validated against the schemas): `docs/examples/incidents/*.json`
  (`plan_*`, `draft_*`, `incident_*`, `request_*`, `create_request_*`).

| API capture | Shows |
|---|---|
| `plan_unpaid_linked` | proposed 4999 for a 499 request, nothing paid, no loss |
| `plan_sensitive_information_hindi` | Hindi guidance, sensitive information possibly shared |
| `plan_missing_information` | nothing known yet, questions to ask |
| `create_standalone_incorrect_amount` | customer reports paying 4999 for 499, difference `4500.00`, `201` and `Location` |
| `create_linked_unpaid_request` | an incident linked to a Phase 2 assessment, nothing paid |
| `get_incident` | read back, nothing regenerated |
| `draft_template_english` | template draft, `execution: template`, allowance unchanged |
| `draft_ai_with_consent`, `draft_ai_hindi_with_consent` | AI mode with consent (mock provider), English and Hindi |
| `patch_update_facts_makes_draft_stale`, `get_incident_with_stale_draft` | `draft_state: stale`, `draft: null` |
| `draft_regenerated_template` | explicit new draft for the changed facts (`5500.00`) |
| `patch_mark_reviewed` | status `customer_reviewed` |
| `patch_report_external_submission` | customer-reported, `verified: false` |
| `patch_close` | status `closed_by_customer` |
| `error_other_session` | identical 404 |
| `error_closed_incident` | `409 incident_closed` |
| `error_draft_limit_reached` | `409 draft_limit_reached` |
| `error_missing_consent` | `422 validation_error` |
| `error_invalid_transition` | `409 invalid_transition` |
| `error_unknown_field` | `422 validation_error` |

The AI error shapes (`ai_provider_unavailable`, `ai_output_invalid`, `ai_timeout`, `ai_rate_limited`) are the
same envelope as Phase 1. See `docs/examples/errors/illustrative/`.

**Known limits for the UI team:** this is a synthetic demonstration, there is no list-incidents endpoint, edits to
the draft text are not stored, the Hindi is a machine-authored first draft, official resource entries other than
the four verified ones are never returned, and restarting a memory-mode server deletes every incident.
