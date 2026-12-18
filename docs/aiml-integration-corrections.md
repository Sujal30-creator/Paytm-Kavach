# AI/ML integration corrections (6E.AI.2)

This milestone corrects the defects found in [`aiml-integration-audit.md`](aiml-integration-audit.md) on
`feature/aiml-integration`. Measured model results are in [`aiml-model-evaluation.md`](aiml-model-evaluation.md).
Synthetic data, mock AI and loopback addresses only.

## 1. Architecture decision AD-ML-1: local ML brought forward from Phase 4

- **Decision.** The product owner approved, on 18 December 2026, running local machine-learning checks in the
  MVP. The steering files and the `backend-ai-foundation` spec had deferred them to Phase 4.
- **Dependencies.**
  - Approved: `scikit-learn` and `numpy`, used only inside `backend/app/ml/`.
  - `scipy`, `joblib` and `threadpoolctl` are transitive only and are never imported.
- **Restrictions that still apply.**
  - No pandas.
  - No transformers, PyTorch, TensorFlow, Keras, ONNX Runtime or sentence-transformers.
  - No model downloads.
  - No external ML service and no vector database.
- **Enforcement** in `tests/unit/test_architecture.py`:
  - the forbidden-package list now includes the packages above;
  - NumPy and scikit-learn may be imported only under `app/ml/`;
  - no ML file may mention Hugging Face, `from_pretrained` or OpenAI.
- **Guarantees.** ML output is advisory. It never changes an amount, never overrides or downgrades the
  deterministic assessment, never verifies a recipient, and never approves, rejects or executes anything. The
  frontend renders ML panels below the deterministic result.

## 2. API contract

- **Operation count.** There are 19 operations: the 14 MVP operations plus 5 ML operations.
  - The ML operations are `POST /analysis/semantic-match`, `GET /demo/profiles`, `POST /payments/anomaly`,
    `POST /payments/impersonation-check` and `POST /payments/intent-check`.
  - `tests/api/operations_contract.py` holds the exact method and path sets.
  - The three failing contract tests now compare against those sets.
  - There is still no operation that lists, searches or deletes analyses. `semantic-match` is POST-only and stores
    nothing.
- **`intent-check` changes.**
  - `extracted_financial_intent` is validated against the `FinancialIntent` enum. An unknown value is a 422.
  - `simulated_action` is now **required**: a debit is established only by an explicit action. The frontend type
    was updated, and all three frontend callers already sent it.
- **Private access removed.** `PaymentService.directory` is a public read-only property and replaces
  `service._directory`.
- **Errors.** The four computational POST endpoints document 429 (`rate_limit_exceeded`) and 503
  (`service_busy`).
- **Docs updated.** `docs/frontend-handoff.md` (endpoint table) and `backend/README.md`. Phase-closure documents
  are historical and were left unchanged.

## 3. Corrections by feature

### Feature 1: scam classifier

- **Evidence grounding.** For each detected label the classifier scores every word of the message. The score
  is the sum of the TF-IDF value × coefficient of each word and character n-gram feature present in this
  message.
  - The returned cues are the highest-scoring spans, copied from the message itself.
  - Spans never cross sentence punctuation and are at most 40 characters.
  - Function words and bare numbers are skipped.
  - If no word supports a label, the list is empty.
  - Global training keywords are never shown.
- **Hindi tokens.** The word tokenizer keeps Devanagari vowel signs inside a word and treats the danda (।) as
  punctuation. Before, the default pattern split Hindi words into fragments.
- **Dataset.** Rebuilt as `app/ml/data/scam_dataset.json`: 338 records with families, languages and
  train/validation splits (see the evaluation document). 164 new records were added.
- **Context guard** (`app/ml/context.py`, shared with F3).
  - What it detects:
    - **advisory** framing (scam warnings, "never ask", awareness tips, with quoted examples ignored);
    - **informational** framing (refund credited, cashback added, nothing to pay, scheduled maintenance, OTP
      delivery);
    - **risky demands**: in one clause, an un-negated request to pay, send, share, enter, click or install a money
      amount, credential, link or app.
  - Rule: signals are suppressed only when advisory or informational framing is present and there is no risky
    demand.
  - A scam that includes a benign phrase ("do not share this message") still makes a demand, so it is still
    flagged. Tests cover both directions.
- **Conservative risk.** HIGH requires a high-risk technique with at least medium strength. Low-strength-only
  detections are reported as MEDIUM.
- **Unchanged.** TF-IDF + Logistic Regression and the 0.40 threshold (re-selected on validation only).
- **Thread safety.** Training is lock-guarded, once per process.

### Feature 2: anomaly detection

- **No leakage.**
  - Training rows use only transactions strictly before each row. Rows with fewer than 3 earlier transactions are
    skipped; before, the first row used the whole history.
  - Transactions at or after the proposed time never enter the baseline or the model.
  - The proposal is never in its own history.
  - A requested hour is placed after the latest recorded transaction.
- **Timestamps.** UTC-aware throughout. A naive timestamp is treated as UTC.
- **Ratio.** Reported to two decimals (23.53).
- **Cache.** Isolation Forest models are cached per immutable history tuple: an LRU of 32, deterministic
  `random_state`, and a fit lock. An unchanged synthetic profile reuses its model; a changed history refits.
- **Weak baselines.** With no comparable category or recipient history, the amount signal is capped at MEDIUM
  with a `no_comparable_history` indicator. Before, a legitimate ₹45,000 tuition payment was HIGH.
- **Small payments.** An Isolation Forest outlier at or below the median is not reported as an unusual amount.
- **Hindi wording.** Median is now "माध्यिका" (it was "माध्य", which means mean), in both the backend and the
  frontend copy.

### Feature 3: semantic matcher

- **Kept.** TF-IDF + TruncatedSVD + cosine. The docstring now says latent semantic analysis, not a transformer.
- **Context guard.** The shared guard runs before any search.
- **Benign anchors.** 18 more, 26 in total: completed refunds, cashback credited, reward points, delivery
  notices, SIP and FD confirmations, salary, maintenance, bank warnings, and Hindi and Hinglish bills.
- **Stricter no-match.** Every match must beat the closest benign anchor by a cosine margin of 0.03.
- **Risky demand as evidence.** A risky demand in the message now counts as supporting evidence at a similarity
  of 0.55 or more.
- **Lock-guarded** index build.

### Feature 4: recipient impersonation

- **Fix.** A non-ASCII confusable character counts only when folding homoglyphs makes the name match the
  reference, or brings it within 2 edits with a Jaro-Winkler similarity of at least 0.88. Unrelated Cyrillic,
  Greek and accented names are no longer HIGH.
- **Body text.** It now names the reference that was actually matched.
- **Unchanged.** Recipient identifiers are never rewritten, and deterministic recipient conflicts in
  `/payments/assess` work as before.

### Feature 5: payment intent

- **Clause-level rules** in English, Hindi and Hinglish, with word-boundary matching only.
  - An **active incoming expectation** needs receipt framing (to receive or claim, approved, pending, "you won",
    a sale to a buyer, a collect request).
  - **Historical** credits (credited, adjusted, previous refund), **promotional** rewards (reward points, bonus
    period, cashback offer on a payment) and **negated** receipt ("will not receive", "nahi milega") never create
    a CREDIT expectation.
  - "won't" is no longer read as "won".
- **Unknown direction.** It stays uncertain, including with `check_only`.
- **Demo fixture.** The mock fixture `pay_refund_collect_2000`, with its eval case `txt-034` and its handoff
  example, demonstrates the check through the primary payment journey. Choose "Approve collect request" at
  checkout. Verified in the browser in English (1280 px) and Hindi (390 px).
  - The deterministic assessment reports "Could not compare" for this refund message.
  - The intent panel shows "You expected to receive money", Receive ₹2,000 versus Pay ₹2,000.

## 4. Performance and endpoint protection

`LocalComputeGate` (`app/core/compute.py`) runs semantic-match, anomaly, impersonation-check and intent-check in
AnyIO worker threads. It reuses the existing `SlidingWindowRateLimiter`. Its settings are:

| Setting | Default | Behaviour |
|---|---|---|
| `ML_MAX_CONCURRENCY` | 2 | One shared capacity limiter, not one thread per request |
| `ML_MAX_PENDING` | 32 | Beyond this, 503 `service_busy` |
| `ML_RATE_LIMIT_PER_MINUTE` | 600 | Process-wide, never keyed on the session id; 429 with `Retry-After` |

Other changes:

- Text post-processing, which runs F1 and F3, runs in a worker thread.
- `ML_WARMUP_ON_STARTUP=true` trains the text models in a thread during startup, so no request pays for training.

Measured on a fresh loopback uvicorn in mock and memory mode, with the same script for both builds:

| Measure | Before | After |
|---|---|---|
| Start to first `/health` 200 | 1.22 s (no warm-up) | 1.17 s (includes model warm-up) |
| First `semantic-match` | 202 ms (trains in the request) | 20 ms |
| Warm `semantic-match` p50 | 13.1 ms | 4.2 ms |
| Warm `/analysis/text` p50 (mock) | 11.5 ms | 4.9 ms |
| Warm `anomaly` p50 | 39.4 ms (fit every request) | 3.1 ms (cached forest; first 44 ms) |
| 20 concurrent `anomaly`, wall time | 795 ms | 68 ms |
| 20 concurrent `semantic-match`, wall time | 257 ms | 89 ms |
| `/health` issued during those 20 semantic-match requests | 152 ms | 29 ms |
| Peak process RSS | 193 MB | 202 MB |

A test (`tests/api/test_ml_endpoint_protection.py`) holds a model call for 600 ms and asserts that `/health`
answers in under 300 ms meanwhile.

## 5. Browser regression root cause

**Symptom.** On 18 December, `resolve` and `journeys` aborted in `aiDraft`, and `responsive` failed
`flow en-1440-200` and `flow hi-1440-200`. The error was
`Cannot read properties of undefined (reading 'querySelector')`. The failure was identical on `8453daf`.

**Investigation.**

- The error comes from indexing the second `.k-draftoption` (the AI choice) when it is not rendered.
- The application state is correct: an instrumented run showed both options present once the panel settled.
- The API responses were 200, with allowance counts as expected.
- No date dependency was found.
- Later the same afternoon the failure no longer reproduced. Five consecutive passes were recorded on both the
  new code and the original code, including one run under full CPU load.

**Defects in the test infrastructure.** Two genuine defects explain an intermittent miss:

1. `openDraftOptions` clicked the "Prepare another draft" toggle, slept a fixed 200 ms, and returned. Callers then
   indexed the AI option without checking it existed. The helper also accepted an unsettled panel.
2. `clickFinder` measured the click point once. The app smooth-scrolls a new draft's heading into view
   (`behavior: "smooth"`), so a point measured mid-animation can land on another element. The toggle then never
   opens.

**Fixes.**

- `clickFinder` now measures only after the target's position is stable for three animation frames.
- New `expectState` helper: it waits for a state and fails with a clear message if the state never arrives.
- `openDraftOptions` waits for the section to settle, clicks only if needed, and waits until both options are
  rendered and visible.
- The fixed sleeps after "open AI" in `aiDraft`, `journeys` and `responsive` are replaced with waits for the
  consent box.

No assertion, scenario, viewport, text scale or safety guard was removed. Reduced motion is not forced. No
application change was needed.

**Result after the fixes.** The full browser regression passed 898 of 898:

| Suite | Passed |
|---|---|
| prevent | 15 |
| protect | 50 |
| protect-edit | 48 |
| resolve | 92 |
| journeys | 51 |
| responsive | 642 |

The original race could not be reproduced on demand, so the fix is verified by passing runs and by the code
change, not by a reproduction.

## 6. Verification

| Check | Result |
|---|---|
| `uv lock --check` / `uv sync --locked` | pass |
| `ruff check` / `ruff format --check` | pass (265 files) |
| Backend offline suite | **3331 passed**, 0 failed (was 3212 passed, 3 failed) |
| PostgreSQL suite (`kavach_test` on localhost, asyncpg) | 153 passed |
| Frontend lint / typecheck / unit tests / production build | pass / pass / 247 of 247 / pass |
| Browser regression | 898 of 898 |

## 7. Remaining issues

**P0:** none known.

**P1**

- Hindi remains the weakest language. On validation, Hindi F1 is 0.67 with 5 scams. Hindi fake traffic-challan
  and card-detail requests were missed, and a Hindi society maintenance request was flagged MEDIUM in held-out B.
- English paraphrases with no strong cue often get no F3 pattern (Recall@1 0.56 on the regression paraphrases,
  0.71 on held-out B). The classifier (F1) still reports these scams.

**P2**

- Ordinary messages can still produce low-strength MEDIUM signals, for example "Hurry! Renew your subscription",
  a gym fee due, or a rent reminder.
- The context rules are lexical and can be evaded by unusual phrasing.
- Held-out A is optimistic (same author, mean similarity 0.56).
- For the refund collect-request demo the deterministic result says "Could not compare". The intent panel carries
  the warning lower on the page; prominence is for the UI milestone.
- Carried over from the audit for the UI milestone:
  - ML failures are not shown in the UI.
  - The synthetic note is collapsed.
  - "Load anomaly demo" overwrites the form without asking.
  - The ML panels lack live-region announcements.

**Limitations.** All data is synthetic; there is no live Gemini evaluation; the limits are process-local; the
production install is about 215 MB.
