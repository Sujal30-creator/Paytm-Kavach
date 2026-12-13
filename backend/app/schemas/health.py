"""Health and readiness schemas."""

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel


class DependencyStatus(StrEnum):
    OPERATIONAL = "operational"
    CONFIGURED = "configured"
    UNAVAILABLE = "unavailable"
    DISABLED = "disabled"


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    version: str


class DependencyState(BaseModel):
    status: DependencyStatus


class ReadinessModes(BaseModel):
    ai_provider: Literal["mock", "gemini"]
    ai_execution_mode: Literal["mock", "live"]
    persistence: Literal["memory", "postgres"]


class ReadinessDependencies(BaseModel):
    ai_provider: DependencyState
    database: DependencyState
    analysis_store: DependencyState


class ReadinessResponse(BaseModel):
    """Readiness report. A 503 response uses this body, not the standard error envelope."""

    status: Literal["ready", "not_ready"]
    version: str
    modes: ReadinessModes
    dependencies: ReadinessDependencies
