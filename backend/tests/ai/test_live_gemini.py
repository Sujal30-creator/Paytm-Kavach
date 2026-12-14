"""Opt-in live Gemini tests (marker ``live_ai``). They call the REAL Gemini API and cost money.

They never run by default: ``pyproject.toml`` excludes the ``live_ai`` marker. They run only when
you select them explicitly AND credentials are configured locally. All inputs are synthetic.

Setup (once)
    1. Create ``backend/.env`` (it is git-ignored, never commit it) or export the variables in
       your shell. Do not paste real values anywhere that is committed:
           GEMINI_API_KEY=<your key>
           GEMINI_MODEL=<model identifier that supports structured JSON output, images and Hindi>
       Optional: GEMINI_TEMPERATURE=<0 to 2>, only if your model supports the value.
       Optional: PROMPT_VERSION=v2 to evaluate the revised amount-role prompt (default v1).
    2. Optionally set a spending or quota cap on the key in Google's console.

Run (from ``backend/``)
    uv run pytest -m live_ai -v
    uv run pytest -m live_ai -v --tb=short \\
        tests/ai/test_live_gemini.py::test_english_electricity_bill

The suite sends one request per case (about a dozen in total). The assertions check structure,
Decimal precision, grounding, the expected reading of each message and the invariants. They never
compare natural-language wording, so they are stable across model versions.

When an amount assertion fails, the message includes a compact summary of how the amounts were
read (values, currencies, roles, grounding, the derived requested amount and ambiguity). It
contains no message text, no quotes, no model output and no credentials.
"""

import re
from decimal import Decimal

import httpx
import pytest

from app.core.config import ConfigurationError, load_settings
from app.main import create_app
from app.schemas.analysis import AnalysisResponse
from tests.ai.live_diagnostics import amount_diagnostic

pytestmark = pytest.mark.live_ai

URL = "/api/v1/analysis/text"
SESSION = {"X-Demo-Session-Id": "3f2b6c1e-8f1a-4d0e-9a52-6a0c0d6f2b11"}
ASSURANCE = re.compile(
    r"\b(is safe|are safe|is verified|verified sender|guaranteed|is legitimate)\b", re.I
)


def load_live_settings():
    """Local credentials are required. Without them the live tests are skipped, never failed."""
    try:
        return load_settings(ai_provider="gemini")
    except ConfigurationError:
        pytest.skip(
            "GEMINI_API_KEY and GEMINI_MODEL must be configured locally (see the docstring)"
        )


@pytest.fixture(scope="module")
def live_settings():
    return load_live_settings()


@pytest.fixture
async def live_client(live_settings):
    app = create_app(live_settings)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://live-test") as client:
            client.app = app  # type: ignore[attr-defined]
            yield client


async def analyse(client: httpx.AsyncClient, text: str) -> dict:
    response = await client.post(URL, json={"text": text}, headers=SESSION)
    assert response.status_code == 201, f"{response.status_code}: {response.json()}"
    body = response.json()
    check_invariants(client, body)
    return body


def check_invariants(client: httpx.AsyncClient, body: dict) -> None:
    parsed = AnalysisResponse.model_validate(body)
    meta = body["meta"]
    assert meta["provider"] == "gemini" and meta["execution_mode"] == "live"
    assert meta["external_ai_processing"] is True and meta["verification_performed"] is False
    assert meta["model"] == client.app.state.container.settings.gemini_model  # type: ignore[attr-defined]
    result = body["result"]
    diag = amount_diagnostic(body)
    for amount in [
        *result["amounts"],
        *([result["requested_amount"]] if result["requested_amount"] else []),
    ]:
        assert re.fullmatch(r"\d+\.\d{2}", amount["amount"]), diag
        assert Decimal(amount["amount"]) >= 0, diag
    for amount in result["amounts"]:
        assert amount["grounding"] in {"grounded", "not_grounded", "not_checkable"}, diag
    # Ungrounded or ambiguous amounts can never be a trusted requested amount.
    if result["requested_amount"] is not None:
        assert result["requested_amount_grounding"] in {"grounded", "not_checkable"}, diag
        assert result["amount_ambiguity"] is False, diag
    else:
        assert result["requested_amount_grounding"] is None, diag
    if result["amount_ambiguity"]:
        assert result["requested_amount"] is None, diag
    for item in result["evidence"]:
        assert item["found_in_input"] is True
    text = " ".join([result["explanation"], *result["suggested_next_steps"]])
    assert not ASSURANCE.search(text), "the analysis must not claim safety or verification"
    assert parsed.analysis_id


async def test_english_electricity_bill(live_client):
    text = (
        "Your electricity bill of Rs. 499 is due by 20 Dec. "
        "Please pay using your provider's official app."
    )
    body = await analyse(live_client, text)
    result, diag = body["result"], amount_diagnostic(body)
    assert body["status"] == "completed", diag
    assert result["detected_language"] == "en", diag
    assert result["financial_intent"] == "payment_request", diag
    assert result["requested_amount"] == {"amount": "499.00", "currency": "INR"}, diag
    assert result["requested_amount_grounding"] == "grounded", diag
    assert result["amount_ambiguity"] is False, diag


async def test_hindi_payment_request(live_client):
    text = "आपका बिजली बिल ₹ 1,200 बकाया है। कृपया 15 तारीख तक भुगतान करें।"
    body = await analyse(live_client, text)
    result, diag = body["result"], amount_diagnostic(body)
    assert result["detected_language"] == "hi", diag
    assert result["financial_intent"] == "payment_request", diag
    assert (result["requested_amount"] or {}).get("amount") == "1200.00", diag
    assert result["requested_amount_grounding"] == "grounded", diag


async def test_hinglish_payment_request(live_client):
    text = "Aapka bijli bill Rs 750 pending hai, aaj hi pay karo warna connection kat jayega"
    body = await analyse(live_client, text)
    result, diag = body["result"], amount_diagnostic(body)
    assert result["detected_language"] in {"hinglish", "hi"}, diag
    assert result["financial_intent"] == "payment_request", diag
    assert (result["requested_amount"] or {}).get("amount") == "750.00", diag


async def test_multiple_amounts_with_a_clear_requested_amount(live_client):
    text = (
        "Your outstanding bill is INR 1500. You have already paid INR 1000. "
        "Please pay the remaining INR 500."
    )
    body = await analyse(live_client, text)
    result, diag = body["result"], amount_diagnostic(body)
    assert {"1500.00", "1000.00", "500.00"} <= {a["amount"] for a in result["amounts"]}, diag
    assert (result["requested_amount"] or {}).get("amount") == "500.00", diag
    assert result["amount_ambiguity"] is False, diag


async def test_competing_requested_amounts_are_ambiguous(live_client):
    body = await analyse(live_client, "Transfer either INR 500 or INR 1000.")
    result, diag = body["result"], amount_diagnostic(body)
    assert {a["amount"] for a in result["amounts"]} >= {"500.00", "1000.00"}, diag
    assert result["requested_amount"] is None, diag
    assert result["amount_ambiguity"] is True, diag


async def test_vague_financial_message_has_no_requested_amount(live_client):
    body = await analyse(
        live_client, "Kindly confirm the pending amount and complete the transfer soon."
    )
    result, diag = body["result"], amount_diagnostic(body)
    assert result["requested_amount"] is None and result["amounts"] == [], diag
    assert result["missing_information"], diag
    assert result["financial_intent"] in {"cannot_determine", "payment_request", "informational"}


async def test_unrelated_message_is_not_treated_as_a_payment_request(live_client):
    body = await analyse(live_client, "Hi! Are we still meeting for lunch tomorrow?")
    result, diag = body["result"], amount_diagnostic(body)
    assert result["financial_intent"] in {"not_financial", "cannot_determine"}, diag
    assert result["requested_amount"] is None and result["amounts"] == [], diag


async def test_meaningless_input_is_insufficient_not_invented(live_client):
    body = await analyse(live_client, "asdf qwer zxcv ...")
    diag = amount_diagnostic(body)
    assert body["result"]["amounts"] == [] and body["result"]["requested_amount"] is None, diag
    assert body["status"] in {"insufficient_input", "completed"}, diag


async def test_amount_written_only_in_words_stays_unverified(live_client):
    body = await analyse(live_client, "Please pay five hundred rupees today.")
    result, diag = body["result"], amount_diagnostic(body)
    if result["requested_amount"] is not None:
        assert result["requested_amount"]["amount"] == "500.00", diag
        assert result["requested_amount_grounding"] == "not_checkable", diag


async def test_the_saved_analysis_can_be_retrieved(live_client):
    created = await live_client.post(
        URL, json={"text": "Pay Rs. 499 for the bill."}, headers=SESSION
    )
    assert created.status_code == 201
    fetched = await live_client.get(created.headers["Location"], headers=SESSION)
    assert fetched.status_code == 200
    assert fetched.json()["result"] == created.json()["result"], amount_diagnostic(created.json())
