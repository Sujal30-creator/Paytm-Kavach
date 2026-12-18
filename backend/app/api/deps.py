"""FastAPI dependencies. Tests override these through ``app.dependency_overrides``."""

from typing import Annotated
from uuid import UUID

from fastapi import Depends, Header, Request

from app.core.compute import LocalComputeGate
from app.core.config import Settings
from app.core.container import AppContainer
from app.core.errors import AppError
from app.core.logging import session_prefix_var
from app.repositories.base import session_key as hash_session_key
from app.services.analysis_service import AnalysisService
from app.services.incident_service import IncidentService
from app.services.payment_service import PaymentService

SESSION_HEADER = "X-Demo-Session-Id"
_SESSION_PREFIX_LENGTH = 8


def get_container(request: Request) -> AppContainer:
    return request.app.state.container


ContainerDep = Annotated[AppContainer, Depends(get_container)]


def get_settings(container: ContainerDep) -> Settings:
    return container.settings


SettingsDep = Annotated[Settings, Depends(get_settings)]


async def get_session_key(
    x_demo_session_id: Annotated[str | None, Header(alias=SESSION_HEADER)] = None,
) -> str:
    """Validate the demo-session UUID and return its SHA-256 key.

    The original identifier is never stored or logged. Only a short prefix of the hash is
    added to the log context.
    """
    value = (x_demo_session_id or "").strip()
    try:
        parsed = UUID(value)
        if len(value) != 36 or str(parsed) != value.lower():
            raise ValueError
    except ValueError:
        raise AppError("invalid_session") from None
    key = hash_session_key(parsed)
    session_prefix_var.set(key[:_SESSION_PREFIX_LENGTH])
    return key


SessionKeyDep = Annotated[str, Depends(get_session_key)]


def get_analysis_service(container: ContainerDep) -> AnalysisService:
    if container.provider is None or container.repository is None:
        raise AppError("internal_error")
    live = container.provider.execution_mode == "live"
    if live and (container.admission is None or container.retry_policy is None):
        raise AppError("internal_error")  # a live provider must never run without its limits
    return AnalysisService(
        provider=container.provider,  # type: ignore[arg-type]
        repository=container.repository,  # type: ignore[arg-type]
        settings=container.settings,
        clock=container.clock,
        admission=container.admission,
        retry_policy=container.retry_policy,
        retry_runtime=container.retry_runtime,
        image_processor=container.image_processor,
    )


AnalysisServiceDep = Annotated[AnalysisService, Depends(get_analysis_service)]


def get_payment_service(container: ContainerDep) -> PaymentService:
    if container.repository is None or container.payment_repository is None:
        raise AppError("internal_error")
    return PaymentService(
        analysis_repository=container.repository,  # type: ignore[arg-type]
        payment_repository=container.payment_repository,
        settings=container.settings,
        clock=container.clock,
    )


PaymentServiceDep = Annotated[PaymentService, Depends(get_payment_service)]


def get_incident_service(container: ContainerDep) -> IncidentService:
    if (
        container.provider is None
        or container.repository is None
        or container.payment_repository is None
        or container.incident_repository is None
    ):
        raise AppError("internal_error")
    return IncidentService(
        incident_repository=container.incident_repository,
        analysis_repository=container.repository,  # type: ignore[arg-type]
        payment_repository=container.payment_repository,
        provider=container.provider,
        settings=container.settings,
        clock=container.clock,
        admission=container.admission,
        retry_policy=container.retry_policy,
        retry_runtime=container.retry_runtime,
    )


IncidentServiceDep = Annotated[IncidentService, Depends(get_incident_service)]


def get_compute_gate(container: ContainerDep) -> LocalComputeGate:
    if container.compute_gate is None:
        raise AppError("internal_error")
    return container.compute_gate


ComputeGateDep = Annotated[LocalComputeGate, Depends(get_compute_gate)]
