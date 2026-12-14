"""A fake async Google Gen AI client for offline tests.

It supports scripted responses and failure sequences, records every call, and tracks lifecycle.
Responses are built from the real SDK types so the provider reads genuine SDK objects.
"""

import json
from collections.abc import Callable
from typing import Any

from google.genai import types

SYNTHETIC_KEY = "AIzaSyFAKEFAKEFAKEFAKEFAKEFAKEFAKE12345"


def extraction_dict(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "sufficient_input": True,
        "detected_language": "en",
        "financial_intent": "payment_request",
        "message_category": "utility_bill",
        "claimed_organisation": None,
        "claimed_recipient_name": None,
        "claimed_recipient_handle": None,
        "payment_purpose": "Electricity bill",
        "amounts": [
            {
                "value": "499",
                "currency": "INR",
                "role": "requested",
                "evidence_text": "bill of Rs. 499",
            }
        ],
        "deadlines": [],
        "urgency_indicators": [],
        "evidence": ["bill of Rs. 499"],
        "observed_facts": ["The message asks for Rs. 499."],
        "inferred_concerns": [],
        "missing_information": ["The message does not say who sent it."],
        "ambiguity_indicators": ["organisation_unclear"],
        "explanation": "The message asks for Rs. 499. This analysis cannot confirm it is genuine.",
        "suggested_next_steps": ["Check the amount in the provider's official app."],
    }
    base.update(overrides)
    return base


def extraction_json(**overrides: Any) -> str:
    return json.dumps(extraction_dict(**overrides))


def text_response(
    text: str | None, *, finish: types.FinishReason = types.FinishReason.STOP
) -> types.GenerateContentResponse:
    content = None if text is None else types.Content(role="model", parts=[types.Part(text=text)])
    return types.GenerateContentResponse(
        candidates=[types.Candidate(content=content, finish_reason=finish)]
    )


def ok_response(**overrides: Any) -> types.GenerateContentResponse:
    return text_response(extraction_json(**overrides))


def blocked_prompt_response(
    reason: types.BlockedReason = types.BlockedReason.SAFETY,
) -> types.GenerateContentResponse:
    return types.GenerateContentResponse(
        prompt_feedback=types.GenerateContentResponsePromptFeedback(block_reason=reason)
    )


def empty_response() -> types.GenerateContentResponse:
    return types.GenerateContentResponse(candidates=[])


class FakeModels:
    def __init__(self, script: list[Any]) -> None:
        self._script = list(script)
        self.calls: list[dict[str, Any]] = []

    async def generate_content(self, *, model: str, contents: Any, config: Any = None) -> Any:
        self.calls.append({"model": model, "contents": contents, "config": config})
        if not self._script:
            raise AssertionError("the fake client ran out of scripted steps")
        step = self._script.pop(0)
        if isinstance(step, BaseException):
            raise step
        if callable(step):
            return await step() if _is_coroutine_function(step) else step()
        return step


def _is_coroutine_function(fn: Callable[..., Any]) -> bool:
    import inspect

    return inspect.iscoroutinefunction(fn)


class FakeAio:
    def __init__(self, script: list[Any]) -> None:
        self.models = FakeModels(script)
        self.close_calls = 0

    async def aclose(self) -> None:
        self.close_calls += 1


class FakeGenAIClient:
    """Stands in for ``google.genai.Client``: only the async surface the provider uses."""

    def __init__(self, *script: Any) -> None:
        self.aio = FakeAio(list(script))

    @property
    def calls(self) -> list[dict[str, Any]]:
        return self.aio.models.calls

    @property
    def closed(self) -> bool:
        return self.aio.close_calls > 0
