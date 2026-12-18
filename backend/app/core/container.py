"""Application container and capability checks for the current build."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol

from app.core.config import ConfigurationError, Settings


class ProviderLike(Protocol):
    """The part of an AI provider that the foundation needs (the full contract comes later)."""

    execution_mode: str


class RepositoryLike(Protocol):
    """The part of a repository that readiness needs (the full contract comes later)."""

    async def ping(self) -> bool: ...


def utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass
class AppContainer:
    settings: Settings
    clock: Callable[[], datetime] = utc_now
    provider: ProviderLike | None = None
    repository: RepositoryLike | None = None
    admission: Any | None = None  # LiveAdmission, only for live providers
    retry_policy: Any | None = None  # RetryPolicy, only for live providers
    retry_runtime: Any | None = None  # RetryRuntime, replaceable in tests
    image_processor: Any | None = None  # ImageProcessor: bounded screenshot processing
    payment_repository: Any | None = None  # PaymentRepository (Phase 2)
    incident_repository: Any | None = None  # IncidentRepository (Phase 3)
    compute_gate: Any | None = None  # LocalComputeGate: bounded off-loop local ML checks

    async def aclose(self) -> None:
        for resource in (
            self.provider,
            self.repository,
            self.payment_repository,
            self.incident_repository,
        ):
            closer: Any = getattr(resource, "aclose", None)
            if callable(closer):
                await closer()


def build_container(
    settings: Settings,
    *,
    provider: ProviderLike | None = None,
    repository: RepositoryLike | None = None,
    clock: Callable[[], datetime] = utc_now,
    admission: Any | None = None,
    retry_policy: Any | None = None,
    payment_repository: Any | None = None,
    incident_repository: Any | None = None,
    compute_gate: Any | None = None,
) -> AppContainer:
    """Build the container, refusing capabilities that do not exist in this build.

    A configured capability that was not created is a startup error. There is never a silent
    substitute (for example memory storage for PostgreSQL).
    """
    problems: list[str] = []
    if provider is None:
        problems.append(
            f"AI_PROVIDER={settings.ai_provider} is configured, but no provider was created."
        )
    if settings.persistence_mode == "postgres" and repository is None:
        problems.append(
            "PERSISTENCE_MODE=postgres is configured, but no PostgreSQL repository was created."
        )
    if problems:
        raise ConfigurationError(problems)
    return AppContainer(
        settings=settings,
        clock=clock,
        provider=provider,
        repository=repository,
        admission=admission,
        retry_policy=retry_policy,
        payment_repository=payment_repository,
        incident_repository=incident_repository,
        compute_gate=compute_gate,
    )
