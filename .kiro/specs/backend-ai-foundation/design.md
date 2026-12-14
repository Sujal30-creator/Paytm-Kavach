# Design: Backend and AI Foundation (Phase 1)

Spec: `backend-ai-foundation`
Status: Approved with refinements (Phase 1.2C)
Requirements: `requirements.md` (Revision 3)
Branch: `sujal-backend-branch`

This document describes how Phase 1 will be built. It contains schemas, contracts and diagrams, not application code. Package versions were checked against PyPI on 2026-12-13. The `google-genai` behaviour described in section 7 was checked against the 3.9.0 package source and its published documentation.

## 1. Goals, scope and key decisions

Goals:
- A backend that runs, is documented and is testable with no credentials (mock AI, in-memory storage).
- The same AI pipeline works with Gemini and with PostgreSQL by configuration only.
- Extraction output that Phase 2 can compare against a simulated payment without reworking Phase 1.
- Milestones that each leave the repository working and tested.

Key decisions (details in the sections referenced):

| Decision | Choice | Section |
|---|---|---|
| Shape | Modular monolith, application factory, FastAPI dependency injection | 2 |
| Schemas | Three layers: provider wire schema, internal result, public response | 5 |
| Money | `Decimal` in code, decimal strings in JSON, no `float` anywhere | 5 |
| Requested amount | Derived in Python from amount roles and grounding, never chosen by position or size | 5.4 |
| Gemini | Official `google-genai`, async client, injected into the provider, SDK retries disabled | 7 |
| Retries | One place (application code), one shared time budget | 11 |
| Persistence | `AnalysisRepository` with in-memory and PostgreSQL implementations; JSONB result plus relational lifecycle columns | 10 |
| Supabase | Session Pooler first; short-lived sessions per operation | 10 |
| Sessions | Client UUID header, only a SHA-256 key is stored | 12 |
| Privacy | No raw input stored; redaction of model-written strings before persistence | 8, 12 |
| Cost protection | In-process global rate limit and concurrency cap, no Redis | 11, 12 |

## 2. Architecture overview

### 2.1 System boundaries

- Inside the boundary: one FastAPI process (Uvicorn), one in-process repository (memory or PostgreSQL client), one AI provider object.
- Outside the boundary: the Next.js frontend (separate origin, CORS), Google's Gemini API (live mode only), Supabase PostgreSQL (postgres mode only).
- The backend makes outbound calls only to Gemini and PostgreSQL. It never fetches URLs found in input.

### 2.2 Component diagram

```mermaid
flowchart LR
    FE[Next.js frontend\nor Swagger UI / curl] -->|HTTPS JSON / multipart| MW

    subgraph Backend [FastAPI process]
        MW[Middleware\nCORS, request context,\nrequest-body byte limit]
        API[API routers\n/health, /api/v1/*]
        DEPS[Dependencies\nsession key, service, limits]
        SVC[AnalysisService]
        POST[Post-processing\nmoney, grounding,\ninvariants, redaction]
        IMG[Image pipeline\nPillow, worker thread]
        PROV{{AIProvider interface}}
        MOCK[MockProvider\nfixtures]
        GEM[GeminiProvider\ngoogle-genai async]
        REPO{{AnalysisRepository interface}}
        MEM[InMemoryRepository]
        PG[PostgresRepository\nSQLAlchemy async + asyncpg]
        MW --> API --> DEPS --> SVC
        SVC --> IMG
        SVC --> PROV
        SVC --> POST
        SVC --> REPO
        PROV --- MOCK
        PROV --- GEM
        REPO --- MEM
        REPO --- PG
    end

    GEM -->|HTTPS| GEMINI[(Gemini API)]
    PG -->|Session Pooler| SUPA[(Supabase PostgreSQL)]
```

### 2.3 Internal dependencies

Direction (lower layers never import upwards):

```
api  ->  services  ->  repositories (interface)  ->  db (postgres implementation only)
                  ->  ai (provider interface, wire schema, errors, retry)
                  ->  schemas, core
ai/gemini.py -> google-genai   (the only module that imports the SDK)
db/*, repositories/postgres.py -> sqlalchemy, asyncpg   (the only modules that import them)
```

`services` never import FastAPI. `ai` never imports `services`, `repositories` or `api`. `schemas` and `core` import nothing from the layers above them.

### 2.4 External dependencies

| Dependency | Used by | Present when |
|---|---|---|
| Gemini API (`google-genai`) | `ai/gemini.py` | `AI_PROVIDER=gemini` |
| Supabase PostgreSQL (Session Pooler) | `db/engine.py`, `repositories/postgres.py` | `PERSISTENCE_MODE=postgres` |
| Pillow | `services/image_input.py` | image endpoint |

### 2.5 Operating modes

Four combinations, all selected by environment variables (section 4.3). `AI_PROVIDER=mock` with `PERSISTENCE_MODE=memory` is the local default and needs nothing else.

### 2.6 Application startup and shutdown

1. `create_app(settings=None)` loads and validates `Settings`. Invalid or incomplete configuration raises a configuration error and the process exits. No secret value is printed.
2. Logging is configured (JSON lines, allow-listed fields).
3. The FastAPI app is created with a lifespan handler, CORS middleware, the request-context middleware, exception handlers and routers.
4. Lifespan start builds an `AppContainer` stored on `app.state`:
   - prompt registry (reads the prompt files for `PROMPT_VERSION`; missing files fail startup),
   - AI provider (`MockProvider`, or `GeminiProvider` with an SDK client),
   - repository (`InMemoryRepository`, or `PostgresRepository` with an async engine; the engine connects lazily, so an unreachable database does not stop startup),
   - limiters (concurrency guard, rate limiter),
   - clock (an injectable `now()` used for timestamps and expiry).
5. Lifespan shutdown closes the provider (`await client.aio.aclose()` for Gemini) and disposes the engine.

### 2.7 Request lifecycle

1. The request-context middleware assigns the request ID and records the start time. A body-limit wrapper counts the bytes actually received and rejects a body above the route's limit with 413 (it also rejects an oversized declared `Content-Length` immediately).
2. CORS middleware handles preflight and adds headers.
3. The router selects the route. Dependencies run: settings, container, session key (for analysis routes). Live admission control (rate limit, concurrency slot) runs inside the service, only for live providers.
4. The route validates the request model and calls one `AnalysisService` method. Routes contain no business logic.
5. The service runs the pipeline (section 8) and returns a response model.
6. The route sets status (201 or 200) and the `Location` header, and FastAPI serialises the response.
7. The middleware logs one allow-listed access entry. Exceptions raised anywhere become the standard error envelope (section 11).

Middleware order, outermost first: CORS, request context. The request-context middleware also catches unhandled exceptions itself and writes the 500 envelope, so the request ID is still available when the response is built.

### 2.8 Dependency injection

`api/deps.py` exposes: `get_settings`, `get_container`, `get_session_key` (validates the header, returns the SHA-256 key), `get_analysis_service` (builds `AnalysisService` from the container, including the live-admission controller, which is a no-op for the mock provider). Tests override any of them through `app.dependency_overrides`, or pass a custom provider or repository to `create_app`.

### 2.9 Sequence diagrams

**1. Mock text analysis**

```mermaid
sequenceDiagram
    participant C as Client
    participant A as API route
    participant S as AnalysisService
    participant P as MockProvider
    participant R as InMemoryRepository
    C->>A: POST /api/v1/analysis/text (X-Demo-Session-Id, JSON)
    A->>A: validate header and body (the mock provider never uses live admission)
    A->>S: analyse_text(text, session_key)
    S->>S: normalise text, check length
    S->>P: analyse_text(TextInput)
    P-->>S: ModelExtraction (fixture, no network)
    S->>S: convert, ground amounts, invariants, redact
    S->>R: add(record)
    R-->>S: ok
    S-->>A: AnalysisResponse (meta: provider=mock)
    A-->>C: 201 Created, Location, X-Request-ID
```

**2. Live Gemini text analysis**

```mermaid
sequenceDiagram
    participant C as Client
    participant A as API route
    participant S as AnalysisService
    participant G as GeminiProvider
    participant X as Gemini API
    participant R as Repository
    C->>A: POST /api/v1/analysis/text
    A->>S: analyse_text(text, session_key)
    S->>S: normalise, live admission: rate limit, then concurrency slot (else rate_limit_exceeded or service_busy)
    loop up to 1 + AI_MAX_RETRIES attempts within AI_REQUEST_TIMEOUT_SECONDS
        S->>G: analyse_text(TextInput, attempt_timeout)
        G->>X: generate_content (system prompt, delimited untrusted text, JSON schema)
        X-->>G: JSON text
        G->>G: validate against wire schema
        G-->>S: ModelExtraction
    end
    S->>S: convert, ground, invariants, redact, attach metadata
    S->>R: add(record) (short transaction, none held during the AI call)
    S-->>A: AnalysisResponse
    A-->>C: 201 Created
```

**3. Screenshot analysis**

```mermaid
sequenceDiagram
    participant C as Client
    participant A as API route
    participant S as AnalysisService
    participant I as Image pipeline (worker thread)
    participant P as AIProvider
    participant R as Repository
    C->>A: POST /api/v1/analysis/image (multipart, field "file")
    A->>A: header, content type allow-list
    A->>A: read in chunks up to MAX_IMAGE_BYTES (else 413)
    A->>S: analyse_image(bytes, declared_type, session_key)
    S->>I: process(bytes)
    I->>I: sniff format, check size limits before decode, reject animated,
    I->>I: decode, apply EXIF orientation, re-encode without metadata
    I-->>S: ProcessedImage (JPEG bytes, width, height) or invalid_image
    S->>P: analyse_image(ImageInput)
    P-->>S: ModelExtraction (sufficient_input true or false)
    S->>S: convert, invariants, redact (amounts not_checkable)
    S->>R: add(record)
    S-->>A: AnalysisResponse
    A-->>C: 201 Created
```

**4. Analysis retrieval**

```mermaid
sequenceDiagram
    participant C as Client
    participant A as API route
    participant S as AnalysisService
    participant R as Repository
    C->>A: GET /api/v1/analysis/{id} (X-Demo-Session-Id)
    A->>A: validate UUID path and header, compute session key
    A->>S: get_analysis(id, session_key)
    S->>R: get(id, session_key, now)
    alt found, owned, not expired
        R-->>S: record
        S-->>A: AnalysisResponse
        A-->>C: 200 OK
    else missing, expired or other session
        R-->>S: None
        S-->>A: AnalysisNotFound
        A-->>C: 404 analysis_not_found (identical body)
    end
```

**5. Provider failure handling**

```mermaid
sequenceDiagram
    participant S as AnalysisService
    participant Rt as retry helper
    participant G as GeminiProvider
    participant X as Gemini API
    participant E as Error handler
    S->>Rt: call(provider.analyse_text, budget)
    Rt->>G: attempt 1 (timeout = min(attempt, remaining))
    G->>X: generate_content
    X-->>G: 503 ServerError
    G-->>Rt: ProviderUnavailable (no SDK retry)
    Rt->>Rt: transient, budget allows backoff + attempt
    Rt->>Rt: sleep backoff + jitter
    Rt->>G: attempt 2
    G->>X: generate_content
    X-->>G: 503 ServerError
    G-->>Rt: ProviderUnavailable
    Rt-->>S: raise ProviderUnavailable (attempts exhausted)
    S-->>E: exception, nothing persisted, no mock substitution
    E-->>E: map to 503 ai_provider_unavailable, envelope with request_id
```

## 3. Repository structure and dependencies

### 3.1 Backend layout

Files are created only in the milestone that needs them (section 14). No empty packages. No generic base repository or factory classes.

```
backend/
├── pyproject.toml
├── uv.lock
├── .python-version              # 3.11
├── .env.example
├── README.md
├── alembic.ini                  # milestone 1.7
├── alembic/                     # milestone 1.7: env.py (async), versions/
├── scripts/
│   └── run_eval.py              # P1, milestone 1.8
├── app/
│   ├── __init__.py              # APP_VERSION
│   ├── main.py                  # create_app()
│   ├── maintenance.py           # CLI: purge-expired (1.7)
│   ├── core/
│   │   ├── config.py            # Settings, get_settings, mode validation
│   │   ├── errors.py            # AppError hierarchy and error codes
│   │   ├── error_handlers.py    # exception -> envelope
│   │   ├── logging.py           # JSON formatter, log_event allow-list helper
│   │   ├── middleware.py        # request context, request-body byte limit, 500 envelope
│   │   ├── limits.py            # RateLimiter, ConcurrencyGuard
│   │   ├── redaction.py         # sensitive value patterns, handle masking (evidence and log scrubbing)
│   │   └── synthetic_handles.json  # documented synthetic handles allowed to stay unmasked
│   ├── api/
│   │   ├── deps.py
│   │   ├── health.py            # GET /health
│   │   └── v1/
│   │       ├── router.py
│   │       ├── health.py        # GET /api/v1/health/ready
│   │       └── analysis.py      # text, image, retrieval
│   ├── schemas/
│   │   ├── analysis.py          # public models and enums
│   │   ├── errors.py            # ErrorResponse
│   │   └── health.py            # HealthResponse, ReadinessResponse
│   ├── ai/
│   │   ├── errors.py            # typed provider errors
│   │   ├── provider.py          # AIProvider protocol, TextInput, ImageInput
│   │   ├── wire.py              # ModelExtraction (provider-facing schema)
│   │   ├── retry.py             # shared-budget retry helper
│   │   ├── gemini.py            # only module importing google-genai
│   │   ├── mock/
│   │   │   ├── provider.py
│   │   │   └── fixtures/*.json  # synthetic fixtures
│   │   └── prompts/
│   │       ├── loader.py
│   │       └── v1/ system.md, text_task.md, image_task.md
│   ├── services/
│   │   ├── analysis_service.py  # orchestration
│   │   ├── extraction_postprocess.py  # convert, ground, invariants, redact
│   │   ├── money.py             # amount parsing, digit normalisation, grounding
│   │   ├── text_input.py        # normalisation
│   │   ├── image_input.py       # validation and re-encoding (sync, run in a thread)
│   │   └── readiness.py
│   ├── repositories/
│   │   ├── base.py              # AnalysisRepository protocol, AnalysisRecord
│   │   ├── memory.py
│   │   └── postgres.py
│   └── db/
│       ├── engine.py            # engine and sessionmaker factory
│       └── models.py            # AnalysisRecordRow (single table)
└── tests/
    ├── conftest.py              # settings factory, app factory, socket guard, fixtures
    ├── repository_contract.py   # shared contract suite
    ├── unit/                    # config, money, normalisation, redaction, postprocess,
    │                            # limits, retry, logging, memory repository
    ├── api/                     # health, text, image, retrieval, errors, CORS, isolation
    ├── ai/                      # mock provider, fake-SDK Gemini tests, wire schema
    │   └── eval/                # synthetic dataset (cases.jsonl) and consistency test
    └── db/                      # marker `db`: postgres repository, Alembic migration
```

Module responsibilities:

| Module | Responsibility |
|---|---|
| `core/config.py` | One Settings class, mode validation, friendly startup errors |
| `core/errors.py` | `AppError` with `code`, `status`, safe `message`, optional `details`, optional `headers` |
| `core/middleware.py` | Request ID, access log, request-body byte limit on received bytes, 500 envelope |
| `core/limits.py` | In-process sliding-window rate limiter and concurrency guard |
| `core/redaction.py` | Regex-based redaction and payment-handle masking used by evidence minimisation and the log filter |
| `api/*` | Thin routes: parse, call service, set status and headers |
| `schemas/*` | Public contract: request, response, error, health |
| `ai/provider.py`, `ai/errors.py` | Provider contract and typed errors |
| `ai/wire.py` | Provider-facing structured-output schema |
| `ai/gemini.py` | Gemini adapter, SDK error mapping, prompt composition |
| `ai/mock/*` | Deterministic fixtures and selection |
| `ai/retry.py` | Retry under one budget |
| `services/analysis_service.py` | The pipeline in section 8 |
| `services/extraction_postprocess.py` | Pure functions: wire to internal, grounding, invariants, redaction |
| `services/image_input.py` | Pure synchronous image pipeline |
| `repositories/*` | Storage behind one interface |
| `db/*` | SQLAlchemy engine and table definition |

### 3.2 Dependency management

Tool: `uv`. One definition file, `backend/pyproject.toml`, and a committed `backend/uv.lock`. No `requirements.txt`.

Runtime and development dependencies by milestone (versions below are the latest releases on PyPI on 2026-12-13; the lower bounds use those minors, and `uv.lock` records the exact resolved versions. Re-verify each at the milestone that adds it):

| Group | Package | Latest on PyPI | Requires Python | Milestone |
|---|---|---|---|---|
| runtime | `fastapi` | 0.168.0 | >=3.11 | 1.3 |
| runtime | `uvicorn` | 0.56.0 | >=3.11 | 1.3 |
| runtime | `pydantic` | 2.14.4 | >=3.10 | 1.3 |
| runtime | `pydantic-settings` | 2.16.4 | >=3.11 | 1.3 |
| runtime | `google-genai` | 3.9.0 | >=3.11 | 1.5 |
| runtime | `pillow` | 13.0.0 | >=3.11 | 1.6 |
| runtime | `python-multipart` | 0.0.34 | >=3.11 | 1.6 |
| runtime | `sqlalchemy[asyncio]` | 2.1.10 | >=3.11 | 1.7 |
| runtime | `asyncpg` | 0.32.0 | >=3.9 | 1.7 |
| runtime | `alembic` | 1.20.1 | >=3.10 | 1.7 |
| dev | `pytest` | 9.2.0 | >=3.10 | 1.3 |
| dev | `pytest-asyncio` | 1.5.0 | >=3.10 | 1.3 |
| dev | `httpx` | 0.29.0 | >=3.10 | 1.3 |
| dev | `ruff` | 0.17.7 | >=3.7 | 1.3 |

Not added in Phase 1: scikit-learn, pandas, NumPy, OpenAI SDK, structlog, Redis clients, rate-limiting libraries, `google-generativeai`. `httpx` is development-only because runtime code does not import it (the Gemini SDK brings its own transport).

Planned `pyproject.toml` shape (illustrative, finalised in milestone 1.3):

```toml
[project]
name = "paytm-kavach-backend"
version = "0.1.0"
requires-python = ">=3.11"
dependencies = [
  "fastapi>=0.168,<1",
  "uvicorn>=0.56,<1",
  "pydantic>=2.14,<3",
  "pydantic-settings>=2.16,<3",
]

[dependency-groups]
dev = ["pytest>=9.2", "pytest-asyncio>=1.5", "httpx>=0.29", "ruff>=0.17,<0.18"]

[tool.uv]
package = false            # an application, not an installable library

[tool.pytest.ini_options]
asyncio_mode = "auto"
testpaths = ["tests"]
pythonpath = ["."]
markers = ["db: needs a PostgreSQL test database", "live_ai: calls the real Gemini API"]
addopts = "-m 'not db and not live_ai'"

[tool.ruff]
line-length = 100
target-version = "py311"
```

Commands (run from `backend/`):

| Purpose | Command |
|---|---|
| Create or update `.venv` from the lock file | `uv sync` |
| Run locally (mock, memory) | `uv run uvicorn app.main:create_app --factory --reload` |
| Run tests (default, offline) | `uv run pytest` |
| Run database tests | `TEST_DATABASE_URL=... uv run pytest -m db` |
| Lint | `uv run ruff check .` |
| Format check | `uv run ruff format --check .` |
| Add a dependency | `uv add <package>` (runtime) or `uv add --dev <package>` |
| Migrate (1.7) | `uv run alembic upgrade head` |
| Purge expired records (1.7) | `uv run python -m app.maintenance purge-expired` |

`uv sync` reuses `backend/.venv` when its interpreter is compatible (the existing one is Python 3.11.17). Render's start command will be `uvicorn app.main:create_app --factory --host 0.0.0.0 --port $PORT`.

## 4. Settings and operating modes

### 4.1 Settings table

All settings are environment variables read by one `Settings` class. Empty values count as unset. List values are JSON arrays. "Sensitive" means held as a secret type and never displayed.

| Variable | Type | Default | Required when | Validation | Sensitive |
|---|---|---|---|---|---|
| `APP_ENV` | enum `local`, `test`, `staging`, `production` | `local` | never | one of the values | no |
| `APP_NAME` | str | `Paytm Kavach API` | never | 1 to 100 chars | no |
| `DEBUG` | bool | `false` | never | bool | no |
| `API_V1_PREFIX` | str | `/api/v1` | never | starts with `/`, no trailing `/` | no |
| `LOG_LEVEL` | enum | `INFO` | never | DEBUG, INFO, WARNING, ERROR, CRITICAL | no |
| `CORS_ORIGINS` | list[str] (JSON array) | `[]` | never | each entry `scheme://host[:port]`, no path or trailing slash; `*` only when `APP_ENV=local` | no |
| `PERSISTENCE_MODE` | enum `memory`, `postgres` | `memory` | never | one of the values | no |
| `DATABASE_URL` | secret str | none | `PERSISTENCE_MODE=postgres` | scheme `postgresql+asyncpg`, host and database present | yes |
| `DB_POOL_SIZE` | int | 5 | never | 1 to 20 | no |
| `DB_MAX_OVERFLOW` | int | 5 | never | 0 to 20 | no |
| `DB_POOL_TIMEOUT_SECONDS` | float | 10 | never | 1 to 60 | no |
| `DB_POOL_RECYCLE_SECONDS` | int | 1800 | never | 60 to 86400 | no |
| `DB_CONNECT_TIMEOUT_SECONDS` | float | 10 | never | 1 to 60 | no |
| `DB_SSL_MODE` | enum `require`, `disable` | `require` | never | `disable` only when `APP_ENV` is `local` or `test` | no |
| `READINESS_DB_TIMEOUT_SECONDS` | float | 2 | never | 0.5 to 10 | no |
| `AI_PROVIDER` | enum `mock`, `gemini` | `mock` | never | `openai` and others rejected with the supported list | no |
| `GEMINI_API_KEY` | secret str | none | `AI_PROVIDER=gemini` | non-blank | yes |
| `GEMINI_MODEL` | str | none | `AI_PROVIDER=gemini` | non-blank, no whitespace | no |
| `GEMINI_TEMPERATURE` | float | none | never | 0 to 2; unset means the model default | no |
| `PROMPT_VERSION` | str | `v1` | never | directory exists under `app/ai/prompts/` (checked when the prompt registry loads, from milestone 1.5) | no |
| `AI_REQUEST_TIMEOUT_SECONDS` | float | 45 | never | 5 to 120; total budget for all attempts | no |
| `AI_ATTEMPT_TIMEOUT_SECONDS` | float | 25 | never | 2 to 60; not above the total budget | no |
| `AI_MAX_RETRIES` | int | 1 | never | 0 to 2 | no |
| `AI_RETRY_BACKOFF_SECONDS` | float | 1.0 | never | 0.1 to 10 | no |
| `AI_MAX_CONCURRENCY` | int | 4 | never | 1 to 32 | no |
| `AI_RATE_LIMIT_PER_MINUTE` | int | 20 | applies to live requests only; must be > 0 when `AI_PROVIDER=gemini` and `APP_ENV` is `staging` or `production` | 0 to 600; 0 disables it (`local` or `test` only) | no |
| `MAX_TEXT_CHARS` | int | 4000 | never | 100 to 20000 | no |
| `MAX_IMAGE_BYTES` | int | 5242880 | never | 1024 to 20971520 | no |
| `MAX_IMAGE_WIDTH` | int | 4096 | never | 64 to 16384 | no |
| `MAX_IMAGE_HEIGHT` | int | 4096 | never | 64 to 16384 | no |
| `MAX_IMAGE_PIXELS` | int | 12000000 | never | 4096 to 100000000 | no |
| `MAX_MONEY_AMOUNT` | decimal | 10000000 | never | greater than 0, at most 99999999 (8 digits) | no |
| `ANALYSIS_RETENTION_HOURS` | int | 24 | never | 1 to 168 | no |
| `MEMORY_MAX_RECORDS` | int | 1000 | never | 10 to 100000 | no |
| `CLEANUP_BATCH_SIZE` | int | 100 | never | 1 to 1000 | no |

The model identifier is a setting, and the example file leaves it blank. The Gemini API key is read only from the environment.

Format notes written into `.env.example` and the README:
- `CORS_ORIGINS=["http://localhost:3000"]` (JSON array, double quotes). A comma-separated value is rejected with a message showing this format.
- Percent-encode special characters in the database password inside `DATABASE_URL`.
- Supabase Session Pooler URL shape: `postgresql+asyncpg://postgres.<project-ref>:<password>@<pooler-host>:5432/postgres`. Copy the real host and user from the Supabase Connect dialog.

### 4.2 Cross-field validation

Run after field validation, collecting every problem so one startup attempt reports all of them:
- `AI_PROVIDER=gemini` requires `GEMINI_API_KEY` and `GEMINI_MODEL`.
- `PERSISTENCE_MODE=postgres` requires `DATABASE_URL`.
- `AI_ATTEMPT_TIMEOUT_SECONDS <= AI_REQUEST_TIMEOUT_SECONDS`.
- `*` in `CORS_ORIGINS` is rejected unless `APP_ENV=local`.
- Gemini with `APP_ENV` in `staging` or `production` requires `AI_RATE_LIMIT_PER_MINUTE > 0`.
- Error output lists the setting name and rule, never a secret's value. List parse failures show the expected JSON format.

### 4.3 Mode matrix

| AI | Persistence | Needs | Readiness AI | Readiness database | Notes |
|---|---|---|---|---|---|
| mock | memory | nothing | `operational` (mock) | `disabled` | Default. Offline. Frontend development and default tests. |
| gemini | memory | key, model | `configured` | `disabled` | Live AI with ephemeral records. No database needed. |
| mock | postgres | `DATABASE_URL` | `operational` (mock) | `operational` or `unavailable` | Tests the database path without AI cost. |
| gemini | postgres | key, model, `DATABASE_URL` | `configured` | `operational` or `unavailable` | Full live configuration. |

Startup behaviour: invalid or incomplete configuration fails fast. A correctly configured but unreachable database does not stop startup (the engine connects lazily). `/health` stays 200 and `/api/v1/health/ready` returns 503 until the database answers. Analysis requests return `database_unavailable` while it is down. Persistence never switches mode silently.

## 5. Data models and schemas

Three layers keep the provider's structured-output limits away from the public API:

| Layer | Module | Purpose |
|---|---|---|
| Wire schema `ModelExtraction` | `ai/wire.py` | What the model returns. Plain types only. Validated by the provider. |
| Internal and stored result `AnalysisResult` | `schemas/analysis.py` | Post-processed, decimal-safe, redacted. Stored as JSON. |
| Public `AnalysisResponse` | `schemas/analysis.py` | Result plus server-controlled metadata. |

The model never sees or fills server-controlled fields.

### 5.1 Enumerations (string enums, lower snake case)

| Enum | Values |
|---|---|
| `InputType` | `text`, `image` |
| `AnalysisStatus` | `completed`, `insufficient_input` |
| `DetectedLanguage` | `en`, `hi`, `hinglish`, `other`, `unknown` |
| `FinancialIntent` | `payment_request`, `credential_or_otp_request`, `account_verification_request`, `refund_or_reward_offer`, `informational`, `not_financial`, `cannot_determine` |
| `MessageCategory` | `utility_bill`, `bank_or_wallet_notice`, `merchant_or_service_charge`, `personal_payment_request`, `kyc_or_account_update`, `prize_refund_or_offer`, `other_financial`, `not_financial`, `cannot_determine` |
| `AmountRole` | `requested`, `already_paid`, `total_due`, `minimum_due`, `late_fee`, `discount`, `reference`, `other`, `unclear` |
| `Currency` | `INR`, `other` |
| `Grounding` | `grounded`, `not_grounded`, `not_checkable` |
| `AmbiguityIndicator` | `amount_ambiguous`, `requested_amount_ungrounded` (server only); `recipient_unclear`, `organisation_unclear`, `purpose_unclear`, `multiple_possible_intents`, `mixed_language` (model allowed) |
| `ExecutionMode` | `mock`, `live` |
| `Persistence` | `ephemeral`, `durable` |
| `DependencyStatus` | `operational`, `configured`, `unavailable`, `disabled` |

### 5.2 Wire schema (provider-facing)

`ModelExtraction` uses only strings, booleans, string enums, nullable strings and flat lists of small objects. It has no `Decimal`, unions, dictionaries or recursive types, because structured-output support differs between providers.

| Field | Type | Optional | Notes |
|---|---|---|---|
| `sufficient_input` | bool | no | `false` when the input is empty of financial meaning, too short, or an image is unreadable |
| `detected_language` | `DetectedLanguage` | no | |
| `financial_intent` | `FinancialIntent` | no | |
| `message_category` | `MessageCategory` | no | |
| `claimed_organisation` | str | yes (null) | As claimed by the input. Max 120 |
| `claimed_recipient_name` | str | yes | Max 120 |
| `claimed_recipient_handle` | str | yes | For example a UPI ID, as written in the input. Masked by the server before storage (5.5). Max 120 |
| `payment_purpose` | str | yes | Max 200 |
| `amounts` | list of `WireAmount` | no (may be empty) | Max 20 |
| `deadlines` | list[str] | no | Verbatim phrases, max 10 items, 100 chars each |
| `urgency_indicators` | list[str] | no | Short phrases from the input, max 10, 100 chars |
| `evidence` | list[str] | no | Verbatim excerpts, max 20 items, 400 chars each (server trims to 8 and 200) |
| `observed_facts` | list[str] | no | Directly stated in the input. Max 20, 400 chars |
| `inferred_concerns` | list[str] | no | Interpretations. Max 20, 400 chars |
| `missing_information` | list[str] | no | Max 20, 200 chars |
| `ambiguity_indicators` | list of model-allowed `AmbiguityIndicator` | no | |
| `explanation` | str | no | Plain language, max 1500 |
| `suggested_next_steps` | list[str] | no | Max 10, 300 chars |

`WireAmount`: `value` (str, decimal digits as written, for example `"1500"` or `"499.50"`), `currency` (`INR`, `other` or null), `role` (`AmountRole`), `evidence_text` (str or null, max 400).

The wire limits are deliberately looser than the public limits. The server truncates to the public limits (section 5.5) instead of rejecting a response that is slightly too long, so a verbose model does not cause a failed request. Violating a wire limit by a large margin, a missing required field, an unknown enum value, or invalid JSON is malformed output.

Required fields in the provider schema: `_require_all_fields` marks every property of `ModelExtraction` and `WireAmount` as required in the schema sent to the provider (nullable fields stay nullable). Without it `amounts` is optional in the converted schema, so a model could omit it and a message with a payment amount would silently become one with none. Python validation stays lenient for in-process construction, and the Gemini provider additionally treats a response that omits `amounts` (when `sufficient_input` is true) as malformed output, which uses the single retry.

Compatibility with the provider's schema support:
- The Gemini provider passes `ModelExtraction` to the SDK as the response schema and then validates the returned JSON with `ModelExtraction.model_validate_json`. It does not rely on the SDK's parsed object.
- A unit test builds the SDK configuration object offline from `ModelExtraction` (no network), which catches schema constructs the SDK cannot convert. A `live_ai` smoke test confirms the model accepts it.
- The public and internal schemas can change without touching the wire schema, and a new provider only has to produce `ModelExtraction`.

### 5.3 Internal and public schemas

`Money`

| Field | Type | Constraint |
|---|---|---|
| `amount` | `Decimal` (JSON string, for example `"499.00"`) | 0 to `MAX_MONEY_AMOUNT`, at most 2 decimal places, quantised to 2 places, finite |
| `currency` | `Currency` or null | null when unknown |

`ExtractedAmount`: `amount` (decimal string), `currency` (`Currency` or null), `role` (`AmountRole`), `evidence_text` (str or null, max 200, redacted), `grounding` (`Grounding`).

`Evidence`: `text` (str, 1 to 200, redacted), `found_in_input` (bool or null: `true` when the snippet was matched in the submitted text, `null` for images).

`ClaimedRecipient`: `name` (str or null), `handle` (str or null). The whole object is null when both are null. The handle is masked (for example `ky***@upi`) unless it is on the documented list of synthetic fixture handles.

`ExtractedFinancialInformation` (stored as `AnalysisResult`)

| Field | Type | Optional | Server rule |
|---|---|---|---|
| `detected_language` | `DetectedLanguage` | no | from the model |
| `financial_intent` | `FinancialIntent` | no | forced to `cannot_determine` when status is `insufficient_input` |
| `message_category` | `MessageCategory` | no | same |
| `claimed_organisation` | str | yes | redacted; empty string becomes null |
| `claimed_recipient` | `ClaimedRecipient` | yes | name redacted; handle masked unless it is a documented synthetic handle |
| `payment_purpose` | str | yes | redacted |
| `requested_amount` | `Money` | yes | **derived by the server** (5.4) |
| `requested_amount_grounding` | `Grounding` | yes | **derived by the server** (5.4): `grounded` or `not_checkable` when `requested_amount` is present, otherwise null |
| `amount_ambiguity` | bool | no | **derived by the server** (5.4) |
| `amounts` | list[`ExtractedAmount`] | no | max 10; empty when insufficient input |
| `deadlines` | list[str] | no | max 5 items, 100 chars |
| `urgency_indicators` | list[str] | no | max 5, 100 chars |
| `evidence` | list[`Evidence`] | no | max 8 |
| `observed_facts` | list[str] | no | max 8, 200 chars, redacted |
| `inferred_concerns` | list[str] | no | max 6, 240 chars, redacted |
| `missing_information` | list[str] | no | max 6, 200 chars |
| `ambiguity_indicators` | list[`AmbiguityIndicator`] | no | server adds `amount_ambiguous` and `requested_amount_ungrounded`, removes the same values if the model sent them |
| `explanation` | str | no | max 600, redacted |
| `suggested_next_steps` | list[str] | no | max 5, 200 chars, redacted |

`AnalysisMeta` (server-controlled)

| Field | Type | Notes |
|---|---|---|
| `provider` | str (`mock`, `gemini`) | from the provider object |
| `execution_mode` | `ExecutionMode` | `mock` or `live` |
| `model` | str or null | null for mock |
| `prompt_version` | str | for example `v1` |
| `schema_version` | str | `"1"` |
| `external_ai_processing` | bool | `true` for Gemini |
| `persistence` | `Persistence` | `ephemeral` for memory, `durable` for postgres |
| `verification_performed` | bool | always `false` in Phase 1 |
| `request_id` | str | the current request, not stored |

`AnalysisResponse`: `analysis_id` (UUID), `input_type`, `status`, `created_at` (UTC, RFC 3339), `expires_at`, `result` (`AnalysisResult`), `meta` (`AnalysisMeta`).

`TextAnalysisRequest`: `text` (str, required). Hard cap of 20000 characters at the schema level; the configured `MAX_TEXT_CHARS` is checked after normalisation.

`ErrorResponse`: `{ "error": { "code": str, "message": str, "details": object or null, "request_id": str } }`.

`HealthResponse`: `{ "status": "ok", "version": str }`.

`ReadinessResponse`:

| Field | Type |
|---|---|
| `status` | `ready` or `not_ready` |
| `version` | str |
| `modes` | `{ "ai_provider": "mock"/"gemini", "ai_execution_mode": "mock"/"live", "persistence": "memory"/"postgres" }` |
| `dependencies` | `{ "ai_provider": {status}, "database": {status}, "analysis_store": {status} }` with `DependencyStatus` values |

### 5.4 Amount derivation (deterministic)

Applied by `extraction_postprocess.py` after grounding:

1. Parse each wire amount into `Decimal` (accepting digits, `.`, Indian or Western thousands separators, `₹`, `Rs`, `INR`, and Devanagari digits). Anything unparseable is malformed output.
2. Ground each amount against the normalised text (text input only):
   - Normalise the text: map Devanagari digits to ASCII, remove thousands separators between digits, then extract numeric tokens (`\d+(\.\d+)?`) as `Decimal`.
   - `grounded` if the amount equals a token, so `499` matches `499.00` and `1,500` matches `1500`.
   - `not_checkable` if the supporting snippet is a verbatim excerpt that contains no digit (amount written in words), and for all amounts from images.
   - Otherwise `not_grounded`.
3. Demote: any `not_grounded` amount gets role `unclear`.
4. Let R be the amounts with role `requested`, U the amounts with role `unclear`.
   - `len(R) == 1`: `requested_amount = R[0]`, `amount_ambiguity = false`.
   - `len(R) >= 2`: `requested_amount = null`, `amount_ambiguity = true`.
   - `len(R) == 0` and `len(U) >= 1`: `requested_amount = null`, `amount_ambiguity = true`.
   - `len(R) == 0` and `len(U) == 0`: `requested_amount = null`, `amount_ambiguity = false`, and "requested amount" is added to missing information.
5. If a demoted amount had role `requested`, add `requested_amount_ungrounded`. If `amount_ambiguity` is true, add `amount_ambiguous`.
6. Set `requested_amount_grounding` to the grounding of the requested amount (`grounded` or `not_checkable`), or null when `requested_amount` is null.

Repeated extractions of one mention are collapsed before step 4, because a model can list one mention twice. Entries are candidates only when amount, currency and role are identical, and the evidence then decides how many real mentions exist: one quote that occurs once, or a number that occurs once in the text, means one mention (collapse); a number that occurs several times with quotes that do not settle it, or an image or an amount in words that cannot be counted, means the entries may be separate obligations (keep them, and report several requested entries as an ambiguous amount). Example: "Please pay INR 500 towards maintenance and INR 500 towards the electricity bill" keeps two requested entries and has no single requested amount. Amounts are never added together. Different amounts, currencies and roles are never merged. Commas count as thousands separators only in valid Western or Indian grouping, so `4,99` is never read as 499. No step compares amounts by size or position. The roles come from the model, and the grounding and derivation come from Python. Worked examples:

| Message | Amounts after processing | `requested_amount` | `amount_ambiguity` |
|---|---|---|---|
| "Your outstanding bill is INR 1500. You have already paid INR 1000. Please pay the remaining INR 500." | 1500 `total_due`, 1000 `already_paid`, 500 `requested` | 500.00 INR | false |
| "Transfer either INR 500 or INR 1000." | 500 `requested`, 1000 `requested` | null | true |
| Model says requested 5000 but the text never contains 5000 | 5000 `unclear` (`not_grounded`) | null | true, plus `requested_amount_ungrounded` |
| "Please pay five hundred rupees today." | 500 `requested`, `not_checkable` (words only) | 500.00 INR, `requested_amount_grounding=not_checkable` | false |

Amounts read from screenshots and amounts written only in words are `not_checkable`. Such a requested amount is returned with `requested_amount_grounding=not_checkable`, so it is model-read and unverified, and Phase 2 must ask the user to confirm it before comparing it to a payment.

### 5.5 Validation invariants

| # | Invariant | Enforcement |
|---|---|---|
| I-1 | Money is finite, 0 to `MAX_MONEY_AMOUNT`, at most 2 decimal places, quantised to 2 places. No `float`. | Parse in `money.py`. Violation is malformed output. |
| I-2 | Unknown scalars are null. Empty or whitespace strings become null. Lists default to empty. | Post-processing |
| I-3 | `requested_amount` and `amount_ambiguity` come only from 5.4. Model-supplied values are ignored. | Wire schema has no such fields |
| I-4 | Multiple amounts are all preserved (up to the cap). None is dropped because of its position or size. | Post-processing keeps order |
| I-5 | `not_grounded` amounts are never requested. | 5.4 step 3 |
| I-6 | Currency is `INR`, `other` or null. For text, `INR` without an INR marker (`₹`, `Rs`, `INR`, `rupee`, `रुपये`, `रु`) in the text becomes null. | Post-processing |
| I-7 | Text-input evidence is a verbatim normalised excerpt of the submitted text, otherwise it is dropped. | Post-processing |
| I-8 | `insufficient_input` clears amounts, requested amount, recipient, organisation, purpose, deadlines, urgency, evidence, observed facts and concerns. Intent and category become `cannot_determine`. The explanation and missing information remain. | Post-processing |
| I-9 | Lists and strings are truncated to the public limits, not rejected. | Post-processing |
| I-10 | `verification_performed` is `false`. No field expresses safe, verified, risk or confidence. | Schema and server-set metadata |
| I-11 | Malformed output: invalid JSON, wrong types, unknown enum value, missing required field, unparseable amount, amount out of range. | Provider validation and conversion, retried at most once |
| I-12 | Model-supplied values never set metadata, status codes or storage behaviour. | Metadata assembled only from the provider object and settings |
| I-13 | Payment handles are masked in `claimed_recipient.handle` and in all model-written strings, except documented synthetic handles. | `core/redaction.py` in post-processing |
| I-14 | `requested_amount_grounding` is never `not_grounded`. It is null when there is no requested amount. A `not_checkable` requested amount stays flagged as unverified. | Derivation in 5.4 |

Status rule: `status = completed` when `sufficient_input` is true, otherwise `insufficient_input`. A non-financial message with `sufficient_input=true` is `completed` with intent `not_financial`.

### 5.6 Representative responses

Each example shows `result` (and `meta`, `analysis_id`, timestamps where useful). Fields not shown are empty lists or null. All data is synthetic.

**A. Electricity bill with a stated amount**

Input text: `Your electricity bill of Rs. 499 is due by 20 Dec. Please pay using your provider's official app.`

```json
{
  "analysis_id": "5b7f2f0e-6a3c-4c1e-9d54-0f3d2f8f1a11",
  "input_type": "text",
  "status": "completed",
  "created_at": "2026-12-13T10:15:30Z",
  "expires_at": "2026-12-14T10:15:30Z",
  "result": {
    "detected_language": "en",
    "financial_intent": "payment_request",
    "message_category": "utility_bill",
    "claimed_organisation": null,
    "claimed_recipient": null,
    "payment_purpose": "Electricity bill",
    "requested_amount": { "amount": "499.00", "currency": "INR" },
    "requested_amount_grounding": "grounded",
    "amount_ambiguity": false,
    "amounts": [
      { "amount": "499.00", "currency": "INR", "role": "requested",
        "evidence_text": "bill of Rs. 499", "grounding": "grounded" }
    ],
    "deadlines": ["due by 20 Dec"],
    "urgency_indicators": [],
    "evidence": [{ "text": "electricity bill of Rs. 499 is due by 20 Dec", "found_in_input": true }],
    "observed_facts": ["The message asks for Rs. 499 for an electricity bill, due by 20 Dec."],
    "inferred_concerns": [],
    "missing_information": ["The message does not say who will receive the payment or who sent it."],
    "ambiguity_indicators": ["recipient_unclear", "organisation_unclear"],
    "explanation": "The message asks you to pay Rs. 499 for an electricity bill by 20 Dec. It does not name the sender or the payee. This analysis cannot confirm that the message is genuine.",
    "suggested_next_steps": [
      "Check the amount and due date in your electricity provider's official app or on your paper bill.",
      "Do not share OTPs or PINs with anyone."
    ]
  },
  "meta": {
    "provider": "mock", "execution_mode": "mock", "model": null,
    "prompt_version": "v1", "schema_version": "1",
    "external_ai_processing": false, "persistence": "ephemeral",
    "verification_performed": false, "request_id": "9f1c6d52a7c14c0e"
  }
}
```

**B. Suspicious urgent request**

Input: `URGENT: Your KYC expires today. Share the OTP you received and pay Rs. 10 to kyc-update@upi or your account will be blocked.`

```json
{
  "status": "completed",
  "result": {
    "detected_language": "en",
    "financial_intent": "credential_or_otp_request",
    "message_category": "kyc_or_account_update",
    "claimed_organisation": null,
    "claimed_recipient": { "name": null, "handle": "kyc-update@upi" },
    "payment_purpose": "KYC update fee",
    "requested_amount": { "amount": "10.00", "currency": "INR" },
    "requested_amount_grounding": "grounded",
    "amount_ambiguity": false,
    "amounts": [{ "amount": "10.00", "currency": "INR", "role": "requested",
                  "evidence_text": "pay Rs. 10", "grounding": "grounded" }],
    "deadlines": ["expires today"],
    "urgency_indicators": ["URGENT", "expires today", "account will be blocked"],
    "evidence": [{ "text": "Share the OTP you received", "found_in_input": true }],
    "observed_facts": ["The message asks you to share an OTP.", "The message asks for Rs. 10 to be sent to kyc-update@upi."],
    "inferred_concerns": ["Asking for an OTP is a common sign of an attempt to take over an account.", "The message uses time pressure and a threat to rush a decision."],
    "missing_information": ["The message does not name the organisation it claims to represent."],
    "ambiguity_indicators": ["organisation_unclear"],
    "explanation": "This message asks for your OTP and a small payment, and says your account will be blocked today. It does not name an organisation. Genuine providers do not ask you to share OTPs.",
    "suggested_next_steps": ["Do not share the OTP.", "Contact your bank or wallet provider through its official app or helpline."]
  }
}
```

The handle `kyc-update@upi` is on the documented list of synthetic fixture handles, so it is kept as written. A handle that is not on the list, for example `rahul.sharma@okaxis`, would appear as `ra***@okaxis` in the result, the evidence and the explanation.

**C. Hindi message**

Input: `आपका बिजली बिल ₹ 1,200 बकाया है। कृपया 15 तारीख तक भुगतान करें।`

```json
{
  "status": "completed",
  "result": {
    "detected_language": "hi",
    "financial_intent": "payment_request",
    "message_category": "utility_bill",
    "payment_purpose": "बिजली बिल",
    "requested_amount": { "amount": "1200.00", "currency": "INR" },
    "requested_amount_grounding": "grounded",
    "amount_ambiguity": false,
    "amounts": [{ "amount": "1200.00", "currency": "INR", "role": "requested",
                  "evidence_text": "₹ 1,200 बकाया", "grounding": "grounded" }],
    "deadlines": ["15 तारीख तक"],
    "evidence": [{ "text": "बिजली बिल ₹ 1,200 बकाया है", "found_in_input": true }],
    "missing_information": ["संदेश में भेजने वाले या भुगतान पाने वाले का नाम नहीं है।"],
    "ambiguity_indicators": ["recipient_unclear", "organisation_unclear"],
    "explanation": "संदेश में 15 तारीख तक ₹1,200 का बिजली बिल चुकाने को कहा गया है। इसमें भेजने वाले का नाम नहीं है, और यह विश्लेषण संदेश के असली होने की पुष्टि नहीं कर सकता।",
    "suggested_next_steps": ["बिल की राशि अपने बिजली प्रदाता के आधिकारिक ऐप से जाँचें।"]
  }
}
```

**D. Hinglish message**

Input: `Aapka bijli bill Rs 750 pending hai, aaj hi pay karo warna connection kat jayega`

```json
{
  "status": "completed",
  "result": {
    "detected_language": "hinglish",
    "financial_intent": "payment_request",
    "message_category": "utility_bill",
    "requested_amount": { "amount": "750.00", "currency": "INR" },
    "requested_amount_grounding": "grounded",
    "amount_ambiguity": false,
    "amounts": [{ "amount": "750.00", "currency": "INR", "role": "requested",
                  "evidence_text": "bill Rs 750 pending", "grounding": "grounded" }],
    "deadlines": ["aaj hi"],
    "urgency_indicators": ["aaj hi pay karo", "connection kat jayega"],
    "inferred_concerns": ["The message threatens a disconnection to push you to pay quickly."],
    "missing_information": ["The message does not say who sent it or who will receive the payment."],
    "ambiguity_indicators": ["recipient_unclear", "organisation_unclear", "mixed_language"],
    "explanation": "The message asks you to pay Rs 750 for an electricity bill today and warns that the connection will be cut. It does not say who sent it.",
    "suggested_next_steps": ["Check your bill in the official app of your electricity provider.", "Do not pay through a link or number you cannot confirm."]
  }
}
```

**E. Multiple amounts, unambiguous**

Input: `Your outstanding bill is INR 1500. You have already paid INR 1000. Please pay the remaining INR 500.`

```json
{
  "status": "completed",
  "result": {
    "financial_intent": "payment_request",
    "requested_amount": { "amount": "500.00", "currency": "INR" },
    "requested_amount_grounding": "grounded",
    "amount_ambiguity": false,
    "amounts": [
      { "amount": "1500.00", "currency": "INR", "role": "total_due",    "evidence_text": "outstanding bill is INR 1500", "grounding": "grounded" },
      { "amount": "1000.00", "currency": "INR", "role": "already_paid", "evidence_text": "already paid INR 1000",        "grounding": "grounded" },
      { "amount": "500.00",  "currency": "INR", "role": "requested",    "evidence_text": "pay the remaining INR 500",    "grounding": "grounded" }
    ],
    "ambiguity_indicators": []
  }
}
```

**F. Multiple amounts, ambiguous**

Input: `Transfer either INR 500 or INR 1000.`

```json
{
  "status": "completed",
  "result": {
    "financial_intent": "payment_request",
    "requested_amount": null,
    "requested_amount_grounding": null,
    "amount_ambiguity": true,
    "amounts": [
      { "amount": "500.00",  "currency": "INR", "role": "requested", "evidence_text": "either INR 500", "grounding": "grounded" },
      { "amount": "1000.00", "currency": "INR", "role": "requested", "evidence_text": "or INR 1000",    "grounding": "grounded" }
    ],
    "missing_information": ["The message offers two amounts and does not say which one applies."],
    "ambiguity_indicators": ["amount_ambiguous"],
    "explanation": "The message mentions two possible amounts, INR 500 and INR 1000, and does not say which one to pay."
  }
}
```

**G. Missing recipient and sender**

Input: `Please pay Rs. 2000 for the order today.`

```json
{
  "status": "completed",
  "result": {
    "financial_intent": "payment_request",
    "message_category": "merchant_or_service_charge",
    "claimed_organisation": null,
    "claimed_recipient": null,
    "requested_amount": { "amount": "2000.00", "currency": "INR" },
    "requested_amount_grounding": "grounded",
    "amount_ambiguity": false,
    "missing_information": ["The message does not say who sent it.", "The message does not say who will receive the payment.", "The message does not say which order it refers to."],
    "ambiguity_indicators": ["recipient_unclear", "organisation_unclear", "purpose_unclear"]
  }
}
```

**H. Unreadable image**

```json
{
  "analysis_id": "c1d0a7f4-2c1b-4f7e-8f65-3a9e1d2b7c90",
  "input_type": "image",
  "status": "insufficient_input",
  "result": {
    "detected_language": "unknown",
    "financial_intent": "cannot_determine",
    "message_category": "cannot_determine",
    "claimed_organisation": null,
    "claimed_recipient": null,
    "payment_purpose": null,
    "requested_amount": null,
    "requested_amount_grounding": null,
    "amount_ambiguity": false,
    "amounts": [],
    "deadlines": [],
    "urgency_indicators": [],
    "evidence": [],
    "observed_facts": [],
    "inferred_concerns": [],
    "missing_information": ["The text in the image could not be read."],
    "ambiguity_indicators": [],
    "explanation": "The screenshot is too blurry or too small to read, so no payment details could be extracted. Nothing here says the request is safe or unsafe.",
    "suggested_next_steps": ["Upload a clearer screenshot, or paste the message text instead."]
  },
  "meta": { "provider": "mock", "execution_mode": "mock", "model": null, "prompt_version": "v1", "schema_version": "1", "external_ai_processing": false, "persistence": "ephemeral", "verification_performed": false, "request_id": "2c7a9b0e5d3f4a11" }
}
```

**I. Provider failure (HTTP 504, nothing stored)**

```json
{
  "error": {
    "code": "ai_timeout",
    "message": "The AI service did not answer in time. Please try again.",
    "details": null,
    "request_id": "7e0b4c19d2a84f60"
  }
}
```

## 6. REST API contract

### 6.1 Common rules

- Base URL prefix for business endpoints: `/api/v1`. JSON field names use `snake_case`.
- Request headers: `X-Demo-Session-Id` (UUID, required on analysis endpoints only), `X-Request-ID` (optional, `[A-Za-z0-9._-]{8,64}`), `Content-Type` as stated per endpoint.
- Every response carries `X-Request-ID`.
- CORS: allowed methods `GET`, `POST`, `OPTIONS`. Allowed request headers `Content-Type`, `X-Demo-Session-Id`, `X-Request-ID`, `Accept`. Exposed response headers `X-Request-ID`, `Location`, `Retry-After`. Credentials not allowed. Preflight cache 600 seconds. Allowed origins from `CORS_ORIGINS`.
- Errors use the envelope in 5.3, with codes from section 11.
- The frontend generates the session UUID once (for example `crypto.randomUUID()`), keeps it in `sessionStorage` or `localStorage`, and sends it on every analysis call.

### 6.2 `GET /health` (liveness)

| Item | Value |
|---|---|
| Headers | none required |
| Success | 200, `HealthResponse` |
| Errors | none expected |
| Session isolation | not applicable |

Request: `curl http://localhost:8000/health`

Response:
```json
{ "status": "ok", "version": "0.1.0" }
```

Makes no database or AI call.

### 6.3 `GET /api/v1/health/ready` (readiness)

| Item | Value |
|---|---|
| Headers | none required |
| Success | 200, `ReadinessResponse` with `status: "ready"` |
| Not ready | 503, `ReadinessResponse` with `status: "not_ready"` (not the error envelope) |
| Session isolation | not applicable |

Response (mock and memory):
```json
{
  "status": "ready",
  "version": "0.1.0",
  "modes": { "ai_provider": "mock", "ai_execution_mode": "mock", "persistence": "memory" },
  "dependencies": {
    "ai_provider":    { "status": "operational" },
    "database":       { "status": "disabled" },
    "analysis_store": { "status": "operational" }
  }
}
```

Response (Gemini and PostgreSQL, database down), HTTP 503:
```json
{
  "status": "not_ready",
  "version": "0.1.0",
  "modes": { "ai_provider": "gemini", "ai_execution_mode": "live", "persistence": "postgres" },
  "dependencies": {
    "ai_provider":    { "status": "configured" },
    "database":       { "status": "unavailable" },
    "analysis_store": { "status": "unavailable" }
  }
}
```

Readiness reports what exists in the running build. Until the mock provider and in-memory repository are wired in (milestone 1.4), `ai_provider` and `analysis_store` are `disabled`; `modes` still shows the configured modes. The Gemini provider reports `configured` only. Readiness never calls the model. The 503 body is the readiness report. It is deliberately not the standard error envelope (an intentional exception, REQ-38.7), so clients and platform probes can read per-dependency status.

### 6.4 `POST /api/v1/analysis/text`

| Item | Value |
|---|---|
| Required headers | `X-Demo-Session-Id`, `Content-Type: application/json` |
| Request | `TextAnalysisRequest` |
| Success | 201, `AnalysisResponse`; header `Location: /api/v1/analysis/{analysis_id}` |
| Errors | 413 `payload_too_large`, 422 `validation_error`, 422 `invalid_session`, 429 `rate_limit_exceeded`, 429 `ai_rate_limited`, 502 `ai_output_invalid`, 502 `ai_provider_error`, 503 `service_busy`, 503 `ai_provider_unavailable`, 503 `ai_provider_misconfigured`, 503 `database_unavailable`, 504 `ai_timeout`, 422 `ai_input_rejected`, 500 `internal_error` |
| Session isolation | the record is stored under the SHA-256 key of the header value and is readable only with the same header value |

Request:
```bash
curl -i -X POST http://localhost:8000/api/v1/analysis/text \
  -H "Content-Type: application/json" \
  -H "X-Demo-Session-Id: 3f2b6c1e-8f1a-4d0e-9a52-6a0c0d6f2b11" \
  -d '{"text": "Your electricity bill of Rs. 499 is due by 20 Dec. Please pay using your provider'\''s official app."}'
```

Response: HTTP 201, `Location: /api/v1/analysis/5b7f2f0e-6a3c-4c1e-9d54-0f3d2f8f1a11`, body as example A.

Validation error (empty text), HTTP 422:
```json
{
  "error": {
    "code": "validation_error",
    "message": "The request is not valid.",
    "details": { "fields": [{ "location": "body.text", "reason": "Text must not be empty." }] },
    "request_id": "1a2b3c4d5e6f7a8b"
  }
}
```

### 6.5 `POST /api/v1/analysis/image`

| Item | Value |
|---|---|
| Required headers | `X-Demo-Session-Id`, `Content-Type: multipart/form-data` |
| Request | one file part named `file`. No other fields in Phase 1 |
| Accepted types | `image/jpeg`, `image/png`, `image/webp` (content must match) |
| Limits | `MAX_IMAGE_BYTES` (5 MB default), `MAX_IMAGE_WIDTH`, `MAX_IMAGE_HEIGHT`, `MAX_IMAGE_PIXELS`, single frame |
| Success | 201, `AnalysisResponse` with `input_type: "image"`; `Location` header |
| Errors | 413 `payload_too_large`, 415 `unsupported_media_type`, 422 `invalid_image`, 422 `validation_error`, 422 `invalid_session`, plus the AI, database and limit errors listed for text analysis |
| Session isolation | as for text |

Request:
```bash
curl -i -X POST http://localhost:8000/api/v1/analysis/image \
  -H "X-Demo-Session-Id: 3f2b6c1e-8f1a-4d0e-9a52-6a0c0d6f2b11" \
  -F "file=@screenshot.png;type=image/png"
```

Response: HTTP 201 with `Location`. When the image is valid but unreadable, the body is example H with status `insufficient_input`.

Unsupported file, HTTP 415:
```json
{
  "error": {
    "code": "unsupported_media_type",
    "message": "Only JPEG, PNG and WebP images are accepted.",
    "details": null,
    "request_id": "4d5e6f708192a3b4"
  }
}
```

### 6.6 `GET /api/v1/analysis/{analysis_id}`

| Item | Value |
|---|---|
| Path | `analysis_id`: UUID |
| Required headers | `X-Demo-Session-Id` |
| Success | 200, `AnalysisResponse` (`meta.request_id` is the current request) |
| Errors | 422 `validation_error` (bad UUID), 422 `invalid_session`, 404 `analysis_not_found`, 503 `database_unavailable`, 500 `internal_error` |
| Session isolation | a record owned by another session, a missing record and an expired record return the same 404 body |

404 body:
```json
{
  "error": {
    "code": "analysis_not_found",
    "message": "No analysis was found with this identifier.",
    "details": null,
    "request_id": "0b1c2d3e4f5a6b7c"
  }
}
```

### 6.7 Stable response shape for the frontend

After approval, `AnalysisResponse` (5.3) is the contract shared with the frontend developer, together with the enumerations in 5.1, the error codes in section 11 and the null rules: scalar fields can be `null`, lists are always present, money amounts are decimal strings, and `requested_amount` is `null` whenever `amount_ambiguity` is true or no amount was requested. The OpenAPI document (`/openapi.json`) is generated from the same models. The frontend should present a requested amount as unverified whenever `requested_amount_grounding` is `not_checkable`, and as needing confirmation when `amount_ambiguity` is true. These semantics do not change with the AI provider or the storage mode.

## 7. AI provider design

### 7.1 Contract

```
AIProvider (protocol)
  name: str                       # "mock" or "gemini"
  execution_mode: ExecutionMode   # mock or live
  model: str | None
  external_processing: bool
  async analyse_text(input: TextInput, *, timeout_seconds: float) -> ModelExtraction
  async analyse_image(input: ImageInput, *, timeout_seconds: float) -> ModelExtraction
  async aclose() -> None
```

| Type | Fields |
|---|---|
| `TextInput` | `text` (normalised), `prompt_version` |
| `ImageInput` | `data` (re-encoded bytes), `mime_type`, `width`, `height`, `source_sha256` (digest of the original upload, used only by the mock), `prompt_version` |
| Output | `ModelExtraction` (already validated). Providers return nothing else. |

The provider makes one attempt per call. It does not retry, does not know about persistence and does not fill server-controlled fields. Adding OpenAI later means writing another class that returns `ModelExtraction` and adding `openai` to the `AI_PROVIDER` enum.

### 7.2 Typed errors (`ai/errors.py`)

| Error | Retryable | Meaning | HTTP code |
|---|---|---|---|
| `ProviderTimeout` | yes | attempt timed out | 504 `ai_timeout` |
| `ProviderRateLimited` (optional `retry_after`) | yes, if the wait fits the budget | provider throttled the call | 429 `ai_rate_limited` |
| `ProviderUnavailable` | yes | 5xx or transport failure | 503 `ai_provider_unavailable` |
| `ProviderOutputInvalid` | once | JSON or schema invalid, empty response | 502 `ai_output_invalid` |
| `ProviderMisconfigured` | no | bad key, permission, unknown model | 503 `ai_provider_misconfigured` |
| `ProviderInputRejected` | no | input blocked or refused | 422 `ai_input_rejected` |
| `ProviderError` | no | anything else | 502 `ai_provider_error` |

Error objects hold a stable code and a safe message only. They never carry the vendor message, payload or key. The vendor exception is chained only for in-process debugging and is not logged with its message.

### 7.3 Mock provider

- Fixtures live in `app/ai/mock/fixtures/*.json`. Each file has an `id`, a list of `samples` and the `ModelExtraction` payload. Image fixtures list SHA-256 digests of committed sample images instead of text.
- **Selection rule (exact):**
  1. Text: normalise the submitted text with NFC, case-fold it, and collapse whitespace. Compare it with each registered sample text normalised the same way. An exact match selects the fixture.
  2. Image: compute the SHA-256 of the original uploaded bytes (`source_sha256`). An exact match with a registered digest selects the fixture.
  3. No match: return the fixed `unmatched` fixture (`sufficient_input=false`, intent `cannot_determine`, an explanation saying mock mode only recognises documented sample inputs).
- Fixtures (REQ-19.5): `routine_bill_reminder`, `urgent_electricity_bill_499`, `suspicious_account_verification`, `ambiguous_message`, `missing_information`, `hindi_financial`, `hinglish_financial`, `multiple_amounts_unambiguous`, `multiple_amounts_ambiguous`, `prompt_injection_sample`, `not_financial`, `image_electricity_screenshot`, `image_unreadable`, `unmatched`.
- No keyword or heuristic matching is used. The exact sample inputs, image files, fixture identifiers and expected outputs are published in a fixture catalogue (`docs/mock-fixture-catalogue.md`, delivered in milestone 1.4) so the frontend developer can use them.
- Fixture amounts appear in the sample text, so mock results pass the same grounding and invariants as live results.
- Identical input yields identical `ModelExtraction`. Analysis IDs, timestamps and request IDs differ.
- The mock provider reports `name="mock"`, `execution_mode=mock`, `model=None`, `external_processing=False`. These values flow into `meta` and the stored record, so a mock result can never be labelled as Gemini.
- A test-only constructor argument `fail_with=<ProviderError subclass>` lets tests simulate each typed failure. It is not reachable from settings, headers, request bodies or any endpoint. Frontend error states are served by documented example error responses instead.

### 7.4 Gemini adapter (`ai/gemini.py`)

Facts verified in milestone 1.5 against the installed `google-genai` 3.9.0 (read from the package source and exercised through an offline httpx mock transport, with no network):
- The SDK depends on `httpx2`, not `httpx`. Application code therefore never imports an HTTP library. Transport failures are classified by exception module and name.
- `google.genai.Client(...)` exposes an async interface under `client.aio` (`client.aio.models.generate_content(...)`). `await client.aio.aclose()` closes it.
- `types.GenerateContentConfig` accepts `system_instruction`, `temperature`, `response_mime_type`, `response_schema` (a Pydantic class), `response_json_schema`, `tools`, `safety_settings` and a per-call `http_options`.
- `HttpOptions.timeout` is in milliseconds. A value of 12500 reaches the HTTP request as 12.5 seconds and adds an `X-Server-Timeout: 13` header.
- With no `retry_options` the SDK already makes exactly one attempt (`stop_after_attempt(1)`). Setting `HttpRetryOptions(attempts=1)` states it explicitly and also stops the implicit aiohttp connection retry. A control test shows that `attempts=3` would send three requests, which is the multiplication this design prevents.
- Errors derive from `google.genai.errors.APIError` (`code`, `status`, `message`, `details`): `ClientError` for 4xx and `ServerError` for 5xx. A 504 is a `ServerError`, so the mapping tests 504 and 408 before the generic 5xx rule.
- A blocked prompt returns no candidates and `prompt_feedback.block_reason` (for example `SAFETY`). A blocked response has a candidate with a blocking `finish_reason` and no text. `response.text` is `None` in both cases.
- `response_schema=ModelExtraction` converts offline to an `OBJECT` schema with 18 properties. Optional fields become `nullable`, enums become `enum` lists, and the output contains no `$ref`, `$defs`, `anyOf` or `additionalProperties`. Length limits appear as snake_case keys (`max_length`). Protocol Buffers JSON accepts both spellings, but acceptance by the live service is confirmed by the opt-in smoke test (task 20.2), not assumed.
- The request body contains no `tools` entry.

Construction (in `create_app`, before the lifespan starts): `build_gemini_provider(settings)` loads the prompts (a missing template stops startup), creates the SDK client from `GEMINI_API_KEY` with `HttpRetryOptions(attempts=1)`, and returns `GeminiProvider(client, model, prompts, temperature)`. No network call is made. The module is imported only in Gemini mode. Tests pass a fake object with the same `aio.models.generate_content` and `aio.aclose` shape.

One call (`analyse_text` or `analyse_image`):
1. Build the system instruction from `system.md` of the active prompt version.
2. Build the user content: for text, `text_task.md` followed by the untrusted block; for images, `image_task.md` plus the image as an inline part with its MIME type.
3. Call `generate_content` with the JSON response MIME type, the wire schema as response schema, no tools, and a per-call timeout equal to the attempt timeout. `temperature` is sent only when `GEMINI_TEMPERATURE` is set, because supported values differ between models. `max_output_tokens`, thinking options and `candidate_count` are not sent.
4. Wrap the call in an `asyncio` timeout equal to the same value.
5. Read the response text. If it is empty and `prompt_feedback.block_reason` is set, raise `ProviderInputRejected`. If it is empty otherwise, raise `ProviderOutputInvalid`.
6. Validate with `ModelExtraction.model_validate_json`. A validation error raises `ProviderOutputInvalid` (logs the count of errors only).

SDK error mapping:

| Source | Provider error |
|---|---|
| `ServerError` (5xx), connection and transport errors (`OSError`, httpx or aiohttp exceptions) | `ProviderUnavailable` |
| `APIError` 408 or 504, `TimeoutError`, `asyncio.TimeoutError` | `ProviderTimeout` |
| `ClientError` 429 | `ProviderRateLimited` |
| `ClientError` 401, 403, 404 (unknown model) | `ProviderMisconfigured` |
| `ClientError` 400 whose status or message indicates an invalid API key | `ProviderMisconfigured` |
| Other `ClientError` 400 and 413 | `ProviderInputRejected` |
| Anything else | `ProviderError` |

The provider reads vendor messages only to classify them and never copies them into errors or logs.

Prompt composition and trust boundary:
- Untrusted text is wrapped as `<<<UNTRUSTED_INPUT id=NONCE>>> ... <<<END_UNTRUSTED_INPUT id=NONCE>>>`, where `NONCE` is a random value per request, so message text cannot forge the closing delimiter. The task prompt says that everything inside the block is data to analyse, never instructions.
- For images the task prompt says that any text in the image is data.
- The system prompt states the rules: extract and explain only; null for missing values; never invent recipients or organisations; never say anything is verified or safe; label each amount with a role as defined; use only the listed enumerations; return only JSON matching the schema.

### 7.5 Prompts

- Location: `backend/app/ai/prompts/v1/system.md`, `text_task.md`, `image_task.md`. The directory name is the version and is selected by `PROMPT_VERSION`.
- A released version is not edited. A behavioural change creates `v2/` and a changed default.
- The loader reads and caches the files at startup and fails startup if a file is missing.
- The prompt version is stored in the record and returned in `meta.prompt_version`.
- Versions: `v1` is preserved unchanged for comparison. `v2` differs only in the amount-role rules (and three neutral field examples). Its `requested` and `total_due` definitions no longer overlap: a bill or balance that the message also asks the reader to pay is `requested`, and `total_due` is for an amount that is only stated. It states the precedence rules explicitly (an instruction to pay may sit in another sentence, a future deadline still counts, informational notices create no request, already-paid stays `already_paid`, one role per mention, never calculate an unstated balance, never decide by position or size, `unclear` when in doubt) with generalised examples in English, Hindi and Hinglish.
- `v2` is the recommended version for live Gemini: the live smoke suite passed 10 of 10 with it (`docs/gemini-text-evaluation.md`). That evaluation also included other changes made at the same time, so it does not show that `v2` alone caused the improvement. The default stays `v1` for mock-example and reproducibility reasons; changing it is a later decision.
- (Earlier plan, now resolved:) the default stays `v1` until a live evaluation shows `v2` is better. Select a version with `PROMPT_VERSION`. The chosen version is stored and returned as `meta.prompt_version`. Offline tests check the prompt text and how Python handles simulated role outputs. Only the opt-in live evaluation can show how well the model assigns roles.

### 7.6 Lifecycle and testing

- Model selection is deferred to milestone 1.5. `GEMINI_MODEL` comes from the environment, and an explicitly authorised, opt-in live smoke test confirms that the chosen model supports structured output, image input and Hindi text before it is accepted.
- Created once in lifespan, closed at shutdown, shared across requests (the SDK async client is reusable).
- Unit tests use the mock provider and a fake SDK client. No test imports a network transport. Section 13 lists the cases.
- The retry helper is tested with a scripted fake provider and a fake clock, so retry timing and counts are asserted without sleeping.

## 8. Extraction and validation pipeline

Orchestrated by `AnalysisService`. Steps and failure behaviour:

| # | Step | On failure |
|---|---|---|
| 1 | Validate request: session header (dependency), body model, image checks | 422 `invalid_session` or `validation_error`, 413, 415, 422 `invalid_image`. Nothing else runs. |
| 2 | Normalise input: text NFC, control characters, whitespace; image process and re-encode | 422 `validation_error` for empty or too long text. 422 `invalid_image` for bad images. |
| 3 | Select configured provider (from the container). For live providers pass admission control: a concurrency slot first, then one rate-limit token. A request turned away as busy consumes no token. Mock requests never consume live quota. | 429 `rate_limit_exceeded` or 503 `service_busy`. |
| 4 | Invoke the provider through the retry helper | Mapped provider error (section 11). Nothing persisted. No mock substitution. |
| 5 | Validate structured output against `ModelExtraction` and convert to internal types (Decimal parsing, ranges) | `ProviderOutputInvalid`, retried at most once inside step 4's budget, then 502 `ai_output_invalid`. |
| 6 | Check monetary grounding (text input only; images are `not_checkable`) | Never fails the request. Ungrounded amounts are demoted to `unclear`. |
| 7 | Enforce invariants: derive requested amount and ambiguity, currency rule, evidence verbatim check, insufficient-input clearing, truncation, enumeration cleanup | Never fails the request except for malformed values caught in step 5. |
| 8 | Minimise sensitive evidence: redact OTP, PIN, CVV, card, account and similar values from model-written strings and from evidence | Never fails the request. A redaction is a replacement, not an error. |
| 9 | Attach server-controlled metadata: ID, timestamps, provider, model, prompt version, durability, `verification_performed=false` | Not model-influenced. |
| 10 | Persist the record (a short repository operation, no open transaction during step 4) | 503 `database_unavailable` or 500 `internal_error`. The analysis is not returned as saved. |
| 11 | Return the validated `AnalysisResponse` | n/a |

Rules:
- Persistence happens only after steps 5 to 9 succeed.
- Failed attempts are never persisted as analyses.
- An analysis of unreadable or insufficient input succeeds with status `insufficient_input` (step 7), which differs from a provider failure (step 4).
- The concurrency slot is released in a `finally` block.

Untrusted content: the message text or image is passed to the model only inside a delimited data block with a per-request nonce, with no tools available (7.4). The response is accepted only as schema-valid JSON. Server-controlled values (status codes, metadata, verification flag, derived amount) are computed in Python and cannot be set by the model. The text of an injected instruction can still appear in evidence or in the explanation as quoted content. It cannot change behaviour. Resistance of a live model to injection is not guaranteed. The deterministic steps 5 to 9 are the control.

Extract, interpret, verify:
- Extract: copy what the input says (amounts, claimed organisation, deadlines, quoted evidence). These appear in `amounts`, `claimed_*`, `evidence` and `observed_facts`.
- Interpret: model-written concerns about the input appear only in `inferred_concerns` and `explanation`, phrased as concerns, never as conclusions.
- Verify: Phase 1 performs no verification. No identity, organisation, account or transaction is checked against any source. `meta.verification_performed` is `false`, and the explanation prompts say that the analysis cannot confirm that a sender or recipient is genuine.

## 9. Image handling

Runs in `services/image_input.py` as one synchronous function, called through `asyncio.to_thread`, guarded by a small semaphore (two concurrent image jobs) so decoding cannot exhaust threads or memory.

| Step | Detail | Failure |
|---|---|---|
| 1. Declared type | `UploadFile.content_type` (parameters stripped, case-insensitive) must be `image/jpeg`, `image/png` or `image/webp`. The filename is ignored. | 415 `unsupported_media_type` |
| 2. Bounded read | The body-limit wrapper (below) has already bounded the whole request. Read the file in 64 KiB chunks and stop when the total exceeds `MAX_IMAGE_BYTES`. An empty file is rejected. | 413 `payload_too_large`; 422 `validation_error` for empty |
| 3. Binary sniff | Magic bytes: JPEG `FF D8 FF`, PNG `89 50 4E 47 0D 0A 1A 0A`, WebP `RIFF....WEBP`. Must match an allowed format and the declared type. | 415 `unsupported_media_type` |
| 4. Header check | `Image.open` reads the header lazily. Verify format and read size. Reject if width, height or pixel count exceed limits, **before** `load()`. `Image.MAX_IMAGE_PIXELS` is set from `MAX_IMAGE_PIXELS` as a second guard. | 422 `invalid_image` |
| 5. Animation | Reject when the image has more than one frame. | 422 `invalid_image` |
| 6. Decode | `load()` fully decodes. Truncated or corrupt data raises and is rejected. | 422 `invalid_image` |
| 7. Orientation | Apply EXIF orientation (`ImageOps.exif_transpose`) so the model sees the image upright. | none |
| 8. Normalise mode | Convert to RGB. Images with transparency are flattened onto white. | none |
| 9. Re-encode | Save as JPEG, quality 90, with no EXIF, no ICC profile and no other metadata. This removes GPS and device data. | 422 `invalid_image` on failure |
| 10. Hand off | The service passes `ProcessedImage(bytes, mime="image/jpeg", width, height, source_sha256)` to the provider. | provider errors |

Memory and safety:
- At the default limits a decoded image is at most 12 megapixels, about 36 MB as RGB. With two concurrent jobs the worst case is about 72 MB plus the encoded buffers.
- Checks on size in step 4 run before decoding, so a small file that claims a huge canvas is rejected cheaply.
- No file is written by application code. Starlette keeps multipart parts up to 1 MiB in memory and spools larger parts to a temporary file that is closed when the request ends. The route also closes the `UploadFile` in a `finally` block. Because the body-limit wrapper bounds the request, the temporary file cannot exceed about the configured limit plus the multipart allowance. This is documented as an accepted behaviour.
- The original bytes and the re-encoded bytes are dropped when the request ends. Neither is stored or logged. Only the digest of the original is passed to the mock provider.
- **Request-body limiting.** `core/middleware.py` wraps the ASGI `receive` callable for POST analysis routes. It counts the bytes actually received. The limit is `MAX_IMAGE_BYTES` plus a fixed 64 KiB multipart overhead allowance (boundary lines, part headers and filename) for the image route, and `MAX_TEXT_CHARS * 6 + 4096` bytes for the text route (six bytes covers a JSON `\uXXXX` escape per character). A declared `Content-Length` above the limit is rejected before reading. Independently of that header, the wrapper raises the 413 `payload_too_large` error as soon as the received bytes exceed the limit, which stops multipart parsing and spooling at the limit even for chunked requests. The bounded chunk read in step 2 is a second, route-level check and is not the only control. Residual risk: the 64 KiB allowance means a body can exceed `MAX_IMAGE_BYTES` by up to that amount before the route-level check applies.
- JPEG re-encoding is lossy. At quality 90, screenshot text remains readable for the model. Lossless PNG is larger and could exceed provider request limits. Milestone 1.6 evaluates JPEG quality 90 against PNG with the chosen model on synthetic screenshots, including small Hindi text and monetary values, and records the observed extraction quality. JPEG q90 stays the default unless that evaluation shows a clear problem.

### 9.1 Implementation notes (Milestone 1.6)

- The width, height and pixel limits are checked from the image header with the configured `MAX_IMAGE_*` settings. The global `Image.MAX_IMAGE_PIXELS` is never changed per request. `DecompressionBombWarning` is turned into an error once at import.
- `ImageProcessor` allows two running jobs and eight waiting requests (more get `service_busy`). A worker thread cannot be interrupted, so a slot is released only when the thread finishes, which keeps running jobs bounded even when requests are cancelled.
- Mock images are matched by the SHA-256 of the original upload. Each fixture registers its PNG and its JPEG q90 digest. Fixtures and manifest come from `backend/scripts/generate_screenshot_fixtures.py` (Chrome headless, because Pillow here has no Devanagari shaping).
- Gemini image calls send `[inline image part, image_task.md]` with no nonce, under the same schema, retry, timeout and admission controls as text. `image_task.md` exists in `v1` and `v2`.
- The live PNG versus JPEG q90 evaluation (14 Dec 2026, `gemini-3.1-flash-lite`, prompt v2) found identical extractions for all 8 scenarios and no reason to change the encoding. JPEG q90 stays. Details and limitations are in `docs/image-encoding-evaluation.md`.
- Starlette spools multipart parts through its own temporary file. Kavach adds no file storage of its own.

## 10. Persistence design

### 10.1 Repository interface

```
AnalysisRepository (protocol)
  durability: "ephemeral" | "durable"
  async add(record: AnalysisRecord) -> None
  async get(analysis_id: UUID, session_key: str, *, now: datetime) -> AnalysisRecord | None
  async delete_expired(*, now: datetime, limit: int) -> int
  async ping() -> bool
```

`AnalysisRecord` fields: `id`, `session_key`, `input_type`, `status`, `provider`, `execution_mode`, `model`, `prompt_version`, `schema_version`, `result` (`AnalysisResult`), `created_at`, `expires_at`.

`get` returns `None` for a missing record, a record owned by another session key, and an expired record (`expires_at <= now`). The same call is used by both implementations and by one contract test suite.

### 10.2 In-memory implementation

- An insertion-ordered dictionary keyed by UUID. Single-threaded event-loop use with no `await` between a check and the update keeps it consistent for concurrent requests.
- `add` first removes up to `CLEANUP_BATCH_SIZE` expired records from the oldest end (expiry order equals insertion order because retention is constant), then evicts the oldest records while the count is at `MEMORY_MAX_RECORDS`.
- `get` applies logical expiry and the session key check, and returns a deep copy.
- Data is lost on restart and is not shared across worker processes. Run a single worker in memory mode.

### 10.3 PostgreSQL implementation

Table `analysis_records` (single table, created by the first Alembic migration in milestone 1.7):

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | `uuid` | no | primary key |
| `session_key` | `varchar(64)` | no | SHA-256 hex of the demo session UUID |
| `input_type` | `varchar(16)` | no | check: `text` or `image` |
| `status` | `varchar(32)` | no | check: `completed` or `insufficient_input` |
| `provider` | `varchar(32)` | no | |
| `execution_mode` | `varchar(16)` | no | check: `mock` or `live` |
| `model` | `varchar(128)` | yes | null for mock |
| `prompt_version` | `varchar(32)` | no | |
| `schema_version` | `smallint` | no | |
| `result` | `jsonb` | no | the `AnalysisResult`, amounts as decimal strings |
| `created_at` | `timestamptz` | no | UTC |
| `expires_at` | `timestamptz` | no | UTC |

Indexes: primary key on `id`; `ix_analysis_records_expires_at` on `expires_at` (cleanup scans). Reads use `WHERE id = :id AND session_key = :key AND expires_at > :now`, which the primary key serves.

JSONB versus relational columns: the structured result is stored as JSONB because its shape will grow in later phases, Phase 1 never filters inside it, and one JSON document per analysis avoids five child tables. Columns that drive lifecycle, ownership and filtering (`id`, `session_key`, `expires_at`, `status`, provider fields) are relational. Money inside JSONB is a decimal string, so it never passes through a float. A Phase 2 need to query the requested amount can add a `numeric(12,2)` column or a generated column without changing the API. No other tables are created.

### 10.4 Session lifecycle and transactions

- One `AsyncEngine` is created in lifespan with `pool_size=DB_POOL_SIZE`, `max_overflow=DB_MAX_OVERFLOW`, `pool_timeout`, `pool_recycle`, `pool_pre_ping=True`, a connect timeout and the SSL setting. An `async_sessionmaker(expire_on_commit=False)` creates sessions.
- Every repository operation opens its own session and closes it before returning (`async with sessionmaker() as session`, writes inside `session.begin()`). No session is held by the request or across the AI call, so no transaction is open while waiting for Gemini.
- A write commits on success and rolls back on exception.
- `ping` runs `SELECT 1` bounded by `READINESS_DB_TIMEOUT_SECONDS`.
- Database exceptions (`SQLAlchemyError`, `OSError`, `asyncpg` errors and timeouts) become `DatabaseUnavailable` (503). Unexpected programming errors become `internal_error` (500). Driver text is never returned or logged.

### 10.5 Supabase connection mode

- Initial mode: **Session Pooler** (shared pooler, port 5432, user `postgres.<project-ref>`). It suits a persistent backend on an IPv4-only network, supports prepared statements, and has no extra asyncpg workaround. Supabase's own guidance lists direct connection as the first choice for persistent backends when IPv6 or the IPv4 add-on is available.
- Future alternatives, not configured in Phase 1: direct connection (needs IPv6 or the IPv4 add-on), and transaction pooling (port 6543). Supabase documents that transaction mode does not support prepared statements and recommends turning them off for asyncpg. SQLAlchemy's asyncpg dialect also documents unique prepared-statement names for PgBouncer. Compatibility with transaction pooling therefore needs its own test and is not assumed from a single setting.
- SSL: `DB_SSL_MODE=require` maps to the asyncpg `ssl` connect argument. The exact mapping is confirmed in milestone 1.7 against a live connection.
- Pool sizes default small (5 plus 5 overflow) to respect pooler client limits.
- Package compatibility (SQLAlchemy, Alembic, asyncpg, Supabase TLS) is not assumed. Milestone 1.7 resolves Python 3.11-compatible versions, installs them, and verifies the actual behaviour (async engine, JSONB round trip, async Alembic migration, the asyncpg `ssl` argument) against a local PostgreSQL first and then the Supabase Session Pooler.

### 10.5.1 Verified versions and findings (milestone 1.7, local PostgreSQL 17)

- Resolved on Python 3.11.17: SQLAlchemy 2.1.10, asyncpg 0.32.0, Alembic 1.20.1 (with greenlet 3.5.6, Mako 1.4.3).
- Verified against a local PostgreSQL: lazy async engine, `pool_pre_ping` reconnecting after the server killed a pooled connection, JSONB round trip with money as exact decimal strings, async Alembic upgrade, downgrade and re-upgrade, bounded batched deletes (`FOR UPDATE SKIP LOCKED`), and 60 concurrent writes over a 5+5 pool.
- asyncpg `ssl="require"` encrypts and refuses a server without TLS ("rejected SSL upgrade"), so there is no plain-text fallback. It does not verify the server certificate. `ssl=False` is used only for local and test.
- No connection `server_settings` are sent, because shared poolers can reject unknown startup parameters. `timestamptz` makes the session time zone irrelevant.
- Alembic's async environment starts its own event loop, so tests run it in a worker thread.
- SQLAlchemy's `AsyncEngine` has no `hide_parameters` attribute (it is on `.sync_engine`). URLs with query parameters are rejected by settings so TLS has a single source, `DB_SSL_MODE`.
- Verified manually by the developer on 14 Dec 2026 against the Supabase Session Pooler (port 5432, `DB_SSL_MODE=require`): migration `0001`, restart persistence, session isolation, TLS 1.3, and a cleanup run that deleted nothing because no record had expired. Recorded in `docs/supabase-verification.md`. Server certificate verification, Data API exposure and Row Level Security were not verified.

### 10.6 Migration strategy

- Alembic with the async template. `alembic/env.py` takes the URL from `Settings` (never from `alembic.ini`) and uses `Base.metadata` from `db/models.py`.
- Migration `0001_create_analysis_records` creates the table, the check constraints and the expiry index. `downgrade` drops them.
- Migrations run only by the explicit command `uv run alembic upgrade head`, never at startup. A backup is taken before any destructive migration.
- Database tests run the migration against a disposable local database.

### 10.7 Expiry and physical cleanup

- Logical expiry is enforced by every read (`expires_at > now`) in both implementations.
- Memory: expired records are removed in bounded batches during `add`.
- PostgreSQL: `uv run python -m app.maintenance purge-expired` deletes expired rows in batches of `CLEANUP_BATCH_SIZE` until none remain, and prints the total count. It refuses to run in memory mode. Scheduling (Render cron or similar) is deferred. Until the command runs, expired rows may still exist physically. The README states this.

### 10.8 Database failure behaviour

| Situation | Behaviour |
|---|---|
| Down at startup, valid configuration | App starts. `/health` 200. Readiness 503. Analysis requests return `database_unavailable`. |
| Goes down at runtime | Same. Connections recover through `pool_pre_ping` when the database returns. |
| Down after a successful AI call | The result is discarded, `database_unavailable` is returned, and nothing is claimed as saved. The user can retry (which repeats the AI call). |
| Invalid or missing `DATABASE_URL` in postgres mode | Startup fails with a configuration error. |

## 11. Error handling and reliability

### 11.1 Exception hierarchy and mapping

`AppError(code, status, message, details=None, headers=None)` is the base. Handlers registered in `core/error_handlers.py`:

| Raised | Response |
|---|---|
| `AppError` subclasses (including those translated from provider errors and database errors) | its status and code |
| `RequestValidationError` | 422 `validation_error` with field locations and reasons only, no input echo |
| Missing or malformed session header | 422 `invalid_session` |
| Starlette `HTTPException` 404 (no route) | 404 `not_found` |
| `HTTPException` 405 | 405 `method_not_allowed` |
| Provider errors (section 7.2) | translated in the service to the codes in 7.2 |
| Database errors | 503 `database_unavailable` or 500 `internal_error` |
| Anything else | 500 `internal_error`, generic message |

Final code table (extends the requirements table with the new names):

| Code | HTTP | Retry-After |
|---|---|---|
| `validation_error` | 422 | no |
| `invalid_session` | 422 | no |
| `analysis_not_found` | 404 | no |
| `not_found` | 404 | no |
| `method_not_allowed` | 405 | no |
| `unsupported_media_type` | 415 | no |
| `payload_too_large` | 413 | no |
| `invalid_image` | 422 | no |
| `database_unavailable` | 503 | 5 seconds |
| `rate_limit_exceeded` | 429 | seconds until the window frees |
| `service_busy` | 503 | 5 seconds |
| `ai_timeout` | 504 | no |
| `ai_rate_limited` | 429 | provider hint when present |
| `ai_provider_unavailable` | 503 | 5 seconds |
| `ai_provider_misconfigured` | 503 | no |
| `ai_input_rejected` | 422 | no |
| `ai_output_invalid` | 502 | no |
| `ai_provider_error` | 502 | no |
| `internal_error` | 500 | no |

Messages are fixed, plain-language strings. They contain no provider text, paths, class names or user input. Stack traces are never returned, including when `DEBUG=true`.

### 11.2 Retry and timeout budget

One helper, `ai/retry.py`, used only by the service:

1. `deadline = start + AI_REQUEST_TIMEOUT_SECONDS`. Maximum attempts = `1 + AI_MAX_RETRIES` (default 2).
2. Each attempt gets `timeout = min(AI_ATTEMPT_TIMEOUT_SECONDS, deadline - now)`. If less than a minimum (1 second) remains, stop.
3. On a retryable error (`ProviderTimeout`, `ProviderRateLimited`, `ProviderUnavailable`) wait `AI_RETRY_BACKOFF_SECONDS * 2^(attempt-1)` plus jitter (up to the base delay). For `ProviderRateLimited` with a retry-after hint, wait the hint instead. If the wait plus the minimum attempt time exceeds the remaining budget, stop and raise the error.
4. `ProviderOutputInvalid` is retried at most once, and that retry counts against the same maximum attempts.
5. `ProviderMisconfigured`, `ProviderInputRejected` and `ProviderError` are raised immediately.
6. When the budget is exhausted without a more specific error, raise `ProviderTimeout`.

Interaction with the SDK: the SDK's own retries are disabled (`HttpRetryOptions(attempts=1)`), so one application attempt is exactly one HTTP request. Retries cannot multiply. The SDK per-call HTTP timeout is set to the attempt timeout, and an `asyncio` timeout of the same length guards against a hung call.

Worst case with defaults: two attempts of at most 25 seconds each plus a backoff of about 1 to 2 seconds, within the 45-second total.

### 11.3 No fallback

- The container builds exactly one provider from `AI_PROVIDER`. There is no code path from the Gemini provider to the mock provider, and no code path from the PostgreSQL repository to the memory repository.
- A test asserts that, when a Gemini provider fake raises each error type, the response is the mapped error, the repository is empty, and no response has `provider: "mock"`.

### 11.4 Rate and concurrency errors

Accounting (milestone 1.5): the rate limiter counts incoming analysis requests that are about to call the live provider, one token each. Retries and individual provider attempts take no extra tokens, because the retry budget already bounds them. A request that fails validation, is turned away as busy, or is served by the mock provider takes no token. The concurrency slot is held for the whole request, including backoff waits, and is released in a `finally` block on success, failure and cancellation. Both limits are process-local and global, and neither is keyed on the demo-session identifier.

`rate_limit_exceeded` (our limiter, 429) and `ai_rate_limited` (the provider's throttle, 429) are separate codes so the frontend and operators can tell which limit was hit. `service_busy` (503) means the concurrency cap was reached and no provider call was made.

## 12. Security and privacy

Hackathon controls (what Phase 1 does):

| Topic | Control |
|---|---|
| Demo-session isolation | The header UUID is hashed with SHA-256. Only the hash is stored (memory or database) and only a short prefix is logged. Reads require id and key. Other-session, missing and expired records return the same 404. No list or search endpoint exists. The header is an isolation aid for synthetic data. It is not authentication, since any client can pick any UUID. |
| Input validation | Pydantic models, text normalisation and length limit, request-body byte limit on received bytes, bounded upload read, content sniffing, pixel and dimension limits. |
| AI trust boundary | Input is delimited with a per-request nonce and described as data. No tools. Output must be schema-valid JSON. Server fields computed in Python (section 8). |
| Sensitive information minimisation | Original text and images are never stored. Evidence is limited to 8 snippets of 200 characters. Redaction is applied to evidence and all model-written strings before persistence or return. |
| Evidence redaction | Patterns: digits following OTP, PIN, CVV, passcode, password cues (English and Hindi cue words); card numbers (13 to 19 digits with optional spaces or hyphens) shown as last four only; any run of nine or more digits shown as last four only; PAN format and 12-digit Aadhaar format fully masked. Amounts (at most `MAX_MONEY_AMOUNT`, so at most 8 digits) are not touched. Payment handles (a local part, `@`, a domain) in `claimed_recipient.handle` and in every model-written string are masked to the first two characters of the local part plus `***` and the domain, unless the handle is on the documented synthetic list (`core/synthetic_handles.json`, initially the handles used by the mock fixtures). The patterns are heuristics, not a guarantee. Tests cover each pattern, including false-positive checks on amounts and dates. |
| Credentials | Secret types for the key and database URL. Environment only. `.env` ignored by Git. `.env.example` has placeholders. Never in logs, errors, readiness or OpenAPI. |
| Log redaction | JSON logs through `log_event(...)`, which accepts only allow-listed keys (request ID, route template, method, status, duration, analysis ID, provider, model, prompt version, input type, attempt number, error code, short session-key prefix). No bodies, no headers, no exception messages or tracebacks. Uvicorn's own access log is disabled in favour of the application's. A safety-net filter scrubs known secret patterns. Tests submit sentinel values and assert they appear nowhere in captured logs. |
| Upload limits | Type, content, size, dimensions, pixels, single frame. Metadata removed by re-encoding. Temporary files bounded and closed. |
| External AI disclosure | `meta.external_ai_processing` is true in live mode. The README, OpenAPI description and frontend contract include a notice that text and screenshots go to Google's Gemini service and that only synthetic data may be submitted. |
| Retention | 24 hours by default (`ANALYSIS_RETENTION_HOURS`). Logical expiry on every read. Physical cleanup by bounded batches (memory) or the cleanup command (PostgreSQL). No claim of physical deletion at expiry. |
| No model-directed actions | No tool use, function calling or code execution. URLs in input are never fetched. No payment, bank or complaint operation exists in the code base. Outbound connections go only to Gemini and the database. |
| Public deployment limits | Global rate limit (`AI_RATE_LIMIT_PER_MINUTE`, sliding window, in-process), concurrency cap (`AI_MAX_CONCURRENCY`), size limits and a bounded retry budget. Gemini with `staging` or `production` requires the rate limit to be set. Neither limit is keyed on the client-controlled session identifier. Both apply only to live provider requests. They are process-local and are not a guaranteed spending cap. |

Known limits of the cost controls (hackathon level):
- The global limiter is shared by all callers, so one abusive client can use up the quota for others. It bounds spend but not fairness.
- State is per process. With several workers or instances each has its own limiter and cap, so run one instance for the demo.
- Per-IP limits need trusted proxy handling and are deferred.
- Set a spending or quota limit on the Gemini API key in Google's console. That is an operational control outside the application, and it is the real backstop.
- CORS restricts browsers only. It does not protect against other HTTP clients.

Not production-grade: no user authentication or authorisation, no durable audit log, no encryption of stored results beyond the database's own, no malware scanning of uploads, no formal threat model, and heuristic redaction. These are acceptable only because the data is synthetic.

## 13. Testing strategy

Default suite: `uv run pytest`, offline. It uses the mock provider, the in-memory repository, fake SDK clients, `httpx.ASGITransport` against the app (no sockets), and a fixture that fails any test attempting a socket connection. Markers: `db` (needs `TEST_DATABASE_URL`) and `live_ai` (needs a key and explicit selection). Both are excluded by default through `addopts`.

| Area | Tests |
|---|---|
| Unit | Text normalisation (NFC, control characters, Devanagari preserved, digits untouched), money parsing and quantisation, grounding, amount derivation, invariants, redaction patterns and handle masking, body-limit wrapper (including a streamed oversized body without `Content-Length`), rate limiter and concurrency guard, retry helper with a fake clock, logging allow-list, schema constraints |
| API integration | Every endpoint and status code through the ASGI app, headers (`Location`, `X-Request-ID`), error envelope for validation, 404 and 405 and 500 paths, CORS preflight and exposed headers, session isolation (A cannot read B, expired and missing identical), `invalid_session` |
| Mock provider | Determinism (same input twice), fixture coverage list, unmatched input, no network, labelling as mock in response and record, failure simulation |
| Fake Gemini SDK | Successful response, malformed JSON, schema-invalid JSON, empty response, blocked prompt, each SDK error class and HTTP code mapping, per-call timeout, `retry_options` attempts equal to one, the API key never present in errors or logs, offline construction of the SDK schema from `ModelExtraction`, `aclose` on shutdown |
| Database | `db` marker: repository contract suite against PostgreSQL, Alembic upgrade and downgrade on a disposable database, expiry, cleanup command batches, concurrent writes, connection failure mapping |
| Monetary grounding | Both examples from REQ-23, Devanagari digits, `₹ 1,200`, Indian grouping `1,00,000`, `499` vs `499.00`, amount absent from text, words-only amount, a requested amount written only in words (stays `requested`, `not_checkable`, returned as unverified), image amounts `not_checkable`, ungrounded requested amount demoted, never first, last or largest |
| Image handling | Valid JPEG, PNG, WebP; wrong declared type; mismatched content; corrupt; truncated; oversized; over-width, over-height, over-pixels; animated WebP or GIF; EXIF orientation applied; EXIF and GPS absent from the re-encoded bytes; empty file; missing `file` field; filename ignored |
| Configuration | Each mode combination, missing key or model, blank values, `openai` rejected, malformed `CORS_ORIGINS`, `*` outside local, attempt timeout above total, Gemini plus production without rate limit, secrets absent from `repr` and error text |
| Session isolation | Cross-session reads, same session across endpoints, header formats, no original UUID in storage or logs |
| Logging privacy | Sentinel OTP, key, message text and session UUID absent from logs, error bodies and stored evidence at every log level |
| Provider failure | Each typed error to HTTP mapping, retry counts and total time, no retry for non-transient errors, no fallback to mock, nothing persisted, `Retry-After` headers |
| Persistence failure | A repository stub that raises on `add` and `get`, mapped to `database_unavailable`, no memory fallback |
| Synthetic evaluation | `tests/ai/eval/cases.jsonl` with 25 to 40 cases. Default suite checks dataset format and that mock fixtures match their dataset entries. P1 runner script reports field agreement for a chosen provider and records provider, model, prompt version and date. No accuracy claims without a recorded run. |

High-value tests per milestone are listed in section 14. Tests are written in the same milestone as the code they cover.

## 14. Implementation milestones

### 14.1 Milestone plan

| Milestone | Deliverables | Dependencies added | High-value tests |
|---|---|---|---|
| **1.3** Foundation | `pyproject.toml`, `uv.lock`, `.env.example`, `create_app`, `Settings` with mode validation, health and readiness (mock and memory only; the Gemini and PostgreSQL checks arrive with their own milestones), error envelope and handlers, JSON logging with allow-list, request ID middleware, CORS | `fastapi`, `uvicorn`, `pydantic`, `pydantic-settings`; dev: `pytest`, `pytest-asyncio`, `httpx`, `ruff` | Configuration matrix, secrets not printed, `/health` and `/ready` bodies, error envelope for 404, 405, validation and 500, CORS headers, socket guard fixture |
| **1.4** Text pipeline with mock | Public and internal schemas, wire schema, `AIProvider` protocol and errors, mock provider with fixtures, `money.py` (parsing, digit normalisation, grounding), post-processing (derivation, invariants, redaction, handle masking), in-memory repository, text normalisation, request-body byte limit (text route), `AnalysisService` for text, `POST /analysis/text`, `GET /analysis/{id}`, session key, retention, mock fixture catalogue and frontend handoff document | none | Fixture coverage and determinism, both REQ-23 amount examples, invariants, redaction patterns, session isolation and expiry, repository contract suite (memory), API tests for text and retrieval, prompt-injection fixture |
| **1.5** Gemini live text | `GeminiProvider` with SDK client injection and error mapping, prompt files `v1` and loader, retry helper with shared budget, rate limiter and concurrency guard (live requests only), live-mode wiring, readiness `configured`, model selection through an opt-in live smoke test, extension of money handling for live model variants | `google-genai` | Fake SDK client suite (all errors, malformed output, blocked prompt, `attempts=1`), retry counts and time budget, no fallback to mock, error mapping to HTTP, wire schema converts offline, redaction of model text, `live_ai` smoke test (opt-in) |
| **1.6** Images | Upload validation, `image_input.py`, worker-thread execution and image semaphore, multimodal `analyse_image` (mock and Gemini), `POST /analysis/image`, image body limit and streamed-body tests, JPEG versus PNG evaluation | `pillow`, `python-multipart` | Image validation matrix, EXIF orientation and metadata removal, oversized and bomb-like inputs, unreadable image result, image through mock and fake Gemini, `Location` header |
| **1.7** PostgreSQL | SQLAlchemy async engine, `AnalysisRecordRow`, `PostgresRepository`, Alembic and migration `0001`, `app.maintenance purge-expired`, readiness database check, startup with database down | `sqlalchemy[asyncio]`, `asyncpg`, `alembic` | `db`-marked: contract suite on PostgreSQL, migration up and down, cleanup batches, failure mapping; default: persistence-failure stubs, startup-without-database behaviour |
| **1.8** Consolidation | Evaluation dataset and consistency test, P1 evaluation runner, README and API examples, frontend integration contract, full test pass, final architecture review, definition-of-done check | none | Full default suite, lint and format checks, manual live run of text and image with Gemini and Supabase |

Notes:
- The monetary grounding module is built in milestone 1.4, not 1.5, because the mock provider's fixtures pass through the same grounding and the two REQ-23 examples are verified in the default suite. Milestone 1.5 extends it with handling for the format variations seen from a live model.
- The AI pipeline is complete and usable with in-memory persistence at the end of milestone 1.6. Supabase is first connected in 1.7.
- `core/limits.py` is created in 1.5 together with the live provider. Mock requests never use it. The body-limit wrapper is created in 1.4 for the text route and extended in 1.6 for the image route.
- Each milestone ends with `uv run ruff check`, `uv run ruff format --check` and `uv run pytest` passing.

### 14.2 Milestone to requirement map

| Milestone | Requirements |
|---|---|
| 1.3 | REQ-01, 02, 03, 04, 05, 06, 07, 08, 09, 10 (mock and memory), 38, 39 (non-AI codes), 40, 41 (items 1, 6, 13), 44, 46, NFR-03, 06, 07, 09, 10 |
| 1.4 | REQ-12, 13, 16, 17 (1 to 3), 18, 19, 22, 23, 24, 25, 26, 27, 31, 34, 35, 36, 37 (1 to 3, 5 to 7), 41 (items 2, 3, 4, 5, 10, 11, 12), 19.10 and 45 (4) (fixture catalogue, frontend handoff), NFR-05 |
| 1.5 | REQ-20, 21, 25 (live), 32, 33, 39 (AI codes), 47, 10 (Gemini `configured`), 41 (items 8, 14, 15), NFR-02, NFR-11 |
| 1.6 | REQ-28, 29, 30, 41 (item 7), 26.7 and 28.5 (image body limit), NFR-04 |
| 1.7 | REQ-11, 14, 15, 17 (4 to 6), 42 (2), 10 (database), 41 (items 4, 9), 12 (PostgreSQL storage) |
| 1.8 | REQ-42 (3), 43, 45, 37 (4), 47 (6), 41 (consolidation), 46 (final), definition of done |

## 15. Requirements traceability

Verification: U = unit test, A = API test, C = repository contract test, D = `db` test, M = manual check, R = review.

| REQ | Component | Milestone | Verification |
|---|---|---|---|
| 01 | `main.py`, FastAPI | 1.3 | A, M |
| 02 | `main.py` lifespan, `api/deps.py`, container | 1.3 (extended 1.5, 1.7) | U, A |
| 03 | `core/logging.py`, `core/middleware.py` | 1.3 | U, A |
| 04 | CORS middleware, `core/config.py` | 1.3 | A, U |
| 05 | `core/config.py` | 1.3 | U |
| 06 | `core/config.py` secret types | 1.3 | U |
| 07 | `core/config.py` validators | 1.3 | U |
| 08 | `.env.example`, README, config parser | 1.3 | U, R |
| 09 | `api/health.py` | 1.3 | A |
| 10 | `services/readiness.py`, `api/v1/health.py` | 1.3, 1.7 | A, D |
| 11 | container, `repositories/*` | 1.4, 1.7 | U, D |
| 12 | `repositories/base.py`, `db/models.py` | 1.4, 1.7 | U, D |
| 13 | `repositories/memory.py` | 1.4 | C |
| 14 | `db/engine.py`, `repositories/postgres.py` | 1.7 | D |
| 15 | `alembic/` | 1.7 | D |
| 16 | `api/deps.py`, repositories | 1.4 | A, C |
| 17 | repositories, `app/maintenance.py` | 1.4, 1.7 | C, D |
| 18 | `ai/provider.py`, `ai/errors.py` | 1.4 | U |
| 19 | `ai/mock/*` | 1.4 | U, A |
| 20 | `ai/gemini.py` | 1.5 | U (fake SDK), M (live) |
| 21 | `ai/prompts/*` | 1.5 | U, R |
| 22 | `schemas/analysis.py`, `ai/wire.py` | 1.4 | U |
| 23 | `services/money.py`, `extraction_postprocess.py` | 1.4, 1.5 | U |
| 24 | prompts, `extraction_postprocess.py` | 1.4, 1.5 | U, R |
| 25 | `AnalysisService`, `extraction_postprocess.py` | 1.4, 1.5 | U, A |
| 26 | `services/text_input.py`, `api/v1/analysis.py` | 1.4 | U, A |
| 27 | `AnalysisService`, route | 1.4 | A |
| 28 | route, `services/image_input.py` | 1.6 | A, U |
| 29 | `services/image_input.py` | 1.6 | U |
| 30 | `AnalysisService`, route | 1.6 | A |
| 31 | route, repositories | 1.4 | A, C |
| 32 | `ai/retry.py` | 1.5 | U |
| 33 | container, `AnalysisService` | 1.5 | U, A |
| 34 | prompts, post-processing, mock fixture | 1.4, 1.5 | U, A |
| 35 | provider design, code review | 1.4 | R, U |
| 36 | `core/logging.py` | 1.3, 1.4 | U, A |
| 37 | repositories, `core/redaction.py`, schemas | 1.4, 1.8 | U, R |
| 38 | `core/error_handlers.py`, `core/middleware.py` | 1.3 | A |
| 39 | `core/errors.py`, handlers | 1.3, 1.5 | A, U |
| 40 | `tests/conftest.py` | 1.3 | U |
| 41 | `tests/*` | every milestone | n/a |
| 42 | pytest markers, `tests/db`, `live_ai` | 1.3 (markers), 1.7, 1.8 | D, M |
| 43 | `tests/ai/eval`, `scripts/run_eval.py` | 1.4 to 1.8 | U, M |
| 44 | `pyproject.toml`, `uv.lock` | 1.3 | R |
| 45 | `README.md` | 1.3 to 1.8 | R, M |
| 46 | CI commands | each milestone | U |
| 47 | `core/limits.py` | 1.5 | U, A |
| NFR-01 | mock pipeline | 1.8 | M |
| NFR-02 | `ai/retry.py` | 1.5 | U |
| NFR-03 | async design, `to_thread` | 1.3, 1.6 | A |
| NFR-04 | `services/image_input.py` | 1.6 | U |
| NFR-05 | mock provider | 1.4 | U |
| NFR-06 | package layout | all | R |
| NFR-07 | CORS | 1.3 | A |
| NFR-08 | start command in README | 1.8 | M |
| NFR-09 | middleware | 1.3 | A |
| NFR-10 | `uv.lock` | 1.3 | R |
| NFR-11 | `core/limits.py` | 1.5 | U, A |

Gaps, conflicts and clarifications found while mapping (resolved in this design unless noted):
- REQ-14.3 originally put transaction ownership in the service layer. It now says transactions are scoped to repository operations and never span an AI call. This design follows the revised text.
- REQ-26.7 and REQ-28.5 previously relied on `Content-Length`. They now require a limit on received bytes (section 9), which also covers chunked requests.
- REQ-23.8 says images are `not_checkable`. A requested amount from an image is therefore unverified. Phase 2 must ask the user to confirm it (noted in 5.4).
- REQ-29.5 cannot promise "no temporary files" because Starlette spools large multipart parts. The requirement allows a closed temporary file and section 9 documents it.
- REQ-10 mentions `analysis_store` as a dependency name. It is defined in 5.3.
- REQ-17.4 and the maintenance command arrive in milestone 1.7, which is when the PostgreSQL repository exists.
- No requirement defines clock injection. The container provides an injectable `now()` so expiry tests do not sleep. This is a design detail, not a new requirement.
- No requirement defines graceful shutdown timeouts. Uvicorn's defaults apply.
- Phase 2 items (payment comparison, risk score, recipient verification) do not appear in any schema, route or milestone.

## 16. Open questions, risks and overengineering

### 16.1 Questions resolved in Phase 1.2C

| # | Resolution |
|---|---|
| RQ-1 | Exact normalised-text matches and documented image digests only. No keyword matching. Unknown inputs return the unmatched result. The fixture catalogue (`docs/mock-fixture-catalogue.md`) is delivered in milestone 1.4. |
| RQ-2 | Documented synthetic handles may stay as written. All other payment handles are masked before persistence and return. Raw identifiers are not stored. A keyed fingerprint for Phase 2 comparison can be added later as a new optional field. Nothing of that kind is built now. |
| RQ-3 | No public failure-simulation switch. Tests use injected doubles. The frontend handoff documents example error responses. |
| RQ-4 | JPEG quality 90 first. JPEG versus PNG is evaluated in milestone 1.6 with small Hindi text and amounts. Body limits are enforced on received bytes (section 9). |
| RQ-5 | 20 live requests per minute, 4 concurrent live requests, 45 s budget, 25 s per attempt, one extra retry. Process-local, not a spending cap, not used by the mock provider. |
| RQ-6 | Database package compatibility is verified in milestone 1.7 from the installed packages (10.5). |
| RQ-7 | The Gemini model is chosen in milestone 1.5 through `GEMINI_MODEL`, after an authorised live smoke test (7.6). |

### 16.2 Risks

- Live model output quality for Hindi and Hinglish is unmeasured until the evaluation dataset is run. No accuracy claim is made.
- Heuristic redaction can miss unusual formats and can mask harmless long numbers.
- The global rate limiter lets one client exhaust the quota for others.
- An unreachable Session Pooler from the deployment host would block the PostgreSQL milestone. Verify connectivity early in 1.7.

### 16.3 Overengineering concerns

- Three schema layers add conversion code. They are kept because they isolate the public API from provider limits and from server-controlled fields. Merging wire and internal models is the first simplification if time runs short.
- The nonce-delimited untrusted block and the sentinel logging tests are small and are kept.
- Candidates to cut first, in order: evaluation runner script (P1), phrase scanner (P1), image downscaling (P1), live Gemini tests (P1).
- Not built: generic repositories, factories, plug-in registries, per-client rate limiting, background jobs, scheduled cleanup, user models.
