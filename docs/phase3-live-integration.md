# Phase 3 live integration (Task 15.3, complete)

**Status: passed on the second attempt (15 December 2026 UTC, complaint prompt v2).** The first attempt (complaint
prompt v1) failed at the AI complaint draft with `502 ai_output_invalid`, for a reason that was not recorded. After an
offline investigation, privacy-safe diagnostics and a new complaint prompt v2, the second developer-run attempt
generated a live Gemini draft, stored it in the hosted PostgreSQL database and the stored AI draft survived a
restart. Both runs are kept. This is a synthetic smoke verification of one incident. It measures no accuracy,
reliability or fraud-detection performance.

| | Attempt 1 (v1) | Attempt 2 (v2) |
|---|---|---|
| Report | `phase3_live_results.json` | `phase3_live_v2_results.json` |
| Complaint prompt | v1 | v2 |
| AI draft | **HTTP 502 `ai_output_invalid`**, 6280 ms | **HTTP 200**, 30182 ms, live Gemini, stored |
| Saved draft after the run | template | AI (`ai_live`) |
| Restart check | pass, template persistence only | pass, AI draft persistence verified |
| Overall | failed | **passed** |

Everything below about the first failure's cause is labelled as a confirmed fact, confirmed implementation
behaviour, or a hypothesis.

## 1. The first live attempt (15 December 2026, complaint prompt v1)

Run by the developer. The sanitised report is `backend/artifacts/evaluations/phase3_live_results.json` (git-ignored,
kept unchanged).

| Step | Result |
|---|---|
| Backend | provider `gemini`, execution `live`, persistence `postgres` |
| Incident creation | HTTP 201, 1079 ms |
| Template draft (no Gemini call) | HTTP 200, 2927 ms |
| AI draft (one request, explicit consent) | **HTTP 502 `ai_output_invalid`, 6280 ms**. Runner category `structured_output_validation` |
| Saved incident retrieval | HTTP 200, 875 ms. Status `draft_prepared`, revision 2, draft state `current` |
| Other session | HTTP 404 |
| Restart check (`--verify-restart`) | PASS for the saved incident, temporary state removed |

What this shows and does not show:
- The template draft was generated and persisted, and it survived a restart.
- The saved draft is the **template** draft. The restart check therefore verified template persistence only. It
  says nothing about AI draft persistence.
- **The rejection reason is unknown.** The API returns only `ai_output_invalid`, and at that time no log line
  recorded more than the error code.

## 1a. The second live attempt (15 December 2026 UTC, complaint prompt v2)

Run by the developer with `AI_PROVIDER=gemini`, `PERSISTENCE_MODE=postgres`, `GEMINI_MODEL=gemini-3.1-flash-lite`,
`PROMPT_VERSION=v2`, `COMPLAINT_PROMPT_VERSION=v2`, `AI_MAX_RETRIES=1` (developer-reported settings). The agent read
the sanitised report `backend/artifacts/evaluations/phase3_live_v2_results.json` and only the AI failure events of
`phase3_live_v2_server.log`. Both files are git-ignored.

**What the report shows** (runner version 2, status `complete_pass`, one AI drafting request sent):

| Item | Evidence in the report |
|---|---|
| Provider and mode | `provider: gemini`, `execution_mode: live`, `persistence_mode: postgres` |
| HTTP statuses | `[201, 200, 200, 200, 200, 404]`: create, template draft, AI draft, mark reviewed, retrieve, other session |
| Durations | create 1078 ms, template 2834 ms, **AI draft 30182 ms**, review 1690 ms, retrieve 844 ms |
| Template draft | labelled `template`, `ai_used: false`, no AI allowance used |
| AI draft | `generation.mode: ai`, `execution: live`, provider `gemini`, model `gemini-3.1-flash-lite`, complaint prompt `v2`, consent recorded, exactly one AI operation counted (`used 1, limit 3, remaining 2`) |
| No silent fallback | the AI response is not mock and not template (checked). The saved draft is `ai_live` |
| Amounts | facts: reported `4999.00`, intended `499.00`. Discrepancy `4500.00`, direction `over`, basis `customer_reported`. Draft discrepancy `499.00 / 4999.00 / 4500.00` and the formatted `₹499`, `₹4,999`, `₹4,500` in the copy text |
| Draft validity | current, no unresolved placeholder in the response, no fabricated payment, refund, recovery or submission wording in the model-written fields, nothing submitted, no payment executed |
| Customer review | status `customer_reviewed`, revision 4 |
| Saved incident | equals the last response on all stable fields, durable, valid `IncidentResponse` |
| Session isolation | another session gets `404 incident_not_found` |
| Checks | 26 of 26 passed |
| Restart | after a server restart: 13 of 13 checks passed (revision, status, timeline, draft content and facts digest, AI allowance, expiry, facts and reference unchanged, still durable, not expired, another session still 404). `mutating_requests_made: 0`, so no analysis or draft request was made during the restart check. Temporary state removed |
| Outcomes | `template_generation pass`, `ai_generation pass`, `persisted_draft ai_live`, `template_only_after_ai_failure false`, `ai_draft_persisted true`, `restart_verification pass`, `ai_draft_persistence_after_restart verified`, `overall pass` |

Provenance: the run used a standalone incident (no analysis or assessment), so both amounts were entered by the
customer, and the discrepancy is labelled `customer_reported`. The report does not record the
`intended_amount_provenance` field itself.

**First-attempt timeout, then success.** The backend log has two failure lines for the AI request, and nothing else:
- `gemini.call_failed`: `error_code ai_timeout`, `error_type ServerError`. By the provider's error mapping this is a
  server answer with HTTP 504 or status `DEADLINE_EXCEEDED`. The exact HTTP code is not logged.
- `ai.attempt_failed`: `attempt 1`, `duration_ms 23531`, `error_code ai_timeout`, `task complaint_draft`,
  `prompt_version v2`, `retry_disposition retry`. No `stage`, `field` or `reason`, because it was not a narrative
  rejection.

No further failure line follows, and the request returned 200 after 30182 ms. So the first provider attempt timed out
and the one permitted retry produced a draft that passed every validation step. The log does not record successful
attempts, so the exact number of SDK requests and the latency of the successful attempt are not observable. The
30182 ms also includes the backoff and two database round trips through the pooler, so it must not be read as the
model's latency.

**What this does not show:** that v2 always succeeds, how often the first attempt times out, or anything about
answers for other categories, Hindi live output, or load. Hindi live drafting was not exercised.

## 2. Investigation of the first failure (offline, no live call)

### 2.1 The path and what survives at each step

| Step | Code | What could produce `ai_output_invalid` | Diagnostic that survived before this change |
|---|---|---|---|
| Request to `DraftInput` | `incident_drafting.build_draft_input` | nothing | n/a |
| Prompt rendering | `prompts/loader.render_draft_task` | nothing (labels and placeholder names only) | n/a |
| SDK schema | `ModelDraft` passed as `response_schema` | nothing. Checked locally with the SDK's own `t_schema`: all three keys required, `discrepancy_description` nullable, string limits kept, property order kept | n/a |
| Response extraction | `GeminiProvider._response_text` | `unreadable_response`, `empty_response`, `truncated_response` | the internal `reason` only, never logged |
| Fence removal, JSON | `parse_model_draft` | `draft_not_json`, `draft_not_object` | same |
| Keys | `parse_model_draft` | `draft_unknown_fields`, `draft_missing_fields` | same |
| `ModelDraft` | Pydantic | `draft_schema_invalid:<count>` | same |
| Semantic validation | `validate_model_draft` | `draft_invalid:<code>`, 27 fixed codes | same |
| Retry | `call_with_budget` | retried once for output-invalid | `ai.attempt_failed` with attempt number and `error_code` only |
| Service re-check | `generate_ai_draft` | the same validator again. It is idempotent, so it cannot reject what the provider accepted (tested) | n/a |
| Service | `IncidentService._ai_draft` | maps to the public error | `incident.draft_failed` with `error_code` only |
| HTTP | error handler | 502, `details: null` | `ai_output_invalid` |
| Runner | `classify_error` | maps the code to `structured_output_validation` | that label only |

Every internal reason tag is a fixed string in code, so the tags were safe to log. They simply were not logged.

### 2.2 Confirmed facts
- HTTP 502 `ai_output_invalid` after 6280 ms. Template and restart steps passed. (Report.)
- The SDK schema conversion preserves the required and nullable fields. (Checked locally.)
- The service re-check cannot be the cause for an accepted narrative. (Tested.)

### 2.3 Confirmed implementation behaviour
- Under the default `AI_MAX_RETRIES=1`, an `ai_output_invalid` on the first attempt is always retried once if
  the budget allows (45 s total). The final code was `ai_output_invalid`, so if the developer's backend used the
  default setting, **two provider attempts were made and the last one was rejected as invalid output.** Whether
  the first attempt failed for the same reason is not recorded.
- The 6280 ms includes database round trips through the pooler. The template draft alone took 2927 ms, so the
  provider time, including a 1 to 2 s backoff, was roughly 3 to 4 s. This does not identify the cause.

### 2.4 Hypotheses (not confirmed)
Complaint prompt v1 conflicts with what the validator accepts. In offline simulation the following natural
phrasings, which v1 does not forbid explicitly, are all rejected:

| Phrasing a model may write | Rejection |
|---|---|
| "I am writing **regarding** an incorrect UPI payment." | `sentence_opener_not_approved` (v1 lists "I am writing to" only) |
| "...a payment I **made** on [[incident_date]]." | `past_or_perfect_tense` |
| "I intended to pay [[intended_amount]] but **was charged** [[reported_amount]]..." | `past_or_perfect_tense` |
| "The intended amount **was**..." | `sentence_opener_not_approved` |
| "**I would appreciate** your help." / "**Could you** please..." | `sentence_opener_not_approved` |
| Any em dash, colon or slash | `disallowed_character` |
| `[[difference]]` or `[[intended_amount]]` in `summary` | `placeholder_not_allowed_here` (v1 only says "no placeholders are needed") |
| "...use **Help and Support**." | `proper_noun` |
| "...the excess amount be **returned**." | `past_tense_or_participle` |

v1 also gives no exact discrepancy sentence and no worked example, although the discrepancy sentence naturally
describes a past event, which the validator forbids. The most likely cause is therefore a semantic-validation
rejection of one of these kinds. A response-stage failure (empty or truncated output) is less likely but cannot be
excluded.

### 2.5 Not knowable without another live run
The stage, field and reason of each rejected attempt, and whether both attempts failed for the same reason.

## 3. Changes for the next attempt

### 3.1 Privacy-safe rejection diagnostics
- `ProviderOutputInvalid` carries optional `stage`, `field`, `reason` and `error_count`. Each is checked against a
  fixed allow-list in `app/ai/errors.py`. Anything else becomes `unrecognised` or is dropped.
- `ai.attempt_failed` (one line per failed attempt) now has `attempt`, `duration_ms`, `error_code`, `provider`,
  `task` (`complaint_draft`), `prompt_version`, `retry_disposition` (`retry` or `final`), `stage`, `field`,
  `reason` and `error_count`.
- `incident.draft_failed` (one line per failed request) adds `prompt_version`, `stage`, `field` and `reason` of the
  final error.
- Never logged: model text, rejected words, unknown key names, Pydantic input values, amounts, descriptions,
  session ids, prompts, keys or exception messages. Tested at INFO and DEBUG.
- The public error envelope is unchanged (`details: null`).

### 3.2 Complaint prompt v2 (`backend/app/ai/prompts/complaint/v2/`)
v1 is unchanged and stays the default. v2 states exact field names and nullable behaviour, an exact discrepancy
sentence (English and Hindi), when to use `null`, which placeholders each field may use, the exact list of
approved sentence openings and some forbidden ones, the tense rule with the words to avoid, punctuation, the
category-gated words, and eight worked examples across five categories and all three draft kinds in English and
Hindi. Every example and both fixed sentences are checked by a test against the real schema and validator, and
every word and opening the prompt names as allowed or forbidden is checked against the validator too.

### 3.3 Validator
Unchanged in its accept and reject behaviour, with one tightening: contact details spelled out in words ("name at
example dot com") were accepted and are now rejected (`contact_detail_words`). Rejected phrasings that look
harmless (section 2.4) were not relaxed. v2 tells the model to avoid them instead.

### 3.4 Temperature
Not changed. `GEMINI_TEMPERATURE` is global, so it would also change analysis. For Gemini 3 models Google
recommends leaving temperature at its default, and later Flash models ignore it.

### 3.5 Runner
- `--expected-complaint-prompt v1|v2` (default `v1`). The version is observable only in a successful AI draft.
- The report has an `outcomes` section: `template_generation`, `ai_generation`, `persisted_draft` (`ai_live`,
  `ai_mock`, `template` or none), `template_only_after_ai_failure`, `ai_draft_persisted`,
  `restart_verification`, `ai_draft_persistence_after_restart` and `overall`. A restart check of a template-only
  incident never counts as AI draft persistence, and `overall` is `pass` only when the AI draft was generated,
  persisted and survived the restart.
- The report says the rejection reason is only in the backend logs. The runner does not claim to know it.

## 4. Reproduction commands (developer-run)

The successful run used these commands with the `v2` file names. To repeat it, use **fresh** file names (`v3` below):
the runner refuses an existing report or state file, so the two recorded runs can never be overwritten. From
`backend/`, with your `.env` holding the live Gemini (`GEMINI_MODEL=gemini-3.1-flash-lite`) and Supabase settings.
Each repeat is a paid Gemini call and writes synthetic rows to the hosted database (they expire after 24 hours).

```bash
# 1. Start the backend in live mode with complaint prompt v2, keeping its JSON log lines
AI_PROVIDER=gemini PERSISTENCE_MODE=postgres PROMPT_VERSION=v2 COMPLAINT_PROMPT_VERSION=v2 \
  uv run uvicorn app.main:create_app --factory 2>&1 | tee artifacts/evaluations/phase3_live_v3_server.log

# 2. In another terminal: dry run, then the one live run
uv run python -m scripts.verify_live_incident_journey --expected-complaint-prompt v2 \
  --output artifacts/evaluations/phase3_live_v3_results.json \
  --state-file artifacts/evaluations/.phase3_live_v3_session.json
uv run python -m scripts.verify_live_incident_journey --live --expected-complaint-prompt v2 \
  --output artifacts/evaluations/phase3_live_v3_results.json \
  --state-file artifacts/evaluations/.phase3_live_v3_session.json

# 3. The rejection diagnostics, if the AI draft failed
grep -E '"event": "(ai.attempt_failed|incident.draft_failed)"' artifacts/evaluations/phase3_live_v3_server.log

# 4. Stop the backend (Ctrl+C), start it again with the same settings, then verify the restart
AI_PROVIDER=gemini PERSISTENCE_MODE=postgres PROMPT_VERSION=v2 COMPLAINT_PROMPT_VERSION=v2 \
  uv run uvicorn app.main:create_app --factory 2>&1 | tee -a artifacts/evaluations/phase3_live_v3_server.log
uv run python -m scripts.verify_live_incident_journey --verify-restart \
  --output artifacts/evaluations/phase3_live_v3_results.json \
  --state-file artifacts/evaluations/.phase3_live_v3_session.json
```

The log file holds only allow-listed fields and stays under the git-ignored `artifacts/` folder. Do not commit it.

**Expected on success:** the live run prints `PASS`, `AI generation: pass, saved draft: ai_live`. The restart prints
`AI draft persistence after restart: VERIFIED` and `overall: PASS`.

**Expected diagnostics on a rejected attempt** (one line per attempt, values illustrative):

```json
{"event": "ai.attempt_failed", "attempt": 1, "duration_ms": 1480, "error_code": "ai_output_invalid", "provider": "gemini", "task": "complaint_draft", "prompt_version": "v2", "retry_disposition": "retry", "stage": "semantic_validation", "field": "summary", "reason": "sentence_opener_not_approved"}
{"event": "ai.attempt_failed", "attempt": 2, "duration_ms": 1390, "error_code": "ai_output_invalid", "provider": "gemini", "task": "complaint_draft", "prompt_version": "v2", "retry_disposition": "final", "stage": "semantic_validation", "field": "discrepancy_description", "reason": "past_or_perfect_tense"}
{"event": "incident.draft_failed", "draft_mode": "ai", "provider": "gemini", "prompt_version": "v2", "error_code": "ai_output_invalid", "stage": "semantic_validation", "field": "discrepancy_description", "reason": "past_or_perfect_tense"}
```

Record the two `reason` values, the fields and the `prompt_version` with the result. Do not run the live command
again in a loop: one request per attempt keeps cost and evidence clear.

## 5. If a later attempt fails

1. Read the `stage`, `field` and `reason` of both attempts.
2. `semantic_validation` with the same reason twice: the prompt still conflicts with that rule. Write a minimal
   reproduction offline, decide whether the rule is too strict for harmless language (relax narrowly, keep the
   safety property) or the prompt is unclear (new prompt version v3). Do not edit v2.
3. `response` stage (`empty_response`, `truncated_response`): a model or output-token problem, not wording.
4. `structure` or `json_parse`: the model ignored the schema. Unusual with `response_schema`.
5. If natural-language narrative stays unreliable, consider the bounded alternative in section 6.

## 6. Future alternative (report only, not implemented)

A **bounded narrative plan**: the model would return choices such as `summary_intent`, `discrepancy_intent`,
`requested_action` and `tone` from small enums, and Python would render approved English and Hindi sentences.

| | Free sentences (now) | Bounded plan |
|---|---|---|
| Reliability | depends on the model following many wording rules | high: a choice from an enum is easy to validate |
| Safety | strong, but a strict validator rejects some harmless text | stronger: every sentence is pre-approved |
| Hindi quality | model-written, unreviewed | written once and reviewable |
| What the AI adds | wording that fits the case | only a selection among fixed sentences |

It would make drafts reliable but would reduce the AI contribution to picking between pre-written sentences, which
is close to the existing template mode. That is a product decision. It is worth it only if v2 also fails for
reasons the prompt cannot fix.

## 7. Limitations
- One successful live run of one synthetic English incident. Not a reliability measurement. Hindi live drafting,
  other categories and concurrent use were not exercised live.
- The first provider attempt timed out after 23.5 seconds. How often that happens is unknown.
- The first failure's reason (v1) is unknown and cannot be recovered.
- The validator's Hindi rules are machine-authored and unreviewed.
- A narrative that passes every check can still read slightly oddly. It is a draft for the customer to review.
- The runner cannot see the rejection reason. Only the backend log has it.


## 8. Recommended live configuration (hackathon MVP)

`AI_PROVIDER=gemini`, `PERSISTENCE_MODE=postgres`, `GEMINI_MODEL=gemini-3.1-flash-lite`, `PROMPT_VERSION=v2`,
`COMPLAINT_PROMPT_VERSION=v2`, `AI_MAX_RETRIES=1`. The code defaults stay `mock`, `memory`, `v1` and `v1`, so the app
starts without credentials and the mock examples are unchanged. Both complaint prompts stay selectable. Retry and
timeout settings were not changed after this single run.

## 9. Performance observations (not benchmarks)

| Observation | Value |
|---|---|
| AI complaint draft request | 30182 ms, including one timed-out attempt |
| First provider attempt | timed out after 23531 ms (attempt timeout 25 s) |
| Template draft request | 2834 ms (no AI: database round trips only) |
| Incident creation | 1078 ms |
| Retrieve, review | 844 ms, 1690 ms |

The template and creation times suggest that most non-AI latency is network time to the hosted database through the
Session Pooler. Live admission control (rate and concurrency limits) is in-process only and is not a spending cap.

Recommended future measurements (not implemented): AI draft latency over repeated runs with first-attempt timeout
rate; the share of database time per request; latency from the deployment region to Supabase; the effect of
`AI_ATTEMPT_TIMEOUT_SECONDS` and `AI_REQUEST_TIMEOUT_SECONDS` on success rate and wait time; concurrent drafting
behaviour under the in-process limits; Hindi live drafting acceptance rate.
