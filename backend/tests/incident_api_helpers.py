"""Helpers for the Phase 3 incident API tests (mock AI and memory storage by default)."""

import json
from datetime import UTC, datetime, timedelta
from typing import Any

from app.ai.mock.provider import MockProvider
from app.ai.retry import RetryRuntime
from app.main import create_app
from tests.ai.fakes import SYNTHETIC_KEY, FakeGenAIClient, text_response
from tests.conftest import SESSION_A, make_client, session_headers
from tests.payment_helpers import FIXTURES

T0 = datetime(2026, 12, 15, 10, 0, tzinfo=UTC)
PLAN = "/api/v1/protection/plan"
INCIDENTS = "/api/v1/incidents"
TEXT = "/api/v1/analysis/text"
ASSESS = "/api/v1/payments/assess"
SENTINEL = "SENTINEL-DESCRIPTION-7731"


class Clock:
    def __init__(self, now: datetime = T0) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kwargs) -> None:
        self.now += timedelta(**kwargs)


class CountingProvider(MockProvider):
    """A mock provider that records every call, so tests can prove when AI is (not) used."""

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self.analysis_calls = 0
        self.draft_inputs: list[Any] = []

    async def analyse_text(self, *args, **kwargs):
        self.analysis_calls += 1
        return await super().analyse_text(*args, **kwargs)

    async def draft_complaint(self, input, *, timeout_seconds):
        self.draft_inputs.append(input)
        return await super().draft_complaint(input, timeout_seconds=timeout_seconds)

    @property
    def draft_calls(self) -> int:
        return len(self.draft_inputs)


def build_app(make_settings, *, provider=None, clock=None, settings=None, **kwargs):
    return create_app(
        make_settings(**(settings or {})),
        provider=provider or CountingProvider(),
        clock=clock or Clock(),
        **kwargs,
    )


def gemini_app(make_settings, monkeypatch, *script, clock=None, **kwargs):
    """Gemini mode with a fake SDK client (no network). Retries never sleep."""
    client = FakeGenAIClient(*script)
    monkeypatch.setattr("app.ai.gemini.build_gemini_client", lambda *a, **k: client)
    settings = make_settings(
        ai_provider="gemini", gemini_api_key=SYNTHETIC_KEY, gemini_model="synthetic-model"
    )
    app = create_app(settings, clock=clock or Clock(), **kwargs)

    async def instant_sleep(seconds: float) -> None:
        return None

    app.state.container.retry_runtime = RetryRuntime(sleep=instant_sleep, uniform=lambda a, b: a)
    return app, client


def narrative(**overrides) -> Any:
    base = {
        "summary": "I am writing to request a review of a payment with an incorrect amount.",
        "discrepancy_description": (
            "I intended an amount of [[intended_amount]], but the amount in my report is "
            "[[reported_amount]], a difference of [[difference]]."
        ),
        "requested_assistance": "Please review this payment and advise what steps are available.",
    }
    base.update(overrides)
    return text_response(json.dumps(base))


def api(app):
    return make_client(app)


def facts_body(**overrides) -> dict[str, Any]:
    """A customer-confirmed incorrect-amount incident (paid 4999, meant 499)."""
    body: dict[str, Any] = {
        "primary_category": "incorrect_amount",
        "payment_status": "made_by_customer",
        "sensitive_info_shared": "no",
        "reported_amount": "4999.00",
        "intended_amount": "499.00",
        "payment_method": "upi",
        "incident_date": "2026-12-14",
        "reported_problems": ["wrong_amount"],
        "language": "en",
    }
    body.update(overrides)
    return body


def create_body(**overrides) -> dict[str, Any]:
    body = facts_body()
    body["customer_confirmed"] = True
    body.update(overrides)
    return {k: v for k, v in body.items() if v is not None}


async def create_incident(client, headers=None, **overrides) -> dict[str, Any]:
    response = await client.post(
        INCIDENTS, json=create_body(**overrides), headers=headers or session_headers(SESSION_A)
    )
    assert response.status_code == 201, response.text
    return response.json()


async def analysis_and_assessment(client, headers=None, amount="4999.00"):
    """The electricity INR 499 fixture and an INR 4999 assessment against the synthetic merchant."""
    headers = headers or session_headers(SESSION_A)
    text = FIXTURES["pay_electricity_499_pending"].samples[0]
    analysis = (await client.post(TEXT, json={"text": text}, headers=headers)).json()
    assessed = (
        await client.post(
            ASSESS,
            json={
                "analysis_id": analysis["analysis_id"],
                "proposed_payment": {
                    "amount": amount,
                    "currency": "INR",
                    "recipient": {"merchant_id": "mch_sunrise_power"},
                },
            },
            headers=headers,
        )
    ).json()
    return analysis["analysis_id"], assessed["assessment_id"]


def draft_url(incident_id: str) -> str:
    return f"{INCIDENTS}/{incident_id}/draft"


TEMPLATE = {"mode": "template", "language": "en"}
AI = {"mode": "ai", "language": "en", "consent_external_ai": True}
