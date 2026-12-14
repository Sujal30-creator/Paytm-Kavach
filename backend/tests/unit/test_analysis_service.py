"""AnalysisService unit tests with stub providers and repositories."""

import json
from datetime import UTC, datetime, timedelta

import pytest

from app.ai.errors import ProviderOutputInvalid, ProviderTimeout
from app.ai.retry import RetryPolicy, RetryRuntime
from app.ai.wire import ModelExtraction
from app.core.errors import AppError
from app.core.limits import ConcurrencyGuard, LiveAdmission, SlidingWindowRateLimiter
from app.repositories.base import RepositoryUnavailable, session_key
from app.repositories.memory import InMemoryRepository
from app.schemas.analysis import AnalysisStatus, ExecutionMode, Persistence
from app.services.analysis_service import AnalysisNotFound, AnalysisService

NOW = datetime(2026, 12, 13, 10, 0, tzinfo=UTC)
KEY = session_key("3f2b6c1e-8f1a-4d0e-9a52-6a0c0d6f2b11")


def extraction(**overrides) -> ModelExtraction:
    base = dict(
        sufficient_input=True,
        detected_language="en",
        financial_intent="payment_request",
        message_category="utility_bill",
        explanation="Explained.",
        amounts=[
            {"value": "499", "role": "requested", "currency": "INR", "evidence_text": "Rs. 499"}
        ],
        evidence=["Rs. 499"],
    )
    return ModelExtraction(**{**base, **overrides})


class StubProvider:
    name = "stubby"
    execution_mode = ExecutionMode.LIVE
    model = "model-1"
    external_processing = True

    def __init__(self, result: ModelExtraction | Exception) -> None:
        self.result = result
        self.calls = 0

    async def analyse_text(self, input, *, timeout_seconds):
        self.calls += 1
        if isinstance(self.result, Exception):
            raise self.result
        return self.result

    async def analyse_image(self, input, *, timeout_seconds):  # pragma: no cover
        raise NotImplementedError

    async def aclose(self):  # pragma: no cover
        return None


async def _instant_sleep(seconds: float) -> None:
    return None


def service(make_settings, provider, repository=None, **settings):
    cfg = make_settings(**settings)
    return AnalysisService(
        provider=provider,
        repository=repository if repository is not None else InMemoryRepository(),
        settings=cfg,
        clock=lambda: NOW,
        admission=LiveAdmission(SlidingWindowRateLimiter(0), ConcurrencyGuard(4)),
        retry_policy=RetryPolicy.from_settings(cfg),
        retry_runtime=RetryRuntime(sleep=_instant_sleep),
    )


async def test_success_builds_server_controlled_metadata_from_the_provider_object(make_settings):
    repo = InMemoryRepository()
    svc = service(make_settings, StubProvider(extraction()), repo)
    response = await svc.analyse_text("Pay Rs. 499 now", KEY, "req-123456789")
    assert response.status == AnalysisStatus.COMPLETED
    assert response.meta.provider == "stubby" and response.meta.model == "model-1"
    assert response.meta.execution_mode == ExecutionMode.LIVE
    assert response.meta.external_ai_processing is True
    assert response.meta.persistence == Persistence.EPHEMERAL
    assert response.meta.verification_performed is False
    assert response.meta.request_id == "req-123456789"
    assert response.created_at == NOW and response.expires_at == NOW + timedelta(hours=24)
    assert str(response.result.requested_amount.amount) == "499.00"
    assert len(repo) == 1


@pytest.mark.parametrize("text", ["", "   ", "\n\t\x00 "])
async def test_blank_text_is_rejected_without_calling_the_provider(make_settings, text):
    provider = StubProvider(extraction())
    with pytest.raises(AppError) as info:
        await service(make_settings, provider).analyse_text(text, KEY, "r")
    assert info.value.code == "validation_error" and provider.calls == 0


async def test_too_long_text_is_rejected_after_normalisation_without_calling_the_provider(
    make_settings,
):
    provider = StubProvider(extraction())
    svc = service(make_settings, provider, max_text_chars=100)
    await svc.analyse_text("a   " * 25, KEY, "r")  # 100 characters once spaces collapse... fine
    provider.calls = 0
    with pytest.raises(AppError) as info:
        await svc.analyse_text("x" * 101, KEY, "r")
    assert info.value.code == "validation_error"
    assert "100" in info.value.details["fields"][0]["reason"]
    assert provider.calls == 0


@pytest.mark.parametrize(
    ("error", "code"),
    [(ProviderTimeout(), "ai_timeout"), (ProviderOutputInvalid("x"), "ai_output_invalid")],
)
async def test_provider_errors_are_mapped_and_nothing_is_stored(make_settings, error, code):
    repo = InMemoryRepository()
    with pytest.raises(AppError) as info:
        await service(make_settings, StubProvider(error), repo).analyse_text("Rs. 5", KEY, "r")
    assert info.value.code == code and len(repo) == 0


async def test_unacceptable_amount_is_malformed_output_and_nothing_is_stored(make_settings):
    bad = extraction(amounts=[{"value": "-5", "role": "requested"}])
    repo = InMemoryRepository()
    with pytest.raises(AppError) as info:
        await service(make_settings, StubProvider(bad), repo).analyse_text("Rs. 5", KEY, "r")
    assert info.value.code == "ai_output_invalid" and len(repo) == 0


class FailingRepository(InMemoryRepository):
    async def add(self, record):
        raise RepositoryUnavailable

    async def get(self, *args, **kwargs):
        raise RepositoryUnavailable


async def test_repository_failure_is_reported_and_the_analysis_is_not_claimed_saved(make_settings):
    svc = service(make_settings, StubProvider(extraction()), FailingRepository())
    with pytest.raises(AppError) as info:
        await svc.analyse_text("Pay Rs. 499", KEY, "r")
    assert info.value.code == "database_unavailable" and info.value.headers["Retry-After"] == "5"
    with pytest.raises(AppError) as info:
        from uuid import uuid4

        await svc.get_analysis(uuid4(), KEY, "r")
    assert info.value.code == "database_unavailable"


async def test_stored_record_never_contains_the_original_message(make_settings):
    message = "SENTINEL-ORIGINAL-MESSAGE please pay Rs. 499 to the merchant today"
    repo = InMemoryRepository()
    svc = service(make_settings, StubProvider(extraction()), repo)
    response = await svc.analyse_text(message, KEY, "r")
    stored = json.dumps([r.model_dump(mode="json") for r in repo._records.values()])
    assert "SENTINEL-ORIGINAL-MESSAGE" not in stored
    assert message not in stored
    assert "SENTINEL-ORIGINAL-MESSAGE" not in response.model_dump_json()
    assert KEY in stored  # only the hash of the session is kept


async def test_missing_record_raises_the_not_found_error(make_settings):
    from uuid import uuid4

    with pytest.raises(AnalysisNotFound) as info:
        await service(make_settings, StubProvider(extraction())).get_analysis(uuid4(), KEY, "r")
    assert info.value.code == "analysis_not_found" and info.value.status == 404
