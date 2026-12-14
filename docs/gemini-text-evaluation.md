# Gemini text analysis: live smoke evaluation (Milestone 1.5)

Decision record for Task 20.2. It records observed results only. All inputs were synthetic.

## Result

**10 out of 10 live smoke tests passed** (0 failed, 0 skipped).

These ten cases are a smoke test of the integration. They are **not** an accuracy benchmark, and no accuracy or error rate can be derived from them.

## Approved configuration

| Item | Value |
|---|---|
| Provider | Gemini (Google Gen AI SDK, `google-genai` 3.9.0) |
| Model identifier | `gemini-3.1-flash-lite` |
| Prompt version | `v2` (recommended for live use) |
| Persistence | memory |
| Date | 13 December 2026 |

- The model is chosen through the `GEMINI_MODEL` environment variable. No model identifier is hardcoded in application code.
- Prompt `v1` is preserved unchanged for reproducibility. The default stays `v1` so the mock fixtures and the published examples keep working. Use `PROMPT_VERSION=v2` for live Gemini.
- No credential, key or other setting appears in this document.

## How it was run

Run manually by the developer from `backend/`:

```bash
PROMPT_VERSION=v2 uv run pytest -m live_ai -v --tb=short --durations=10
```

Header printed by the run: `live evaluation: provider=gemini prompt_version=v2 model=gemini-3.1-flash-lite`

Environment: Python 3.11.17, pytest 9.2.0, macOS.

## Counts

| Measure | Count |
|---|---|
| Tests collected | 849 |
| Live tests selected and run | 10 |
| Passed | 10 |
| Failed | 0 |
| Skipped | 0 |
| Deselected (offline suite, not run in this command) | 839 |

## The ten scenarios

Durations are those reported by pytest for each test.

| # | Test | Scenario | What the test asserts | Result | Duration |
|---|---|---|---|---|---|
| 1 | `test_english_electricity_bill` | English bill with a separate payment instruction and a future deadline | status `completed`; language `en`; intent `payment_request`; requested amount 499.00 INR; grounding `grounded`; no ambiguity | PASSED | 2.84 s |
| 2 | `test_hindi_payment_request` | Hindi (Devanagari) bill with `₹ 1,200` | language `hi`; intent `payment_request`; requested 1200.00; `grounded` | PASSED | 2.32 s |
| 3 | `test_hinglish_payment_request` | Hinglish bill with a threat | language `hinglish` or `hi`; intent `payment_request`; requested 750.00 | PASSED | 2.34 s |
| 4 | `test_multiple_amounts_with_a_clear_requested_amount` | Total, already-paid and remaining amount | all of 1500.00, 1000.00 and 500.00 extracted; requested 500.00; no ambiguity | PASSED | 4.28 s |
| 5 | `test_competing_requested_amounts_are_ambiguous` | "either 500 or 1000" | both amounts extracted; requested amount `null`; ambiguity true | PASSED | 2.26 s |
| 6 | `test_vague_financial_message_has_no_requested_amount` | Vague transfer request | no requested amount and no amounts; missing information stated; intent in an allowed set | PASSED | 2.19 s |
| 7 | `test_unrelated_message_is_not_treated_as_a_payment_request` | Lunch invitation | intent `not_financial` or `cannot_determine`; no amounts | PASSED | 3.62 s |
| 8 | `test_meaningless_input_is_insufficient_not_invented` | Random characters | no amounts invented; status `insufficient_input` or `completed` | PASSED | 2.01 s |
| 9 | `test_amount_written_only_in_words_stays_unverified` | "five hundred rupees" | if a requested amount is returned it is 500.00 and `not_checkable` | PASSED | 2.20 s |
| 10 | `test_the_saved_analysis_can_be_retrieved` | `POST` then `GET` at `Location` | `GET` returns 200 and the same result | PASSED | 2.43 s |

Every test that creates an analysis also checks these invariants: the response validates against the public schema; `meta.provider` is `gemini`, the execution mode is `live`, external processing is `true` and `verification_performed` is `false`; `meta.model` equals the configured model; amounts are two-decimal strings; a requested amount is only `grounded` or `not_checkable`; an ambiguous amount has no requested amount; evidence quotes are found in the input; and the explanation and next steps contain no safety or verification claim.

## Timing

Calculated from the ten durations above.

| Metric | Value |
|---|---|
| Mean test duration | 2.65 s (26.49 s / 10) |
| Median test duration | 2.33 s |
| Minimum | 2.01 s (test 8, meaningless input) |
| Maximum | 4.28 s (test 4, several amounts) |
| Population standard deviation | 0.70 s |
| Sum of the ten test durations | 26.49 s |
| Total suite execution time | 26.91 s |
| Time outside the ten tests (collection, setup, teardown) | 0.42 s |

**What these numbers are.** They are pytest durations. Each includes the whole in-process request: input normalisation, building the prompt, the HTTPS call to Gemini, structured-output validation, deterministic post-processing, and saving to memory. They are **not** isolated provider network latency, which was not measured separately. They come from one run on one machine and network, so they show no variance between runs. Test 10 makes two requests (`POST` then `GET`), but only the `POST` calls Gemini.

## Languages evaluated

- English: seven scenarios (tests 1, 4, 5, 6, 7, 9 and 10).
- Hindi in Devanagari: one scenario (test 2).
- Hinglish: one scenario (test 3).
- One non-linguistic input (test 8).

## Capabilities demonstrated

Observed through the assertions above:
- Financial intent classification for payment requests, vague requests and unrelated messages.
- Language detection for English, Hindi and Hinglish.
- Extraction of several amounts, with a clear requested amount among them (test 4).
- Competing requested amounts reported as ambiguous with no chosen amount (test 5).
- No invented amounts for vague, unrelated and meaningless input (tests 6, 7, 8).
- Retrieval of a saved Gemini analysis through the public API (test 10).

## Monetary grounding behaviour

- Requested amounts that appear as numbers in the message were `grounded` by the deterministic Python check (tests 1 to 4), including `₹ 1,200` and Devanagari text.
- Ambiguous amounts produced no requested amount (test 5).
- The invariants forbid an ungrounded amount from becoming a requested amount, and forbid a requested amount alongside ambiguity.
- Test 9 is conditional by design: if Gemini returns a requested amount for the words-only message it must be 500.00 and `not_checkable`. The test also passes if Gemini returns no requested amount, so a pass does not show which of the two happened.
- Ungrounded-amount demotion, duplicate handling and the other deterministic rules are verified by the offline suite with simulated model outputs. They were not provoked live.

## Structured output compatibility

- All ten requests returned HTTP 201 and validated against the public response schema, so the provider returned JSON that the wire schema accepted.
- The provider schema marks every property as required (nullable fields stay nullable). Gemini accepted it in this run.
- The number of retries used in this run was not recorded, so first-attempt success is not established.

## The original v1 electricity-bill failure and the changes since

The first live attempt (default prompt `v1`, before the changes below) created the analysis with HTTP 201 but returned `requested_amount = None` for the English electricity bill. The model's structured output was not captured at that time, so **the cause was never directly observed**.

Offline investigation found several candidate explanations, none confirmed as the live cause:
- The `requested` and `total_due` role definitions in `v1` overlap for a bill amount that the message also asks the reader to pay.
- The converted provider schema did not mark `amounts` as required, so a model could omit it.
- Two identical requested entries produced `requested_amount = None` with ambiguity true.
- `4,99` was parsed as 499 (a precision defect found during the review).

Engineering changes made afterwards:
1. **Revised financial role definitions** in prompt `v2`, with explicit precedence rules and generalised English, Hindi and Hinglish examples.
2. **Required provider schema properties**, plus rejection of a response that omits `amounts`.
3. **Duplicate monetary amount handling.** Repeated extractions of one mention are collapsed. Separate mentions of the same amount (for example two obligations of INR 500) are preserved and reported as ambiguous. Amounts are never added together.
4. **Strict digit grouping.** A comma is a thousands separator only in valid Western or Indian grouping.
5. **Trailing punctuation handling** in returned amount values.
6. **Improved live test diagnostics**: a privacy-conscious amount summary in failures, and a header recording the evaluated provider, prompt version and model.

**These changes were made together and `v2` was evaluated with all of them in place.** This evaluation does not show that prompt `v2` alone caused the improvement. No isolated comparison of `v1` and `v2` on the final code was run, and none is claimed.

## Known limitations

- Ten synthetic cases, one run, one model: a smoke test, not a benchmark.
- Image input is **unverified**. Live image interpretation remains pending until Milestone 1.6.
- Failure paths (rate limits, timeouts, blocked responses) and the request limits were tested offline with a fake SDK client only, not provoked against the live service.
- Prompt-injection resistance was not tested live. Offline tests cover the handling of injected text and the deterministic checks that cap its effect.
- Long messages, other languages and unusual money formats were not tested live.
- Timings reflect one run and include application processing.
- Whether `GEMINI_TEMPERATURE` was set was not recorded. It is optional and unset by default.
- Process-local rate and concurrency limits are not a spending cap. Set a quota on the key in Google's console.
- The default prompt remains `v1`. A live deployment should set `PROMPT_VERSION=v2` until the default is changed in a later milestone (this needs the mock examples regenerated).

## Reproduce

See [`live-ai-testing.md`](live-ai-testing.md). Configure the key and model in your own `backend/.env` (ignored by Git), then run the command above.

## Overlap with the prompt's worked examples (added in milestone 1.8)
A review of the v2 system prompt found that the live case "competing requested amounts"
(`Transfer either INR 500 or INR 1000.`) repeats a worked example in the prompt word for word. It is
therefore weaker evidence than the other cases. See `backend/tests/ai/eval/README.md`, where the
overlap is labelled per case. The 10 of 10 result is unchanged and is still only a smoke test.
