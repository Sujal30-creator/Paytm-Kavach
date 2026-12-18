"""Service layer for synthetic customer profiles and personalised anomaly detection."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.core.config import Settings
from app.core.errors import AppError
from app.ml.anomaly_detector import detect_payment_anomaly
from app.ml.personas import get_persona, list_personas
from app.schemas.anomaly import (
    AnomalyBaselineView,
    AnomalyConcernLevel,
    AnomalyMeta,
    AnomalyMethod,
    AnomalyStatus,
    DeviationIndicatorView,
    PaymentAnomalyRequest,
    PaymentAnomalyResponse,
    PersonaHistoryItem,
    PersonaSummary,
    ProfileDirectoryResponse,
)
from app.schemas.payment import SUPPORTED_CURRENCY
from app.services.payments.compare import InvalidAmount, require_valid_amount
from app.services.payments.merchants import MerchantDirectory


def _field_error(location: str, reason: str) -> AppError:
    return AppError(
        "validation_error", details={"fields": [{"location": location, "reason": reason}]}
    )


def list_demo_profiles() -> ProfileDirectoryResponse:
    """Return all synthetic customer profiles and a preview of their history."""
    profiles: list[PersonaSummary] = []
    for persona in list_personas():
        categories = sorted({t.category for t in persona.transactions})
        ordered = sorted(persona.transactions, key=lambda t: t.occurred_at, reverse=True)
        preview = [
            PersonaHistoryItem(
                transaction_id=t.transaction_id,
                occurred_at=t.occurred_at,
                amount=t.amount,
                currency=t.currency,
                category=t.category,
                merchant_id=t.merchant_id,
                recipient_label=t.recipient_label,
            )
            for t in ordered[:8]
        ]
        profiles.append(
            PersonaSummary(
                profile_id=persona.profile_id,
                display_name=persona.display_name,
                display_name_hi=persona.display_name_hi,
                typical_behaviour=persona.typical_behaviour,
                typical_behaviour_hi=persona.typical_behaviour_hi,
                transaction_count=len(persona.transactions),
                categories=categories,
                history_preview=preview,
            )
        )
    return ProfileDirectoryResponse(
        notice=(
            "Synthetic customer personas for demonstration only. Not real Paytm user data or "
            "financial history."
        ),
        profiles=profiles,
    )


def assess_payment_anomaly(
    body: PaymentAnomalyRequest,
    *,
    directory: MerchantDirectory,
    settings: Settings,
    request_id: str,
) -> PaymentAnomalyResponse:
    """Evaluate a proposed payment against a synthetic customer persona's behaviour."""
    persona = get_persona(body.profile_id)
    if persona is None:
        raise _field_error("body.profile_id", "unknown synthetic customer profile")

    if body.currency != SUPPORTED_CURRENCY:
        raise AppError(
            "unsupported_currency",
            details={"currency": body.currency, "supported": [SUPPORTED_CURRENCY]},
        )

    try:
        amount = require_valid_amount(
            body.amount,
            max_amount=settings.max_money_amount,
            reason="invalid_proposed_amount",
        )
    except InvalidAmount as exc:
        raise _field_error("body.amount", exc.reason) from None

    category = body.category
    if body.merchant_id is not None:
        merchant = directory.get(body.merchant_id)
        if merchant is None:
            raise _field_error("body.merchant_id", "unknown synthetic demo merchant")
        if category is None:
            category = merchant.category

    occurred_at = None
    if body.hour is not None:
        # The proposed payment is placed at the requested hour, after the latest recorded
        # transaction, so no recorded transaction is ever treated as being in its future.
        latest = max((t.occurred_at for t in persona.transactions), default=datetime.now(UTC))
        occurred_at = latest.replace(hour=body.hour, minute=0, second=0, microsecond=0)
        if occurred_at <= latest:
            occurred_at += timedelta(days=1)

    detected = detect_payment_anomaly(
        persona,
        amount=amount,
        category=category,
        merchant_id=body.merchant_id,
        occurred_at=occurred_at,
    )
    hi = body.language == "hi"
    return PaymentAnomalyResponse(
        profile_id=persona.profile_id,
        profile_name=persona.display_name_hi if hi else persona.display_name,
        proposed_amount=amount,
        currency=body.currency,
        category=category,
        merchant_id=body.merchant_id,
        status=AnomalyStatus(detected.status),
        concern_level=AnomalyConcernLevel(detected.concern_level),
        method=AnomalyMethod(detected.method),
        isolation_forest_used=detected.isolation_forest_used,
        baseline=AnomalyBaselineView(
            scope=detected.baseline.scope,  # type: ignore[arg-type]
            sample_count=detected.baseline.sample_count,
            min_amount=detected.baseline.min_amount,
            max_amount=detected.baseline.max_amount,
            median_amount=detected.baseline.median_amount,
            mad_amount=detected.baseline.mad_amount,
            ratio_to_median=detected.baseline.ratio_to_median,
        ),
        indicators=[
            DeviationIndicatorView(
                code=ind.code,
                severity=ind.severity,  # type: ignore[arg-type]
                label=ind.label_hi if hi else ind.label,
                detail=ind.detail_hi if hi else ind.detail,
            )
            for ind in detected.indicators
        ],
        features_evaluated=list(detected.feature_names),
        headline=detected.headline_hi if hi else detected.headline,
        body=detected.body_hi if hi else detected.body,
        guidance=detected.guidance_hi if hi else detected.guidance,
        language=body.language,
        meta=AnomalyMeta(request_id=request_id),
    )
