# AI/ML integration audit (Prompt 6E.AI.1)

Independent audit of the five AI/ML features from `origin/feature/1-5` (commit `b4f3eff`) as integrated on
`feature/aiml-integration`. Baseline for every comparison: `origin/testing-branch` at `8453daf`.

All checks used synthetic data, `AI_PROVIDER=mock`, in-memory persistence (plus the local `kavach_test` database for
the `db` suite) and loopback addresses only. No Gemini, OpenAI or Supabase call was made. Evaluations ran in an
isolated `git archive` export with a minimal environment, not in the working tree.

The only repository change made during the audit is the corrected `backend/uv.lock`. This document is new. No
application code, test, algorithm, parameter or frontend file was changed.

## 1. Git state

| Item | Value |
|---|---|
| Branch | `feature/aiml-integration` |
| HEAD | `b4f3eff`, identical to `origin/feature/1-5` |
| Relation to `origin/testing-branch` (`8453daf`) | 1 commit ahead, 0 behind |
| Diff against `8453daf` | 86 files, +10,024 / −49 |
| `feature/deployment-preparation` | Not touched, not merged |

## 2. Dependency correction

`pyproject.toml` declared `scikit-learn>=1.5,<2` and `numpy>=1.26,<3`, but `uv.lock` had not been regenerated, so
`uv lock --check` and `uv sync --locked` failed. Fixed with a plain `uv lock` (no `--upgrade`):

- Added 7 packages: scikit-learn 1.9.1 (Python < 3.12) / 1.10.0, numpy 2.4.6 / 2.5.5, scipy 1.17.1 / 1.18.1,
  joblib 1.6.0, threadpoolctl 3.8.0, narwhals 2.31.0, cloudpickle 3.1.3. Nothing removed, no existing version changed.
- `uv lock --check` passes. `uv sync --locked` passes.
- Clean `--no-dev` install on Python 3.11.17: numpy 2.4.6, scikit-learn 1.9.1, scipy 1.17.1 import correctly;
  pytest and ruff are absent.
- The production virtual environment grows from 68 MB to 215 MB (scipy 82 MB, scikit-learn 32 MB, numpy 26 MB).

## 3. Scope and process

- No spec in `.kiro/specs/` covers Features 1–5. `AGENTS.md` asks for a spec before implementation.
- The steering files and the `backend-ai-foundation` spec reserve scikit-learn, NumPy and Isolation Forest for
  Phase 4. The branch adds them and removes `scikit-learn` and `numpy` from `FORBIDDEN_PACKAGES` in
  `test_architecture.py`, with no recorded decision.
- Other modified tests: `conftest.py` (loopback `socketpair` allowance, low risk), CRLF normalisation in
  `test_complaint_prompt_v2.py` and `requestInput.test.ts` (slight weakening), and an injected clock in
  `test_incident_examples.py`.

## 4. Feature implementations

| Feature | Module | Method | Where it runs |
|---|---|---|---|
| F1 scam classifier | `app/ml/classifier.py`, `scam_detector.py`, `dataset.py` | Word 1–2-gram TF-IDF + char_wb 3–5-gram TF-IDF, one-vs-rest Logistic Regression (10 categories, 8 techniques), threshold 0.40 | `POST /analysis/text` (text only), `POST /analysis/semantic-match` |
| F2 anomaly | `app/ml/anomaly_detector.py`, `services/payments/anomaly.py`, `personas.py` | Median/MAD baseline; Isolation Forest (100 trees) fitted on every request when history ≥ 15 | `POST /payments/anomaly` |
| F3 semantic | `app/ml/semantic_matcher.py`, `scam_patterns.json` | TF-IDF + TruncatedSVD (36 components, LSA) + cosine similarity, concept bridge regexes, 9 patterns, 8 benign anchors. Not a transformer and not a pretrained embedding | Same as F1 |
| F4 impersonation | `app/ml/impersonation_detector.py` | Confusable skeleton, Levenshtein, Jaro-Winkler, 3-gram Dice against the synthetic directory and 4 extra references | `POST /payments/impersonation-check` |
| F5 intent | `app/ml/intent_direction.py` | Regex priority rules plus the extracted `financial_intent` | `POST /payments/intent-check` |

None of these features calls an AI provider. All responses carry `ai_used: false`, `payment_executed: false` and
`verification_performed: false`.

## 5. API

There are 19 operations, up from 14 (confirmed from `/openapi.json`). The five new ones:

- `POST /api/v1/analysis/semantic-match`
- `GET /api/v1/demo/profiles` (no session needed)
- `POST /api/v1/payments/anomaly`
- `POST /api/v1/payments/impersonation-check`
- `POST /api/v1/payments/intent-check`

All four POST endpoints reject a missing session (`422 invalid_session`). They also reject float or negative
amounts and unknown profiles (`422 validation_error`). They have no rate limit. The advanced checks read
`service._directory`, which is a private attribute. `extracted_financial_intent` accepts any string up to 64
characters instead of the `FinancialIntent` enum.

## 6. Dataset and leakage (F1)

- 175 records: 129 English, 46 Hinglish, **0 Devanagari Hindi**. 50 legitimate, 125 scam. 1 exact duplicate.
- Test leakage: in `tests/.../test_scam_detector.py`, 26 of 44 test strings are exact training texts (29 have
  similarity > 0.8). `test_ml_classifier.py` has 2 of 22 and `test_scam_postprocess.py` has 2 of 20. The repository
  tests therefore mostly measure memorisation.

## 7. Independent evaluations

The evaluation scripts were kept outside the repository (`/tmp/kavach-ai1/eval/`).

### F1 scam classifier (46 unseen cases: 28 scam, 18 hard legitimate)

None of the cases was taken from the training data. The highest similarity to any training text is 0.66 and the
mean is 0.41. A message counts as "flagged" when its concern level is anything other than NONE.

| Slice | n | Precision | Recall | F1 | Legitimate rated HIGH |
|---|---|---|---|---|---|
| All | 46 | 0.64 | 0.75 | 0.69 | 6 of 18 |
| English | 24 | 0.58 | 0.92 | 0.71 | 4 |
| Devanagari Hindi | 11 | 0.60 | 0.38 | 0.46 | 1 |
| Hinglish | 11 | 0.78 | 0.88 | 0.82 | 1 |

- Macro-F1 is 0.26 over the scam categories and 0.47 over the techniques. Electricity, customer-support,
  government, refund, cashback and delivery categories each scored 0 recall on unseen wording.
- Hard legitimate messages rated HIGH:
  - bank "we never ask for OTP" warnings (English and Hinglish);
  - an awareness tip that quotes scam wording;
  - a real "parcel arrives today, no payment due" message;
  - a scheduled power-maintenance notice;
  - a Hindi refund-processed notice, labelled `job_and_task_scam`.
- Salary-credited and genuine cashback messages are rated MEDIUM.
- **Evidence defect.** `_top_evidence` returns each label's globally top-weighted features, not words from the
  message. Only 69 of 313 "Matched cues" (22%) appear in the message they are shown for. For example, the KYC
  fixture shows "immediately, hours, in" under urgency, and an electricity message shows "kyc".
- The UI never shows a probability. Strengths are low, medium or high bands.

### F2 anomaly

- The billing example reproduces exactly: history 480, 525, 510, 495, 550 gives median ₹510 and MAD ₹15. A proposed
  ₹12,000 gives HIGH with ratio 23.5× (quantised from 23.53).
- Money is `Decimal` end to end. Float input is rejected.
- Results for 14 scenarios:
  - household ₹520 and ₹600 are NONE;
  - household ₹1,200 is HIGH (MEDIUM without Isolation Forest);
  - new_customer returns insufficient_history;
  - a legitimate salaried ₹45,000 tuition payment is HIGH (false positive, overall scope);
  - a senior ₹0.01 payment is MEDIUM on Isolation Forest alone, with the body "0.0×".
- Isolation Forest changed the outcome in 2 of 14 scenarios.
- The first training row uses the full history as its "prior" (minor leakage).
- The default timestamp is naive `datetime.now()`.
- Synthetic labelling: the profile picker and history heading say "synthetic". The result panel's
  "Demonstration only" note is inside a collapsed disclosure, and the profile name has no synthetic tag.
- Hindi labels the median "माध्य", which means mean. It should be "माध्यिका".

### F3 semantic matcher (46 cases)

| Set | n | Recall@1 | Recall@2 | No match | Correct where F1 missed the category |
|---|---|---|---|---|---|
| Exact library references | 9 | 1.00 | 1.00 | 0 | 0 |
| English paraphrases | 9 | 0.56 | 0.56 | 3 | 2 |
| Devanagari Hindi | 7 | 1.00 | 1.00 | 0 | 7 |
| Hinglish | 7 | 1.00 | 1.00 | 0 | 3 |

- False matches on legitimate messages: 4 of 11 (36%). These were:
  - a genuine refund notice and a genuine cashback notice, both rated a strong "Fake refund";
  - a delivery-today notice;
  - an SIP confirmation, rated a strong "investment".
- False matches on awareness messages: 3 of 4 (75%). An anti-scam tip that quotes KYC scam wording gets a strong
  "Fake KYC verification" match.
- F3 adds real value over F1 for Devanagari Hindi. The library contains Hindi references and the concept regexes
  include Hindi keywords.
- The UI subtitle says "multilingual semantic embeddings". The method is LSA over TF-IDF, so this overstates it.

### F4 impersonation (24 names)

- All requested attacks are HIGH with the right reference:
  - Sunrise Power Ltd / Sunrlse Power Ltd (1 edit);
  - Amazon / Amaz0n;
  - Paytm Support / Paytm Supp0rt.
- Other attacks are also HIGH: Fl1pkart, Arnazon, Cyrillic "Аmazon", and the handle `sunrlse.power@kavachdemo`.
- Exact names and handles are NONE. The copy reads "matches a synthetic directory entry", never "verified".
- Legitimate similar names:
  - NONE: Sunrise Bakery, Paytm Payments Bank, Flipkart Seller Hub, Devanagari "राम किराना स्टोर".
  - MEDIUM: Amazon Pay, Sunrise Power Solutions Pvt Ltd, Ujala Electric Co. This is acceptable as a prompt to
    double-check.
- **Defect.** Any name containing a Cyrillic or Greek character is HIGH against an unrelated reference. Examples:
  "Сергей Иванов" and mixed-script "Rаmesh Kumar" both "look like Corner Kirana Store", and "Σοφία Shop" looks like
  "Lakeview Academy".
- Empty or blank input is rejected with 422.

### F5 intent direction

- Correct cases:
  - Refund, cashback, marketplace "scan to receive" and collect-request scams give a CREDIT-versus-DEBIT mismatch,
    HIGH.
  - The same holds in Hindi and Hinglish.
  - Bills in English, Hindi and Hinglish are consistent, NONE.
  - `check_only` gives NOT_ESTABLISHED, NONE. The amount is echoed unchanged.
- **False HIGH mismatches on legitimate bill payments.** Each message below is shown "you were expecting to receive
  money":
  - "I won't be home, please pay the electricity bill" (the pattern `\bwon\b` matches "won't");
  - "Pay your broadband bill … and earn reward points";
  - "… before the bonus period ends";
  - a bill that mentions an earlier refund.
- Screenshots send empty `message_text`, so the result depends only on the extracted intent. `cannot_determine`
  gives uncertain, MEDIUM.
- None of the 17 mock text fixtures triggers the intent panel in the main journey. It can only be demonstrated in
  the standalone simulator.

## 8. Frontend integration and financial priority

- In `PaymentJourney`, assess, anomaly (only when a profile is selected), impersonation (only when a recipient label
  exists) and intent run in parallel. ML results are display only. The deterministic headline, badge, explanation
  and amount comparison come only from `/payments/assess` and always render above the ML panels. The browser
  screenshots confirm this for both overlap cases.
- ML cannot change an amount, downgrade a warning, auto-continue, auto-approve or auto-submit. The submit button
  gating is unchanged. A HIGH ML result can add the warning tone, which only adds a warning.
- No UI string calls a payment or recipient safe or verified. A scam result of NONE is shown with a positive
  (green) tone and a check icon: "No social-engineering patterns flagged … Still check amounts and recipient
  details."
- When an ML call fails, its panel is omitted without notice. The user cannot tell "failed" from "not run" or
  "nothing found".
- "Load anomaly demo" overwrites the checkout amount and recipient without confirmation. It never touches the
  analysed request.
- If the comparison is absent (insufficient information), the anomaly panel shows a positive "Amount mismatch:
  None" chip.
- Accessibility: the ML panels are not announced (no live region when the panel mounts). The simulator tab pattern
  is incomplete (no tabpanel, no arrow keys). A literal "⚠" is read aloud. A few simulator validation strings are
  English only.

## 9. Performance (isolated loopback uvicorn, mock, memory)

| Measure | Result |
|---|---|
| Import + `create_app` | 1.7 s; scikit-learn is imported at startup |
| Peak RSS after warm-up | ~190 MB |
| First F1/F3 call (lazy training inside the request) | ~0.36–0.38 s; standalone with imports 1.35 s |
| Warm `semantic-match` | p50 25.5 ms |
| Warm `/analysis/text` (mock) | p50 1.6 ms |
| `anomaly` (Isolation Forest fitted per request) | p50 77 ms |
| `impersonation-check` / `intent-check` | p50 4.8 ms / 1.3 ms |
| 20 concurrent `anomaly` requests | 1.53 s wall, linear |

The ML code runs synchronously inside `async def` handlers, so it blocks the event loop and requests queue one
behind another.

## 10. Regressions

| Suite | Baseline | Result |
|---|---|---|
| Ruff check / format | pass | pass (256 files) |
| Backend offline | 3,056 | **3,212 passed, 3 failed** |
| PostgreSQL (`kavach_test` on localhost, asyncpg) | 153 | 153 passed |
| Frontend `npm ci`, lint, typecheck, build | pass | pass |
| Frontend unit | 237 | 247 passed |
| Browser | 898 | 812 passed, 2 failed, 2 suites aborted. **Identical on `8453daf` today** |

- The 3 backend failures are API-contract tests that were not updated for the 5 new endpoints:
  - `test_incident_contract.py::test_fourteen_http_operations_are_registered_not_fourteen_paths`
  - `test_incidents.py::test_openapi_lists_the_five_new_endpoints_and_fourteen_in_total`
  - `test_retrieval.py::test_there_is_no_endpoint_that_lists_or_searches_analyses`
- The browser shortfall is not caused by this branch. A clean export of `8453daf` produced exactly the same
  failures:
  - `resolve` and `journeys` abort in `aiDraft` with "Cannot read properties of undefined (reading
    'querySelector')";
  - `responsive` fails `flow en-1440-200` and `hi-1440-200`.
  
  The cause is in the existing RESOLVE draft flow or test environment (today's date or timing). It was not
  investigated further.

## 11. Visual pack

The pack is outside the repository:

- Contact sheet: `/tmp/kavach-aiml-review/aiml-contact-sheet.png`
- Captioned PDF: `/tmp/kavach-aiml-review/aiml-review-pack.pdf` (44 pages)
- Source screenshots: `/tmp/kavach-aiml-review/shots/`

It has 11 scenarios at 1280 px and 390 px in English and Hindi: F1 panel, F3 panel, F2 checkout profile, F2 result
panel, F2/F4/F5 simulator, F4 result, plus two overlapping-warning results (amount + anomaly, and amount + recipient
+ lookalike + anomaly).

## 12. Findings

**P0 (blocks merge into `testing-branch`)**
1. Three backend contract tests fail. `tech.md` requires tests to pass before merging.
2. There is no approved spec or recorded decision for adding scikit-learn/NumPy and Isolation Forest before Phase 4.
   `test_architecture.py` was relaxed to allow them.

**P1**
1. The F1 "Matched cues" are not taken from the message (22% present). The evidence shown to users is misleading.
2. F5 gives false HIGH "expected to receive money" warnings on ordinary bills ("won't", "reward points", "bonus",
   any mention of a refund).
3. F1 and F3 rate bank anti-scam warnings, awareness tips and genuine refund, cashback and delivery notices as HIGH
   or strong matches. Devanagari Hindi recall for F1 is 0.38, and the training set has no Devanagari text.
4. F4 rates any Cyrillic or Greek name HIGH against an unrelated reference.
5. The F1 repository tests are largely memorisation (26 of 44 strings are training texts).

**P2**
1. Isolation Forest is fitted per request, and all ML code blocks the event loop. There is no rate limit on the ML
   endpoints.
2. Hindi uses "माध्य" for median.
3. "Multilingual semantic embeddings" overstates LSA.
4. ML failures are silent in the UI. The synthetic note is collapsed. There is a positive "Amount mismatch: None"
   chip when nothing was compared.
5. "Load anomaly demo" overwrites the form without confirmation.
6. `extracted_financial_intent` is not validated against the enum. `service._directory` is accessed from outside.
7. Naive `datetime.now()`. Prior-row leakage in Isolation Forest training. "0.0×" body for tiny amounts.
8. Accessibility gaps in the ML panels and the simulator. Some simulator strings are English only.
9. The production install grows by 147 MB.

## 13. Verdicts

| Feature | Verdict |
|---|---|
| F1 scam classifier | REQUIRES CORRECTION |
| F2 personalised anomaly | PARTIALLY VERIFIED |
| F3 semantic patterns | PARTIALLY VERIFIED |
| F4 recipient impersonation | PARTIALLY VERIFIED |
| F5 intent direction | REQUIRES CORRECTION |

**Readiness:** not ready to merge into `testing-branch`. The lock file is now correct, and ML output never
overrides or downgrades the deterministic payment assessment. The branch first needs the P0 items resolved and the
F1 evidence and F5 false-positive defects corrected.
