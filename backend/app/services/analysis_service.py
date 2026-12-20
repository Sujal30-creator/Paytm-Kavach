"""Analysis orchestration for text input (design section 8).

Order: normalise, provider call, convert and post-process, attach server-controlled metadata,
persist, return. Persistence happens only after the output is validated. A failed analysis is
never stored, and there is no fallback from one provider to another.
"""

from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from functools import partial
from uuid import UUID, uuid4

import anyio
import anyio.to_thread

from app.ai.errors import ProviderError
from app.ai.provider import AIProvider, ImageInput, TextInput
from app.ai.retry import RetryPolicy, RetryRuntime, call_with_budget
from app.core.config import Settings
from app.core.errors import AppError
from app.core.limits import LiveAdmission
from app.core.logging import get_logger, log_event
from app.repositories.base import AnalysisRecord, AnalysisRepository, RepositoryUnavailable
from app.schemas.analysis import (
    SCHEMA_VERSION,
    AnalysisMeta,
    AnalysisResponse,
    AnalysisResult,
    AnalysisStatus,
    ExecutionMode,
    InputType,
    Persistence,
)
from app.schemas.incident import Language
from app.services.extraction_postprocess import postprocess
from app.services.image_input import ImageLimits, ImageProcessor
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
        admission: LiveAdmission | None = None,
        retry_policy: RetryPolicy | None = None,
        retry_runtime: RetryRuntime | None = None,
        image_processor: ImageProcessor | None = None,
    ) -> None:
        self._provider = provider
        self._repository = repository
        self._settings = settings
        self._clock = clock
        self._admission = admission
        self._retry_policy = retry_policy
        self._retry_runtime = retry_runtime or RetryRuntime()
        self._image_processor = image_processor or ImageProcessor()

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

    async def _run(
        self,
        attempt: Callable[[float], Awaitable[tuple[AnalysisResult, AnalysisStatus]]],
    ) -> tuple[AnalysisResult, AnalysisStatus]:
        """One extraction: provider call, then deterministic post-processing.

        Live providers run under admission control and the shared retry budget. Each attempt
        includes post-processing, so malformed output (including an unacceptable amount) can use
        the single allowed retry. Mock providers make one direct call and use no live quota.
        """
        if self._provider.execution_mode != ExecutionMode.LIVE:
            return await attempt(self._settings.ai_attempt_timeout_seconds)
        if self._admission is None or self._retry_policy is None:
            raise AppError("internal_error")
        runtime = self._retry_runtime
        async with self._admission.admit():
            return await call_with_budget(
                attempt,
                self._retry_policy,
                monotonic=runtime.monotonic,
                sleep=runtime.sleep,
                uniform=runtime.uniform,
                provider=self._provider.name,
            )

    async def _extract(
        self, normalised: str, *, language: str = "en"
    ) -> tuple[AnalysisResult, AnalysisStatus]:
        settings = self._settings

        async def attempt(timeout_seconds: float) -> tuple[AnalysisResult, AnalysisStatus]:
            wire = await self._provider.analyse_text(
                TextInput(
                    text=normalised,
                    prompt_version=settings.prompt_version,
                    language=Language(language),
                ),
                timeout_seconds=timeout_seconds,
            )
            # Text post-processing runs the local scam classifier and semantic matcher (CPU-bound
            # NumPy/scikit-learn), so it runs in a worker thread instead of on the event loop.
            return await anyio.to_thread.run_sync(
                partial(
                    postprocess,
                    wire,
                    input_type=InputType.TEXT,
                    source_text=normalised,
                    max_money_amount=settings.max_money_amount,
                )
            )

        return await self._run(attempt)

    async def extract_image(self, image: ImageInput) -> tuple[AnalysisResult, AnalysisStatus]:
        """Provider call and post-processing for an already processed image.

        This is the shared core of ``analyse_image``. It validates, stores and maps nothing, so
        provider errors propagate as ``ProviderError``. Admission control and retry still apply
        in live mode. The offline evaluation runner uses it to reuse the production path.
        """
        settings = self._settings

        async def attempt(timeout_seconds: float) -> tuple[AnalysisResult, AnalysisStatus]:
            wire = await self._provider.analyse_image(image, timeout_seconds=timeout_seconds)
            return postprocess(
                wire,
                input_type=InputType.IMAGE,
                source_text=None,
                max_money_amount=settings.max_money_amount,
            )

        return await self._run(attempt)

    async def _save(
        self,
        input_type: InputType,
        result: AnalysisResult,
        status: AnalysisStatus,
        session_key: str,
        request_id: str,
    ) -> AnalysisResponse:
        created_at = self._clock()
        record = AnalysisRecord(
            id=uuid4(),
            session_key=session_key,
            input_type=input_type,
            status=status,
            provider=self._provider.name,
            execution_mode=self._provider.execution_mode.value,
            model=self._provider.model,
            prompt_version=self._settings.prompt_version,
            schema_version=int(SCHEMA_VERSION),
            result=result,
            created_at=created_at,
            expires_at=created_at + timedelta(hours=self._settings.analysis_retention_hours),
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

    async def analyse_text(
        self,
        text: str,
        session_key: str,
        request_id: str,
        *,
        language: str = "en",
    ) -> AnalysisResponse:
        settings = self._settings
        normalised = normalise_text(text)
        if not normalised:
            raise _validation_error("Text must not be empty.")
        if len(normalised) > settings.max_text_chars:
            raise _validation_error(f"Text must be at most {settings.max_text_chars} characters.")

        try:
            result, status = await self._extract(normalised, language=language)
        except ProviderError as exc:
            log_event(
                logger, "analysis.failed", error_code=exc.app_code, provider=self._provider.name
            )
            raise exc.to_app_error() from None

        return await self._save(InputType.TEXT, result, status, session_key, request_id)

    async def analyse_image(
        self,
        raw: bytes,
        declared_mime: str | None,
        session_key: str,
        request_id: str,
        *,
        language: str = "en",
    ) -> AnalysisResponse:
        """Validate and re-encode the screenshot, extract, post-process and save the result.

        The uploaded bytes and the re-encoded image stay in this call. Only the post-processed
        result reaches the repository.
        """
        processed = await self._image_processor.process(
            raw, declared_mime, ImageLimits.from_settings(self._settings)
        )
        image = ImageInput(
            data=processed.data,
            mime_type=processed.mime_type,
            width=processed.width,
            height=processed.height,
            source_sha256=processed.source_sha256,
            prompt_version=self._settings.prompt_version,
            language=Language(language),
        )
        try:
            result, status = await self.extract_image(image)
        except ProviderError as exc:
            log_event(
                logger, "analysis.failed", error_code=exc.app_code, provider=self._provider.name
            )
            raise exc.to_app_error() from None
        return await self._save(InputType.IMAGE, result, status, session_key, request_id)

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
