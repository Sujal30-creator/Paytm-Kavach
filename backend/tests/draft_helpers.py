"""Builders for complaint-draft tests: the three offline modes and the Milestone 3.3 scenarios."""

import json
from datetime import UTC, datetime

from app.ai.gemini import GeminiProvider
from app.ai.mock.draft_narratives import mock_draft
from app.ai.mock.provider import MockProvider
from app.ai.prompts.loader import load_complaint_prompts, load_prompts
from app.ai.retry import RetryPolicy
from app.schemas.incident import CustomerFacts, Language
from app.services.incident_drafting import (
    build_draft_input,
    generate_ai_draft,
    generate_template_draft,
)
from app.services.incidents.draft import prepare_draft
from app.services.incidents.facts import build_context
from tests.ai.fakes import FakeGenAIClient, text_response

NOW = datetime(2026, 12, 15, 10, 0, tzinfo=UTC)
POLICY = RetryPolicy(total_timeout=45, attempt_timeout=25, max_retries=1, backoff_base=1.0)
EMPTY = build_context(None, None)


async def no_sleep(seconds: float) -> None:
    return None


class FastRuntime:
    """A retry runtime that never waits."""

    def __init__(self):
        import time

        self.monotonic = time.monotonic
        self.sleep = no_sleep
        self.uniform = lambda a, b: 0.0


def template_draft(facts: CustomerFacts, language="en", context=EMPTY):
    return generate_template_draft(facts, context, Language(language), NOW)


async def mock_ai_draft(facts: CustomerFacts, language="en", context=EMPTY):
    return await generate_ai_draft(
        facts,
        context,
        Language(language),
        NOW,
        provider=MockProvider(),
        prompt_version="v1",
        consent_external_ai=False,
        policy=POLICY,
        runtime=FastRuntime(),
    )


def fake_gemini(*script) -> tuple[GeminiProvider, FakeGenAIClient]:
    client = FakeGenAIClient(*script)
    provider = GeminiProvider(
        client,
        model="synthetic-model",
        prompts=load_prompts("v1"),
        complaint_prompts=load_complaint_prompts("v1"),
    )
    return provider, client


def valid_reply(facts: CustomerFacts, language="en", context=EMPTY):
    """A Gemini reply that equals what the mock would write for these facts."""
    basis = prepare_draft(facts, context, Language(language))
    narrative = mock_draft(build_draft_input(basis, "v1"))
    return text_response(json.dumps(narrative.model_dump()))


async def gemini_ai_draft(facts, *script, language="en", context=EMPTY):
    provider, client = fake_gemini(*(script or (valid_reply(facts, language, context),)))
    draft = await generate_ai_draft(
        facts,
        context,
        Language(language),
        NOW,
        provider=provider,
        prompt_version="v1",
        consent_external_ai=True,
        policy=POLICY,
        runtime=FastRuntime(),
    )
    return draft, client


# ---- synthetic facts --------------------------------------------------------------------------


def incorrect_amount(**kw) -> CustomerFacts:
    base = {
        "primary_category": "incorrect_amount",
        "payment_status": "made_by_customer",
        "sensitive_info_shared": "no",
        "reported_amount": "4999",
        "intended_amount": "499",
        "payment_method": "upi",
        "incident_date": "2026-12-14",
        "reported_problems": ["wrong_amount"],
    }
    base.update(kw)
    return CustomerFacts(**base)


def wrong_recipient(**kw) -> CustomerFacts:
    base = {
        "payment_status": "made_by_customer",
        "sensitive_info_shared": "no",
        "reported_amount": "2500",
        "payment_method": "upi",
        "reported_problems": ["wrong_recipient"],
    }
    base.update(kw)
    return CustomerFacts(**base)


def suspicious_unpaid(**kw) -> CustomerFacts:
    base = {
        "payment_status": "not_made",
        "sensitive_info_shared": "no",
        "reported_problems": ["suspicious_request"],
    }
    base.update(kw)
    return CustomerFacts(**base)


def unrecognised(**kw) -> CustomerFacts:
    base = {
        "payment_status": "made_without_customer_authorisation",
        "sensitive_info_shared": "no",
        "reported_amount": "1200",
        "payment_method": "upi",
        "reported_problems": ["unrecognised_transaction"],
    }
    base.update(kw)
    return CustomerFacts(**base)


def sensitive_shared(**kw) -> CustomerFacts:
    base = {
        "payment_status": "not_made",
        "sensitive_info_shared": "yes",
        "shared_info_types": ["otp", "card_details"],
    }
    base.update(kw)
    return CustomerFacts(**base)


def sparse(**kw) -> CustomerFacts:
    base = {"payment_status": "made_by_customer", "sensitive_info_shared": "no"}
    base.update(kw)
    return CustomerFacts(**base)
