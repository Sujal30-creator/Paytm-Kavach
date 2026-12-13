"""Analysis orchestration for text input (design section 8).

Order: normalise, provider call, convert and post-process, attach server-controlled metadata,
persist, return. Persistence happens only after the output is validated. A failed analysis is
never stored, and there is no fallback from one provider to another.
"""

from collections.abc import Callable
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from app.ai.errors import ProviderError
from app.ai.provider import AIProvider, TextInput
from app.core.config import Settings
from app.core.errors import AppError
from app.core.logging import get_logger, log_event
from app.repositories.base import AnalysisRecord, AnalysisRepository, RepositoryUnavailable
from app.schemas.analysis import (
    SCHEMA_VERSION,
    AnalysisMeta,
    AnalysisResponse,
    ExecutionMode,
    InputType,
    Persistence,
)
from app.services.extraction_postprocess import postprocess
from app.services.text_input import normalise_text

logger = get_logger("analysis")


class AnalysisNotFound(AppError):
    def __init__(self) -> None:
        super().__init__("analysis_not_found")


def _validation_error(reason: str) -> AppError:
    return AppError(
        "validation_error", details={"fields": [{"location": "body.text", "reason": reason}]}
    )


class AnalysisService:
    def __init__(
        self,
        *,
        provider: AIProvider,
        repository: AnalysisRepository,
        settings: Settings,
        clock: Callable[[], datetime],
    ) -> None:
        self._provider = provider
        self._repository = repository
        self._settings = settings
        self._clock = clock

    def _response(self, record: AnalysisRecord, request_id: str) -> AnalysisResponse:
        return AnalysisResponse(
            analysis_id=record.id,
            input_type=record.input_type,
            status=record.status,
            created_at=record.created_at,
            expires_at=record.expires_at,
            result=record.result,
            meta=AnalysisMeta(
                provider=record.provider,
                execution_mode=ExecutionMode(record.execution_mode),
                model=record.model,
                prompt_version=record.prompt_version,
                schema_version=str(record.schema_version),
                external_ai_processing=record.execution_mode == ExecutionMode.LIVE,
                persistence=(
                    Persistence.DURABLE
                    if self._repository.durability == "durable"
                    else Persistence.EPHEMERAL
                ),
                request_id=request_id,
            ),
        )

    async def analyse_text(self, text: str, session_key: str, request_id: str) -> AnalysisResponse:
        settings = self._settings
        normalised = normalise_text(text)
        if not normalised:
            raise _validation_error("Text must not be empty.")
        if len(normalised) > settings.max_text_chars:
            raise _validation_error(f"Text must be at most {settings.max_text_chars} characters.")

        try:
            wire = await self._provider.analyse_text(
                TextInput(text=normalised, prompt_version=settings.prompt_version),
                timeout_seconds=settings.ai_attempt_timeout_seconds,
            )
            result, status = postprocess(
                wire,
                input_type=InputType.TEXT,
                source_text=normalised,
                max_money_amount=settings.max_money_amount,
            )
        except ProviderError as exc:
            log_event(
                logger, "analysis.failed", error_code=exc.app_code, provider=self._provider.name
            )
            raise exc.to_app_error() from None

        created_at = self._clock()
        record = AnalysisRecord(
            id=uuid4(),
            session_key=session_key,
            input_type=InputType.TEXT,
            status=status,
            provider=self._provider.name,
            execution_mode=self._provider.execution_mode.value,
            model=self._provider.model,
            prompt_version=settings.prompt_version,
            schema_version=int(SCHEMA_VERSION),
            result=result,
            created_at=created_at,
            expires_at=created_at + timedelta(hours=settings.analysis_retention_hours),
        )
        try:
            await self._repository.add(record)
        except RepositoryUnavailable:
            log_event(logger, "analysis.not_saved", error_code="database_unavailable")
            raise AppError("database_unavailable") from None

        log_event(
            logger,
            "analysis.created",
            analysis_id=str(record.id),
            provider=record.provider,
            prompt_version=record.prompt_version,
            input_type=record.input_type.value,
        )
        return self._response(record, request_id)

    async def get_analysis(
        self, analysis_id: UUID, session_key: str, request_id: str
    ) -> AnalysisResponse:
        try:
            record = await self._repository.get(analysis_id, session_key, now=self._clock())
        except RepositoryUnavailable:
            raise AppError("database_unavailable") from None
        if record is None:
            # Missing, expired and other-session records are indistinguishable.
            raise AnalysisNotFound()
        return self._response(record, request_id)
