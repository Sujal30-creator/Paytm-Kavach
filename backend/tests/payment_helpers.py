"""Builders for payment tests: constructed analyses, and real mock-provider analyses."""

import asyncio
import json
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

from app.ai.mock.provider import MockProvider, load_fixtures
from app.ai.provider import ImageInput, TextInput
from app.schemas.analysis import AnalysisResult, InputType
from app.schemas.payment import ConfirmationState
from app.services.extraction_postprocess import postprocess
from app.services.payments.context import TrustedConfirmation, build_context

EVAL = Path(__file__).parent / "ai" / "eval"
MAX_MONEY = Decimal("10000000")
FIXTURES = {f.id: f for f in load_fixtures()}


def amount(value, role, *, currency="INR", grounding="grounded"):
    return {"amount": value, "currency": currency, "role": role, "grounding": grounding}


def make_result(
    *,
    amounts=(),
    requested=None,
    grounding=None,
    ambiguity=False,
    intent="payment_request",
    urgency=(),
    requested_currency="INR",
    **extra,
) -> AnalysisResult:
    """A constructed ``AnalysisResult``. ``requested`` is the derived requested amount, if any."""
    return AnalysisResult.model_validate(
        {
            "detected_language": "en",
            "financial_intent": intent,
            "message_category": "utility_bill",
            "requested_amount": (
                None if requested is None else {"amount": requested, "currency": requested_currency}
            ),
            "requested_amount_grounding": grounding,
            "amount_ambiguity": ambiguity,
            "amounts": list(amounts),
            "urgency_indicators": list(urgency),
            "explanation": "Synthetic test analysis.",
            **extra,
        }
    )


def mock_text(fixture_id: str):
    """(result, status, input_type) for a mock text fixture, through the real post-processing."""
    text = FIXTURES[fixture_id].samples[0]
    wire = asyncio.run(MockProvider().analyse_text(TextInput(text, "v1"), timeout_seconds=1))
    result, status = postprocess(
        wire, input_type=InputType.TEXT, source_text=text, max_money_amount=MAX_MONEY
    )
    return result, status, InputType.TEXT


def mock_image(scenario: str):
    """(result, status, input_type) for a committed screenshot scenario, via its SHA-256."""
    manifest = json.loads((EVAL / "images" / "manifest.json").read_text("utf-8"))["images"]
    entry = next(e for e in manifest if e["id"] == scenario)
    image = ImageInput(b"", "image/jpeg", 1, 1, entry["sha256"]["png"], "v1")
    wire = asyncio.run(MockProvider().analyse_image(image, timeout_seconds=1))
    result, status = postprocess(
        wire, input_type=InputType.IMAGE, source_text=None, max_money_amount=MAX_MONEY
    )
    return result, status, InputType.IMAGE


def confirmation(value="1200.00", *, kind=ConfirmationState.CUSTOMER_CONFIRMED, currency="INR"):
    return TrustedConfirmation(
        confirmation_id=uuid4(), kind=kind, amount=Decimal(value), currency=currency
    )


def context_for(analysis, trusted=None):
    result, status, input_type = analysis
    return build_context(result, input_type=input_type, status=status, confirmation=trusted)
