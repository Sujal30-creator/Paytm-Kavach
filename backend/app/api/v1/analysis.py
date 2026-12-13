"""Analysis endpoints. Routes stay thin: parse, call the service, set status and headers."""

from uuid import UUID

from fastapi import APIRouter, Request, Response

from app.api.deps import AnalysisServiceDep, SessionKeyDep, SettingsDep
from app.core.error_handlers import request_id_of
from app.schemas.analysis import AnalysisResponse, TextAnalysisRequest
from app.schemas.errors import ErrorResponse

router = APIRouter(prefix="/analysis", tags=["analysis"])

_ERRORS = {
    404: "analysis_not_found: missing, expired, or owned by another session (identical body).",
    413: "payload_too_large: the request body is too large.",
    422: "validation_error, invalid_session or ai_input_rejected.",
    429: "rate_limit_exceeded or ai_rate_limited.",
    502: "ai_output_invalid or ai_provider_error.",
    503: "database_unavailable, service_busy, ai_provider_unavailable, ai_provider_misconfigured.",
    504: "ai_timeout.",
}


def _errors(*codes: int) -> dict[int | str, dict]:
    return {c: {"model": ErrorResponse, "description": _ERRORS[c]} for c in codes}


@router.post(
    "/text",
    response_model=AnalysisResponse,
    status_code=201,
    summary="Analyse a text message",
    responses=_errors(413, 422, 429, 502, 503, 504),
)
async def analyse_text(
    body: TextAnalysisRequest,
    request: Request,
    response: Response,
    session_key: SessionKeyDep,
    service: AnalysisServiceDep,
    settings: SettingsDep,
) -> AnalysisResponse:
    """Extract structured financial information from a message.

    Requires the `X-Demo-Session-Id` header (a client-generated UUID that scopes the saved
    analysis to your session). It is not authentication. Returns 201 with a `Location` header.
    In live mode the text is sent to Google's Gemini service: use synthetic data only.
    """
    created = await service.analyse_text(body.text, session_key, request_id_of(request))
    response.headers["Location"] = f"{settings.api_v1_prefix}/analysis/{created.analysis_id}"
    return created


@router.get(
    "/{analysis_id}",
    response_model=AnalysisResponse,
    summary="Retrieve a saved analysis",
    responses=_errors(404, 422, 503),
)
async def get_analysis(
    analysis_id: UUID,
    request: Request,
    session_key: SessionKeyDep,
    service: AnalysisServiceDep,
) -> AnalysisResponse:
    """Return a saved analysis for the same `X-Demo-Session-Id`.

    A missing, expired or other-session analysis returns the same 404 body.
    """
    return await service.get_analysis(analysis_id, session_key, request_id_of(request))
