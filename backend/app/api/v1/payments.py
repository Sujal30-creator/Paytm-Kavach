"""Payment assessment endpoints. Nothing here executes, approves or blocks a payment."""

from uuid import UUID

from fastapi import APIRouter, Request, Response

from app.api.deps import ComputeGateDep, PaymentServiceDep, SessionKeyDep, SettingsDep
from app.core.error_handlers import request_id_of
from app.schemas.anomaly import PaymentAnomalyRequest, PaymentAnomalyResponse
from app.schemas.errors import ErrorResponse
from app.schemas.payment import AssessmentResponse, AssessRequest
from app.schemas.protection_checks import (
    ImpersonationCheckRequest,
    ImpersonationCheckResponse,
    IntentCheckRequest,
    IntentCheckResponse,
)
from app.services.payments.advanced_checks import (
    evaluate_impersonation_check,
    evaluate_intent_check,
)
from app.services.payments.anomaly import assess_payment_anomaly

router = APIRouter(prefix="/payments", tags=["payments"])

_ERRORS = {
    404: "analysis_not_found or assessment_not_found: missing, expired or another session's.",
    409: "stale_confirmation: the pinned confirmation_id is no longer the current one.",
    422: "validation_error, invalid_session or unsupported_currency.",
    429: "rate_limit_exceeded: too many local ML checks in the last minute (process-wide).",
    503: "database_unavailable or service_busy.",
}


def _errors(*codes: int) -> dict[int | str, dict]:
    return {c: {"model": ErrorResponse, "description": _ERRORS[c]} for c in codes}


@router.post(
    "/assess",
    response_model=AssessmentResponse,
    status_code=201,
    summary="Assess a simulated payment against a saved analysis",
    responses=_errors(404, 409, 422, 503),
)
async def assess_payment(
    body: AssessRequest,
    request: Request,
    response: Response,
    session_key: SessionKeyDep,
    service: PaymentServiceDep,
    settings: SettingsDep,
) -> AssessmentResponse:
    """Compare what the saved analysis says with the payment the customer is about to make.

    Requires `X-Demo-Session-Id`. The expected amount comes from the saved analysis and the
    customer's stored confirmation, never from the request. No AI is called. **No payment is
    executed, approved or blocked**, and no recipient is verified: a directory match means only
    "Matches a synthetic demo directory entry". Returns 201 with a `Location` header.
    """
    created = await service.assess(body, session_key, request_id_of(request))
    response.headers["Location"] = (
        f"{settings.api_v1_prefix}/payments/assessments/{created.assessment_id}"
    )
    return created


@router.get(
    "/assessments/{assessment_id}",
    response_model=AssessmentResponse,
    summary="Retrieve a saved assessment",
    responses=_errors(404, 422, 503),
)
async def get_assessment(
    assessment_id: UUID,
    request: Request,
    session_key: SessionKeyDep,
    service: PaymentServiceDep,
) -> AssessmentResponse:
    """Return the assessment exactly as it was saved. It is never recomputed.

    A missing, expired or other-session assessment returns the same 404 body.
    """
    return await service.get_assessment(assessment_id, session_key, request_id_of(request))


@router.post(
    "/anomaly",
    response_model=PaymentAnomalyResponse,
    summary="Evaluate a proposed payment against a synthetic customer profile",
    responses=_errors(422, 429, 503),
)
async def assess_anomaly(
    body: PaymentAnomalyRequest,
    request: Request,
    _session_key: SessionKeyDep,
    service: PaymentServiceDep,
    settings: SettingsDep,
    gate: ComputeGateDep,
) -> PaymentAnomalyResponse:
    """Run local personalised anomaly detection (Isolation Forest + Median/MAD baseline)
    against a synthetic customer profile. Requires `X-Demo-Session-Id`. No AI is called and
    no payment is executed, approved or blocked. Runs in a bounded worker pool.
    """
    return await gate.run(
        assess_payment_anomaly,
        body,
        directory=service.directory,
        settings=settings,
        request_id=request_id_of(request),
    )


@router.post(
    "/impersonation-check",
    response_model=ImpersonationCheckResponse,
    summary="Check whether a selected recipient looks visually similar to a known recipient",
    responses=_errors(422, 429, 503),
)
async def check_impersonation(
    body: ImpersonationCheckRequest,
    request: Request,
    _session_key: SessionKeyDep,
    service: PaymentServiceDep,
    gate: ComputeGateDep,
) -> ImpersonationCheckResponse:
    """Detect lookalike recipient spellings, confusable characters and near-matches against
    the expected recipient or synthetic merchant directory. Requires `X-Demo-Session-Id`.
    A lookalike is a reason to check, never proof; no recipient is verified or rewritten.
    """
    return await gate.run(
        evaluate_impersonation_check,
        body,
        directory=service.directory,
        request_id=request_id_of(request),
    )


@router.post(
    "/intent-check",
    response_model=IntentCheckResponse,
    summary="Check whether expected money direction matches the simulated payment action",
    responses=_errors(422, 429, 503),
)
async def check_intent(
    body: IntentCheckRequest,
    request: Request,
    _session_key: SessionKeyDep,
    settings: SettingsDep,
    gate: ComputeGateDep,
) -> IntentCheckResponse:
    """Identify mismatches between expecting to receive money (e.g. refund or sale) and
    approving an outgoing debit or collect request. Requires `X-Demo-Session-Id` and an
    explicit `simulated_action`: a debit is only ever established by the selected action.
    """
    return await gate.run(
        evaluate_intent_check,
        body,
        settings=settings,
        request_id=request_id_of(request),
    )
