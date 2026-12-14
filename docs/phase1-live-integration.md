# Phase 1 consolidated live integration (Task 36.3)

Manual run performed by the developer on **14 December 2026**. **The agent did not execute it and
did not connect to Gemini or Supabase.** This page records what the developer reported. It holds
no connection string, key, password, session id or analysis id. All inputs were synthetic.

## Configuration under test
| Item | Value |
|---|---|
| `AI_PROVIDER` | `gemini` (execution mode `live`) |
| `GEMINI_MODEL` | `gemini-3.1-flash-lite` |
| `PROMPT_VERSION` | `v2` |
| `PERSISTENCE_MODE` | `postgres`, on the project's Supabase PostgreSQL (Session Pooler, `DB_SSL_MODE=require`) |
| Readiness before the run | `ready`. Database and analysis store `operational` |

## Evidence against the Task 36.3 criteria
Task 36.3: *one consolidated live run with Gemini and PostgreSQL: a text analysis, an image
analysis, retrieval after an application restart, one migration. Record results without accuracy
claims.*

| Required part | Expected | Observed (reported) | Result |
|---|---|---|---|
| Text analysis, live | 201, `provider=gemini`, durable, a structured result | see below | met |
| Image analysis, live | 201, image grounding `not_checkable`, durable | see below | met |
| Retrieval after restart | same analysis and result, 200, other session 404, both inputs | see below | met |
| One migration | revision `0001` applied and reported as head | earlier evidence, see below | met, as earlier evidence |

### Live text analysis
Input (synthetic): "Your monthly broadband bill is INR 3200. We have received your previous
payment of INR 1250. Please pay the remaining INR 1950 before 20 December."

| Field | Expected | Observed |
|---|---|---|
| HTTP status | 201 | 201 |
| `status` | `completed` | `completed` |
| `meta.provider`, `meta.model`, `meta.prompt_version` | `gemini`, the configured model, `v2` | `gemini`, `gemini-3.1-flash-lite`, `v2` |
| `meta.persistence` | `durable` | `durable` |
| `detected_language` | `en` | `en` |
| `requested_amount` | 1950.00 INR (the balance the message asks for) | 1950.00 INR |
| `requested_amount_grounding` | `grounded` (the amount appears in the text) | `grounded` |
| `amount_ambiguity` | `false` | `false` |

The report lists only these fields. The roles of 3200 and 1250 were not reported, so this page makes
no statement about them.

### Live image analysis
Fixture: `tests/ai/eval/images/hi_electricity_1200.png` (synthetic Hindi bill).

| Field | Expected | Observed |
|---|---|---|
| HTTP status | 201 | 201 |
| `status` | `completed` | `completed` |
| `meta.provider`, `meta.model`, `meta.prompt_version` | `gemini`, the configured model, `v2` | `gemini`, `gemini-3.1-flash-lite`, `v2` |
| `meta.persistence` | `durable` | `durable` |
| `detected_language` | `hi` | `hi` |
| `requested_amount` | 1200.00 INR | 1200.00 INR |
| `requested_amount_grounding` | `not_checkable` (image amounts are never checked) | `not_checkable` |
| `amount_ambiguity` | `false` | `false` |

### Retrieval after an application restart
The application was restarted, then each analysis was fetched with its own demo session.

| | Status | Same analysis id | Same structured result | Persistence | Different session |
|---|---|---|---|---|---|
| Text | 200 | yes | yes | `durable` | 404 |
| Image | 200 | yes | yes | `durable` | 404 |

### Migration (earlier evidence, not part of this run)
The migration was **not applied during the consolidated run**. It was applied earlier, to the same
project, with `AI_PROVIDER=mock uv run alembic upgrade head`, and `uv run alembic current` reported
`0001 (head)`. The consolidated run used the already-migrated database. See
`docs/supabase-verification.md` for the 14 December 2026 record of that step.

### Earlier TLS and cleanup observations
- PostgreSQL-side TLS, observed earlier: `ssl=true`, TLSv1.3, `TLS_AES_256_GCM_SHA384`.
- `purge-expired` completed and deleted zero records, because none had expired. Real deletion was
  verified only on the local PostgreSQL test suite (`uv run pytest -m db`, 42 passed).

## Assessment
Every element of Task 36.3 is covered. The only qualification is the migration, which is earlier
evidence from the same project rather than a step inside the consolidated run. Definition-of-done
item 8 asks that a migration succeed and be recorded, which it was.

## What this does not show
- **Not an accuracy result.** It is one text and one image, with one run each. No rate or
  accuracy can be derived.
- **Synthetic data only.** No real-world fraud detection accuracy is established.
- **Prompt overlap.** The v2 prompt contains worked examples about bill, paid and balance amounts.
  The text input has the same structure as one of them, with different values. The Hindi fixture is
  not a worked example.
- **Image amounts remain unverified.** `not_checkable` means 1200.00 is only what the model read
  from the picture. Phase 2 needs customer confirmation before using it.
- **No verified merchant or recipient identity.** The backend reports what a message claims. It
  never confirms who will receive a payment.
- **Unreadable PNG.** In the separate image evaluation, one PNG scenario (`unreadable_obscured`) was
  classified `completed` instead of `insufficient_input` (no amount was invented). This run did not
  test that case.
- **Database certificate verification is unverified.** `DB_SSL_MODE=require` encrypts the connection
  and does not verify the server certificate.
- **Supabase Row Level Security and Data API exposure are unverified.**
- **Not covered:** direct connections, transaction pooling, a Render deployment, concurrent load.
- **Timing and token counts were not reported** for this run.
