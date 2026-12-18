# AI/ML model evaluation (6E.AI.2)

Offline evaluation of the five local ML checks after the corrections in
[`aiml-integration-corrections.md`](aiml-integration-corrections.md). The baseline is the original
implementation from `b4f3eff`, audited in [`aiml-integration-audit.md`](aiml-integration-audit.md).

All data is synthetic. No AI provider, database or network was used. **These numbers describe small synthetic
sets written by the project team. They are not real-world accuracy and must not be presented as a fraud
probability.**

Reproduce from `backend/`:

```sh
uv run python scripts/evaluate_ml_models.py              # full report
uv run python scripts/evaluate_ml_models.py --json out.json
uv run pytest tests/ai/test_ml_evaluation.py             # the same sets as regression floors
```

## 1. Data and separation

| | Before (`b4f3eff`) | After |
|---|---|---|
| Training records | 175 (1 exact duplicate) | 338 (no duplicates, enforced at load) |
| English / Devanagari Hindi / Hinglish | 129 / **0** / 46 | 189 / 72 / 77 |
| Legitimate (no label) | 50 | 136 (en 75, hi 31, hinglish 30) |
| Storage | Python list in `dataset.py` | `app/ml/data/scam_dataset.json` |
| Splits | none | `train` 280, `validation` 58 |
| Template families | none | 328 |

The scam scenarios covered are fake KYC, electricity disconnection, fake refunds, cashback bait, job and task
fees, fake customer support, government impersonation, investment schemes, delivery fees, emergency requests and
credential-only requests. Per-category counts range from 17 to 25.

The hard legitimate negatives are:

- bill reminders and overdue reminders;
- completed refunds and genuine cashback;
- bank anti-scam warnings and awareness tips that quote scam wording;
- delivery notices and "nothing to pay" messages;
- salary credits, scheduled maintenance, OTP delivery messages, SIP and FD confirmations, and family messages.

**Separation.**

- A family is a template, its variants and any near-duplicate (difflib ratio ≥ 0.7). Each family sits in one
  split only, and the loader rejects a family that spans two splits.
- The production model trains on `train` and `validation`. Validation is scored by a model trained on `train`
  only.
- Held-out files live under `backend/tests/ai/ml_eval/` and are never trained on:
  - `scam_heldout.json`: 60 cases, 20 per language.
  - `scam_heldout_b.json`: 30 cases in a different style, with SMS abbreviations, typos and indirect wording.
- `scam_regression.json` holds the 46 cases on which the original model failed in the 6E.AI.1 audit. They were
  visible during the corrections, so they are reported separately as regressions.
- The original unit tests that reuse training sentences are kept. They check the model fits its training data,
  not that it generalises.

**Similarity of each evaluation set to the training text** (highest difflib ratio per case):

| Set | Max | Mean |
|---|---|---|
| Held-out A | 0.80 | 0.56 |
| Held-out B | 0.59 | 0.44 |
| Regression | 0.84 | 0.60 |

**Caveats.**

- Held-out A was written by the same author just before the new training data, using the same scenario list. Its
  results are therefore optimistic.
- Held-out A was viewed once while the model was still being developed. After that, only changes driven by the
  validation split were made. One of those, ignoring quoted text inside an advisory, also fixed two held-out
  false positives that had been seen.
- Held-out B was written after the model was final and scored once. Two later generic fixes changed its scores:
  - Bare numbers no longer count as money unless a money verb is present.
  - A Hindi bill anchor was added, prompted by the `hindi_financial` demo fixture.

  The F1 score on held-out B did not change (0.91). The F3 legitimate false-match rate on held-out B went from
  15% to 8%.
- **Validation and held-out B are the most credible figures.**

## 2. Feature 1: scam classifier

Model: TF-IDF (words 1–2, char_wb 3–5) with one-vs-rest Logistic Regression, threshold 0.40. The threshold was
kept after a sweep on the validation split only; 0.40 gave the best F1, 0.90. A message is "flagged" when its
concern level is not NONE.

| Set | n | Precision | Recall | F1 | Legitimate rated HIGH |
|---|---|---|---|---|---|
| Held-out A, before | 60 | 0.70 | 0.83 | 0.76 | 7 of 24 |
| Held-out A, after | 60 | 1.00 | 1.00 | 1.00 (optimistic, see §1) | 0 |
| Held-out B, before | 30 | 0.76 | 0.76 | 0.76 | 3 of 13 |
| **Held-out B, after** | 30 | 0.94 | 0.88 | **0.91** | 0 |
| **Validation, after** (train-only model) | 58 | 0.86 | 0.94 | **0.90** | 0 |
| Regression, before | 46 | 0.64 | 0.75 | 0.69 | 6 of 18 |
| Regression, after | 46 | 0.96 | 0.93 | 0.95 | 0 |

**By language, after** (precision / recall / F1):

| Set | English | Hindi | Hinglish |
|---|---|---|---|
| Validation | 0.90 / 1.00 / 0.95 | 0.75 / 0.60 / 0.67 (5 scams) | 0.82 / 1.00 / 0.90 |
| Held-out B | 1.00 / 0.88 / 0.93 | 0.80 / 0.80 / 0.80 | 1.00 / 1.00 / 1.00 |

Hindi recall was 0.50 on held-out A and 0.40 on held-out B before the corrections. It is now 1.00 and 0.80.

**Category and technique macro-F1, after:**

| Set | Category | Technique |
|---|---|---|
| Validation | 0.65 | 0.66 |
| Held-out B | 0.59 | 0.71 |
| Regression | 0.89 | 0.73 (category was 0.26 before) |

**Remaining errors.**

- Validation false positives (5): a Hinglish request to a friend for ₹250, "Hurry! Renew your subscription", a
  rent reminder, a gym fee reminder and a Hindi delivery-OTP instruction. All are MEDIUM with low-strength
  signals, never HIGH.
- Validation false negatives (2): a Hindi fake traffic-challan fine and a Hindi card-detail (CVV) request.
- Held-out B false positive: a Hindi society maintenance request.
- Held-out B false negatives: an indirect English job-fee pitch and a Hindi refund-approval request.

**Evidence grounding.**

| | Before | After |
|---|---|---|
| Held-out A | 111 of 448 cues (25%) found in the message | 423 of 423 (100%) |
| Regression | 69 of 313 (22%) | 277 of 277 |
| Validation | n/a | 366 of 366 |
| Held-out B | n/a | 150 of 150 |

Cues are now spans copied from the message (see the corrections document). A test asserts this for every
evaluation set.

## 3. Feature 2: anomaly detection

| Scenario | Result |
|---|---|
| Household, history 480, 525, 510, 495, 550, proposed ₹12,000 | Median **510.00**, MAD **15.00**, ratio **23.53**, HIGH (Isolation Forest + baseline) |
| Household ₹520 / ₹600 | NONE |
| Household ₹1,200 | HIGH |
| Household broadband ₹2,500 against a fixed ₹799 plan | HIGH (MAD 0 rule) |
| Salaried professional ₹45,000 tuition, no comparable history | MEDIUM with `no_comparable_history` (was HIGH) |
| Senior citizen ₹0.01 | NONE (was MEDIUM "0.0×") |
| New customer (2 transactions) | `insufficient_history` |

## 4. Feature 3: semantic pattern matching

TF-IDF and TruncatedSVD (latent semantic analysis) with cosine similarity. This is not a transformer and not a
pretrained model. "Recall@2" means the expected pattern is among the top two matches.

| Set | Before | After |
|---|---|---|
| Held-out A scams, Recall@2 (n=33) | 0.88 | 0.91 |
| By language (en / hi / hinglish) | n/a | 0.82 / 0.91 / 1.00 |
| **Held-out A legitimate, false-match rate (n=34)** | **79%** (Hindi 100%) | **3%** (1 Hinglish SIP confirmation) |
| Held-out B scams, Recall@2 (n=17) | 0.59 | 0.71 |
| Held-out B legitimate, false-match rate (n=13) | 31% | 8% |
| Regression awareness messages, false-match rate | 75% | **0%** |
| Regression legitimate, false-match rate | 36% | 9% |
| Regression Hindi / Hinglish, Recall@1 | 1.00 / 1.00 | 1.00 / 1.00 |
| Regression English paraphrases, Recall@1 | 0.56 | 0.56 |
| Library references, Recall@1 | 1.00 | 1.00 |

The no-match decision is now stricter, so English paraphrases with no strong cue go unmatched more often. In
those cases the classifier (F1) still reports the scam.

## 5. Feature 4: recipient impersonation

28 cases in `impersonation_cases.json`, all as expected:

- HIGH, with the correct reference:
  - Sunrise Power Ltd / Sunrlse Power Ltd;
  - Amazon / Amaz0n;
  - Paytm Support / Paytm Supp0rt;
  - lookalike handles (`sunrlse.power@`, `sunrise.p0wer@`);
  - Cyrillic `Аmazon`, `Рaytm Support` and `Ujaӏa Electricity`;
  - `Fl1pkart` and `Arnazon`.
- NONE:
  - exact names and handles;
  - Sunrise Bakery, Paytm Payments Bank and Flipkart Seller Hub;
  - unrelated international names, such as "Сергей Иванов", "Σοφία Shop", "Müller Bäckerei" and
    "Østergaard Møbler". Before the fix, every Cyrillic or Greek name was HIGH.
- MEDIUM is accepted for "Amazon Pay" as a prompt to check.

## 6. Feature 5: payment intent

29 cases in `intent_cases.json`, all as expected: English 19, Hindi 5, Hinglish 5.

These four false HIGH mismatches from the audit are now consistent:

- "I won't be home, please pay the electricity bill";
- "Pay the broadband bill and earn reward points";
- "Pay before the bonus period ends";
- "Pay the bill after adjusting the previous refund".

Refund, cashback, prize and marketplace-sale scams still give CREDIT against DEBIT, a mismatch. Completed or
negated refunds give UNKNOWN, uncertain. `check_only` gives NOT_ESTABLISHED.

## 7. Limits of this evaluation

- The sets are small: 58, 60 and 30 messages, with 5 to 12 scams per language. One message moves a
  per-language figure by 8 to 20 points.
- All data was written by the project team and none comes from real customers. Real messages are longer, noisier
  and adversarial.
- The context rules in `app/ml/context.py` are lexical, in English, Hindi and Hinglish. Unusual phrasing can
  evade them in both directions.
- No live Gemini evaluation was run. The `live_ai` tests remain manual and opt-in.
