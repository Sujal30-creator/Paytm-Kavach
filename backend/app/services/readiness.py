"""Readiness evaluation.

Reports only what exists in the running build. A capability with no implementation is
``disabled``, never ``operational``. Gemini is only ever ``configured``: readiness never
performs inference or any billable call.
"""

import asyncio

from app import APP_VERSION
from app.core.container import AppContainer
from app.schemas.health import (
    DependencyState,
    DependencyStatus,
    ReadinessDependencies,
    ReadinessModes,
    ReadinessResponse,
)


async def _ping(container: AppContainer) -> DependencyStatus:
    repository = container.repository
    if repository is None:
        return DependencyStatus.DISABLED
    timeout = container.settings.readiness_db_timeout_seconds
    try:
        ok = await asyncio.wait_for(repository.ping(), timeout=timeout)
    except Exception:
        # The failure detail is deliberately not reported (it may contain connection details).
        return DependencyStatus.UNAVAILABLE
    return DependencyStatus.OPERATIONAL if ok else DependencyStatus.UNAVAILABLE


def _provider_status(container: AppContainer) -> DependencyStatus:
    provider = container.provider
    if provider is None:
        return DependencyStatus.DISABLED
    if provider.execution_mode == "mock":
        return DependencyStatus.OPERATIONAL
    return DependencyStatus.CONFIGURED


async def build_readiness(container: AppContainer) -> ReadinessResponse:
    settings = container.settings
    store = await _ping(container)
    if settings.persistence_mode == "postgres":
        database = store
    else:
        database = DependencyStatus.DISABLED
    dependencies = ReadinessDependencies(
        ai_provider=DependencyState(status=_provider_status(container)),
        database=DependencyState(status=database),
        analysis_store=DependencyState(status=store),
    )
    states = (dependencies.ai_provider, dependencies.database, dependencies.analysis_store)
    unavailable = any(s.status == DependencyStatus.UNAVAILABLE for s in states)
    return ReadinessResponse(
        status="not_ready" if unavailable else "ready",
        version=APP_VERSION,
        modes=ReadinessModes(
            ai_provider=settings.ai_provider,
            ai_execution_mode=settings.ai_execution_mode,
            persistence=settings.persistence_mode,
        ),
        dependencies=dependencies,
    )
