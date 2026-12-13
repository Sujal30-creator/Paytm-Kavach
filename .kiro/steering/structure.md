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

Planned backend layout (create only when a spec calls for it):
```
backend/
├── pyproject.toml
├── alembic.ini
├── alembic/
├── .env.example
├── app/
│   ├── main.py             # App factory, router registration
│   ├── core/               # Settings, logging, exceptions, error handlers
│   ├── api/v1/             # Route modules and router aggregation
│   ├── schemas/            # Pydantic request/response models
│   ├── services/           # Business logic
│   ├── db/                 # Engine, session, base
│   │   ├── models/         # SQLAlchemy models
│   │   └── repositories/   # Data access
│   ├── ai/
│   │   ├── providers/      # base interface, mock, gemini, openai
│   │   ├── prompts/        # Versioned prompt files, e.g. v1/
│   │   ├── pipelines/      # Multi-step AI workflows
│   │   └── schemas/        # Structured AI output models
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
- `db/models`: SQLAlchemy table definitions.
- `db/repositories`: Queries and persistence. The only layer that touches the session.
- `ai/providers`: Vendor-specific calls behind one interface.
- `ai/prompts`: Prompt text, versioned.
- `ai/pipelines`: Compose prompts, providers and validation into a task such as message analysis.
- `ai/schemas`: Models that AI output must conform to.
- `core`: Settings, logging, custom exceptions, error handlers.

## Dependency direction
`api` -> `services` -> `repositories` and `ai/pipelines` -> `ai/providers`.
- Lower layers never import from higher layers.
- `services` do not import FastAPI.
- `ai/providers` do not import services, repositories or API code.
- Providers are injected (FastAPI dependencies), not imported by name inside services.
- Avoid circular imports. Shared types go in `schemas` or `core`.

## API naming conventions
- Base path `/api/v1`.
- Plural, lowercase, kebab-case nouns: `/api/v1/message-analyses`, `/api/v1/payments`, `/api/v1/grievances`.
- Actions that are not CRUD use a sub-resource verb sparingly: `/api/v1/payments/{id}/review`.
- JSON fields use `snake_case`. Money is a decimal string with an explicit `currency`.
- Standard error body: `{ "error": { "code": "...", "message": "...", "details": null } }`.
- Health: `GET /api/v1/health`.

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
