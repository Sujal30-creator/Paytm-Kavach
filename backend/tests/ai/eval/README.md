# Synthetic evaluation dataset

`cases.jsonl` holds 42 labelled synthetic cases (one JSON object per line): 34 text messages and 8
screenshots. Five of the text cases (`txt-030` to `txt-034`) are **demonstration fixtures** for the
payment verification demo (`txt-034` demonstrates the payment-direction check). They are not independent evaluation evidence. All data is invented. Organisations are fictional and there are no real names,
accounts or numbers.

Each case records `id`, `input_type`, the `text` or the screenshot scenario id in `image`,
`language`, `category`, the expected result (`status`, optional `financial_intent`, `amounts` as
`[decimal string, role]`, `requested_amount`, `amount_ambiguity`, `requested_amount_grounding`),
the `mock_fixture` that must agree with it, `prompt_overlap` and a `rationale`.

Categories: routine bills, misleading urgent messages, payment confirmations, unambiguous and
ambiguous multiple amounts, missing information, amounts in words, non-financial text,
insufficient input, prompt-injection attempts, and the eight screenshot scenarios in
`images/manifest.json` (PNG and JPEG q90 files, see `images/`).

## What the tests check (`tests/ai/test_eval_dataset.py`)
- the file parses and the required categories and languages are present;
- expected values are internally consistent (for example a requested amount exists only when
  exactly one amount has the role `requested`, and two requested amounts mean ambiguity);
- every mock fixture sample, and every screenshot fixture, appears in the dataset, and the mock
  provider plus post-processing produce exactly the expected result;
- screenshot cases agree with `images/manifest.json`;
- the `prompt_overlap` labels are true.

## No accuracy figures
**No accuracy figure exists for this dataset.** It has not been run against a live model. The
mock agreement test only proves that the fixtures and the post-processing agree with the labels.
Any figure in documentation must come from a recorded run (provider, model, prompt version, date).

## Overlap with the prompt's worked examples (limitation)
The v2 system prompt contains worked examples, and some earlier live results used cases that
repeat them. These cases are weaker independent evidence for a live model, and are labelled:
- `verbatim`: the text appears word for word in the v2 prompt (`txt-006`, "Transfer either INR 500
  or INR 1000."). The earlier live competing-amounts text case used the same sentence.
- `close`: the same structure, wording or values as a prompt example, rendered as a screenshot
  (`img-003` Hinglish gas bill, `img-004` fee notice with 4,500, 2,000 and 2,500, `img-005` payment
  confirmation of 700 on 3 Jan, `img-006` either/or amounts of 500 and 1,000, and the demonstration
  receipt `txt-033`).

The other cases use different wording and values (`txt-014` to `txt-032`, `img-001`, `img-002`,
`img-007`, `img-008`, and the remaining mock-backed samples). Do not report a single pass rate
over the whole file without also reporting the labelled subsets separately.
