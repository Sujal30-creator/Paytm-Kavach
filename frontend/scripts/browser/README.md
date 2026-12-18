# Browser regression suites

Real-browser checks of the Kavach frontend against a local backend in mock AI and in-memory mode. They use plain
Node (22 or later) and a local Chrome or Chromium over the DevTools protocol. There is no test framework and no
extra dependency.

| Suite | Covers |
|---|---|
| `prevent.mjs` | PREVENT: analysis, checkout, recipients, 499 versus 4,999 warning, total due, already paid, recipient mismatch, screenshot confirmation and correction, Hindi home |
| `protect.mjs` | PROTECT: Get help, intake, payment status rules, strict amounts, sensitive details, plan, resources, linked entry, create, dashboard, resume, privacy |
| `protect-edit.mjs` | Editing, stale draft after an edit, closed record, other session, backend restart and outage, create timeout, new session, Hindi, keyboard |
| `resolve.mjs` | RESOLVE: template and AI drafts, consent, preview, copy, review, stale drafts, allowance, failures, external submission, closure, timeline, new-session protection, Hindi, keyboard, expiry |
| `journeys.mjs` | Integration audit journeys A–J end to end (overpayment, recipient, Hindi screenshot, correction, multiple amounts, unpaid help, full resolution, unauthorised, regeneration, failures). With `KAVACH_REVIEW_DIR=<dir>` it also writes 20 curated viewport screenshots to `<dir>/selected` |
| `responsive.mjs` | 10 sizes, English and Hindi, 100% and 200% text, for the help journey and RESOLVE screens, plus reduced motion |
| `unified.mjs` | Unified payment result (6E.AI.3), scenarios A–L: authoritative warnings lead, direction conflicts in the headline, grounded evidence, synthetic anomaly chart, lookalike recipient, unavailable checks [double], stale results after edits, demo overwrite dialog, Hindi at 200% text. With `KAVACH_REVIEW_DIR` it writes the 12 curated review captures |
| `guided.mjs` | Guided demonstration (6F.1): home scenario cards, the seven scenarios through the real pipeline, suggestion only on click, replace dialog, no stale results, Hindi at 320 px and 200% text. 6F.2: "Wrong payment amount", the "View all 7 scenarios" / "Show fewer scenarios" toggle (keyboard, reduced motion), the refund "no amount comparison" context in English and Hindi. With `KAVACH_REVIEW_DIR` it writes six of the 6F.2 review captures |
| `readiness.mjs` | Backend readiness and cold start (6F.2), scenarios A–F [double]: ready at once (one GET, no notice), unreachable then ready, persistently unreachable (bounded, then "Try again"), manual retry, connection lost during a payment check (one attempt, entries kept, nothing resubmitted), Hindi at 320 px and 200% text. The double fails API requests in the page and advances the page clock; the backend itself stays up. With `KAVACH_REVIEW_DIR` it writes the startup and unavailable captures |

Lines in the output are `PASS`, `FAIL` or `INFO`. A label that starts with `[double]` uses a controlled test double
injected into the page (for example a hanging request or a refused clipboard). `[API setup]` means state was
prepared or probed with a direct API call. Everything else is a real interaction with the mock backend.

## Run

1. Build and start the frontend with the API address the suites will use:

   ```sh
   cd frontend
   NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:54672 npm run build
   npx next start -p 54673
   ```

2. In another terminal, run the suites. `KAVACH_START_BACKEND=1` lets them start (and, for the expiry and outage
   scenarios, restart) the backend themselves in mock and memory mode, from a temporary working directory with a
   minimal environment. No `.env` file, database or AI credential is used.

   ```sh
   cd frontend
   KAVACH_START_BACKEND=1 npm run test:browser            # all suites
   KAVACH_START_BACKEND=1 node scripts/browser/run-all.mjs resolve
   ```

   Without `KAVACH_START_BACKEND=1`, start a mock backend yourself on the API address, with `CORS_ORIGINS` set to
   the frontend origin. The restart scenarios are then skipped.

The backend needs its virtual environment at `backend/.venv` (see `backend/README.md`), or set
`KAVACH_BACKEND_PYTHON`.

Every suite first checks, and refuses to run otherwise, that:

- both addresses are loopback (no hosted frontend or API);
- the API answers readiness like a Kavach backend (not some other local server);
- `ai_provider` and `ai_execution_mode` are both `mock` (the suites never use live AI or consume Gemini requests);
- persistence is `memory`, unless `KAVACH_ALLOW_LOCAL_POSTGRES=1` is set for a mock backend you started on the local
  disposable `kavach_test` database (readiness cannot show which database it is, so you confirm it).

Inside the page, any request to an origin other than the configured frontend and API is blocked, so a frontend built
with a different `NEXT_PUBLIC_API_BASE_URL` cannot reach it.

## Waiting for valid states

- `clickFinder` measures the click point only after the target's position has been unchanged for three animation
  frames. The app smooth-scrolls new content into view (for example a fresh complaint draft), and a point measured
  mid-scroll could land on another element.
- `expectState(p, expression, what)` waits for a state and fails with `timed out waiting for <what>` if it never
  arrives. `openDraftOptions` uses it: it waits for the complaint section to settle (not busy, no loading note), then
  opens the options only if they are not already shown, and waits until both draft choices are rendered. Callers then
  index the AI option safely. Before 6E.AI.2 a fixed 200 ms sleep was used here, and a slow render surfaced as
  `Cannot read properties of undefined (reading 'querySelector')`.

## Configuration

| Variable | Default |
|---|---|
| `KAVACH_FRONTEND_URL` | `http://localhost:54673` |
| `KAVACH_API_URL` | `http://127.0.0.1:54672` |
| `KAVACH_START_BACKEND` | unset (use a backend you started) |
| `KAVACH_BACKEND_DIR` | `backend/` of this repository |
| `KAVACH_BACKEND_PYTHON` | `<KAVACH_BACKEND_DIR>/.venv/bin/python` |
| `KAVACH_BROWSER_OUT` | `<system temp>/kavach-browser` (Chrome profile, results, backend log) |
| `KAVACH_SHOTS_DIR` | `<KAVACH_BROWSER_OUT>/shots` |
| `KAVACH_CDP_PORT` | `9567` |
| `CHROME_PATH` | the usual macOS and Linux locations |
| `KAVACH_ALLOW_LOCAL_POSTGRES` | unset (refuse a PostgreSQL backend) |
| `KAVACH_REVIEW_DIR` | unset (journeys: write the curated review screenshots here) |
| `KAVACH_RESPONSIVE_ONLY` | run one responsive combination, for example `en-390-100` |

Screenshots, profiles and results are written outside the repository. Do not commit them.

## Data

`fixtures.json` holds the synthetic messages from `docs/mock-fixture-catalogue.md`. The screenshot cases use the
synthetic images in `backend/tests/ai/eval/images/`. No real personal or payment data is used, and nothing is
sent to an external service: the backend runs with `AI_PROVIDER=mock`.
