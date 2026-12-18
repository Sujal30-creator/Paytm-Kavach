# Paytm Kavach

**You expect a ₹2,000 refund. The request says ₹2,000. Would approving it send money or receive it?**

Paytm Kavach compares a payment request with the action a customer is about to take. It explains mismatches in English or Hindi and helps customers who already paid prepare a complaint for review.

[Open the public demo](https://paytm-kavach.vercel.app) · [Model evaluation](docs/aiml-model-evaluation.md) · [Deployment guide](docs/deployment-guide.md)

**Team Rocket** · Sujal Vaishnav, Sakshi Vishwakarma and Swayam Raut

Problem Statement 7 · Cross Cutting Plays

> Hackathon prototype. Use synthetic examples only. Never enter real credentials, payment details or personal screenshots. Kavach cannot move money, verify a recipient, submit a complaint or guarantee recovery.

## Try the refund example

1. Open **A suspicious refund** under **Explore Kavach with sample scenarios**.
2. Select **Analyse request**, review the message and choose **Continue to demo payment**.
3. Select **Use this suggestion** to simulate approving a collect request.
4. Choose **Check this payment**. The warning explains that you expected money to come in, while the selected action would send it out.

If you see **Getting Kavach ready**, you can explore the examples while the API starts. If the connection fails, choose **Try again**. The readiness monitor repeats only the status check.

## Seven guided scenarios

Choose **View all 7 scenarios** on the homepage to reveal the full list.

| Scenario | What to look for |
| --- | --- |
| Wrong payment amount | A ₹499 request and a ₹4,999 entry differ by ₹4,500. Use the requested amount and check again. |
| A suspicious refund | The amounts match, but the selected action sends money in the wrong direction. |
| Pressure to pay now | Compare highlighted phrases with the original disconnection threat. |
| A lookalike recipient | Compare the spelling of `sunrise` and `sunrlse` in the two handles. |
| An unusual monthly bill | Compare ₹12,000 with a typical ₹510 payment in a synthetic profile. |
| A Hindi electricity bill | Confirm ₹1,200 from the screenshot before comparing it with ₹12,000. The potential difference is ₹10,800. |
| Already paid? | Start a protection plan without a previous check or a saved incident. |

## From a warning to a complaint

**Prevent.** Paste a sample message or select a synthetic screenshot. Review the extracted details, enter a proposed payment and inspect the evidence behind each warning.

**Protect.** Choose **Get help** from a result or the homepage. The customer reports whether a payment happened. Kavach uses those answers to separate immediate steps from follow-up tasks and explain the purpose of each official resource.

**Resolve.** Save an optional demo incident, prepare a standard or assisted draft, review the wording and copy it. Assisted drafting requires consent each time. The timeline records what the customer reports sending elsewhere. Closing the record makes it read-only.

## How the checks work

The Next.js and TypeScript frontend calls a Python 3.11 FastAPI backend. Python uses decimal arithmetic for amounts. A required confirmation or strong deterministic warning takes priority. Optional findings can draw attention to additional risks. Failed checks appear as unavailable.

| Check | Method |
| --- | --- |
| Message wording | TF-IDF features and logistic regression identify cues quoted from the input. |
| Familiar patterns | Text similarity compares wording with a library of scam examples. |
| Unusual amount | Isolation Forest and historical summary statistics use earlier synthetic payments. |
| Recipient spelling | Name and handle comparisons flag substitutions and visually similar characters. |
| Payment direction | Clause-level rules compare the expected direction with the selected action. |

### What runs where

| | Public demo | Separate developer verification |
| --- | --- | --- |
| Application | Vercel frontend and Render API | Local frontend and API |
| Extraction and assisted drafting | Prepared sample responses | Live Gemini with synthetic inputs |
| Storage | Temporary process memory | PostgreSQL on Supabase |

The public backend runs the local ML checks. A backend restart clears in-memory records. Reloading the page can lose access to the current journey. The developer test separately verified same-session incident retrieval after a backend restart. See the [live integration report](docs/final-live-integration-verification.md).

## Run locally

Use Python 3.11, uv, Node.js 24 and npm. The mock setup needs no API key or database. Run these commands from a fresh checkout in two terminals.

**Terminal 1 — API**

```sh
cd backend
uv sync --locked
APP_ENV=local AI_PROVIDER=mock PERSISTENCE_MODE=memory \
  uv run uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000
```

**Terminal 2 — frontend**

```sh
cd frontend
npm ci
NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8000 npm run dev
```

Open [localhost:3000](http://localhost:3000). The default CORS configuration expects that exact browser origin. Check [API readiness](http://127.0.0.1:8000/api/v1/health/ready) if the page cannot connect.

## Verification and limits

Run these from the repository root after installing dependencies.

```sh
(cd backend && uv run pytest)
(cd backend && uv run python scripts/evaluate_ml_models.py)
(cd frontend && npm run lint && npm run typecheck && npm test)
```

Follow the [browser test instructions](frontend/scripts/browser/README.md) for the production-build regression suite. Use a loopback mock backend. The [backend guide](backend/README.md) covers separate database and provider tests.

- **Model evaluation.** On a separate set of 30 synthetic messages, the classifier scored 0.94 precision, 0.88 recall and 0.91 F1. The small sample and limited Hindi coverage constrain what these scores establish about real-world performance.
- **Startup.** Production builds train static models and check equivalence before deployment. Runtime loads validated artifacts. Two observed Render runs took 131.2 seconds and 26.3 seconds respectively from start command to application readiness, before and after optimisation. These timings exclude any earlier platform wake-up delay.
- **Release checks.** The optimisation run reported 3,376 offline backend tests, 153 local PostgreSQL tests, 296 frontend unit tests and 1,007 browser checks passing. The browser suite used mock AI and included simulated failures.

## Deployment notes

Set the public API origin before building the frontend. Configure the exact frontend origin on the backend. Use one worker for the in-memory demo. Keep credentials out of the public setup. The prototype lacks account authentication and requires additional access controls before handling personal data.

[Frontend setup](frontend/README.md) · [Environment settings](docs/deployment-environment-matrix.md) · [Build-time model generation and rollback](docs/ml-cold-start-optimisation.md)
