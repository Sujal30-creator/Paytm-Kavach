---
inclusion: always
---

# Technology

## Stack
Backend: Python 3.11, FastAPI, Uvicorn, Pydantic, Pydantic Settings, SQLAlchemy 2.x (async), Alembic, asyncpg, PostgreSQL on Supabase, HTTPX, Pytest, Ruff.

AI: Google Gemini through `google-genai` (initial provider), Pillow for image validation, OpenAI (optional alternative), a provider-independent interface, Pydantic-validated structured outputs, multimodal text and screenshot input, version-controlled prompts, and a mock provider for offline work and tests.

ML: scikit-learn, pandas, NumPy. Isolation Forest is reserved for a later anomaly detection feature (Phase 4).

Frontend (later, Developer 2): Next.js, TypeScript, Tailwind CSS, shadcn/ui, Framer Motion.

Deployment: Render (backend), Vercel (frontend), Supabase (database).

Not allowed at this stage: LangChain, LangGraph, Redis, Celery, vector databases, microservices. Adding any of them needs an explicit decision recorded in a spec.

## Dependency management
- `uv` is the package and environment manager. Dependencies are declared only in `backend/pyproject.toml`, and `backend/uv.lock` is committed. Do not maintain `requirements.txt` as a separate source of versions. If a platform needs one, generate it from the lock file and label it generated.
- Separate runtime dependencies from dev dependencies (pytest, ruff).
- Provider SDKs and ML libraries (scikit-learn, pandas, NumPy) are added only when the feature that needs them is implemented. The Gemini provider uses the official `google-genai` SDK (async interface). Do not use the deprecated `google-generativeai` package. HTTPX is a development dependency for tests unless runtime code needs it directly.
- Pin versions with compatible ranges. Do not add a dependency for something the standard library or an existing dependency does.
- The virtual environment lives at `backend/.venv` and is git-ignored.

## Development environment
- Python 3.11. Work from `backend/`.
- The app must start locally with no AI credentials and no database. `GET /health`, `GET /api/v1/health/ready` and mock-mode AI must work in that state.
- Database-dependent features need `DATABASE_URL`. Tests that touch the database must be marked and skippable.
- Commit `.env.example` only. Real `.env` files are git-ignored and never created by agents with real credentials.

## Configuration principles
- All configuration comes from environment variables through a single Pydantic Settings class.
- No hardcoded model identifiers, API keys, database credentials, or production URLs. Model names, provider choice, timeouts, CORS origins and limits are settings.
- `AI_PROVIDER` selects `mock`, `gemini` or `openai`. Live providers fail loudly on missing credentials. Never silently fall back to mock in live mode.
- Secrets are wrapped in `SecretStr` and never logged.
- Settings are validated at startup. Mock mode must not require live keys.

## Testing strategy
- Pytest with `pytest-asyncio` (or AnyIO) for async code.
- Unit tests: deterministic logic (amount comparison, risk aggregation, validation) with no network.
- Contract tests: AI provider interface against the mock provider, and schema validation of AI outputs including malformed outputs.
- API tests: FastAPI `TestClient`/`httpx.AsyncClient` against the app in mock mode.
- Database tests: separate, marked `db`, run against a test database, not Supabase production data.
- Live AI tests: marked `live_ai`, off by default, never run in CI without explicit opt-in.
- Ruff for lint and format. Tests and Ruff must pass before merging to `testing-branch`.

## Deployment strategy
- Backend on Render as a web service running Uvicorn. Frontend on Vercel. Database on Supabase PostgreSQL.
- Configuration through the platform's environment variable settings. CORS origins come from settings.
- Migrations with Alembic, run as an explicit deploy step. Back up before destructive migrations.
- Deploy in Phase 5, but keep the app deployable (health endpoint, env-driven config) from Phase 1.

## Technical decisions
- Modular monolith. One deployable backend.
- Async-first for network and database I/O. Use sync code for pure computation.
- REST API versioned under `/api/v1`.
- Money is `Decimal` in Python and `NUMERIC` in PostgreSQL. Never `float`. Currency is explicit (INR default).
- Pydantic schemas are separate from SQLAlchemy models.
- Prompts are files under version control, not inline strings.
- Repositories wrap database access. Services own business rules. No raw SQL built from user input.
