---
inclusion: always
---

# Structure

## Repository layout
```
Paytm-Kavach/
├── backend/            # FastAPI app, AI layer, DB, tests (Developer 1)
├── frontend/           # Next.js app (Developer 2, later)
├── docs/               # Architecture notes, API notes, demo script
├── .kiro/
│   ├── steering/       # Always-included project guidance
│   └── specs/          # Approved feature specifications
├── AGENTS.md           # Entry point for non-Kiro coding agents
└── README.md
```

Planned backend layout (create files only when a spec milestone needs them; the authoritative layout is in `.kiro/specs/backend-ai-foundation/design.md`):
```
backend/
├── pyproject.toml          # uv project definition (single source of dependencies)
├── uv.lock                 # committed lock file
├── alembic.ini
├── alembic/
├── .env.example
├── app/
│   ├── main.py             # create_app() application factory
│   ├── core/               # Settings, logging, errors, middleware, limits, redaction
│   ├── api/                # deps.py, /health, v1/ routers
│   ├── schemas/            # Public Pydantic request/response models
│   ├── services/           # Business logic, deterministic checks, orchestration
│   ├── repositories/       # Repository interface, in-memory and PostgreSQL implementations
│   ├── db/                 # Async engine and SQLAlchemy models
│   ├── ai/                 # Provider interface, mock, Gemini, wire schema, prompts, retry
│   └── ml/                 # Later: anomaly detection
└── tests/
    ├── unit/
    ├── api/
    ├── ai/
    └── db/
```

## Application architecture
Modular monolith. A request flows: route, service, (repository | AI pipeline), response schema.

## Module responsibilities
- `api`: HTTP only. Parse and validate requests, call a service, return a response schema. No business logic or database queries.
- `services`: Business rules, orchestration, deterministic checks (amount comparison, risk aggregation).
- `schemas`: Pydantic models for API contracts.
- `repositories`: Repository interface plus in-memory and PostgreSQL implementations. The only layer that touches a database session.
- `db`: Async engine/session factory and SQLAlchemy table definitions.
- `ai`: Provider interface and typed errors, mock and Gemini providers (vendor SDK code only inside the provider), the provider-facing wire schema, versioned prompts, and the retry helper.
- `core`: Settings, logging, custom exceptions, error handlers.

## Dependency direction
`api` -> `services` -> `repositories` and `ai` (provider interface).
- Lower layers never import from higher layers.
- `services` do not import FastAPI.
- `ai` does not import services, repositories or API code.
- Providers are injected (FastAPI dependencies), not imported by name inside services.
- Avoid circular imports. Shared types go in `schemas` or `core`.

## API naming conventions
- Business API base path `/api/v1`. `GET /health` (liveness) is the one intentional unversioned exception, so platform health checks stay stable across API versions.
- Readiness: `GET /api/v1/health/ready`.
- Resource paths are lowercase, kebab-case. For this API the analysis resource is intentionally named `analysis` (not pluralised): `POST /api/v1/analysis/text`, `POST /api/v1/analysis/image`, `GET /api/v1/analysis/{analysis_id}`. Other resources in later phases use plural nouns, for example `/api/v1/payments`, `/api/v1/grievances`.
- Actions that are not CRUD use a sub-resource verb sparingly: `/api/v1/payments/{id}/review`.
- JSON fields use `snake_case`. Money is a decimal string with an explicit `currency`.
- Standard error body, used for every error response:
  `{ "error": { "code": "stable_machine_readable_code", "message": "Human-readable message", "details": null, "request_id": "request-identifier" } }`

## File naming conventions
- Python: `snake_case.py`, singular module names for a concept (`payment.py`), classes in `PascalCase`.
- Prompts: `ai/prompts/v1/<task>.md` (or `.txt`). A prompt change that alters behaviour gets a new version folder.
- Tests: `test_<module>.py` mirroring the app path.
- Specs: `.kiro/specs/<feature-name>/` in kebab-case.
- Migrations: Alembic-generated, with a descriptive message.

## Git workflow
- Branches: `main` (stable/demo), `testing-branch` (integration and verification), `sujal-backend-branch` (backend development), `feature/frontend` (frontend).
- Backend work happens on `sujal-backend-branch`. Merge into `testing-branch` after tests pass, then into `main`.
- Agents must not commit, push, merge or switch branches unless asked.
- Do not touch `frontend/` from backend work, and the reverse.
- Never commit secrets, `.env`, `.venv`, or user uploads.

## Testing organisation
- `backend/tests/` mirrors `app/`. Subfolders: `unit`, `api`, `ai`, `db`.
- Shared fixtures in `conftest.py`. Mock AI provider is the default test provider.
- Markers: `db`, `live_ai`. Both are excluded from the default run.
- Every deterministic rule has unit tests including boundary cases (equal amounts, off-by-paise, currency mismatch).
