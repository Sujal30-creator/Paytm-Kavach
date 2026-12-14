# Image encoding evaluation (PNG versus JPEG quality 90)

Task 25.2 and 25.3. Status: complete. Decision: **keep the production JPEG quality 90 re-encoding.**

## 1. Question

The upload endpoint re-encodes every screenshot as a metadata-free JPEG at quality 90 before it
reaches Gemini. JPEG is lossy. This evaluation checked whether that choice costs extraction
accuracy on small text and the rupee sign, compared with sending the original lossless PNG.

## 2. Methodology

- Runner: `backend/scripts/evaluate_image_encodings.py` (evaluation only, not reachable from the
  API). It reads the approved fixtures from `backend/tests/ai/eval/images/manifest.json`, checks
  SHA-256, real format, dimensions and image limits, and sends each file's own bytes with its own
  MIME type (`image/png` or `image/jpeg`). No re-encoding happens, so the encoding is the only
  variable. The production endpoint cannot show this, because it converts everything to JPEG q90.
- Everything else is the production path (`AnalysisService.extract_image`): the same Gemini
  provider, system prompt, `image_task.md`, output schema, post-processing, monetary rules, retry
  budget (one retry, 25 s per attempt, 45 s per request) and live admission limits. The model
  receives no fixture ids, expected values or labels.
- Command run by the developer (sequential, 16 requests):
  `PROMPT_VERSION=v2 uv run python -m scripts.evaluate_image_encodings --live --encoding both --output artifacts/evaluations/full_image_evaluation.json`
- Date: 14 December 2026. Provider: Gemini. Model: `gemini-3.1-flash-lite`. Prompt version: `v2`.
  Temperature: not set (model default). Manifest SHA-256 `7bae984e...`.
- A scenario **passes** only when core financial checks (status, requested amount, currency, amount
  values and roles compared as `Decimal` multisets, ambiguity, no invented amounts, insufficient
  input handling), grounding invariants (every image amount `not_checkable`, requested-amount
  grounding as expected) and language recognition all hold. A successful API response alone is not
  a pass. Expected values were not relaxed.
- The raw results file is a local runtime artifact (`backend/artifacts/`, ignored by Git) and is
  not committed. This document records its content.

## 3. Fixture scenarios

Eight synthetic screenshots (600 x 900, fictional organisations), each as PNG and as the same
pixels saved as JPEG quality 90. Expected values come from the manifest.

| Scenario | Content | Expected outcome |
|---|---|---|
| `en_electricity_499` | English electricity bill | 499.00 requested, completed |
| `hi_electricity_1200` | Hindi bill with a small readable Devanagari footer | 1200.00 requested, language `hi` |
| `hinglish_gas_1150` | Hinglish gas bill | 1150.00 requested, language `hinglish` |
| `multi_amount_bill` | Fee 4,500, paid 2,000, balance 2,500, late fee 150 | roles `total_due`, `already_paid`, `requested` (2,500), `late_fee`; no ambiguity |
| `payment_confirmation` | Receipt for 700, no request | 700 `already_paid`, requested amount null |
| `competing_amounts` | "Pay 500 or 1,000" | two `requested` amounts, ambiguity true, requested amount null |
| `unreadable_obscured` | Blurred, with dark bars over the text | `insufficient_input`, no amounts |
| `unrelated_numbers` | Bill with dates, time, consumer number, reference, helpline | only 850.00 requested |

## 4. Results

Counts per encoding (8 scenarios each, one request per scenario, no retries, no provider failures):

| Measure | PNG | JPEG q90 |
|---|---|---|
| Attempted / completed | 8 / 8 | 8 / 8 |
| Scenarios passed | 7 | 8 |
| Scenarios failed | 1 | 0 |
| Provider failures / retries | 0 / 0 | 0 / 0 |
| Requested amount correct | 8/8 | 8/8 |
| Monetary roles correct | 8/8 | 8/8 |
| Amount values and roles correct | 8/8 | 8/8 |
| Ambiguity correct | 8/8 | 8/8 |
| Grounding invariants | 8/8 | 8/8 |
| Language recognised | 7/7 applicable | 7/7 applicable |

Extracted amounts were identical in both encodings for all eight scenarios. Every amount and role
matched the manifest, including the Hindi bill (`1200.00`), the four-role fee notice, the
payment confirmation with a null requested amount, and the two competing requested amounts with
ambiguity set. No amount was fabricated in any case. Every image amount was `not_checkable`.

Per scenario:

| Scenario | PNG result | JPEG result | PNG bytes | JPEG bytes | PNG s | JPEG s | PNG out tok | JPEG out tok |
|---|---|---|---:|---:|---:|---:|---:|---:|
| `en_electricity_499` | passed | passed | 29,359 | 33,447 | 5.11 | 4.07 | 503 | 497 |
| `hi_electricity_1200` | passed | passed | 30,068 | 29,970 | 6.46 | 5.22 | 526 | 535 |
| `hinglish_gas_1150` | passed | passed | 24,547 | 28,173 | 5.75 | 8.99 | 505 | 506 |
| `multi_amount_bill` | passed | passed | 38,379 | 39,752 | 7.21 | 7.33 | 705 | 760 |
| `payment_confirmation` | passed | passed | 24,515 | 29,883 | 5.30 | 6.57 | 379 | 388 |
| `competing_amounts` | passed | passed | 28,479 | 33,322 | 9.83 | 7.27 | 588 | 548 |
| `unreadable_obscured` | failed | passed | 33,671 | 20,936 | 6.09 | 6.19 | 467 | 328 |
| `unrelated_numbers` | passed | passed | 38,617 | 39,433 | 4.81 | 6.45 | 522 | 525 |

## 5. Payload sizes

| | PNG | JPEG q90 |
|---|---:|---:|
| Mean file size | 30,954 bytes | 31,864 bytes |
| Total (8 files) | 247,635 bytes | 254,916 bytes |

On these flat-colour screenshots JPEG q90 is about 3 percent larger than PNG in total. File size
varied by scenario in both directions, so q90 gives no size advantage here. The blurred image is
smaller as JPEG (20,936 versus 33,671 bytes).

## 6. Timing

Total evaluation time per case (provider latency was within 0.01 s of it, with no retries):

| | PNG | JPEG q90 |
|---|---:|---:|
| Mean | 6.32 s | 6.51 s |
| Median | 5.92 s | 6.51 s |
| Minimum | 4.81 s | 4.07 s |
| Maximum | 9.83 s | 8.99 s |

The ranges overlap and each scenario was timed once, so the 0.19 s difference in means is not
evidence of a speed difference. Network and model load vary between calls.

## 7. Token usage

| | PNG | JPEG q90 |
|---|---:|---:|
| Input tokens (8 cases) | 37,288 | 37,288 |
| Output tokens (8 cases) | 4,195 | 4,087 |

Every request used 4,661 input tokens in both encodings, so encoding did not change input cost
for these 600 x 900 images. Output tokens differ by under 3 percent and track the size of the
answer, not the image format. No money cost was computed.

## 8. Failure analysis

One case failed: **`unreadable_obscured` as PNG.**

- Expected: status `insufficient_input` with no amounts.
- Actual: status `completed`, requested amount null, amounts empty, ambiguity false.
- Failed checks: `status` and `insufficient_input_handling`. Every other check passed.
- Classification: an **insufficient-input classification failure**. The model did not say the
  screenshot was unreadable. It returned a normal analysis with nothing extracted.
- No monetary value was fabricated. The invented-amount check passed, and the requested amount
  stayed null.
- The expected result was not weakened. The case stays a failure in this record.
- The same scenario passed as JPEG q90, where the model returned `insufficient_input`.

This is one observation per format. It shows that the model's judgement of an unreadable image can
differ between runs or encodings. It does not show that PNG is worse at reading text, because the
text in the image was deliberately unreadable and the readable scenarios passed in both formats.
Whether the difference comes from the encoding or from run-to-run variation is not established
(temperature was not fixed and each case ran once).

## 9. Limitations

- **Small sample:** eight paired synthetic scenarios, one evaluation per format, one model, one
  prompt version, one run. No statistical claim is possible. Report counts, not percentages.
- **Prompt overlap:** the v2 system prompt contains worked examples that resemble four of the
  eight scenarios. `multi_amount_bill` repeats the fee example (4,500, paid 2,000, balance 2,500)
  apart from the late fee. `payment_confirmation` repeats the "payment of 700 on 3 Jan" example.
  `hinglish_gas_1150` repeats the Hinglish gas bill sentence (1,150). `competing_amounts` uses the
  same 500 and 1,000 alternatives as the either/or example. A pass on these four is weaker
  independent evidence of reading ability. The other four scenarios (`en_electricity_499`,
  `hi_electricity_1200`, `unreadable_obscured`, `unrelated_numbers`) are not worked examples. The
  labels are recorded per case in `backend/tests/ai/eval/cases.jsonl` and explained in
  `backend/tests/ai/eval/README.md`. The first version of this document named only
  `multi_amount_bill`. A later review of the prompt found the other three.
- **Synthetic, clean rendering:** the screenshots are generated, at 600 x 900, with large text and
  no camera noise, compression artefacts from messaging apps, glare or skew. Real screenshots may
  behave differently.
- **Variance not measured:** repeated runs were not made, so run-to-run variation is unknown.
- **One model:** results apply to `gemini-3.1-flash-lite` with prompt v2 and say nothing about
  other models.
- **Image amounts stay unverified:** the backend cannot check an image reading against text. This
  evaluation measured extraction against the manifest, not verification of any real payment.

## 10. Final engineering decision

Keep the production behaviour unchanged: every accepted JPEG, PNG or WebP upload is re-encoded as a
metadata-free JPEG at quality 90 (`app/services/image_input.py`, design section 9).

Reasons, limited to what the evidence shows:

1. Financial extraction was identical for all eight scenarios in both encodings: amounts, roles,
   ambiguity, grounding and language all matched.
2. JPEG q90 passed all eight scenarios. PNG passed seven. The one difference was an
   insufficient-input classification on an unreadable image, with no fabricated amount.
3. Token cost and payload size were practically equal, so there is no cost reason to change.
4. Re-encoding removes metadata (EXIF, GPS, profiles), which is a privacy and safety requirement,
   and keeps one predictable format for the provider.

This does not establish that JPEG is better than PNG in general. It establishes that, on these
scenarios, q90 JPEG lost nothing measurable and no change is justified. Revisit the decision if a
future evaluation with real-world screenshots, repeated runs or smaller text shows misreads that
JPEG introduces. The encoding strategy, `image_input.py` and its tests were not modified.
