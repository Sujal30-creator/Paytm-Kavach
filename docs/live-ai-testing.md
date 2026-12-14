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
