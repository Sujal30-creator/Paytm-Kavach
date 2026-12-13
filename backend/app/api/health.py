"""Liveness endpoint: the intentional unversioned exception to the /api/v1 convention."""

from fastapi import APIRouter

from app import APP_VERSION
from app.schemas.health import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse, summary="Liveness")
async def liveness() -> HealthResponse:
    """Report that the process is running. Makes no database, AI or network call."""
    return HealthResponse(version=APP_VERSION)
