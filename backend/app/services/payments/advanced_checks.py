"""Service layer for Feature 4 (Recipient Impersonation) and Feature 5 (Intent Direction)."""

from __future__ import annotations

from decimal import Decimal

from app.core.config import Settings
from app.core.errors import AppError
from app.ml.impersonation_detector import detect_recipient_impersonation
from app.ml.intent_direction import assess_intent_direction
from app.schemas.payment import SUPPORTED_CURRENCY
from app.schemas.protection_checks import (
    CheckConcernLevel,
    CheckMeta,
    ImpersonationCheckRequest,
    ImpersonationCheckResponse,
    IntentCheckRequest,
    IntentCheckResponse,
)
from app.services.payments.compare import InvalidAmount, require_valid_amount
from app.services.payments.merchants import MerchantDirectory


def _field_error(location: str, reason: str) -> AppError:
    return AppError(
        "validation_error", details={"fields": [{"location": location, "reason": reason}]}
    )


def evaluate_impersonation_check(
    request: ImpersonationCheckRequest,
    *,
    directory: MerchantDirectory,
    request_id: str,
) -> ImpersonationCheckResponse:
    """Compare selected recipient against expected recipient and synthetic directory."""
    selected = request.selected_recipient.strip()
    if not selected:
        raise _field_error("selected_recipient", "Enter a selected recipient name or handle.")

    expected = request.expected_recipient.strip() if request.expected_recipient else None
    result = detect_recipient_impersonation(
        selected,
        expected_recipient=expected,
        directory=directory,
    )
    is_hi = request.language == "hi"
    return ImpersonationCheckResponse(
        status="lookalike_detected"
        if result.status == "lookalike_detected"
        else "no_lookalike_detected",
        concern_level=CheckConcernLevel(result.concern_level),
        expected_recipient=result.expected_recipient,
        selected_recipient=result.selected_recipient,
        matched_reference=result.matched_reference,
        techniques_triggered=list(result.techniques_triggered),
        levenshtein_edits=result.levenshtein_edits,
        headline=result.headline_hi if is_hi else result.headline,
        body=result.body_hi if is_hi else result.body,
        guidance=result.guidance_hi if is_hi else result.guidance,
        language=request.language,
        meta=CheckMeta(request_id=request_id),
    )


def evaluate_intent_check(
    request: IntentCheckRequest,
    *,
    settings: Settings,
    request_id: str,
) -> IntentCheckResponse:
    """Compare expected financial direction from message against simulated payment action."""
    if request.currency != SUPPORTED_CURRENCY:
        raise _field_error("currency", "Only INR is supported in this demo.")

    parsed_amount: Decimal | None = None
    if request.amount is not None:
        try:
            parsed_amount = require_valid_amount(
                request.amount,
                max_amount=settings.max_money_amount,
                reason="invalid_proposed_amount",
            )
        except InvalidAmount as exc:
            raise _field_error("amount", exc.reason) from exc

    result = assess_intent_direction(
        message_text=request.message_text,
        extracted_financial_intent=(
            request.extracted_financial_intent.value
            if request.extracted_financial_intent is not None
            else None
        ),
        amount=parsed_amount,
        simulated_action=request.simulated_action.value,
    )
    is_hi = request.language == "hi"
    mismatch_val = result.intent_mismatch
    if mismatch_val not in ("mismatch", "consistent", "uncertain"):
        mismatch_val = "uncertain"

    return IntentCheckResponse(
        detected_intent=result.detected_intent,
        expected_direction=result.expected_direction,
        proposed_direction=result.proposed_direction,
        intent_mismatch=mismatch_val,  # type: ignore[arg-type]
        concern_level=CheckConcernLevel(result.concern_level),
        amount=parsed_amount,
        currency=request.currency,
        expected_action_label=(
            result.expected_action_label_hi if is_hi else result.expected_action_label
        ),
        proposed_action_label=(
            result.proposed_action_label_hi if is_hi else result.proposed_action_label
        ),
        headline=result.headline_hi if is_hi else result.headline,
        body=result.body_hi if is_hi else result.body,
        guidance=result.guidance_hi if is_hi else result.guidance,
        language=request.language,
        meta=CheckMeta(request_id=request_id),
    )
