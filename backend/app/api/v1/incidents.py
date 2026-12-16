"""Protection plan and incident endpoints (Phase 3).

Demo only. Nothing here submits a complaint, contacts a bank or authority, or executes a payment.
Only ``POST /incidents/{id}/draft`` in mode ``ai`` can call an AI provider. Plan, create, get and
patch never do.
"""

from uuid import UUID

from fastapi import APIRouter, Request, Response

from app.api.deps import IncidentServiceDep, SessionKeyDep, SettingsDep
from app.core.error_handlers import request_id_of
from app.schemas.errors import ErrorResponse
from app.schemas.incident import (
    CreateIncidentRequest,
    DraftRequest,
    IncidentResponse,
    PatchRequest,
    PlanRequest,
    ProtectionPlan,
)

router = APIRouter(tags=["incidents"])

_ERRORS = {
    404: "incident_not_found (missing, expired or another session's), analysis_not_found or "
    "assessment_not_found.",
    409: "incident_closed, invalid_transition or draft_limit_reached.",
    413: "payload_too_large: the JSON body is over 16 KiB.",
    422: "validation_error or invalid_session.",
    429: "rate_limit_exceeded or ai_rate_limited (live AI drafting only).",
    502: "ai_output_invalid or ai_provider_error (AI drafting only).",
    503: "database_unavailable, service_busy or an ai_* availability error.",
    504: "ai_timeout (AI drafting only).",
}


def _errors(*codes: int) -> dict[int | str, dict]:
    return {c: {"model": ErrorResponse, "description": _ERRORS[c]} for c in codes}


@router.post(
    "/protection/plan",
    response_model=ProtectionPlan,
    summary="Get a protection plan (stateless guidance)",
    responses=_errors(404, 413, 422, 503),
)
async def protection_plan(
    body: PlanRequest, session_key: SessionKeyDep, service: IncidentServiceDep
) -> ProtectionPlan:
    """Deterministic guidance from what the customer says. Stores nothing and calls no AI.

    Optional `analysis_id` and `assessment_id` add context from this session's saved records.
    Demo only: nothing is submitted, no authority or bank is contacted and no payment is made.
    """
    return await service.plan(body, session_key)


@router.post(
    "/incidents",
    response_model=IncidentResponse,
    status_code=201,
    summary="Create an incident from customer-confirmed facts",
    responses=_errors(404, 413, 422, 503),
)
async def create_incident(
    body: CreateIncidentRequest,
    request: Request,
    response: Response,
    session_key: SessionKeyDep,
    service: IncidentServiceDep,
    settings: SettingsDep,
) -> IncidentResponse:
    """Save the incident the customer confirmed (`customer_confirmed` must be true) and its plan.

    The free-text description is optional, redacted and never sent to an AI model. The demo
    reference is a display label, not a credential. Returns 201 with a `Location` header. Calls no
    AI. Demo only: nothing is submitted, no authority or bank is contacted and no payment is made.
    """
    created = await service.create(body, session_key, request_id_of(request))
    response.headers["Location"] = f"{settings.api_v1_prefix}/incidents/{created.incident_id}"
    return created


@router.get(
    "/incidents/{incident_id}",
    response_model=IncidentResponse,
    summary="Retrieve a saved incident",
    responses=_errors(404, 422, 503),
)
async def get_incident(
    incident_id: UUID,
    request: Request,
    session_key: SessionKeyDep,
    service: IncidentServiceDep,
) -> IncidentResponse:
    """The incident with its plan, current draft state and timeline. Nothing is regenerated and no
    AI is called. `draft_state` is `none`, `current` or `stale`: a stale draft is not returned.
    A missing, expired or other-session incident returns the same 404 body. Demo only: nothing is
    submitted and no payment is made.
    """
    return await service.get(incident_id, session_key, request_id_of(request))


@router.post(
    "/incidents/{incident_id}/draft",
    response_model=IncidentResponse,
    summary="Prepare a complaint draft (template or AI-assisted)",
    responses=_errors(404, 409, 413, 422, 429, 502, 503, 504),
)
async def prepare_draft(
    incident_id: UUID,
    body: DraftRequest,
    request: Request,
    session_key: SessionKeyDep,
    service: IncidentServiceDep,
) -> IncidentResponse:
    """Create or replace the draft, only on this explicit request.

    `template` is deterministic, needs no consent and does not use the AI allowance. `ai` needs
    `consent_external_ai: true`, counts against the per-incident allowance (default 3) before the
    provider is called, and never falls back to a template: on a provider error the incident,
    its plan and any earlier draft are unchanged. The draft is for the customer to review. It is
    not submitted anywhere. Demo only.
    """
    return await service.draft(incident_id, session_key, body, request_id_of(request))


@router.patch(
    "/incidents/{incident_id}",
    response_model=IncidentResponse,
    summary="Update facts, mark reviewed, record an external submission or close",
    responses=_errors(404, 409, 413, 422, 503),
)
async def patch_incident(
    incident_id: UUID,
    body: PatchRequest,
    request: Request,
    session_key: SessionKeyDep,
    service: IncidentServiceDep,
) -> IncidentResponse:
    """One of `update_facts` (replaces the complete fact set), `mark_reviewed`,
    `report_external_submission` (records what the customer says they did, which Kavach does not
    verify) or `close`. Changing facts can make an earlier draft stale. No AI is called. Demo only.
    """
    return await service.patch(incident_id, session_key, body, request_id_of(request))
