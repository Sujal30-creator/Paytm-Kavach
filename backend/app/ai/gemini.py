"""Gemini provider: the ONLY module that imports the Google Gen AI SDK.

One provider call is one HTTP attempt. SDK retries are disabled (``attempts=1``), so retries
happen only in ``app.ai.retry``. Vendor exceptions are translated into typed provider errors
here. Vendor messages are read only to classify a failure. They are never copied into an error,
a log line or a response, and neither are prompts, submitted text, model output or credentials.
"""

import asyncio
import math
import re
from collections.abc import Callable
from typing import Any

from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from pydantic import ValidationError

from app.ai.draft_validation import parse_model_draft
from app.ai.errors import (
    ProviderError,
    ProviderInputRejected,
    ProviderMisconfigured,
    ProviderOutputInvalid,
    ProviderRateLimited,
    ProviderTimeout,
    ProviderUnavailable,
)
from app.ai.prompts.loader import (
    ComplaintPromptSet,
    PromptSet,
    load_complaint_prompts,
    load_prompts,
    new_nonce,
    render_draft_task,
    render_text_task,
)
from app.ai.provider import DraftInput, ImageInput, TextInput
from app.ai.wire import ModelDraft, ModelExtraction
from app.core.config import Settings
from app.core.logging import get_logger, log_event
from app.schemas.analysis import ExecutionMode
from app.schemas.incident import Language

_HINDI_OUTPUT_INSTRUCTION = (
    "\n\n# Customer display language\n"
    "Write `explanation`, `observed_facts`, `inferred_concerns`, `missing_information`, "
    "`suggested_next_steps`, and `payment_purpose` in clear, plain Hindi (Devanagari script), "
    "even when the submitted message or screenshot is in English or Hinglish. "
    "Keep `detected_language` accurate to the submitted input, and keep exact quoted substrings "
    "in `evidence`, `urgency_indicators`, `deadlines`, and `claimed_*` verbatim from the input."
)

logger = get_logger("gemini")

_BLOCKING_FINISH_REASONS = frozenset(
    {
        types.FinishReason.SAFETY,
        types.FinishReason.BLOCKLIST,
        types.FinishReason.PROHIBITED_CONTENT,
        types.FinishReason.SPII,
        types.FinishReason.IMAGE_SAFETY,
        types.FinishReason.IMAGE_PROHIBITED_CONTENT,
        types.FinishReason.MODEL_ARMOR,
    }
)
_CLIENT_MODULES = (
    "httpx",
    "httpx2",
    "httpcore",
    "httpcore2",
    "aiohttp",
    "requests",
    "urllib3",
    "ssl",
)
_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)
_RETRY_DELAY = re.compile(r"^(\d+(?:\.\d+)?)s$")


def _retry_after(exc: genai_errors.APIError) -> float | None:
    """Read a retry hint from the error details or headers. Returns seconds or ``None``."""
    details = getattr(exc, "details", None)
    items: list[Any] = []
    if isinstance(details, dict):
        items = details.get("error", {}).get("details", []) or []
    for item in items:
        if isinstance(item, dict) and str(item.get("@type", "")).endswith("RetryInfo"):
            match = _RETRY_DELAY.match(str(item.get("retryDelay", "")))
            if match:
                return float(match.group(1))
    headers = getattr(getattr(exc, "response", None), "headers", None)
    if headers is not None:
        try:
            return float(headers.get("retry-after"))
        except (TypeError, ValueError):
            return None
    return None


def map_sdk_exception(exc: BaseException) -> ProviderError:
    """Translate any SDK or transport exception into a typed provider error.

    Specific mappings come before general ones. In particular HTTP 504 and 408 are timeouts even
    though the SDK reports 504 as a server error, and 429 is a rate limit.
    """
    if isinstance(exc, TimeoutError):
        return ProviderTimeout("attempt_timeout")

    if isinstance(exc, genai_errors.APIError):
        code = int(exc.code) if isinstance(exc.code, int) else 0
        status = str(exc.status or "").upper()
        message = str(exc.message or "").lower()  # read only to classify, never stored
        if code in (408, 504) or status == "DEADLINE_EXCEEDED":
            return ProviderTimeout(f"http_{code}")
        if code == 429 or status == "RESOURCE_EXHAUSTED":
            return ProviderRateLimited("http_429", retry_after=_retry_after(exc))
        if code in (401, 403) or status in ("UNAUTHENTICATED", "PERMISSION_DENIED"):
            return ProviderMisconfigured(f"http_{code}")
        if code == 404 or status == "NOT_FOUND":
            return ProviderMisconfigured("model_not_found")
        if code == 400 and (
            "api key" in message or "api_key" in message or status == "FAILED_PRECONDITION"
        ):
            return ProviderMisconfigured("invalid_credentials_or_region")
        if code in (400, 413, 422):
            return ProviderInputRejected(f"http_{code}")
        if code >= 500 or isinstance(exc, genai_errors.ServerError):
            return ProviderUnavailable(f"http_{code}")
        return ProviderError(f"http_{code}")

    module = type(exc).__module__.split(".")[0]
    if module in _CLIENT_MODULES or isinstance(exc, OSError):
        if "timeout" in type(exc).__name__.lower():
            return ProviderTimeout("transport_timeout")
        return ProviderUnavailable("transport_error")
    return ProviderError("unexpected_sdk_error")


def build_gemini_client(api_key: str, *, http_options: types.HttpOptions | None = None) -> Any:
    """Create the SDK client. SDK retries are restricted to one attempt."""
    options = http_options or types.HttpOptions()
    options.retry_options = types.HttpRetryOptions(attempts=1)
    return genai.Client(api_key=api_key, http_options=options)


class GeminiProvider:
    name = "gemini"
    execution_mode = ExecutionMode.LIVE
    external_processing = True

    def __init__(
        self,
        client: Any,
        *,
        model: str,
        prompts: PromptSet,
        temperature: float | None = None,
        nonce_factory: Callable[[], str] = new_nonce,
        complaint_prompts: ComplaintPromptSet | None = None,
    ) -> None:
        self._complaint_prompts = complaint_prompts
        self._client = client
        self.model = model
        self._prompts = prompts
        self._temperature = temperature
        self._nonce_factory = nonce_factory
        self._closed = False

    def _config(
        self,
        timeout_seconds: float,
        *,
        system: str | None = None,
        schema: type[ModelExtraction] | type[ModelDraft] = ModelExtraction,
    ) -> types.GenerateContentConfig:
        # Only options that every structured-output model accepts are always sent. Temperature is
        # sent only if the operator configured it, because supported values vary by model.
        # No tools, function calling, code execution, search or URL retrieval is enabled.
        return types.GenerateContentConfig(
            system_instruction=system if system is not None else self._prompts.system,
            response_mime_type="application/json",
            response_schema=schema,
            temperature=self._temperature,
            http_options=types.HttpOptions(timeout=max(1, math.ceil(timeout_seconds * 1000))),
        )

    async def analyse_text(self, input: TextInput, *, timeout_seconds: float) -> ModelExtraction:
        prompt = render_text_task(self._prompts, input.text, self._nonce_factory())
        system = (
            f"{self._prompts.system}{_HINDI_OUTPUT_INSTRUCTION}"
            if input.language == Language.HI
            else None
        )
        return await self._generate([prompt], timeout_seconds, system=system)

    async def analyse_image(self, input: ImageInput, *, timeout_seconds: float) -> ModelExtraction:
        # The screenshot is sent as one inline part followed by the task text. There is no nonce:
        # the image is a separate part, so it cannot close a text delimiter.
        image = types.Part.from_bytes(data=input.data, mime_type=input.mime_type)
        system = (
            f"{self._prompts.system}{_HINDI_OUTPUT_INSTRUCTION}"
            if input.language == Language.HI
            else None
        )
        return await self._generate(
            [image, self._prompts.image_task], timeout_seconds, system=system
        )

    async def draft_complaint(self, input: DraftInput, *, timeout_seconds: float) -> ModelDraft:
        """One attempt at the complaint narrative. Retries belong to ``app.ai.retry`` only.

        The prompt holds enum values and placeholder names only (see ``DraftInput``). No tools,
        browsing, function calling or retrieval is enabled. The output is parsed and validated
        here, so an unacceptable narrative is ``ProviderOutputInvalid`` and uses the existing
        single invalid-output retry. It never reaches a caller as partly trusted data.
        """
        prompts = self._complaint_prompts
        if prompts is None:
            raise ProviderMisconfigured("complaint_prompts_not_loaded")
        task = render_draft_task(
            prompts,
            language=input.language.value,
            category=input.category.value,
            draft_kind=input.draft_kind.value,
            placeholders=", ".join(f"[[{p.value}]]" for p in input.placeholders_available)
            or "none",
        )
        response = await self._request(
            [task],
            self._config(timeout_seconds, system=prompts.system, schema=ModelDraft),
            timeout_seconds,
        )
        text = self._response_text(response)
        return parse_model_draft(_FENCE.sub("", text.strip()), input)

    async def _generate(
        self,
        contents: list[Any],
        timeout_seconds: float,
        *,
        system: str | None = None,
    ) -> ModelExtraction:
        response = await self._request(
            contents, self._config(timeout_seconds, system=system), timeout_seconds
        )
        return self._parse(response)

    async def _request(
        self, contents: list[Any], config: types.GenerateContentConfig, timeout_seconds: float
    ) -> Any:
        try:
            async with asyncio.timeout(timeout_seconds):
                response = await self._client.aio.models.generate_content(
                    model=self.model, contents=contents, config=config
                )
        except ProviderError:
            raise
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            error = map_sdk_exception(exc)
            log_event(
                logger,
                "gemini.call_failed",
                provider=self.name,
                model=self.model,
                error_code=error.app_code,
                error_type=type(exc).__name__,
            )
            raise error from None
        return response

    def _response_text(self, response: Any) -> str:
        """The response text, after the shared block, empty and truncation checks."""
        feedback = getattr(response, "prompt_feedback", None)
        block_reason = getattr(feedback, "block_reason", None)
        if (
            block_reason is not None
            and block_reason != types.BlockedReason.BLOCKED_REASON_UNSPECIFIED
        ):
            raise ProviderInputRejected("prompt_blocked")
        candidates = getattr(response, "candidates", None) or []
        finish = getattr(candidates[0], "finish_reason", None) if candidates else None
        if finish in _BLOCKING_FINISH_REASONS:
            raise ProviderInputRejected("response_blocked")
        try:
            text = response.text
        except Exception:
            raise ProviderOutputInvalid(
                "unreadable_response", stage="response", rejection="unreadable_response"
            ) from None
        if text is None or not text.strip():
            raise ProviderOutputInvalid(
                "empty_response", stage="response", rejection="empty_response"
            )
        if finish == types.FinishReason.MAX_TOKENS:
            raise ProviderOutputInvalid(
                "truncated_response", stage="response", rejection="truncated_response"
            )
        return text

    def _parse(self, response: Any) -> ModelExtraction:
        text = self._response_text(response)
        try:
            extraction = ModelExtraction.model_validate_json(_FENCE.sub("", text.strip()))
        except ValidationError as exc:
            # Only the error count is kept. Error details quote the model's output.
            raise ProviderOutputInvalid(f"schema_invalid:{exc.error_count()}") from None
        if extraction.sufficient_input and "amounts" not in extraction.model_fields_set:
            # The schema marks amounts as required. A response that omits it would silently lose
            # every monetary amount, so it is treated as malformed output (retried once).
            raise ProviderOutputInvalid("amounts_omitted")
        return extraction

    async def aclose(self) -> None:
        if self._closed:
            return
        self._closed = True
        await self._client.aio.aclose()


def build_gemini_provider(settings: Settings) -> GeminiProvider:
    """Build the provider from validated settings. Makes no network call."""
    assert settings.gemini_api_key is not None and settings.gemini_model is not None
    prompts = load_prompts(settings.prompt_version)
    complaint_prompts = load_complaint_prompts(settings.complaint_prompt_version)
    client = build_gemini_client(settings.gemini_api_key.get_secret_value())
    return GeminiProvider(
        client,
        model=settings.gemini_model,
        prompts=prompts,
        temperature=settings.gemini_temperature,
        complaint_prompts=complaint_prompts,
    )
