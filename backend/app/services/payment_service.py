"""Payment verification service: confirm an amount, assess a proposed payment, read it back.

Everything is deterministic and offline. No AI provider is called, nothing is paid and no balance
exists. The expected amount always comes from the stored analysis plus the server-side
confirmation, never from the client.

Confirmation writes use compare-and-swap with a bounded retry (design: concurrency). A retrieved
assessment is the stored snapshot and is never recomputed.
"""

from collections.abc import Callable
from datetime import datetime
from uuid import UUID, uuid4

from app.core.config import Settings
from app.core.errors import AppError
from app.core.logging import get_logger, log_event
from app.repositories.base import (
    AnalysisRecord,
    AnalysisRepository,
    RepositoryUnavailable,
)
from app.repositories.payments import (
    AssessmentRecord,
    AssessmentSnapshot,
    ConfirmationConflict,
    ParentRecordMissing,
    PaymentRepository,
)
from app.schemas.payment import (
    PAYMENT_SCHEMA_VERSION,
    SUPPORTED_CURRENCY,
    AmountSource,
    AssessmentMeta,
    AssessmentResponse,
    AssessRequest,
    ConfirmationResponse,
    ConfirmationState,
    ConfirmRequest,
    ExpectedAmountView,
    MerchantDirectoryResponse,
    MerchantView,
    Thresholds,
)
from app.services.analysis_service import AnalysisNotFound
from app.services.payments.assess import AssessConfig, assess_payment
from app.services.payments.compare import InvalidAmount
from app.services.payments.confirmation import (
    apply_confirmation,
    check_pinned_reference,
    trusted_confirmation,
)
from app.services.payments.context import build_context
from app.services.payments.merchants import MerchantDirectory, load_directory
from app.services.payments.recipient import UnknownMerchant, compare_recipient

logger = get_logger("payments")

MAX_CONFIRM_ATTEMPTS = 3
_RECIPIENT_FIELD = "body.proposed_payment.recipient.merchant_id"


def _field_error(location: str, reason: str) -> AppError:
    return AppError(
        "validation_error", details={"fields": [{"location": location, "reason": reason}]}
    )


class PaymentService:
    def __init__(
        self,
        *,
        analysis_repository: AnalysisRepository,
        payment_repository: PaymentRepository,
        settings: Settings,
        clock: Callable[[], datetime],
        directory: MerchantDirectory | None = None,
        new_id: Callable[[], UUID] = uuid4,
    ) -> None:
        self._analyses = analysis_repository
        self._payments = payment_repository
        self._settings = settings
        self._clock = clock
        self._directory = directory or load_directory()
        self._new_id = new_id
        self._config = AssessConfig.from_settings(settings)

    @property
    def directory(self) -> MerchantDirectory:
        """The immutable synthetic merchant directory this service compares against."""
        return self._directory

    # ---- helpers -------------------------------------------------------------------------
    async def _analysis(self, analysis_id: UUID, session_key: str, now: datetime) -> AnalysisRecord:
        try:
            record = await self._analyses.get(analysis_id, session_key, now=now)
        except RepositoryUnavailable:
            raise AppError("database_unavailable") from None
        if record is None:
            raise AnalysisNotFound()
        return record

    async def _current(self, analysis_id: UUID, session_key: str, now: datetime):
        try:
            return await self._payments.get_confirmation(analysis_id, session_key, now=now)
        except RepositoryUnavailable:
            raise AppError("database_unavailable") from None

    # ---- confirm -------------------------------------------------------------------------
    async def confirm(
        self, analysis_id: UUID, session_key: str, body: ConfirmRequest, request_id: str
    ) -> ConfirmationResponse:
        now = self._clock()
        analysis = await self._analysis(analysis_id, session_key, now)
        for _ in range(MAX_CONFIRM_ATTEMPTS):
            current = await self._current(analysis_id, session_key, now)
            record = apply_confirmation(
                analysis.result,
                input_type=analysis.input_type,
                status=analysis.status,
                analysis_id=analysis_id,
                session_key=session_key,
                analysis_expires_at=analysis.expires_at,
                request=body,
                current=current,
                now=now,
                max_amount=self._settings.max_money_amount,
                new_id=self._new_id,
            )
            if record is not current:  # a new or replacing confirmation: store it
                try:
                    await self._payments.save_confirmation(
                        record,
                        expected_current_id=None if current is None else current.confirmation_id,
                    )
                except ConfirmationConflict:
                    continue  # someone else changed it: read again and decide again
                except ParentRecordMissing:
                    raise AnalysisNotFound() from None
                except RepositoryUnavailable:
                    raise AppError("database_unavailable") from None
            log_event(
                logger,
                "payment.confirmed",
                analysis_id=str(analysis_id),
                confirmation_state=record.kind.value,
            )
            corrected = record.kind is ConfirmationState.CUSTOMER_CORRECTED
            return ConfirmationResponse(
                confirmation_id=record.confirmation_id,
                analysis_id=record.analysis_id,
                state=record.kind,  # type: ignore[arg-type]
                revision=record.revision,
                candidate_id=record.candidate_id,
                expected_amount=ExpectedAmountView(
                    amount=record.amount,
                    currency=record.currency,
                    source=(
                        AmountSource.CUSTOMER_CORRECTED
                        if corrected
                        else AmountSource.CUSTOMER_CONFIRMED
                    ),
                    original_extracted_amount=record.extracted_amount if corrected else None,
                ),
                differs_from_extracted=record.differs_from_extracted,
                created_at=record.created_at,
                expires_at=record.expires_at,
                meta={
                    "request_id": request_id,
                    "payment_executed": False,
                    "verification_performed": False,
                },
            )
        raise AppError("service_busy")

    # ---- assess --------------------------------------------------------------------------
    async def assess(
        self, body: AssessRequest, session_key: str, request_id: str
    ) -> AssessmentResponse:
        now = self._clock()
        analysis = await self._analysis(body.analysis_id, session_key, now)
        current = await self._current(body.analysis_id, session_key, now)
        check_pinned_reference(
            current, body.confirmation_id
        )  # a replaced pin is stale_confirmation
        trusted = trusted_confirmation(current, analysis_id=body.analysis_id, now=now)
        context = build_context(
            analysis.result,
            input_type=analysis.input_type,
            status=analysis.status,
            confirmation=trusted,
        )
        proposed = body.proposed_payment
        try:
            recipient = compare_recipient(analysis.result, proposed.recipient, self._directory)
        except UnknownMerchant:
            raise _field_error(_RECIPIENT_FIELD, "unknown_merchant") from None
        if proposed.currency != SUPPORTED_CURRENCY:
            raise AppError("unsupported_currency")
        try:
            detail = assess_payment(
                context,
                proposed_amount=proposed.amount,
                proposed_currency=proposed.currency,
                recipient=recipient,
                config=self._config,
                language=body.language,
            )
        except InvalidAmount:
            raise _field_error("body.proposed_payment.amount", "invalid_amount") from None
        record = AssessmentRecord(
            assessment_id=self._new_id(),
            analysis_id=body.analysis_id,
            session_key=session_key,
            confirmation_id=trusted.confirmation_id if trusted else None,
            confirmation_revision=trusted.revision if trusted else None,
            outcome=detail.outcome,
            proposed_amount=proposed.amount,
            snapshot=AssessmentSnapshot(
                detail=detail,
                thresholds=Thresholds(
                    significant_percent=self._config.significant_percent,
                    significant_min_amount=self._config.significant_min_amount,
                ),
                directory_version=self._directory.version,
                schema_version=PAYMENT_SCHEMA_VERSION,
            ),
            created_at=now,
            expires_at=analysis.expires_at,  # inherited, never extended
        )
        try:
            await self._payments.add_assessment(record)
        except ParentRecordMissing:
            raise AnalysisNotFound() from None
        except RepositoryUnavailable:
            raise AppError("database_unavailable") from None
        log_event(
            logger,
            "payment.assessed",
            analysis_id=str(record.analysis_id),
            assessment_id=str(record.assessment_id),
            outcome=record.outcome.value,
            confirmation_state=detail.confirmation.state.value,
        )
        return self._response(record, request_id)

    async def get_assessment(
        self, assessment_id: UUID, session_key: str, request_id: str
    ) -> AssessmentResponse:
        try:
            record = await self._payments.get_assessment(
                assessment_id, session_key, now=self._clock()
            )
        except RepositoryUnavailable:
            raise AppError("database_unavailable") from None
        if record is None:  # missing, expired and other-session are indistinguishable
            raise AppError("assessment_not_found")
        return self._response(record, request_id)

    @staticmethod
    def _response(record: AssessmentRecord, request_id: str) -> AssessmentResponse:
        """Built from the stored snapshot only. Nothing is recomputed."""
        snapshot = record.snapshot
        return AssessmentResponse(
            **snapshot.detail.model_dump(),
            assessment_id=record.assessment_id,
            analysis_id=record.analysis_id,
            created_at=record.created_at,
            expires_at=record.expires_at,
            meta=AssessmentMeta(
                directory_version=snapshot.directory_version,
                thresholds=snapshot.thresholds,
                schema_version=snapshot.schema_version,
                request_id=request_id,
            ),
        )

    # ---- demo directory ------------------------------------------------------------------
    def merchants(self) -> MerchantDirectoryResponse:
        return MerchantDirectoryResponse(
            directory_version=self._directory.version,
            notice=self._directory.notice,
            merchants=[
                MerchantView(
                    merchant_id=m.merchant_id,
                    display_name=m.display_name,
                    category=m.category,
                    synthetic_payment_handle=m.synthetic_payment_handle,
                )
                for m in self._directory.merchants
            ],
        )
