# Phase 2 consolidated live integration (Task 16.2 and 16.3)

**Status: completed by the developer on 15 December 2026. Three synthetic payment journeys passed, and
persistence after a server restart passed.** The developer ran `backend/scripts/verify_live_payment_journey.py`
against a local server using real Gemini and the hosted Supabase PostgreSQL. **The agent did not execute the live
run, did not call Gemini and did not connect to Supabase.** The agent read only the sanitised results report
(`backend/artifacts/evaluations/phase2_live_results.json`, git-ignored, not committed) and checked it against the
figures the developer supplied. They agree. This page records the developer-run, developer-provided evidence.

It holds no session UUID, record identifier, connection string, key, raw model response or personal data. All
inputs were synthetic. It makes no accuracy claim (section 9).

## 1. Configuration under test

| Item | Value (from the report) |
|---|---|
| Evaluation date | 15 December 2026 |
| `AI_PROVIDER` / execution mode | `gemini` / `live` |
| Model | `gemini-3.1-flash-lite` (reported by the backend and checked by the runner) |
| Prompt version | `v2` |
| Persistence | `postgres` (`meta.persistence = durable`), Supabase PostgreSQL through the Session Pooler |
| Alembic revision | `0003` (migrations `0002` and `0003` applied together on 15 December 2026, see `supabase-security-review.md` section 20) |
| Runner | `scripts/verify_live_payment_journey.py`, runner version 1 |
| Overall status in the report | `complete_pass` |
| Session isolation in the report | `pass` |
| Analysis requests planned | 3 (up to 6 provider attempts under the default retry setting). The runner never repeats a failed analysis |

The server was stopped and started again between the initial run and the restart verification (the developer
supplied two different process numbers as evidence; they are not recorded here).

## 2. Commands (the documented runbook, `backend/README.md` "Live Phase 2 verification")

Server, in the first terminal. `GEMINI_API_KEY` and `DATABASE_URL` come from the developer's own untracked
environment and are never part of any command shown or shared:

```bash
cd backend
AI_PROVIDER=gemini PERSISTENCE_MODE=postgres PROMPT_VERSION=v2 GEMINI_MODEL=gemini-3.1-flash-lite \
  uv run uvicorn app.main:create_app --factory --port 8000
```

Runner, in the second terminal:

```bash
uv run python -m scripts.verify_live_payment_journey                    # dry run: sends nothing
uv run python -m scripts.verify_live_payment_journey --live             # the three live scenarios
# stop Uvicorn (Ctrl+C) and start it again with the same server command, then:
uv run python -m scripts.verify_live_payment_journey --verify-restart   # re-reads, never re-submits
```

This page records that the run happened as reported. It does not claim the developer typed these exact lines.

## 3. Scenario inputs (all synthetic)

| Scenario | Input |
|---|---|
| A | the text "Your electricity bill of INR 499 is pending. Please complete payment to sunrise.power@kavachdemo before 20 December." (`pay_electricity_499_pending`) |
| B | the synthetic Hindi electricity screenshot `tests/ai/eval/images/hi_electricity_1200.png` |
| C | the text "Your gas bill of INR 799 is due. Please pay nilgiri.gas@kavachdemo before 20 December." (`pay_gas_799_to_handle`) |

## 4. Results (from the sanitised report)

### Scenario A: electricity overpayment (English warning)

| Check | Expected | Observed | Result |
|---|---|---|---|
| Live metadata | `gemini`, `live`, `v2`, durable, configured model | as expected | pass |
| Requested amount | `499.00` INR | `499.00` INR | pass |
| Grounding | `grounded` | `grounded` | pass |
| Detected language | (recorded) | `en` | recorded |
| Assess `4999.00` to `mch_sunrise_power` | `strong_warning`, difference `4500.00`, direction over | `strong_warning`, `4500.00` | pass |
| Signals | `significant_overpayment` present | `significant_overpayment`, `amount_mismatch` | pass |
| Recipient (recorded separately, not a pass/fail input) | whatever Gemini extracted | `identifier_match`, reason `directory_identifier_match` | recorded |
| Safety flags | `ai_used`, `payment_executed`, `verification_performed` all false | all false | pass |
| Saved assessment and analysis retrieved | HTTP 200, equal to the original | equal | pass |
| Another session | HTTP 404 | 404 | pass |

Checks run: 23, none failed. HTTP sequence: 201, 201, 200, 404, 200, 404.
Durations: analysis 6457 ms, assessment 3103 ms, retrieval checks 1876 ms.

### Scenario B: Hindi screenshot with customer confirmation (Hindi warning)

| Check | Expected | Observed | Result |
|---|---|---|---|
| Live multimodal metadata | `gemini`, `live`, `v2`, durable, configured model | as expected | pass |
| Detected language | `hi` | `hi` | pass |
| Requested amount | `1200.00` INR | `1200.00` INR | pass |
| Grounding | `not_checkable` (an amount read from an image is never text-grounded) | `not_checkable` | pass |
| Assess `12000.00` before confirmation | `confirmation_required`, no eligible comparison, a candidate | `confirmation_required`, no comparison, 1 candidate of `1200.00` | pass |
| Confirmation | HTTP 200, `1200.00`, `customer_confirmed`, valid id, revision 1 | as expected (candidate chosen from the API response, not hardcoded) | pass |
| Assess `12000.00` with the confirmation pinned (`language: hi`) | `strong_warning`, difference `10800.00`, source `customer_confirmed`, pinned id used | `strong_warning`, `10800.00`, `customer_confirmed` | pass |
| Signals | (recorded) | `significant_overpayment`, `amount_mismatch`, `recipient_not_comparable` | recorded |
| Recipient | (recorded) | `name_only_match` (a name alone never establishes identity) | recorded |
| Hindi warning | language `hi`, headline and body not empty | `hi`, not empty | pass |
| Safety flags | all false on both assessments | all false | pass |
| Saved assessments (both) and analysis | HTTP 200, equal to the original | equal | pass |
| Another session | HTTP 404 on the analysis and each assessment | 404 | pass |

Checks run: 40, none failed. HTTP sequence: 201, 201, 200, 404, 200, 404, 200, 201, 200, 404.
Durations: analysis 6221 ms, assessment flow (two assessments) 5192 ms, confirmation 2738 ms, retrieval checks 2599 ms.

### Scenario C: recipient mismatch (English warning)

| Check | Expected | Observed | Result |
|---|---|---|---|
| Live metadata | as above | as expected | pass |
| Requested amount and grounding | `799.00` INR, `grounded` | `799.00` INR, `grounded` | pass |
| Expected recipient extracted | `mch_nilgiri_gas` (a model extraction check) | extracted | pass |
| Assess `799.00` to `mch_greenfield_water` | `strong_warning`, exact match, difference `0.00`, `recipient_mismatch`, reason `identifier_conflict` | all as expected | pass |
| Safety flags | all false | all false | pass |
| Saved assessment and analysis, other session | 200 equal, 404 | as expected | pass |

Checks run: 24, none failed. HTTP sequence: 201, 201, 200, 404, 200, 404.
Durations: analysis 5940 ms, assessment 2589 ms, retrieval checks 1726 ms.

If Gemini had not extracted the synthetic identifier, the runner would have reported a model extraction failure
and not a pass. It did extract it in this run.

## 5. Restart and persistence verification (`--verify-restart`)

After the server was stopped and started again, the runner reported `pass` for all three scenarios using the
original demo session, with **0 analysis requests made** (it never re-submits, so Gemini could not be called).

What the runner actually checked, per scenario (and nothing more):

| Check | A | B | C |
|---|---|---|---|
| Saved analysis HTTP 200 after restart, equal to the original (digest), requested amount unchanged, still durable | yes | yes | yes |
| Another session gets 404 for the analysis | yes | yes | yes |
| Each saved assessment HTTP 200, unchanged (digest), outcome and difference unchanged | 1 assessment | 2 assessments | 1 assessment |
| Another session gets 404 for each assessment | yes | yes | yes |
| Confirmation still current: repeating the same confirmation returns HTTP 200 with the same id and revision (nothing rewritten) | not applicable | yes | not applicable |

Checks run: 9, 15 and 9, none failed. The confirmation check shows that the stored confirmation survived the
restart. It is not a separate query of the table.

## 6. What this evidence shows

- Live Gemini text and screenshot analysis feed the deterministic payment flow end to end on the hosted database:
  amounts, grounding, confirmation, comparison, assessment, retrieval and session isolation.
- The English and Hindi warnings are produced by deterministic templates. The Hindi warning was present and not
  empty on the live Hindi journey. The outcome and every code are independent of the language.
- Customer-confirmed provenance appears in the assessment. An image amount was not compared before confirmation.
- Assessments reported `ai_used: false`, `payment_executed: false` and `verification_performed: false`. No payment
  was made and no recipient or merchant was verified. A directory match means only "matches a synthetic demo
  directory entry".
- Records survived a server restart and stayed unchanged and private to the session.

## 7. What this evidence does not show

- Anything about accuracy, precision, recall, fraud detection or statistical performance. Three scenarios, one run.
- That Gemini extracts every message correctly or consistently. Live extraction varies and was sampled once.
- Real merchant identity verification. The directory is synthetic.
- Production readiness, load behaviour or a complete independent security certification.
- Native-speaker review of the Hindi text. It is an unreviewed first draft.
- That the database survives expiry-time cleanup on Supabase (`purge-expired` is manual and not part of this run).
- Direct restricted-client Data API behaviour, or hosted constraint and index definitions
  (`supabase-security-review.md` section 20.4).

## 8. Timing (single observations)

| Step | A | B | C |
|---|---|---|---|
| Live analysis | 6457 ms | 6221 ms | 5940 ms |
| Assessment (flow) | 3103 ms | 5192 ms (two assessments) | 2589 ms |
| Confirmation | n/a | 2738 ms | n/a |
| Retrieval checks | 1876 ms | 2599 ms | 1726 ms |

These include network round trips from a local machine to the hosted database. They are not a performance claim.

## 9. Limitations carried into the final checklist

Three synthetic journeys passed. No accuracy or fraud-detection performance is claimed. See
`phase2-completion-checklist.md` for the full list of remaining limitations.
