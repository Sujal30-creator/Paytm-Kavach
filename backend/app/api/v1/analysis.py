"""Analysis endpoints. Routes stay thin: parse, call the service, set status and headers."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, File, Request, Response, UploadFile

from app.api.deps import (
    AnalysisServiceDep,
    ComputeGateDep,
    PaymentServiceDep,
    SessionKeyDep,
    SettingsDep,
)
from app.core.error_handlers import request_id_of
from app.core.errors import AppError
from app.schemas.analysis import (
    AnalysisResponse,
    SemanticMatchMeta,
    SemanticMatchRequest,
    SemanticMatchResponse,
    TextAnalysisRequest,
)
from app.schemas.errors import ErrorResponse
from app.schemas.payment import ConfirmationResponse, ConfirmRequest
from app.services.extraction_postprocess import run_local_pattern_checks
from app.services.image_input import ALLOWED_MIME_TYPES, normalise_mime, read_upload
from app.services.text_input import normalise_text

router = APIRouter(prefix="/analysis", tags=["analysis"])

_ERRORS = {
    404: "analysis_not_found: missing, expired, or owned by another session (identical body).",
    409: "stale_confirmation: the confirmation was replaced by another request.",
    413: "payload_too_large: the request body or the image file is too large.",
    415: "unsupported_media_type: only JPEG, PNG and WebP images (checked by content).",
    422: "validation_error, invalid_session, invalid_image or ai_input_rejected.",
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
    created = await service.analyse_text(
        body.text, session_key, request_id_of(request), language=body.language
    )
    response.headers["Location"] = f"{settings.api_v1_prefix}/analysis/{created.analysis_id}"
    return created


@router.post(
    "/image",
    response_model=AnalysisResponse,
    status_code=201,
    summary="Analyse a screenshot",
    responses=_errors(413, 415, 422, 429, 502, 503, 504),
)
async def analyse_image(
    request: Request,
    response: Response,
    session_key: SessionKeyDep,
    service: AnalysisServiceDep,
    settings: SettingsDep,
    file: Annotated[
        UploadFile,
        File(description="A JPEG, PNG or WebP screenshot (multipart form field `file`)."),
    ],
    language: Literal["en", "hi"] = "en",
) -> AnalysisResponse:
    """Extract structured financial information from a screenshot.

    Send `multipart/form-data` with one `file` field and the `X-Demo-Session-Id` header (a
    client-generated UUID, not authentication). Other form fields are ignored. Accepted formats:
    JPEG, PNG and WebP (checked by content, not the file name or declared type), up to the
    configured size and dimension limits. Animated or multi-frame images are rejected.

    The image is re-encoded as a plain JPEG with all metadata removed, analysed, and then
    discarded. Only the extracted result is saved (for 24 hours, for the same session).

    Amounts read from an image are never checked against text, so every amount has the grounding
    `not_checkable`. A screenshot that cannot be read reliably returns 201 with status
    `insufficient_input` and no payment details, which is not an error. Returns 201 with a
    `Location` header.

    In live mode the image is sent to Google's Gemini service: use synthetic data only.
    """
    declared = normalise_mime(file.content_type)
    try:
        if declared not in ALLOWED_MIME_TYPES:
            raise AppError(
                "unsupported_media_type", details={"reason": "declared_type_not_allowed"}
            )
        raw = await read_upload(file, settings.max_image_bytes)
        created = await service.analyse_image(
            raw, declared, session_key, request_id_of(request), language=language
        )
    finally:
        await file.close()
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


@router.post(
    "/{analysis_id}/confirm",
    response_model=ConfirmationResponse,
    summary="Confirm or correct the amount from a saved analysis",
    responses=_errors(404, 409, 422, 503),
)
async def confirm_amount(
    analysis_id: UUID,
    body: ConfirmRequest,
    request: Request,
    session_key: SessionKeyDep,
    payments: PaymentServiceDep,
) -> ConfirmationResponse:
    """Record which amount the customer says the message asked for.

    Send `{"action": "confirm", "candidate_id": "c1"}` to pick an amount found in the analysis, or
    `{"action": "correct", "amount": "499.00", "currency": "INR"}` to type one. This is the
    customer's own confirmation. It is not verification by a merchant or Paytm, and no payment is
    made. Repeating the same request changes nothing. Requires `X-Demo-Session-Id`.
    """
    return await payments.confirm(analysis_id, session_key, body, request_id_of(request))


@router.post(
    "/semantic-match",
    response_model=SemanticMatchResponse,
    summary="Run local scam and semantic pattern checks on any message",
    responses=_errors(413, 422, 429, 503),
)
async def match_patterns(
    body: SemanticMatchRequest,
    request: Request,
    _session_key: SessionKeyDep,
    gate: ComputeGateDep,
) -> SemanticMatchResponse:
    """Match any English, Hindi, or Hinglish payment message against the local ML classifier
    and curated semantic scam pattern library. Offline and deterministic; calls no AI provider
    and stores nothing. Runs in a bounded worker pool with a process-wide rate limit.
    """
    normalised = normalise_text(body.text)
    scam_analysis, semantic_patterns = await gate.run(run_local_pattern_checks, normalised)
    return SemanticMatchResponse(
        scam_analysis=scam_analysis,
        semantic_patterns=semantic_patterns,
        meta=SemanticMatchMeta(request_id=request_id_of(request)),
    )
