"""Application factory.

Run locally with:  uv run uvicorn app.main:create_app --factory --reload
"""

import logging
import re
import sys
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import datetime
from typing import IO, Any

import anyio
import anyio.to_thread
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import APP_VERSION
from app.ai.mock.provider import MockProvider
from app.ai.prompts.loader import PromptError
from app.ai.retry import RetryPolicy
from app.api import health as liveness_api
from app.api.v1.router import router as v1_router
from app.core.compute import LocalComputeGate
from app.core.config import ConfigurationError, Settings, load_settings
from app.core.container import ProviderLike, RepositoryLike, build_container, utc_now
from app.core.error_handlers import register_exception_handlers
from app.core.limits import ConcurrencyGuard, LiveAdmission, SlidingWindowRateLimiter
from app.core.logging import configure_logging, get_logger, log_event
from app.core.middleware import BodyLimitMiddleware, RequestContextMiddleware
from app.db.engine import build_engine
from app.ml.local_models import ModelLoadError
from app.ml.warmup import warm_up_local_models
from app.repositories.incidents import InMemoryIncidentRepository
from app.repositories.memory import InMemoryRepository
from app.repositories.payments import InMemoryPaymentRepository
from app.repositories.postgres import PostgresRepository
from app.repositories.postgres_incidents import PostgresIncidentRepository
from app.repositories.postgres_payments import PostgresPaymentRepository
from app.services.image_input import MULTIPART_OVERHEAD_BYTES, ImageProcessor

API_DESCRIPTION = """\
Paytm Kavach backend: extracts structured financial information from messages and screenshots.

**Synthetic data only.** In live mode (`AI_PROVIDER=gemini`) submitted text and screenshots are
sent to Google's Gemini service for processing. Do not submit real personal or financial data.
In mock mode nothing leaves this server.

Phase 3 adds guidance and incident endpoints (`/protection/plan`, `/incidents`). They are a demo:
nothing is submitted to any bank, company or authority and no payment is made.
The readiness endpoint `GET /api/v1/health/ready` returns its readiness report as the body of a
503 response. This is an intentional exception to the standard error envelope.
"""

ALLOWED_METHODS = ["GET", "POST", "PATCH", "OPTIONS"]
ALLOWED_HEADERS = ["Content-Type", "X-Demo-Session-Id", "X-Request-ID", "Accept"]
EXPOSED_HEADERS = ["X-Request-ID", "Location", "Retry-After"]
CORS_MAX_AGE_SECONDS = 600


def _build_provider(settings: Settings) -> ProviderLike:
    """Create the configured provider. There is exactly one, and no fallback between them."""
    if settings.ai_provider == "mock":
        return MockProvider()
    # Imported lazily so mock mode never loads the SDK.
    from app.ai.gemini import build_gemini_provider

    try:
        return build_gemini_provider(settings)
    except PromptError as exc:
        raise ConfigurationError([f"PROMPT_VERSION: {exc}"]) from None


def create_app(
    settings: Settings | None = None,
    *,
    provider: ProviderLike | None = None,
    repository: RepositoryLike | None = None,
    payment_repository: Any | None = None,
    incident_repository: Any | None = None,
    log_stream: IO[str] | None = None,
    clock: Callable[[], datetime] = utc_now,
) -> FastAPI:
    """Create the application.

    With no ``settings`` the environment is used, and a configuration problem prints an
    actionable message (no secret values) and exits with status 1. With explicit settings a
    ``ConfigurationError`` is raised so callers and tests can inspect it.
    """
    from_environment = settings is None
    try:
        if settings is None:
            settings = load_settings()
        if provider is None:
            provider = _build_provider(settings)
        if repository is None and settings.persistence_mode == "memory":
            repository = InMemoryRepository(
                max_records=settings.memory_max_records,
                cleanup_batch_size=settings.cleanup_batch_size,
            )
        if repository is None and settings.persistence_mode == "postgres":
            # Lazy: no connection is opened here, so an unreachable database does not stop
            # startup. Readiness reports it. There is no fallback to memory.
            repository = PostgresRepository(build_engine(settings))
        if payment_repository is None:
            if settings.persistence_mode == "postgres":
                # Shares the analysis repository's pool when it has one. Still lazy, no fallback.
                engine = getattr(repository, "engine", None) or build_engine(settings)
                payment_repository = PostgresPaymentRepository(engine)
            else:
                payment_repository = InMemoryPaymentRepository(
                    max_records=settings.memory_max_records
                )
        if incident_repository is None:
            if settings.persistence_mode == "postgres":
                # The same shared pool as the other repositories. Still lazy, no fallback.
                engine = getattr(repository, "engine", None) or build_engine(settings)
                incident_repository = PostgresIncidentRepository(engine)
            else:
                incident_repository = InMemoryIncidentRepository(
                    max_records=settings.memory_max_records
                )
        admission = retry_policy = None
        if provider is not None and provider.execution_mode == "live":
            # Live (billable) requests get a shared retry budget and process-local limits.
            retry_policy = RetryPolicy.from_settings(settings)
            admission = LiveAdmission(
                SlidingWindowRateLimiter(settings.ai_rate_limit_per_minute),
                ConcurrencyGuard(settings.ai_max_concurrency),
            )
        container = build_container(
            settings,
            provider=provider,
            repository=repository,
            clock=clock,
            admission=admission,
            retry_policy=retry_policy,
            payment_repository=payment_repository,
            incident_repository=incident_repository,
            compute_gate=LocalComputeGate(
                max_concurrency=settings.ml_max_concurrency,
                max_pending=settings.ml_max_pending,
                rate_limit_per_minute=settings.ml_rate_limit_per_minute,
            ),
        )
    except ConfigurationError as exc:
        if not from_environment:
            raise
        print(str(exc), file=sys.stderr)
        raise SystemExit(1) from None

    configure_logging(settings.log_level, stream=log_stream)
    logger = get_logger("app")

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        log_event(
            logger,
            "app.startup",
            version=APP_VERSION,
            app_env=settings.app_env,
            ai_provider=settings.ai_provider,
            persistence_mode=settings.persistence_mode,
        )
        policy = settings.effective_ml_artifact_policy
        if settings.ml_warmup_on_startup or policy == "required":
            # Prepare the local text models in a worker thread before serving, so no customer
            # request pays for it and the event loop is never blocked. With "required" this
            # always runs: missing or invalid build artifacts stop startup instead of training.
            started = time.perf_counter()
            try:
                models = await anyio.to_thread.run_sync(warm_up_local_models, policy)
            except ModelLoadError as exc:
                log_event(
                    logger, "ml.artifacts_unavailable", level=logging.ERROR, reason=exc.reason
                )
                raise
            if models.rejected_reason:
                log_event(
                    logger,
                    "ml.artifacts_rejected",
                    level=logging.WARNING,
                    reason=models.rejected_reason,
                )
            log_event(
                logger,
                "ml.warmup_completed",
                duration_ms=round((time.perf_counter() - started) * 1000),
                source=models.source,
                policy=policy,
                load_ms=models.duration_ms,
            )
        try:
            yield
        finally:
            await container.aclose()
            log_event(logger, "app.shutdown")

    app = FastAPI(
        title=settings.app_name,
        version=APP_VERSION,
        description=API_DESCRIPTION,
        lifespan=lifespan,
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
    )
    container.image_processor = ImageProcessor()
    app.state.container = container

    register_exception_handlers(app)
    app.include_router(liveness_api.router)
    app.include_router(v1_router, prefix=settings.api_v1_prefix)

    # Last added is outermost: CORS wraps request context, which wraps the body limit.
    app.add_middleware(
        BodyLimitMiddleware,
        limits={
            ("POST", f"{settings.api_v1_prefix}/analysis/text"): settings.max_text_chars * 6 + 4096,
            ("POST", f"{settings.api_v1_prefix}/analysis/semantic-match"): (
                settings.max_text_chars * 6 + 4096
            ),
            ("POST", f"{settings.api_v1_prefix}/analysis/image"): (
                settings.max_image_bytes + MULTIPART_OVERHEAD_BYTES
            ),
            ("POST", f"{settings.api_v1_prefix}/payments/assess"): settings.max_json_body_bytes,
            ("POST", f"{settings.api_v1_prefix}/payments/anomaly"): settings.max_json_body_bytes,
            (
                "POST",
                f"{settings.api_v1_prefix}/payments/impersonation-check",
            ): settings.max_json_body_bytes,
            ("POST", f"{settings.api_v1_prefix}/payments/intent-check"): (
                settings.max_json_body_bytes
            ),
            ("POST", f"{settings.api_v1_prefix}/protection/plan"): settings.max_json_body_bytes,
            ("POST", f"{settings.api_v1_prefix}/incidents"): settings.max_json_body_bytes,
        },
        pattern_limits=[
            (
                "POST",
                re.compile(rf"{re.escape(settings.api_v1_prefix)}/incidents/[^/]+/draft"),
                settings.max_json_body_bytes,
            ),
            (
                "PATCH",
                re.compile(rf"{re.escape(settings.api_v1_prefix)}/incidents/[^/]+"),
                settings.max_json_body_bytes,
            ),
            (
                "POST",
                re.compile(rf"{re.escape(settings.api_v1_prefix)}/analysis/[^/]+/confirm"),
                settings.max_json_body_bytes,
            ),
        ],
    )
    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=ALLOWED_METHODS,
        allow_headers=ALLOWED_HEADERS,
        expose_headers=EXPOSED_HEADERS,
        allow_credentials=False,
        max_age=CORS_MAX_AGE_SECONDS,
    )
    return app
