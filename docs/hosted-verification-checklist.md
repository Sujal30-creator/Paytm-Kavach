# Hosted verification checklist (developer-run)

Run after following [deployment-guide.md](deployment-guide.md). Synthetic data only: the catalogue messages and the
screenshots in `backend/tests/ai/eval/images/`. Never enter real personal, account or payment details. Record pass or
fail, HTTP status and rough timings; never record keys, connection strings, session or incident ids.

`<api>` = `https://<service>.onrender.com`, `<web>` = `https://<project>.vercel.app`.

## Part 1. Public demo (mock AI, memory)

### Infrastructure

| Check | Expected | Fail if |
|---|---|---|
| `GET <api>/health` | 200 `{"status":"ok"}` (the first call after idle may take about a minute: Free spin-up) | non-2xx after spin-up |
| `GET <api>/api/v1/health/ready` | 200; modes `mock` / `mock` / `memory` | `gemini`, `live` or `postgres` |
| `<web>` loads over https | home page; footer "Backend mode: Demo data" | "Live AI mode" or "Status unavailable" |
| API base URL | DevTools Network: requests go to `<api>/api/v1/…` over https | any request to `localhost`, `127.0.0.1` or http |
| CORS preflight (curl in the guide) | `access-control-allow-origin: <web>` | missing, or `*` |
| Unlisted origin (same curl, `Origin: https://example.com`) | no allow-origin header | allowed |
| Console | no errors on load and through the journeys | errors other than intended 4xx in failure checks |

### Journeys

| Journey | Expected |
|---|---|
| PREVENT English: sample "electricity bill of INR 499…", Analyse, ₹4,999 to Sunrise Power Ltd | "You may be paying ₹4,500 extra"; recipient described as a synthetic directory match, not verified |
| "Use the requested amount", check again | no detected mismatch |
| Recipient mismatch: the ₹799 gas sample, ₹799, Sunrise Power Ltd | "The selected recipient is different" with a zero amount difference |
| PREVENT Hindi screenshot: switch to हिन्दी, upload `hi_electricity_1200.png`, ₹12,000, confirm ₹1,200 | confirmation first, then "आप ₹10,800 अतिरिक्त भुगतान कर सकते हैं" |
| Customer correction: same screenshot, "None of these", ₹1,250 | ₹10,750; "corrected by you" shown |
| PROTECT: Get help from the ₹4,999 warning, "I made the payment", ₹4,999 / ₹499 | nothing preselected; plan with ₹4,500 reported difference; official links open only when clicked, in a new tab |
| RESOLVE: create the incident; Complaint, Create a standard draft | "Kavach standard template" with ₹4,999, ₹499 and ₹4,500 |
| Mock AI draft: Prepare another draft, Prepare with AI | the disclosure says an offline demo generator is used; consent box unticked; label "Demo AI generator (offline, simulated)"; allowance 3 → 2 |
| Copy and review | Copy complaint pastes the draft text; "I have reviewed this draft" recorded |
| Submission and closure | "Reported by you · Not verified by Kavach"; close → "Closed by you", read-only |
| Session isolation | `curl -H "X-Demo-Session-Id: <new random UUID>" <api>/api/v1/incidents/<id>` → 404 `incident_not_found` (take the id from the Network panel; do not record it) |
| Reload and restart limits | after a full page reload the incident cannot be reopened (no list endpoint); after a Render restart or spin-down, Resume shows "no longer available" (memory). Both are expected |
| Mobile | a phone-width window or a real phone: no sideways scrolling; dialogs centred |
| Latency | note rough times; mock answers should take well under a second once the service is awake |
| No provider calls | readiness stays `mock`; nothing in the Network panel goes anywhere except `<web>` and `<api>` |
| No payment or submission | no page claims a payment was made or a complaint was sent |

## Part 2. Controlled live demo (Gemini, PostgreSQL), team only

Only on a backend the team controls (local, or a separate hand-made Render service whose URL is not shared). Billable.

| Check | Expected | Fail if |
|---|---|---|
| Spend control set first | Gemini project spend cap and a small Prepay balance with auto-reload off (or a monthly auto-charge limit) | none set |
| Readiness | `gemini` / `live` / `postgres`, database `operational`, AI provider `configured`; footer "Live AI mode" | mock or memory |
| Migration | `alembic current` = `0004 (head)` (developer, read-only) | anything else |
| Journeys | follow [live-verification-checklist.md](live-verification-checklist.md) F–K | |
| AI calls | 3 operations for the core journey (text, AI draft, image), up to 2 attempts each | more than planned (repeat presses, "Check again in …") |
| AI label | "AI-assisted wording", never "Demo AI generator" | wrong label |
| Restart | the same session reads the incident back | 404 for the same session |
| After the session | suspend the hosted live service or stop the local backend | left running publicly |
