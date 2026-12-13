"""Readiness endpoint."""

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.api.deps import ContainerDep
from app.schemas.health import ReadinessResponse
from app.services.readiness import build_readiness

router = APIRouter(prefix="/health", tags=["health"])


@router.get(
    "/ready",
    response_model=ReadinessResponse,
    summary="Readiness",
    responses={
        503: {
            "model": ReadinessResponse,
            "description": (
                "A required dependency is unavailable. This is an intentional exception to the "
                "standard error envelope: the body is the readiness report."
            ),
        }
    },
)
async def readiness(container: ContainerDep) -> JSONResponse:
    """Report the state of the dependencies that exist in this build.

    Never performs model inference or any billable call.
    """
    report = await build_readiness(container)
    status = 200 if report.status == "ready" else 503
    return JSONResponse(status_code=status, content=report.model_dump(mode="json"))
