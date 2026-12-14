# Live Gemini tests (opt-in)

The live tests call the real Gemini API. They are **not** part of the normal test run, they cost
money, and they use synthetic messages only. Run them yourself, deliberately.

## 1. Configure credentials locally

Create `backend/.env` (it is ignored by Git, never commit it) or export the variables in your shell:

```bash
# backend/.env
GEMINI_API_KEY=<your key>
GEMINI_MODEL=<model identifier>
# Optional. Leave unset to use the model's default sampling:
# GEMINI_TEMPERATURE=0
```

- `GEMINI_MODEL` has no default. Choose a model that supports **structured JSON output**, **image
  input** (needed in a later milestone) and **Hindi text**. Check the model list in Google AI Studio.
- Set a spending or quota cap for the key in Google's console. The application's own limits are
  process-local and are not a spending cap.
- Use `.env.example` as the template. It contains placeholders only.

## 2. Choose the prompt version

Two prompt versions exist. `v1` is the default. `v2` adds explicit rules for choosing between a
requested amount and a total, balance or earlier payment. Select one with `PROMPT_VERSION` (in
`backend/.env` or the shell). The response reports it as `meta.prompt_version`.

```bash
PROMPT_VERSION=v2 uv run pytest -m live_ai -v
```

`v2` is the recommended version for live Gemini. The full suite passed with it (10 of 10, see
[`gemini-text-evaluation.md`](gemini-text-evaluation.md)). `v1` stays the default and is preserved
for reproducibility, so set `PROMPT_VERSION=v2` for live use. Changing the default is a later
decision, because it also changes `meta.prompt_version` in the mock examples.

## 3. Run

From `backend/`:

```bash
uv run pytest -m live_ai -v
# a single case, with short tracebacks:
uv run pytest -m live_ai -v --tb=short tests/ai/test_live_gemini.py::test_english_electricity_bill
```

- Plain `uv run pytest` never runs these tests (`-m 'not db and not live_ai'` is the default).
- Without `GEMINI_API_KEY` and `GEMINI_MODEL` every live test is **skipped**, not failed.
- About ten requests are sent, one per case. The run is a few minutes at most.

## 3a. Record the run

The test header prints one line, `live evaluation: provider=... prompt_version=... model=...`, and
`--durations=0` lists how long each case took. Keep both with the results. Use `-rA` to list passed,
failed and skipped cases. A skipped case counts as unverified, not as passed.

```bash
uv run pytest -m live_ai -v -rA --durations=0 --tb=short
```

Targeted commands for single cases (replace the name after `::`):

```bash
uv run pytest -m live_ai -v -rA --tb=short tests/ai/test_live_gemini.py::test_multiple_amounts_with_a_clear_requested_amount
uv run pytest -m live_ai -v -rA --tb=short tests/ai/test_live_gemini.py::test_competing_requested_amounts_are_ambiguous
uv run pytest -m live_ai -v -rA --tb=short tests/ai/test_live_gemini.py::test_vague_financial_message_has_no_requested_amount
uv run pytest -m live_ai -v -rA --tb=short tests/ai/test_live_gemini.py::test_unrelated_message_is_not_treated_as_a_payment_request
uv run pytest -m live_ai -v -rA --tb=short tests/ai/test_live_gemini.py::test_meaningless_input_is_insufficient_not_invented
uv run pytest -m live_ai -v -rA --tb=short tests/ai/test_live_gemini.py::test_amount_written_only_in_words_stays_unverified
uv run pytest -m live_ai -v -rA --tb=short tests/ai/test_live_gemini.py::test_the_saved_analysis_can_be_retrieved
```

## 4. What the tests check

English bill, Hindi request, Hinglish request, several amounts with one clearly requested, competing
requested amounts, a vague message, an unrelated message, meaningless input, an amount written only
in words, and retrieval of a saved analysis. For each: the response validates against the public
schema, amounts are two-decimal strings, the requested amount is grounded or marked unverified, an
ambiguous amount is never chosen, evidence is quoted from the message, and the explanation makes
no safety or verification claim. They never compare natural-language wording.

## 5. If a test fails

- A `502 ai_output_invalid` or a schema failure usually means the model does not follow the
  structured-output schema. Try another model.
- `503 ai_provider_misconfigured` means the key or model name is wrong, or the model is not
  available to your key.
- An amount assertion prints an **amount diagnostic**: status, language, intent, category, prompt
  version, each extracted amount with its currency, role and grounding, the derived requested
  amount, and the ambiguity flags. It never contains the message, quotes, explanations,
  recipients, model output or credentials. Read it first: it shows whether the model returned no
  amounts, labelled the amount with a different role (for example `total_due` instead of
  `requested`), or returned an amount that could not be grounded.
- Record the model, the date and which cases passed. Do not report accuracy percentages from a run
  this small.

## 6. Image encoding evaluation (Task 25.2)
This is a separate, opt-in tool. It is not part of `pytest`, and it is not an API endpoint.

**Purpose.** Find out whether Gemini reads the synthetic screenshots equally well as PNG and as
JPEG quality 90, so the production decision (every upload is re-encoded as JPEG q90) is based on
evidence. The upload endpoint cannot show this, because it re-encodes every image. The runner reads
the approved fixture files listed in `backend/tests/ai/eval/images/manifest.json` and sends each
file's own bytes with its own MIME type: `image/png` for the PNG, `image/jpeg` for the q90 JPEG.
Nothing is re-encoded. It reuses the production Gemini provider, the same model, prompt files,
output schema, post-processing, retry budget and live admission limits
(`AnalysisService.extract_image`). The encoding is the only difference between the two runs of a
scenario. Only manifest-listed files are read, and each is checked for SHA-256, real image format,
dimensions and `MAX_IMAGE_*` limits first. The model receives the image and the unchanged
`image_task.md` and system prompt. It never receives fixture ids, expected values or labels.

### Settings (live runs only)
The live run uses the normal settings, from `backend/.env` or the shell:
```bash
GEMINI_API_KEY=<your key>
GEMINI_MODEL=<model identifier>      # recorded in the results, never hardcoded
PROMPT_VERSION=v2                    # a live run refuses any other version
# Optional: AI_MAX_RETRIES (default 1), AI_RATE_LIMIT_PER_MINUTE (default 20)
```
The runner sets `AI_PROVIDER=gemini` itself and checks it. It never falls back to the mock provider.

### Commands (from `backend/`)
```bash
# 1. Dry run: no credentials, no .env, no network. This is also the default with no flags.
uv run python -m scripts.evaluate_image_encodings --dry-run

# 2. One scenario, both encodings (2 requests):
uv run python -m scripts.evaluate_image_encodings --live --fixture en_electricity_499 --encoding both

# 3. The full evaluation, 8 scenarios x 2 encodings (16 requests):
uv run python -m scripts.evaluate_image_encodings --live --encoding both
```
Other options: `--encoding png|jpeg|both`, repeatable `--fixture <scenario id>`, `--output <path>`,
`--resume`, `--allow-any-prompt-version`. Scenario ids are the `id` values in `manifest.json`.

### Request count and retries
- Initial requests: one per scenario and encoding, so **16** for the full run, 2 per scenario.
- Maximum attempts: initial requests x (1 + `AI_MAX_RETRIES`), so **32** with the default of one retry.
  A retry happens only for a timeout, rate limit, temporary unavailability or malformed output
  (malformed output at most once). Each attempt is billable.
- Each request has a 45 s budget by default, so the worst case is about 12 minutes. A normal run is
  a few minutes. Requests run one at a time.
- The application's own limit `AI_RATE_LIMIT_PER_MINUTE` (default 20) counts requests. The dry run
  warns if the plan exceeds it. A case turned away by it is recorded as an `admission` failure and
  can be retried with `--resume`.
- A bad key or model (`misconfigured`) stops the run after the first request.

### Output
Results are written to `backend/artifacts/evaluations/image_encoding_results.json` (the folder is
ignored by Git) after every case, so an interrupted run keeps what finished. The tool never
overwrites an existing results file. Re-run with `--resume` to keep finished results and retry only
cases that had a provider failure. A resume is refused if the model, prompt version, manifest or
fixture files differ from the earlier run. The file holds identifiers, enumerations, amounts,
timings, token counts and error codes only. It holds no image bytes, prompts, raw SDK or provider
responses, explanations, or credentials. The writer refuses to save anything that looks like a key
or image data.

### Reading the summary
Each encoding has its own block:
- `attempted / completed / passed / failed / provider failures / skipped`. A **provider failure** is
  a request that produced no usable analysis (timeout, rate limit, unavailable, malformed output
  after retries, or a configuration error). It says nothing about extraction quality, so it is
  counted separately from **failed**, which is a completed analysis with wrong content.
- Rates such as `requested amount correct : 7/8` are correct cases over applicable completed cases.
- `total duration` is the whole evaluation of one case: admission, every attempt, backoff waits and
  post-processing. `provider latency` is only the time spent inside SDK calls, summed over attempts.
- `retries observed` is attempts beyond the first. `tokens` come from the SDK's usage metadata when
  it reports them. Nothing is estimated, and no money cost is computed.
- The `By fixture` table puts PNG and JPEG side by side, and flags `encodings disagree`.

**A scenario passes only if all three groups hold** (a check marked not applicable is ignored):
1. Core financial: status; requested amount (`null` expected means `null` actual); requested and
   amount currency; amount values, roles and value-role pairs compared as multisets with `Decimal`
   (order ignored, duplicates counted); ambiguity flag; no invented amounts when none are expected;
   an unreadable image returns `insufficient_input` with no amounts.
2. Grounding: every image amount is `not_checkable` and the requested-amount grounding equals the
   manifest value.
3. Language: `detected_language` equals the manifest language (not applicable to the unreadable
   image).

A successful API response alone never counts as a pass. Natural-language explanations are not
compared. The expected values are never relaxed to fit the model.

### Caveats to keep with any result
- The v2 system prompt's worked examples resemble four scenarios: `multi_amount_bill` (fee 4,500,
  paid 2,000, balance 2,500), `payment_confirmation`, `hinglish_gas_1150` and `competing_amounts`.
  A pass on these is weaker evidence. The live text case "Transfer either INR 500 or INR 1000."
  is word for word an example in the prompt. See `backend/tests/ai/eval/README.md`.
- Eight synthetic screenshots are a small sample. Report counts, not percentages.
- The final report `docs/image-encoding-evaluation.md` (Task 25.3) is written only after real
  results exist.
