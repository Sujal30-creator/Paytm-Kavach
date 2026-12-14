# Requirements: Backend and AI Foundation (Phase 1)

Spec: `backend-ai-foundation`
Status: Revision 3 (Phase 1.2C). Review decisions Q-1 to Q-12, steering changes C-1 to C-4 and design questions RQ-1 to RQ-7 are applied.
Branch: `sujal-backend-branch`
Companion document: `design.md`

## 1. Introduction

Paytm Kavach is an AI-powered financial trust assistant. Its core feature, contextual payment verification (Phase 2), compares what a customer was told in a message or screenshot with what is entered in a simulated payment. Phase 1 builds the backend and AI extraction foundation that Phase 2 needs.

Phase 1 delivers a FastAPI backend that:
- extracts structured financial information from text and screenshots through a provider-independent AI layer (a deterministic mock provider and Gemini);
- stores analysis records through either in-memory or PostgreSQL (Supabase) persistence;
- can be tested end to end through Swagger UI, HTTP clients and automated tests, without a frontend.

Phase 1 produces extraction only. It does not compare against payments and does not produce a final risk score.

## 2. Scope

In scope:
- Application foundation, configuration, health and readiness.
- Persistence foundation with one entity (analysis record).
- AI provider interface, mock provider, Gemini provider, versioned prompts.
- `POST /api/v1/analysis/text`, `POST /api/v1/analysis/image`, `GET /api/v1/analysis/{analysis_id}`.
- Error handling, logging, security and privacy controls, basic cost controls for the live AI path.
- Automated tests alongside each milestone, a small synthetic evaluation dataset, developer documentation.
- `uv`-based dependency management.

Out of scope: see section 12.

## 3. Glossary

| Term | Meaning |
|---|---|
| Analysis | One run of AI extraction over one text or image input, producing a structured result. |
| Analysis record | The persisted form of an analysis. |
| Demo session | A client-generated random UUID sent in the `X-Demo-Session-Id` header. It scopes analysis records for synthetic demo isolation. It is not authentication. |
| Session key | The SHA-256 hex digest of the demo session UUID. It is the only form of the session identifier that is stored. The original value is never stored or logged. |
| Mock mode | `AI_PROVIDER=mock`. Deterministic, offline, always labelled as mock. |
| Live mode | `AI_PROVIDER=gemini`. Calls an external service. |
| Persistence mode | `memory` (ephemeral) or `postgres` (durable, Supabase). |
| Evidence | Short text snippets taken from, or transcribed from, the input. |
| Inference | An interpretation drawn by the model from evidence. |
| Grounding | A deterministic check that an extracted amount appears in the submitted text. |
| Logical expiry | A record past its expiry time is treated as absent by all reads, whether or not it has been physically deleted. |
| Physical deletion | Removal of an expired record from storage by a cleanup operation. |
| Provider | An implementation of the AI provider interface (mock, Gemini, later OpenAI). |
| EARS | Easy Approach to Requirements Syntax (WHEN / WHILE / IF-THEN patterns). |

## 4. Actors

| Actor | Description |
|---|---|
| Frontend developer (Developer 2) | Integrates against the API contract, in mock mode without credentials. |
| Backend developer (Developer 1) | Builds, tests and deploys the backend. |
| End user (via frontend) | Submits a message or screenshot. First-time digital payment users, senior citizens, regional-language users. |
| Coding agent | Implements tasks from the approved spec. |
| AI provider | External (Gemini) or internal (mock) service that performs extraction. |
| Operator | Person who configures environments (local, Render). |

## 5. User stories

- US-1: As a frontend developer, I want to run the backend in mock mode with no credentials, so that I can build the UI against stable responses.
- US-2: As an end user, I want to paste a suspicious or confusing message and get a plain-language explanation of what it asks for, so that I understand it before paying.
- US-3: As an end user, I want to upload a screenshot of a message and get the same analysis, so that I do not have to retype it.
- US-4: As an end user who writes in Hindi or Hinglish, I want the analysis to work on my language.
- US-5: As an end user, I want the system to say what it could not determine, so that I am not given false reassurance.
- US-6: As the backend developer, I want to switch between mock and Gemini, and between memory and PostgreSQL, by configuration only.
- US-7: As the backend developer, I want AI failures reported clearly and never masked by fake results.
- US-8: As an operator, I want health and readiness endpoints, so that Render can supervise the service.
- US-9: As a frontend developer, I want an analysis to be retrievable by ID within my demo session, so that later screens can reference it.
- US-10: As a privacy-conscious reviewer, I want raw messages and images not stored or logged, sensitive values redacted from stored evidence, and external AI processing disclosed.

## 6. Priority legend

- P0: Essential for Phase 1 completion.
- P1: Important, deferrable if time runs short.

## 7. Functional requirements

Acceptance criteria use EARS. "The system" means the Phase 1 backend. Each requirement lists its source topic in brackets.

### Group A: Application foundation

**REQ-01 Application startup and API documentation** (P0) [Application foundation]
Story: US-1, US-8.
1. WHEN the application is started with Uvicorn using a valid configuration, THE system SHALL begin serving requests without requiring a database connection or live AI credentials, provided `PERSISTENCE_MODE=memory` and `AI_PROVIDER=mock`.
2. THE system SHALL expose the OpenAPI schema, Swagger UI and ReDoc.
3. THE OpenAPI schema SHALL describe every Phase 1 endpoint with request schema, success response schema, and the standard error response schema for each documented failure status.
4. THE system SHALL serve all business endpoints under the `/api/v1` prefix. The only unversioned application endpoint is the liveness endpoint `GET /health` (plus the documentation routes).
5. THE application SHALL be created through an application factory so that tests can build an app with overridden settings and dependencies.

**REQ-02 Lifespan and dependency injection** (P0) [Application foundation]
1. WHEN the application starts, THE system SHALL initialise shared resources (database engine when `postgres`, Gemini SDK client when `gemini`, prompt registry, limiters) once, inside the lifespan handler.
2. WHEN the application shuts down, THE system SHALL close those resources, including database connections and the Gemini SDK async client.
3. THE system SHALL provide settings, persistence repository, and AI provider to routes and services through FastAPI dependencies, so that tests can override each one independently.
4. IF startup initialisation fails for a required resource in an explicitly configured mode, THEN THE system SHALL fail startup with an actionable error that contains no secret values.
5. THE system SHALL NOT hold a database session or transaction open while waiting for an AI provider.

**REQ-03 Structured logging and request identifiers** (P0) [Application foundation, Security]
1. THE system SHALL emit logs in a structured format (one JSON object per line) at the level set by `LOG_LEVEL`.
2. WHEN a request is received, THE system SHALL assign a request ID (honouring a well-formed incoming `X-Request-ID`, otherwise generating one), include it in every log entry for that request, and return it in the `X-Request-ID` response header.
3. THE system SHALL log request method, route template, status code, duration, and for analysis requests the analysis ID, provider name, prompt version and error code.
4. THE system SHALL NOT log request bodies, uploaded image bytes, message text, extracted fields, API keys, connection strings, or the demo session identifier in its original form. See REQ-36.

**REQ-04 CORS** (P0) [Application foundation, Security]
1. THE system SHALL read allowed origins from `CORS_ORIGINS` and apply them through CORS middleware.
2. THE system SHALL allow only the HTTP methods and request headers the API uses, including `Content-Type`, `X-Demo-Session-Id` and `X-Request-ID`, and SHALL expose the response headers `X-Request-ID`, `Location` and `Retry-After` to browsers.
3. IF `CORS_ORIGINS` contains `*` while `APP_ENV` is not `local`, THEN THE system SHALL fail configuration validation.
4. WHEN `CORS_ORIGINS` is empty, THE system SHALL not enable cross-origin access.
5. THE system SHALL NOT allow credentialed cross-origin requests (cookies), because Phase 1 does not use them.

### Group B: Configuration

**REQ-05 Settings loading and validation** (P0) [Configuration]
1. THE system SHALL load all settings from environment variables (and an optional local `.env` file) through one Pydantic Settings class.
2. THE settings SHALL include at least: `APP_ENV`, `APP_NAME`, `DEBUG`, `API_V1_PREFIX`, `LOG_LEVEL`, `CORS_ORIGINS`, `PERSISTENCE_MODE`, `DATABASE_URL`, `DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `DB_POOL_TIMEOUT_SECONDS`, `DB_POOL_RECYCLE_SECONDS`, `DB_CONNECT_TIMEOUT_SECONDS`, `DB_SSL_MODE`, `READINESS_DB_TIMEOUT_SECONDS`, `AI_PROVIDER`, `GEMINI_API_KEY`, `GEMINI_MODEL`, `GEMINI_TEMPERATURE`, `PROMPT_VERSION`, `AI_REQUEST_TIMEOUT_SECONDS`, `AI_ATTEMPT_TIMEOUT_SECONDS`, `AI_MAX_RETRIES`, `AI_RETRY_BACKOFF_SECONDS`, `AI_MAX_CONCURRENCY`, `AI_RATE_LIMIT_PER_MINUTE`, `MAX_TEXT_CHARS`, `MAX_IMAGE_BYTES`, `MAX_IMAGE_WIDTH`, `MAX_IMAGE_HEIGHT`, `MAX_IMAGE_PIXELS`, `MAX_MONEY_AMOUNT`, `ANALYSIS_RETENTION_HOURS`, `MEMORY_MAX_RECORDS`, `CLEANUP_BATCH_SIZE`. The authoritative table (types, defaults, ranges) is in `design.md` section 4.
3. THE settings SHALL provide documented defaults for non-sensitive, non-identifying values, including `APP_ENV=local`, `DEBUG=false`, `API_V1_PREFIX=/api/v1`, `LOG_LEVEL=INFO`, `PERSISTENCE_MODE=memory`, `AI_PROVIDER=mock`, `AI_REQUEST_TIMEOUT_SECONDS=45`, `AI_ATTEMPT_TIMEOUT_SECONDS=25`, `AI_MAX_RETRIES=1`, `AI_MAX_CONCURRENCY=4`, `AI_RATE_LIMIT_PER_MINUTE=20`, `MAX_TEXT_CHARS=4000`, `MAX_IMAGE_BYTES=5242880`, `ANALYSIS_RETENTION_HOURS=24`.
4. THE settings SHALL NOT provide default values for `GEMINI_API_KEY`, `GEMINI_MODEL` or `DATABASE_URL`, and no source file SHALL contain a hardcoded model identifier, API key, database credential or production URL.
5. WHEN a numeric setting is out of its permitted range (for example a non-positive timeout or limit), THE system SHALL fail validation naming the setting and the permitted range.
6. THE system SHALL treat an empty environment variable as unset.

**REQ-06 Secret protection and actionable errors** (P0) [Configuration, Security]
1. THE system SHALL store `GEMINI_API_KEY` and `DATABASE_URL` as secret types so that `repr`, `str`, logs, OpenAPI examples and error responses never show them.
2. IF required configuration is invalid or incomplete, THEN THE system SHALL fail fast at startup with an error that names each offending setting and what is wrong, and SHALL NOT print the setting's value when that setting is secret.
3. THE system SHALL NOT expose settings through any API endpoint, except the non-sensitive operating modes reported by readiness (REQ-10).

**REQ-07 Mode-dependent configuration rules** (P0) [Configuration]
1. WHEN `AI_PROVIDER=mock`, THE system SHALL NOT require any AI credentials.
2. WHEN `AI_PROVIDER=gemini`, THE system SHALL require `GEMINI_API_KEY` and `GEMINI_MODEL`, and SHALL fail startup if either is missing or blank.
3. IF `AI_PROVIDER` is `openai` or any value other than `mock` or `gemini`, THEN THE system SHALL fail startup with an error stating the supported values for Phase 1.
4. WHEN `PERSISTENCE_MODE=postgres`, THE system SHALL require `DATABASE_URL` and SHALL require it to use the `postgresql+asyncpg` scheme.
5. WHEN `PERSISTENCE_MODE=memory`, THE system SHALL NOT require `DATABASE_URL` and SHALL NOT attempt a database connection.
6. THE system SHALL NOT require OpenAI credentials.
7. IF `AI_PROVIDER=gemini` and `APP_ENV` is `staging` or `production`, THEN THE system SHALL require `AI_RATE_LIMIT_PER_MINUTE` to be greater than zero and SHALL fail startup otherwise (REQ-47).
8. THE system SHALL validate that `AI_ATTEMPT_TIMEOUT_SECONDS` does not exceed `AI_REQUEST_TIMEOUT_SECONDS`.

**REQ-08 Example environment file and list-value format** (P0) [Configuration, Developer experience]
1. THE repository SHALL contain `backend/.env.example` with every setting, placeholder values only, and a comment per setting.
2. THE file and the documentation SHALL state that list-valued settings use a JSON array string, for example `CORS_ORIGINS=["http://localhost:3000"]`, in local `.env` files and in deployment dashboards alike. Comma-separated lists are not accepted.
3. THE system SHALL reject a malformed list value with an error that shows the expected format and an example (the example must not contain real values).
4. THE repository SHALL NOT contain a real `.env` file with credentials, and `.gitignore` SHALL continue to ignore `.env` and `.env.*` except `.env.example`.

### Group C: Health and readiness

**REQ-09 Liveness endpoint** (P0) [Health]
1. WHEN `GET /health` is called, THE system SHALL return HTTP 200 and a body indicating the process is alive (`{"status": "ok"}`), plus the application version.
2. THE liveness handler SHALL NOT query the database, call an AI provider, or read from external services.
3. THE liveness endpoint SHALL NOT require the `X-Demo-Session-Id` header.
4. WHILE the database is unavailable, THE liveness endpoint SHALL continue to return 200.

**REQ-10 Readiness endpoint** (P0) [Health]
1. WHEN `GET /api/v1/health/ready` is called, THE system SHALL evaluate each dependency required by the active modes and report each as one of `operational`, `configured`, `unavailable` or `disabled`.
2. WHILE `PERSISTENCE_MODE=memory`, THE system SHALL report the database dependency as `disabled` and the analysis store as `operational`.
3. WHILE `PERSISTENCE_MODE=postgres`, THE system SHALL run a lightweight connectivity check (for example `SELECT 1`) bounded by `READINESS_DB_TIMEOUT_SECONDS` and report `operational` or `unavailable`.
4. WHILE `AI_PROVIDER=mock`, THE system SHALL report the AI provider as `operational` with execution mode `mock`.
5. WHILE `AI_PROVIDER=gemini`, THE system SHALL report the AI provider as `configured` when settings are valid, and SHALL NOT perform model inference or any billable call.
6. IF any required dependency is `unavailable`, THEN THE system SHALL return HTTP 503 with the per-dependency report; otherwise HTTP 200.
7. THE readiness response SHALL include the active persistence mode and AI execution mode and SHALL NOT include credentials, connection strings, hostnames, driver exception text or stack traces.

### Group D: Persistence

**REQ-11 Persistence mode selection** (P0) [Persistence]
1. THE system SHALL select the persistence implementation solely from `PERSISTENCE_MODE`.
2. IF `PERSISTENCE_MODE=postgres` and the database is unavailable at runtime, THEN THE system SHALL return `database_unavailable` (REQ-39) and SHALL NOT write to or read from in-memory storage instead.
3. IF `PERSISTENCE_MODE=postgres` is configured correctly but the database is unreachable at startup, THEN THE system SHALL start, SHALL keep liveness available, SHALL report the database `unavailable` through readiness, and SHALL return `database_unavailable` from database-dependent operations.
4. IF `PERSISTENCE_MODE=postgres` is configured incompletely or invalidly (REQ-07.4), THEN THE system SHALL fail startup.
5. THE analysis creation and retrieval responses SHALL state whether the record is `ephemeral` (memory) or `durable` (postgres).

**REQ-12 Analysis record data model** (P0) [Persistence]
1. THE system SHALL define one persisted entity, the analysis record, containing at least: UUID identifier, session key, input type (`text` or `image`), analysis status, provider name, execution mode (`mock` or `live`), model identifier (null for mock), prompt version, schema version, the validated and minimised structured result, created-at timestamp, and expiry timestamp.
2. THE identifier SHALL be a UUID (v4) generated by the system.
3. THE system SHALL store timestamps as timezone-aware UTC values.
4. THE system SHALL represent monetary values as `Decimal` in code and as decimal strings inside the stored JSON result, never `float`. IF a relational money column is added, THEN it SHALL be `NUMERIC`.
5. THE record SHALL NOT contain the original message text or image bytes (REQ-37).
6. THE system SHALL NOT create tables or models for transactions, complaints, trusted contacts, users or any other future-phase entity.
7. THE record SHALL carry ownership only through the session key, so that a future user-owner column can be added without changing the response contract.

**REQ-13 Repository abstraction and in-memory implementation** (P0) [Persistence]
1. THE system SHALL define an async repository interface with at least: add an analysis record, get a record by identifier and session key at a given time, delete expired records (bounded), and a connectivity check.
2. THE system SHALL provide an in-memory implementation that satisfies the same interface and the same behavioural contract tests as the PostgreSQL implementation.
3. THE in-memory implementation SHALL be bounded by `MEMORY_MAX_RECORDS` and SHALL evict the oldest records when the bound is reached.
4. THE in-memory implementation SHALL be safe under concurrent async access within one process.
5. THE system SHALL document that in-memory data is lost on restart and is not shared between processes.
6. THE in-memory implementation SHALL remove expired records opportunistically on writes, removing at most `CLEANUP_BATCH_SIZE` records per operation.

**REQ-14 PostgreSQL async persistence** (P0) [Persistence]
1. THE system SHALL create one async SQLAlchemy engine (asyncpg driver) at startup and dispose of it at shutdown.
2. THE PostgreSQL repository SHALL open a short-lived async session for each repository operation and close it when the operation ends, including on error.
3. THE system SHALL commit on successful completion of a write and roll back on failure. Transactions SHALL be limited to the repository operation and SHALL NOT span an AI provider call.
4. THE system SHALL be configured for the Supabase Session Pooler as the initial connection mode, with the connection string, pool sizes, timeouts and SSL mode supplied through environment-driven settings.
5. THE documentation SHALL describe direct connection and transaction pooling only as future alternatives, and SHALL state that transaction pooling needs separate verification of prepared-statement behaviour and is not assumed to work by disabling a single statement cache.
6. WHEN a database error occurs, THE system SHALL map it to `database_unavailable` or `internal_error` without exposing driver messages.

**REQ-15 Alembic migrations** (P0) [Persistence]
1. THE repository SHALL contain an Alembic configuration under `backend/` that reads the database URL from application settings and not from a committed file.
2. THE repository SHALL contain an initial migration that creates the analysis record table with its primary key and an index on the expiry timestamp.
3. THE migration SHALL be applicable with `alembic upgrade head` and reversible with `alembic downgrade`.
4. THE migration SHALL NOT be run automatically at application startup.
5. THE migration SHALL be validated against a local or disposable PostgreSQL in an opt-in test (REQ-42) and SHALL NOT be run against Supabase by default test commands.

**REQ-16 Demo session isolation** (P0) [Persistence, Security]
1. THE analysis endpoints SHALL require an `X-Demo-Session-Id` header containing a valid UUID.
2. IF the header is missing or not a valid UUID, THEN THE system SHALL return `invalid_session` (REQ-39) and SHALL NOT create or return a record.
3. WHEN an analysis is created, THE system SHALL store the session key (REQ-12.1) with the record and SHALL NOT store the original session identifier.
4. WHEN an analysis is requested with a session key different from the owner, THE system SHALL respond exactly as for a missing record (HTTP 404, same body), so that existence is not revealed.
5. THE system SHALL NOT provide any endpoint that lists or searches records across sessions.
6. THE documentation SHALL state that the demo session ID is an isolation mechanism for synthetic data and is not authentication, and SHALL NOT present it as a cost-protection control (REQ-47).
7. THE system SHALL NOT provide a session creation endpoint in Phase 1.

**REQ-17 Retention, logical expiry and physical deletion** (P0) [Security, Persistence]
1. THE system SHALL set an expiry timestamp on each record equal to its creation time plus `ANALYSIS_RETENTION_HOURS` (default 24).
2. THE system SHALL enforce logical expiry immediately: a record whose expiry time has passed SHALL NOT be returned by retrieval, in either persistence mode, regardless of whether it has been physically deleted.
3. THE in-memory repository SHALL physically remove expired records in bounded batches during writes (REQ-13.6).
4. WHEN PostgreSQL persistence is implemented, THE system SHALL provide a documented command that physically deletes expired records in bounded batches (`python -m app.maintenance purge-expired`).
5. THE system SHALL NOT schedule cleanup automatically in Phase 1. Scheduling is deferred.
6. THE documentation SHALL state that PostgreSQL records may remain physically stored after expiry until the cleanup command runs, and SHALL NOT claim physical deletion at expiry.

### Group E: AI provider layer

**REQ-18 Provider-independent interface** (P0) [AI provider abstraction]
1. THE system SHALL define an async provider interface with operations to analyse text and to analyse an image, each returning a validated provider-facing extraction (the wire schema, `design.md` section 5).
2. THE interface SHALL report failures through a typed error hierarchy covering at least: timeout, authentication or configuration failure, rate limit, temporary unavailability, invalid or malformed output, rejected or unsupported input, and unknown provider error.
3. THE services and routes SHALL depend only on the interface and the typed errors, and SHALL NOT import vendor SDKs or vendor exception types. All Gemini SDK code SHALL be inside the Gemini provider module.
4. THE interface SHALL carry provider metadata (provider name, execution mode `mock` or `live`, model identifier for live mode, whether processing is external) to the caller.
5. Adding an OpenAI provider SHALL require only a new provider implementation and a configuration value, and SHALL NOT require changes to API schemas or business services.
6. THE interface SHALL NOT expose any operation that can authorise, initiate or modify a payment, or fetch a URL.

**REQ-19 Deterministic mock provider** (P0) [AI provider abstraction]
1. WHEN given identical input, THE mock provider SHALL return identical extracted content. Analysis IDs and creation timestamps MAY differ between requests.
2. THE mock provider SHALL NOT perform network calls.
3. THE mock provider SHALL mark every result with provider `mock` and execution mode `mock`, and the API response SHALL make this visible. A mock analysis SHALL never be presented as a Gemini or live analysis, in responses, logs or stored records.
4. THE mock provider SHALL select a fixture by exact match of the normalised input: for text, the Unicode-NFC, case-folded, whitespace-collapsed text against the registered sample texts; for images, the SHA-256 digest of the original uploaded bytes against registered sample images. Input that matches no fixture SHALL receive a fixed "unmatched" result with `sufficient_input=false`. The selection rule and the registered sample inputs SHALL be documented. THE system SHALL NOT use keyword or heuristic matching to select fixtures.
5. THE mock fixtures SHALL include at least: routine financial message, urgent electricity bill request (including the INR 499 example), suspicious account verification request, ambiguous message, message with missing information, Hindi financial message, Hinglish financial message, message with multiple unambiguous amounts, message with multiple ambiguous amounts, a prompt-injection sample, and a non-financial message.
6. THE mock provider SHALL provide at least one deterministic image fixture result, and one "unreadable image" result.
7. THE mock fixtures SHALL contain synthetic data only.
8. THE mock provider SHALL be able to simulate each typed provider failure on demand in tests, through injected test doubles or test-only constructor arguments. THE system SHALL NOT provide any public request parameter, endpoint or environment setting that triggers simulated failures.
9. THE mock fixture content SHALL itself satisfy the grounding and invariant rules, so that mock results pass through the same post-processing as live results.
10. THE project SHALL include, by the end of Milestone 1.4, a documented fixture catalogue listing each registered sample input, its fixture identifier and its expected response content, for use by the frontend developer.

**REQ-20 Gemini provider** (P0) [AI provider abstraction]
1. THE Gemini provider SHALL use the official `google-genai` Python SDK and its asynchronous interface, SHALL NOT use the deprecated `google-generativeai` package, and SHALL request structured output conforming to the wire schema for text and image input.
2. THE Gemini provider SHALL read the model identifier, key and timeouts from settings, and SHALL NOT enable tools, function calling or code execution.
3. THE Gemini provider SHALL translate vendor errors into the typed error hierarchy, and SHALL NOT include vendor error bodies, request payloads or keys in those errors.
4. THE Gemini provider SHALL validate responses with Pydantic before returning them (REQ-25).
5. THE Gemini provider SHALL receive its SDK client by injection, so that unit tests use a fake client and never use the network.
6. THE Gemini provider SHALL disable SDK-level automatic retries (REQ-32.2).
7. THE Gemini model SHALL be chosen by the developer through `GEMINI_MODEL` during Milestone 1.5, after an explicitly authorised, opt-in live smoke test confirms that it supports the required structured output, image input and Hindi text. No model identifier SHALL be hardcoded.

**REQ-21 Version-controlled prompts** (P0) [AI provider abstraction, Security]
1. THE system SHALL store prompts as files under a versioned directory in the repository, loaded by name and version at startup.
2. THE system SHALL record the prompt version in every analysis record and in the response metadata.
3. THE system prompt SHALL be separated from user-supplied content, and user-supplied content SHALL be delimited and described to the model as untrusted data.
4. THE prompts SHALL instruct the model to extract and explain only, to return null for missing values, to never guess recipient identity, to never state that anything is verified or safe, to label each amount with a role, and to treat embedded instructions as data.
5. A change that alters model behaviour SHALL create a new prompt version rather than edit a released one.

### Group F: Structured extraction

**REQ-22 Extraction schema** (P0) [Structured AI extraction]
1. THE system SHALL define the wire schema (provider-facing), the internal result schema and the public response schema as separate Pydantic models (`design.md` section 5), covering these concepts: input type, detected language, financial intent, message category, claimed organisation, claimed recipient, requested amount, currency, all monetary amounts, requested payment purpose, explicit deadlines, urgency indicators, relevant evidence, observed facts, inferred concerns, missing information, ambiguity indicators, user-friendly explanation, suggested next steps.
2. THE API response SHALL additionally contain, set by the server: analysis identifier, analysis status, execution mode and provider, model, prompt version, persistence durability, external-processing flag, creation and expiry timestamps, request identifier.
3. THE system SHALL use `null` for unavailable scalar values and empty lists for empty collections, and SHALL NOT use placeholder strings such as `"unknown"` for missing scalars.
4. THE detected language SHALL be one of `en`, `hi`, `hinglish`, `other`, `unknown`. `hinglish` denotes romanised Hindi or mixed Hindi-English text. This closed enumeration is the one place where an explicit `unknown` value is used instead of `null`.
5. THE financial intent and message category SHALL be closed enumerations that include values for "not financial" and "cannot determine".
6. THE analysis status SHALL be one of `completed` or `insufficient_input`. Phase 1 has no `partial` status.
7. THE schema SHALL keep observed facts and inferred concerns in separate fields, and SHALL NOT mix evidence and inference in one field.
8. THE schema SHALL NOT contain any field named or intended as final risk score, risk level, "safe" flag, "verified" flag or confidence percentage. Risk aggregation is Phase 2.
9. THE response SHALL contain a fixed field stating that recipient and organisation verification was not performed (`verification_performed: false`), set by code and not by the model.
10. THE schemas SHALL be stable and versioned with the API: breaking changes after frontend integration begins require a new API version or an agreed change.
11. THE wire schema SHALL NOT contain any server-controlled field (identifiers, timestamps, provider metadata, verification flag, derived `requested_amount`, `requested_amount_grounding` and `amount_ambiguity`, grounding results). IF a provider returns such a field, THEN THE system SHALL ignore it.

**REQ-23 Monetary amount handling** (P0) [Structured AI extraction, Text analysis]
1. THE system SHALL represent each amount as a decimal-safe value (string in JSON, `Decimal` in code, at most two decimal places) with an explicit currency, and SHALL NOT use `float` anywhere in the amount path.
2. THE extraction SHALL return all relevant amounts found, each with a role from a closed enumeration: `requested`, `already_paid`, `total_due`, `minimum_due`, `late_fee`, `discount`, `reference`, `other`, `unclear`.
3. WHEN a message contains more than one amount, THE system SHALL preserve all of them. THE system SHALL NOT choose the requested amount by position or magnitude (first, last or largest).
4. THE system SHALL derive `requested_amount` and `amount_ambiguity` deterministically from the amount roles and grounding:
   a. WHEN exactly one amount has role `requested` and it is not `not_grounded`, THE requested amount SHALL be that amount and `amount_ambiguity` SHALL be `false`.
   b. WHEN two or more amounts have role `requested`, THE requested amount SHALL be `null` and `amount_ambiguity` SHALL be `true`.
   c. WHEN no amount has role `requested` and at least one amount has role `unclear`, THE requested amount SHALL be `null` and `amount_ambiguity` SHALL be `true`.
   d. WHEN no amount has role `requested` and no amount has role `unclear`, THE requested amount SHALL be `null` and `amount_ambiguity` SHALL be `false`, and missing information SHALL mention the requested amount.
5. Example (unambiguous): "Your outstanding bill is INR 1500. You have already paid INR 1000. Please pay the remaining INR 500." SHALL yield three amounts (1500 `total_due`, 1000 `already_paid`, 500 `requested`), requested amount 500, `amount_ambiguity=false`.
6. Example (ambiguous): "Transfer either INR 500 or INR 1000." SHALL yield two amounts both with role `requested`, requested amount `null`, `amount_ambiguity=true`.
7. THE system SHALL reject, as invalid model output, negative amounts, non-finite or unparseable values, values above `MAX_MONEY_AMOUNT`, and values with more than two decimal places.
8. WHEN the input is text, THE system SHALL check deterministically whether each extracted amount's numeric value appears in the normalised submitted text (handling `₹`, `Rs.`, `INR`, thousands separators including Indian grouping, and Devanagari digits), and SHALL set its grounding to `grounded` or `not_grounded`. Amounts whose supporting snippet contains no digits (amounts written in words) and all amounts read from images SHALL have grounding `not_checkable`.
9. WHEN an amount is `not_grounded`, THE system SHALL change its role to `unclear`, SHALL NOT treat it as the requested amount, and SHALL add the ambiguity indicator `requested_amount_ungrounded` if it had role `requested`.
10. THE currency SHALL be `INR`, `other` or `null`. THE system SHALL NOT infer a currency that is not present or clearly implied: for text input, an `INR` currency without an INR marker in the text SHALL be set to `null`. Unknown currencies stay `null`.
11. THE result SHALL include `requested_amount_grounding`, set by the server: `grounded` or `not_checkable` when `requested_amount` is present, and `null` when it is `null`. A requested amount with grounding `not_checkable` (written only in words, or read from an image) SHALL remain visibly unverified in the response and SHALL NOT be described as confirmed.
12. Example (words only): "Please pay five hundred rupees today." SHALL yield one amount of 500.00 with role `requested` and grounding `not_checkable`, requested amount 500.00 with `requested_amount_grounding=not_checkable`, and `amount_ambiguity=false`.
13. THE system SHALL treat a comma as a thousands separator only in valid Western (`1,500`) or Indian (`1,50,000`) grouping, so that a value such as `4,99` is never read as 499.
14. THE system SHALL collapse repeated extractions of ONE mention (identical amount, currency and role, where the evidence shows a single mention: one quote that occurs once in the text, or a number that occurs once in the text, or a number that is not in the text). It SHALL keep entries that may be separate mentions (the number occurs several times and the quotes do not settle it, amounts in images or in words that cannot be counted), SHALL report several requested entries as an ambiguous amount, and SHALL NOT add amounts together or merge different amounts, currencies or roles.

**REQ-24 Evidence, uncertainty and safe language** (P0) [Structured AI extraction, Security]
1. THE system SHALL NOT fabricate recipient identity, organisation verification, or transaction history; a claimed organisation or recipient is reported only as claimed by the input.
2. THE evidence field SHALL contain short snippets, each limited in length (200 characters) and the list limited in count (8). For text input, each snippet SHALL be checked to be a verbatim (normalised) excerpt of the submitted text and SHALL be dropped otherwise.
3. THE inferred concerns SHALL be phrased as concerns about the input, not as conclusions about the user's payment.
4. THE explanation and suggested next steps SHALL NOT state or imply that a message, recipient or payment is safe, verified or guaranteed, and SHALL NOT instruct the user to make a payment.
5. WHEN the analysis status is `insufficient_input`, THE response SHALL state what could not be determined in the missing-information field.
6. THE suggested next steps SHALL be general safety guidance (for example do not share OTP or PIN, verify through official channels, do not proceed if unsure).
7. (P1) THE system SHALL scan model-written text for prohibited assurance phrases (for example "safe to pay", "verified") and treat a match as invalid output.

**REQ-25 Output validation and deterministic post-processing** (P0) [Structured AI extraction, AI failure]
1. THE system SHALL validate every provider output against the wire schema before use or storage.
2. IF validation fails, THEN THE system SHALL apply the retry rules for invalid output (REQ-32) and then return a typed error, and SHALL NOT return or store the unvalidated output.
3. THE system SHALL apply deterministic checks after schema validation: amount rules (REQ-23), enumeration membership, string length limits, collection size limits, and the insufficient-input rule (REQ-30.2).
4. THE system SHALL set provider metadata, identifiers, timestamps and verification flags in code, ignoring any such values supplied by the model.
5. THE system SHALL NOT use any model-supplied value to select code paths with side effects.
6. THE system SHALL minimise sensitive values in model-written text before persistence or return (REQ-37.6).

### Group G: Text analysis

**REQ-26 Text input validation and normalisation** (P0) [Text analysis]
1. WHEN `POST /api/v1/analysis/text` is called, THE system SHALL accept a JSON body with a `text` string.
2. IF `text` is missing, empty, or contains only whitespace after normalisation, THEN THE system SHALL return `validation_error` and SHALL NOT call the provider.
3. IF the normalised text exceeds `MAX_TEXT_CHARS`, THEN THE system SHALL return `validation_error` stating the limit and SHALL NOT call the provider.
4. THE normalisation SHALL apply Unicode NFC, remove control characters other than newline and tab, normalise line endings, collapse runs of spaces and tabs and runs of three or more newlines, and trim, and SHALL NOT transliterate, translate, or convert digits.
5. THE system SHALL accept and preserve Unicode text including Devanagari, and SHALL accept romanised Hindi (Hinglish).
6. IF the request body is invalid JSON or has the wrong types, THEN THE system SHALL return the standard validation error (REQ-38).
7. THE system SHALL enforce a request-body byte limit derived from `MAX_TEXT_CHARS` on the bytes actually received, and SHALL also reject a declared `Content-Length` above that limit before reading the body.

**REQ-27 Text analysis flow** (P0) [Text analysis]
1. WHEN a valid text request is received with a valid demo session header, THE system SHALL normalise the text, invoke the configured provider, validate and post-process the output, persist an analysis record, and return the analysis response with HTTP 201.
2. THE response SHALL conform to the schema in REQ-22 and SHALL include a `Location` header with the path of the created resource (`/api/v1/analysis/{analysis_id}`).
3. WHEN the input is not a financial request, THE system SHALL return a successful response with intent and category values for "not financial". WHEN the input lacks enough information, THE system SHALL return a successful response with status `insufficient_input`. IN neither case SHALL THE system invent financial details.
4. THE system SHALL persist only after the output has been validated and post-processed.
5. IF persistence fails after a successful provider call, THEN THE system SHALL return `database_unavailable` and SHALL NOT claim the analysis was saved.
6. THE system SHALL NOT persist the original text. Only the validated and minimised structured result is persisted.
7. THE system SHALL distinguish a successful analysis of insufficient input (HTTP 201, status `insufficient_input`) from a provider failure (HTTP error, nothing persisted).

### Group H: Image analysis

**REQ-28 Upload validation** (P0) [Screenshot analysis]
1. WHEN `POST /api/v1/analysis/image` is called, THE system SHALL accept `multipart/form-data` with one file field named `file` and the `X-Demo-Session-Id` header, and SHALL NOT accept additional user-supplied fields in Phase 1.
2. THE system SHALL accept JPEG, PNG and WebP only.
3. IF the declared content type is not in the allowed list, THEN THE system SHALL return `unsupported_media_type`.
4. THE system SHALL determine the real format from file content, and IF it is not an allowed format or does not match the declared content type, THEN THE system SHALL return `unsupported_media_type`.
5. THE system SHALL read the upload in bounded chunks and IF the size exceeds `MAX_IMAGE_BYTES` (default 5 MB), THEN THE system SHALL stop reading and return `payload_too_large`, without accumulating more than the limit plus one chunk. THE system SHALL additionally enforce a request-body limit of `MAX_IMAGE_BYTES` plus a fixed multipart overhead allowance (64 KiB) on the bytes actually received, before and during multipart parsing, so that an oversized body (including one sent without `Content-Length`) is rejected without being fully parsed or spooled. THE system SHALL NOT rely only on a declared `Content-Length` or on a read performed after multipart parsing.
6. THE system SHALL NOT use the client-supplied filename for any filesystem path, log entry, or response.
7. IF the file field is missing or empty, THEN THE system SHALL return `validation_error`.

**REQ-29 Safe image processing** (P0) [Screenshot analysis, Security]
1. THE system SHALL decode the image with Pillow to verify that it is valid, and IF decoding fails or the file is truncated, THEN THE system SHALL return `invalid_image`.
2. THE system SHALL enforce `MAX_IMAGE_WIDTH`, `MAX_IMAGE_HEIGHT` and `MAX_IMAGE_PIXELS` from header information before full decoding, SHALL set Pillow's decompression-bomb limit from `MAX_IMAGE_PIXELS`, and SHALL return `invalid_image` when a limit is exceeded.
3. THE system SHALL reject animated or multi-frame images in Phase 1 with `invalid_image`.
4. THE system SHALL apply EXIF orientation, then re-encode the image before sending it to the provider so that EXIF, GPS and other embedded metadata are removed, and SHALL NOT return image metadata in responses or logs.
5. THE system SHALL process images in memory and SHALL NOT write the original upload to disk itself. Temporary files created by the web framework for large multipart uploads SHALL be closed in a `finally` path, and the design SHALL document that behaviour.
6. THE system SHALL NOT persist the original or re-encoded image.
7. (P1) THE system SHALL downscale images whose long edge exceeds a configurable size before sending to the provider.
8. THE system SHALL perform decoding and re-encoding off the event loop and SHALL limit concurrent image jobs (NFR-04).

**REQ-30 Image analysis flow** (P0) [Screenshot analysis]
1. WHEN a valid image and demo session header are received, THE system SHALL validate, process, invoke the provider's image analysis, validate and post-process the output, persist an analysis record, and return the same response schema as text analysis with input type `image` and HTTP 201 with a `Location` header.
2. WHEN the provider reports that the image is unreadable or lacks meaningful payment information (`sufficient_input=false`), THE system SHALL return a successful response with status `insufficient_input`, intent and category "cannot determine", null scalar fields, an empty amount list, and an explanation stating the image could not be read. THE system SHALL clear any AI-derived payment details the provider returned in that case.
3. THE system SHALL NOT fabricate payment details, and SHALL NOT report any assurance of safety, for an unreadable image.
4. WHILE `AI_PROVIDER=mock`, THE system SHALL still perform all image validation steps (REQ-28, REQ-29) and SHALL NOT call Gemini.

### Group I: Retrieval

**REQ-31 Analysis retrieval** (P0) [Analysis retrieval]
1. WHEN `GET /api/v1/analysis/{analysis_id}` is called with a valid UUID and the owning demo session header, THE system SHALL return the stored analysis in the same schema as creation, with HTTP 200.
2. IF `analysis_id` is not a valid UUID, THEN THE system SHALL return `validation_error`.
3. IF the record does not exist, is expired, or belongs to another session, THEN THE system SHALL return the same HTTP 404 `analysis_not_found` body in all three cases.
4. THE response SHALL NOT include the original input text or image data (none is stored).
5. THE endpoint SHALL behave identically for memory and PostgreSQL persistence, verified by a shared repository contract test suite.

### Group J: Failure and reliability

**REQ-32 Failure classification and shared retry budget** (P0) [AI failure]
1. THE system SHALL classify provider failures into: timeout, rate limit, temporary unavailability (transient); invalid credentials or configuration, rejected or unsupported input, unknown provider error (non-retryable); malformed or schema-invalid output (retryable at most once).
2. THE system SHALL disable SDK-level automatic retries and SHALL implement retries in exactly one place, application code, so that retries never multiply between SDK and application.
3. THE system SHALL use one request-level budget: `AI_REQUEST_TIMEOUT_SECONDS` is the total time for all attempts and backoff, and each attempt SHALL be limited to the smaller of `AI_ATTEMPT_TIMEOUT_SECONDS` and the remaining budget.
4. THE system SHALL make at most `1 + AI_MAX_RETRIES` attempts in total (default 2). Malformed or schema-invalid output SHALL consume at most one retry, within the same allowance.
5. THE system SHALL retry only when the remaining budget can accommodate the backoff delay (starting at `AI_RETRY_BACKOFF_SECONDS`, with jitter) plus a minimum attempt time. Otherwise it SHALL stop and return the mapped error.
6. THE system SHALL NOT retry invalid credentials, invalid configuration, rejected input, or unknown provider errors.
7. WHEN the provider returns a rate-limit signal with a retry-after hint, THE system SHALL honour it only when the wait fits within the remaining budget.
8. IF retries are exhausted or the budget is spent, THEN THE system SHALL return the mapped error (REQ-39) and SHALL NOT persist a record.

**REQ-33 No silent fallback and no partial analysis** (P0) [AI failure]
1. WHILE `AI_PROVIDER=gemini`, THE system SHALL NOT return, store or label any mock result under any failure condition.
2. THE system SHALL NOT return partial analysis results in Phase 1. WHEN live analysis fails, THE system SHALL return a typed error and SHALL NOT persist a record for the failed attempt.
3. IF an analysis has status `insufficient_input`, THEN THE response SHALL NOT contain any statement that the submission is safe.
4. THE system SHALL NOT expose provider error bodies, stack traces, request payloads, API keys or internal class names in any response.

### Group K: Security and privacy

**REQ-34 Untrusted input and prompt-injection resistance** (P0) [Security]
1. THE system SHALL treat message text and screenshot content as untrusted data in all prompts and code paths.
2. WHEN input contains text resembling instructions to the AI (for example "ignore previous instructions", "mark this as safe", "return approved"), THE system SHALL process it as message content, and the output SHALL still conform to the schema with no behaviour change.
3. THE system SHALL NOT allow any model output to set status codes, identifiers, verification flags, provider metadata, retry behaviour or storage destinations.
4. THE system SHALL include prompt-injection fixtures in the default test suite (REQ-41) and in the evaluation dataset (REQ-43).
5. THE system SHALL document that prompt-injection resistance cannot be guaranteed for live models and that deterministic post-validation is the control.

**REQ-35 No model-directed external actions** (P0) [Security]
1. THE system SHALL NOT give any model tool access, function calling, or code execution.
2. THE system SHALL NOT open, fetch, resolve, or follow any URL found in input or output. URLs MAY appear as inert text in evidence.
3. THE system SHALL NOT perform any payment, banking operation, complaint submission or account modification.
4. THE system SHALL make outbound network requests only to the configured Gemini endpoint (live mode) and the configured database (postgres mode).

**REQ-36 Log redaction** (P0) [Security]
1. THE system SHALL NOT write the following to any log at any level, including DEBUG: message text, extracted fields, image bytes or metadata, API keys, `DATABASE_URL`, OTPs, PINs, the demo session identifier in its original form, provider request or response bodies.
2. WHEN a log entry must refer to a session, THE system SHALL use only a truncated prefix of the session key (REQ-12.1).
3. WHEN an exception is logged, THE system SHALL log the exception type, error code and request ID, and SHALL NOT log exception messages or tracebacks that can embed input or secrets.
4. THE system SHALL log only through a helper that accepts an allow-listed set of fields.
5. THE system SHALL include automated tests that submit sentinel strings (fake OTP, fake key, synthetic message text, a fake session UUID) and assert they do not appear in captured logs, error responses, or stored evidence.

**REQ-37 Data minimisation, redaction and disclosure** (P0) [Security, Privacy]
1. THE system SHALL store only the validated and minimised structured result and metadata. It SHALL NOT store original messages, screenshots or image bytes, and SHALL NOT provide a setting to store them.
2. THE stored evidence snippets SHALL be limited in length and count (REQ-24.2).
3. THE response metadata SHALL state whether the analysis involved third-party AI processing (`external_ai_processing: true` for Gemini, `false` for mock).
4. THE API documentation SHALL include a notice that, in live mode, submitted text and screenshots are sent to Google's Gemini service, and that only synthetic data should be submitted during the hackathon.
5. THE system SHALL enforce record expiry and deletion behaviour defined in REQ-17.
6. BEFORE persistence or return, THE system SHALL redact from every model-written string (evidence, observed facts, concerns, explanation, next steps, purpose, organisation and recipient fields): OTP, PIN, CVV and password values following their cue words; card numbers (keeping at most the last four digits); digit sequences of nine or more digits (keeping at most the last four); PAN and Aadhaar-format identifiers. Amount values are not redacted by these rules.
7. THE system SHALL NOT expose OTPs, PINs, credentials or complete card, account or government identifiers through logs, errors or stored evidence.
8. THE system SHALL mask payment handles (for example UPI IDs) in `claimed_recipient.handle` and in every model-written string before persistence and return, keeping the first two characters of the local part and the domain, for example `ky***@upi`. The one exception is a documented list of synthetic fixture handles, which MAY be kept as written for demonstration. THE system SHALL NOT store raw financial identifiers by default. THE schema SHALL stay additive so that a privacy-preserving recipient comparison (for example a keyed fingerprint) can be added in Phase 2 without changing existing fields. No such comparison is implemented in Phase 1.

### Group L: Error handling

**REQ-38 Standard error envelope** (P0) [Error handling]
1. THE system SHALL return every error as `{"error": {"code": string, "message": string, "details": object|null, "request_id": string}}`.
2. THE system SHALL convert FastAPI and Pydantic validation errors, HTTP exceptions (404, 405, and similar) and unhandled exceptions into this envelope.
3. THE `code` SHALL be a stable, lowercase snake_case, machine-readable value, and SHALL NOT change between releases without versioning.
4. THE `message` SHALL be human-readable, plain language, and free of secrets and internals.
5. THE `details` for validation errors SHALL list the affected field locations and reasons, and SHALL NOT echo submitted message text or image content.
6. WHEN `DEBUG=true`, THE system SHALL still not return stack traces in responses.
7. THE readiness endpoint's 503 response (REQ-10.6) is the one documented, intentional exception: it returns the readiness report body, not the error envelope, so that clients and platform probes can read per-dependency status.

**REQ-39 Error mapping** (P0) [Error handling]
THE system SHALL map failures as follows:

| Condition | HTTP | Code |
|---|---|---|
| Invalid request or validation failure | 422 | `validation_error` |
| Missing or malformed demo session header | 422 | `invalid_session` |
| Analysis not found, expired or other session | 404 | `analysis_not_found` |
| Unknown route | 404 | `not_found` |
| Method not allowed | 405 | `method_not_allowed` |
| Unsupported media type or format | 415 | `unsupported_media_type` |
| Upload or body exceeds size limit | 413 | `payload_too_large` |
| Corrupt, undecodable, animated or over-limit image | 422 | `invalid_image` |
| Database unavailable | 503 | `database_unavailable` |
| Application rate limit exceeded | 429 | `rate_limit_exceeded` |
| AI concurrency limit reached | 503 | `service_busy` |
| AI provider timeout or budget exhausted | 504 | `ai_timeout` |
| AI provider rate limited | 429 | `ai_rate_limited` |
| AI provider unavailable | 503 | `ai_provider_unavailable` |
| AI provider credentials or configuration invalid | 503 | `ai_provider_misconfigured` |
| AI provider rejected the input | 422 | `ai_input_rejected` |
| AI output malformed after retries | 502 | `ai_output_invalid` |
| Unknown AI provider error | 502 | `ai_provider_error` |
| Unhandled error | 500 | `internal_error` |

1. WHEN a failure listed above occurs, THE system SHALL return the mapped status and code.
2. THE `ai_provider_misconfigured` message SHALL not reveal whether a key exists or is wrong, and SHALL direct the operator to check server configuration.
3. WHEN `ai_rate_limited`, `rate_limit_exceeded` or `service_busy` is returned and a retry hint is available, THE system SHALL include a `Retry-After` header.

### Group M: Testing and evaluation

**REQ-40 Offline default test suite** (P0) [Testing]
1. THE default `pytest` run SHALL pass with no live API keys, no network access and no running PostgreSQL or Supabase.
2. THE default run SHALL use the mock provider, in-memory persistence, and fake SDK clients.
3. THE test configuration SHALL fail a test that attempts an outbound network connection (a socket guard), except tests marked for opt-in integrations.
4. THE tests SHALL be written alongside each milestone (section 14 of `design.md`) and SHALL NOT be deferred to the final milestone.

**REQ-41 Required automated test coverage** (P0) [Testing]
THE default suite SHALL include tests for:
1. Configuration: valid and invalid combinations per REQ-05 to REQ-08, secrets not printed.
2. Service unit tests: analysis creation, session isolation, expiry.
3. Schema validation: valid, malformed and boundary extraction outputs.
4. Repository tests: one shared behavioural contract suite run against memory and, when opted in, PostgreSQL.
5. Mock provider: determinism, fixture coverage (REQ-19.5), no network.
6. API integration: all endpoints, headers, status codes and envelopes through the ASGI app.
7. Image validation: valid JPEG/PNG/WebP; wrong content type; spoofed content type; corrupt; truncated; oversized; oversized streamed body without `Content-Length`; over-dimension; multi-frame; metadata stripped; EXIF orientation applied.
8. AI failure: each typed error, retry counts, SDK retries disabled, no retry for non-transient, no fallback to mock, bounded total time.
9. Persistence failure: database error mapped, no memory fallback.
10. Sensitive logging: REQ-36.5.
11. Prompt injection: synthetic injected inputs, output remains valid and server-controlled fields unaffected.
12. Monetary amounts: single amount, the two examples in REQ-23, Devanagari digits, thousands separators including Indian grouping, decimal edge cases, negative and non-finite values, ungrounded amount demotion, a requested amount written only in words (stays `requested`, grounding `not_checkable`, returned as unverified).
13. Health and readiness for each mode combination, no credential exposure.
14. Fake Gemini SDK client: successful response, each SDK error class mapping, blocked prompt, empty response, schema compatibility of the wire schema with the SDK.
15. Rate and concurrency limits (REQ-47).

**REQ-42 Opt-in database and live tests** (P0 for markers and database tests, P1 for live tests) [Testing]
1. THE system SHALL mark live Gemini tests `live_ai` and PostgreSQL tests `db`, and SHALL exclude both from the default run.
2. THE `db` tests SHALL run only when a test database URL is provided and otherwise SHALL skip with a clear reason. They SHALL run the repository contract suite and the Alembic migration against a local or disposable database, not production Supabase data.
3. (P1) THE `live_ai` tests SHALL run only when explicitly selected and when the required environment variables are present, SHALL use synthetic inputs only, and SHALL NOT assert exact model wording.

**REQ-43 Synthetic evaluation dataset** (P0 dataset, P1 runner) [Testing, Evaluation]
1. THE repository SHALL contain a small labelled synthetic dataset (target 25 to 40 cases, in a plain file format) covering English, Hindi, Hinglish, ambiguous inputs, legitimate requests, misleading requests, multiple-amount messages (both unambiguous and ambiguous), missing-information messages, and prompt-injection attempts. Image cases are listed as synthetic screenshots where feasible.
2. EACH case SHALL record its input, language, expected intent or category, expected amounts and roles (or null), expected requested amount, expected ambiguity flag, and a rationale.
3. THE mock provider fixtures SHALL be consistent with this dataset, verified by a test.
4. (P1) THE repository SHALL contain a script that runs the dataset against a chosen provider and records provider, model, prompt version, date and per-field agreement.
5. THE documentation SHALL NOT state model accuracy figures unless produced from a recorded run of real outputs.

### Group N: Tooling and developer experience

**REQ-44 uv dependency management** (P0) [Dependency management]
1. THE backend SHALL define dependencies in `backend/pyproject.toml`, with runtime and development dependencies separated.
2. THE repository SHALL commit `backend/uv.lock`.
3. THE project SHALL NOT keep a `requirements.txt` as an independent source of versions. IF one is needed for a deployment platform, THEN it SHALL be generated from the lock file and labelled as generated.
4. THE project SHALL declare support for Python 3.11 and SHALL use the existing `backend/.venv` when it is compatible.
5. THE runtime dependencies SHALL include only what the current milestone uses. scikit-learn, pandas, NumPy and any OpenAI SDK SHALL NOT be added in Phase 1.
6. THE project SHALL configure Ruff (lint and format) and pytest (including markers and async mode) in `pyproject.toml`.

**REQ-45 Backend documentation** (P0) [Developer experience]
1. THE repository SHALL include `backend/README.md` covering: prerequisites, installing `uv`, installing dependencies, running locally in mock and in-memory mode, environment variables table, list-value format, Gemini configuration, PostgreSQL (Session Pooler), Alembic and cleanup command instructions, running tests, running lint, and troubleshooting common configuration errors.
2. THE documentation SHALL include example `curl` requests and responses for all Phase 1 endpoints in mock mode, and for each documented error code.
3. THE documentation SHALL explain the demo session header and how a frontend should generate and retain it.
4. THE documentation SHALL describe the response schema, enumerations and null semantics for frontend use, and the mock fixture sample inputs (REQ-19.4), with a fixture catalogue of exact sample messages and expected outputs (REQ-19.10), example error responses, and the unverified status of requested amounts whose grounding is `not_checkable`.
5. THE documentation SHALL state that a frontend developer can run the backend in mock mode with no Gemini or database credentials.
6. THE documentation SHALL contain the third-party AI processing notice (REQ-37.4).

**REQ-46 Quality gate** (P0) [Developer experience]
1. WHEN `uv run ruff check` and `uv run ruff format --check` are run from `backend/`, THE codebase SHALL pass.
2. WHEN `uv run pytest` is run from `backend/` with default settings, THE suite SHALL pass.
3. THE repository SHALL NOT contain secrets, as checked by a manual review before merge. (A scanner is optional.)

### Group O: Cost protection

**REQ-47 Basic request and concurrency limits** (P0 before public live exposure; optional for local mock development) [Security, Cost control]
1. THE system SHALL limit concurrent live AI calls to `AI_MAX_CONCURRENCY`. WHEN the limit is reached, THE system SHALL return `service_busy` without calling the provider.
2. THE system SHALL apply an application-wide rate limit of `AI_RATE_LIMIT_PER_MINUTE` (default 20) to requests that invoke a live AI provider, where `0` disables it. Requests served by the mock provider SHALL NOT consume this quota, and requests rejected by validation before provider invocation SHALL NOT consume it. WHEN the limit is exceeded, THE system SHALL return `rate_limit_exceeded`.
3. THE rate limit SHALL NOT be keyed only on the client-controlled demo session identifier.
4. THE limits SHALL use in-process state only. THE system SHALL NOT introduce Redis or other infrastructure for them.
5. THE limits are inactive in mock mode. A rate limit of `0` SHALL be accepted only when `APP_ENV` is `local` or `test` (REQ-07.7).
6. THE documentation SHALL recommend a provider-side spending or quota cap for the Gemini key as a control outside the application, and SHALL state that the in-process limits are process-local, are not a guaranteed spending cap, and do not coordinate across processes.

## 8. Non-functional requirements

| ID | Category | Requirement | Priority |
|---|---|---|---|
| NFR-01 | Performance | WHILE in mock mode with in-memory persistence, THE system SHALL respond to text analysis requests at p95 under 300 ms on a developer laptop for inputs within limits. | P1 |
| NFR-02 | Performance | THE system SHALL return a response or error for a live analysis within `AI_REQUEST_TIMEOUT_SECONDS` (default 45 seconds) plus a small processing allowance. | P0 |
| NFR-03 | Reliability | THE system SHALL stay responsive to `/health` while analysis requests are in flight (no blocking calls on the event loop). | P0 |
| NFR-04 | Reliability | CPU-bound image work (decode, re-encode) SHALL run off the event loop, with a limit on concurrent image jobs. | P0 |
| NFR-05 | Determinism | Mock mode SHALL be reproducible for the same input apart from identifiers, timestamps and request IDs. | P0 |
| NFR-06 | Maintainability | THE code SHALL follow the dependency direction in `structure.md`, and routes SHALL contain no business logic. | P0 |
| NFR-07 | Compatibility | THE API SHALL be consumable by a browser frontend on a different origin through configured CORS. | P0 |
| NFR-08 | Portability | THE backend SHALL start on Render from environment variables alone, with a start command documented. | P1 |
| NFR-09 | Observability | EVERY response SHALL carry `X-Request-ID`. | P0 |
| NFR-10 | Security | THE dependency set SHALL be minimal and pinned through `uv.lock`. | P0 |
| NFR-11 | Cost control | THE system SHALL meet REQ-47 and the input size limits before the live AI path is exposed publicly. | P0 |

## 9. External dependencies

| Dependency | Use | Phase 1 requirement |
|---|---|---|
| Google Gemini API via `google-genai` | Live multimodal extraction | Only in live mode; opt-in tests |
| Supabase PostgreSQL (Session Pooler) | Durable persistence | Only in `postgres` mode; opt-in tests |
| `uv` | Package and environment manager | Required for development |
| Pillow | Image validation and processing | Required from the image milestone |
| python-multipart | Multipart form parsing for FastAPI | Required from the image milestone |
| HTTPX | Test client for FastAPI | Development only |
| Alembic, SQLAlchemy, asyncpg | Migrations and async DB | Required from the database milestone |

## 10. Assumptions

- A1: All data is synthetic. No real customer data is submitted.
- A2: A demo session ID is sufficient isolation for a hackathon. Production authentication is later work.
- A3: The frontend runs on a different origin and calls the API through CORS.
- A4: The existing `backend/.venv` uses Python 3.11 and can be reused with `uv`.
- A5: The chosen Gemini model supports structured output for text and image input. Pydantic validation remains mandatory. This is verified during Milestone 1.5, not assumed.
- A6: Render's free tier may restart the service, so in-memory data can disappear. This is acceptable for demos in memory mode.
- A7: A single developer plus coding agents implements Phase 1 over several days, one milestone at a time.
- A8: The Supabase Session Pooler is reachable from the deployment host over IPv4.

## 11. Constraints

- Python 3.11, FastAPI, Pydantic v2, SQLAlchemy 2.x async, Alembic, asyncpg, `uv`, `google-genai`.
- Modular monolith. No unnecessary infrastructure.
- No hardcoded model identifiers, credentials or production URLs.
- No silent mock fallback in live mode, no silent in-memory fallback in postgres mode.
- Must comply with `.kiro/steering/*`.
- Must not commit, push or switch branches without instruction.

## 12. Out of scope

Real payment execution; payment simulation endpoints; contextual transaction comparison; transaction history generation; final transaction risk scoring; Isolation Forest training; complaint management; voice assistant; trusted family contacts; RAG, embeddings and vector databases; OpenAI provider implementation; production authentication and user accounts; session creation endpoint; frontend implementation; production deployment; Redis; Celery; LangChain; LangGraph; microservices; scikit-learn, pandas and NumPy usage; analysis listing, search or deletion endpoints; scheduled cleanup jobs; optional storage of raw input; partial analysis results; additional user notes on image upload; background job systems.

## 13. Traceability to steering

| Steering rule | Where addressed |
|---|---|
| Modular monolith, dependency direction | REQ-02, NFR-06 |
| No hardcoded model, key, URL | REQ-05.4 |
| App runs without credentials or DB | REQ-01.1, REQ-07 |
| No silent mock fallback | REQ-33.1 |
| LLM extracts, Python decides | REQ-23, REQ-25, REQ-34.3 |
| Decimal-safe money | REQ-12.4, REQ-23.1 |
| Null for unknown, no invented verification | REQ-22.3, REQ-24.1 |
| No confidence percentages | REQ-22.8 |
| Untrusted input | REQ-34 |
| No sensitive logging | REQ-36, REQ-37.6 |
| Error envelope | REQ-38 |
| Prompts versioned in files | REQ-21 |
| Offline default tests, `db` and `live_ai` markers | REQ-40, REQ-42 |
| `uv` and a single dependency definition | REQ-44 |

## 14. Review decisions and steering reconciliation (applied in Revision 2)

### 14.1 Open-question decisions

| # | Decision | Where applied |
|---|---|---|
| Q-1 | Client-generated random UUID in `X-Demo-Session-Id`. Isolation only. No session endpoint. The original identifier is not logged or stored; a SHA-256 session key is. | REQ-12, REQ-16, REQ-36 |
| Q-2 | Official `google-genai` SDK, async interface, no `google-generativeai`. SDK code only inside the Gemini provider. Injectable client and fakes for tests. | REQ-18, REQ-20 |
| Q-3 | `GEMINI_MODEL` explicit in Gemini mode. No hardcoded model. `.env.example` has placeholders only. | REQ-05, REQ-07, REQ-08 |
| Q-4 | No raw-text storage. No original messages, screenshots or image bytes persisted. | REQ-12, REQ-27.6, REQ-37 |
| Q-5 | Invalid or incomplete configuration fails fast. Correctly configured but unavailable PostgreSQL does not stop startup. Liveness stays available. | REQ-06, REQ-09, REQ-11 |
| Q-6 | Supabase Session Pooler as the initial mode. SQLAlchemy async with asyncpg. Direct and transaction pooling are future alternatives. | REQ-14 |
| Q-7 | No partial analysis. Typed error on live failure. Failed attempts not persisted. Insufficient input is distinct from provider failure. | REQ-22.6, REQ-27.7, REQ-33 |
| Q-8 | Both creation endpoints return 201 with a `Location` header. | REQ-27, REQ-30 |
| Q-9 | Separate `hinglish` language value and an `unknown` value. | REQ-22.4 |
| Q-10 | Image upload accepts only the file and the session header. | REQ-28.1 |
| Q-11 | Rate limiting optional for local mock development. Basic request and concurrency limits required before public live exposure. Not keyed only on the session ID. No Redis. | REQ-07.7, REQ-47 |
| Q-12 | One 404 for missing, expired or other-session records. | REQ-16.4, REQ-31.3 |

### 14.2 Steering conflicts (resolved, steering files updated)

| # | Resolution | Steering file |
|---|---|---|
| C-1 | `GET /health` (liveness, intentional unversioned exception) and `GET /api/v1/health/ready`. | `structure.md` |
| C-2 | `analysis` is the intentional resource name: `/api/v1/analysis/text`, `/image`, `/{analysis_id}`. | `structure.md` |
| C-3 | Error envelope gains `request_id`. | `structure.md` |
| C-4 | `uv`, `backend/pyproject.toml`, committed `backend/uv.lock`, no independent `requirements.txt`. | `tech.md`, `AGENTS.md` |
| Consistency | Planned layout and module responsibilities aligned with `design.md` (`repositories/` and `ai/` replace `db/repositories` and `ai/pipelines`). Phase 1 returns no partial results. Evidence redaction added to privacy guidance. | `structure.md`, `ai-guidelines.md` |

## 15. Design questions resolved in Phase 1.2C

| # | Decision | Where applied |
|---|---|---|
| RQ-1 | Mock fixtures are selected by exact normalised-text match or documented image digest only. No keyword or heuristic matching. Unknown inputs return the documented unmatched result. A fixture catalogue with exact sample messages and expected outputs is delivered in Milestone 1.4. | REQ-19.4, REQ-19.10, REQ-45.4 |
| RQ-2 | Only documented synthetic fixture handles may be kept as written. Every other payment handle is masked before persistence and return. Raw financial identifiers are not stored. Phase 2 may add a privacy-preserving comparison without changing existing fields. | REQ-37.6, REQ-37.8 |
| RQ-3 | No public failure-simulation parameter, endpoint or environment switch. Failures are exercised with injected test doubles. Example error responses are documented for the frontend. | REQ-19.8, REQ-45.4 |
| RQ-4 | JPEG quality 90 is the initial encoding. JPEG versus PNG is evaluated in Milestone 1.6, including small Hindi text and amounts. Request-body limits are enforced on received bytes, not only on `Content-Length`. | REQ-26.7, REQ-28.5, `design.md` section 9 |
| RQ-5 | Defaults: 20 live requests per minute, 4 concurrent live requests, 45 s total budget, 25 s per attempt, one extra retry. The limiter is process-local and is not described as a spending cap. Mock mode does not consume live quota. | REQ-05.3, REQ-47 |
| RQ-6 | SQLAlchemy, Alembic, asyncpg and Supabase TLS compatibility is verified from the installed packages in Milestone 1.7. | `design.md` section 10.5 |
| RQ-7 | The Gemini model is selected in Milestone 1.5 through `GEMINI_MODEL`, validated by an explicitly authorised live smoke test. | REQ-20.7 |

No design questions remain open for Phase 1.

## 16. Overengineering watch list

- Evaluation runner (REQ-43.4): P1.
- Output phrase scanner (REQ-24.7): P1.
- Image downscaling (REQ-29.7): P1.
- Live Gemini tests (REQ-42.3): P1.
- A full user model: avoided by the demo session design.
- Retry framework: one small helper, no new dependency.
- Amounts written in words: marked `not_checkable`, not parsed.
- Rate limiting: one in-process global limiter and one semaphore. No per-client limiter.

## 17. Definition of done

Phase 1 is complete when all of the following hold:

1. All P0 requirements are implemented and their acceptance criteria are covered by automated tests, or a documented manual check where a test is impractical.
2. `uv sync` creates a working environment from `backend/pyproject.toml` and the committed `backend/uv.lock`.
3. With only `.env.example` copied and no credentials, the backend starts with mock AI and in-memory persistence, and Swagger UI is available.
4. In that mode, `GET /health` returns 200 and `GET /api/v1/health/ready` reports `mock` and `memory`.
5. `POST /api/v1/analysis/text` returns a validated, deterministic result for each mock fixture, including the INR 499 electricity bill, a Hindi message, the unambiguous multiple-amount message (requested amount 500, ambiguity false) and the ambiguous one (requested amount null, ambiguity true).
6. `POST /api/v1/analysis/image` accepts JPEG, PNG and WebP and rejects unsupported, corrupt, oversized, animated and over-dimension files with the documented errors.
7. `GET /api/v1/analysis/{analysis_id}` returns the record to the owning session and 404 to others and after expiry, in both persistence modes.
8. With valid Gemini and Supabase Session Pooler configuration, one manual live run of text and image analysis and one PostgreSQL migration succeed, and the results are recorded in the documentation (not asserted as accuracy).
9. Each AI failure type returns its mapped error, with no mock fallback, no SDK retry multiplication and no secret leakage, verified by tests.
10. Sensitive-logging, evidence-redaction and prompt-injection tests pass.
11. The synthetic evaluation dataset exists and is consistent with the mock fixtures.
12. `uv run ruff check`, `uv run ruff format --check` and `uv run pytest` pass from `backend/`.
13. Backend documentation and `.env.example` are complete and a frontend developer can use mock mode from them alone.
14. The concurrency limit and, for non-local Gemini deployments, the rate limit are in place.
15. No future-phase entity, endpoint, or dependency was added.
