"""Customer confirmation rules. Pure functions: no storage, no web layer, no model.

A confirmation records which amount the *customer* says the message asked for. It is not merchant or
bill verification, and it never changes the stored analysis. Candidates are derived only from the
stored analysis (``context.candidates_of``), ids are ``c1``, ``c2``... in stored order, and nothing
the client sends can add or alter a candidate.

Rules (design section 6):
* only a payable analysis can be confirmed, otherwise ``confirmation_not_applicable``;
* ``confirm`` selects a candidate (unknown id: ``invalid_candidate``; currency ``other``:
  ``unsupported_currency``);
* ``correct`` types an INR amount and keeps the original reading alongside it;
* repeating the same confirmation changes nothing (same id, same revision);
* a different value replaces it with a new id and ``revision + 1``;
* a pinned ``confirmation_id`` that is not the current one is ``stale_confirmation``;
* a confirmation belongs to one analysis and never outlives it (``expires_at`` is the analysis
  expiry, and a stored confirmation is ignored from that instant on).
Ownership by session and the time of expiry checks belong to the service and repository boundary,
which pass ``analysis_id`` and ``now`` into these functions.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from app.core.errors import AppError
from app.schemas.analysis import AnalysisResult, AnalysisStatus, InputType
from app.schemas.payment import (
    SUPPORTED_CURRENCY,
    ConfirmationState,
    ConfirmRequest,
)
from app.services.payments.compare import InvalidAmount, require_valid_amount
from app.services.payments.context import ContextKind, TrustedConfirmation, build_context


@dataclass(frozen=True)
class ConfirmationRecord:
    """A stored confirmation, as the server keeps it. One current record per analysis."""

    confirmation_id: UUID
    analysis_id: UUID
    kind: ConfirmationState  # CUSTOMER_CONFIRMED or CUSTOMER_CORRECTED
    amount: Decimal
    currency: str
    revision: int
    candidate_id: str | None  # set for a confirmed candidate
    extracted_amount: Decimal | None  # the original reading (single candidate), if there was one
    differs_from_extracted: bool
    created_at: datetime
    updated_at: datetime
    expires_at: datetime  # always the analysis expiry


def _same_choice(record: ConfirmationRecord, kind, amount, currency, candidate_id) -> bool:
    return (
        record.kind is kind
        and record.amount == amount
        and record.currency == currency
        and record.candidate_id == candidate_id
    )


def apply_confirmation(
    result: AnalysisResult,
    *,
    input_type: InputType,
    status: AnalysisStatus,
    analysis_id: UUID,
    analysis_expires_at: datetime,
    request: ConfirmRequest,
    current: ConfirmationRecord | None,
    now: datetime,
    max_amount: Decimal,
    new_id: Callable[[], UUID] = uuid4,
) -> ConfirmationRecord:
    """Return the confirmation to store: ``current`` when the choice repeats, else a new record.

    Raises ``AppError`` with a registry code. Never modifies ``result``.
    """
    if now >= analysis_expires_at:  # defence in depth: the service has already checked this
        raise AppError("analysis_not_found")
    if current is not None and current.analysis_id != analysis_id:
        raise AppError("stale_confirmation")  # a confirmation never crosses analyses

    context = build_context(result, input_type=input_type, status=status)
    if context.kind is not ContextKind.PAYABLE or not context.candidates:
        raise AppError("confirmation_not_applicable")

    usable = [c for c in context.candidates if c.currency in (None, SUPPORTED_CURRENCY)]
    extracted = usable[0].amount if len(usable) == 1 else None
    candidate_id: str | None = None

    if request.action == "confirm":
        chosen = next(
            (c for c in context.candidates if c.candidate_id == request.candidate_id), None
        )
        if chosen is None:
            raise AppError("invalid_candidate")
        if chosen.currency not in (None, SUPPORTED_CURRENCY):
            raise AppError("unsupported_currency")
        kind, amount, candidate_id = (
            ConfirmationState.CUSTOMER_CONFIRMED,
            chosen.amount,
            chosen.candidate_id,
        )
        extracted, differs = chosen.amount, False
    else:
        if request.currency != SUPPORTED_CURRENCY or not usable:
            raise AppError("unsupported_currency")
        try:
            amount = require_valid_amount(request.amount, max_amount=max_amount, reason="invalid")
        except InvalidAmount:
            raise AppError("validation_error") from None
        kind = ConfirmationState.CUSTOMER_CORRECTED
        differs = amount not in {c.amount for c in usable}

    if current is not None and _same_choice(
        current, kind, amount, SUPPORTED_CURRENCY, candidate_id
    ):
        return current  # idempotent: same id, same revision, nothing rewritten

    return ConfirmationRecord(
        confirmation_id=new_id(),
        analysis_id=analysis_id,
        kind=kind,
        amount=amount,
        currency=SUPPORTED_CURRENCY,
        revision=1 if current is None else current.revision + 1,
        candidate_id=candidate_id,
        extracted_amount=extracted,
        differs_from_extracted=differs,
        created_at=now if current is None else current.created_at,
        updated_at=now,
        expires_at=analysis_expires_at,  # never extended
    )


def check_pinned_reference(current: ConfirmationRecord | None, pinned: UUID | None) -> None:
    """A pinned ``confirmation_id`` must be the current one. No pin is always accepted."""
    if pinned is None:
        return
    if current is None or current.confirmation_id != pinned:
        raise AppError("stale_confirmation")


def trusted_confirmation(
    record: ConfirmationRecord | None, *, analysis_id: UUID, now: datetime
) -> TrustedConfirmation | None:
    """The only way a stored record becomes trusted input to the engine.

    A record for another analysis, or one at or past its expiry, is ignored (``None``), so a stale
    or foreign confirmation can never supply an expected amount.
    """
    if record is None or record.analysis_id != analysis_id or now >= record.expires_at:
        return None
    return TrustedConfirmation(
        confirmation_id=record.confirmation_id,
        kind=record.kind,
        amount=record.amount,
        currency=record.currency,
        revision=record.revision,
        differs_from_extracted=record.differs_from_extracted,
        extracted_amount=record.extracted_amount,
    )


__all__ = [
    "ConfirmationRecord",
    "apply_confirmation",
    "check_pinned_reference",
    "trusted_confirmation",
]
