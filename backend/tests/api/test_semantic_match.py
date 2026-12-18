"""API tests for Feature 3 — Semantic Scam Pattern Intelligence endpoints."""

import pytest

from app.ai.mock.provider import load_fixtures
from app.main import create_app
from tests.conftest import make_client, session_headers

SEMANTIC_URL = "/api/v1/analysis/semantic-match"
ANALYSIS_URL = "/api/v1/analysis/text"


@pytest.fixture
async def api(make_settings):
    app = create_app(make_settings())
    async with make_client(app) as client:
        yield client


async def test_semantic_match_requires_session_header(api):
    response = await api.post(SEMANTIC_URL, json={"text": "hello"})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_session"


async def test_semantic_match_identifies_pdf_hinglish_kyc_paraphrase(api):
    response = await api.post(
        SEMANTIC_URL,
        json={"text": "Aapka account suspend hone wala hai. Verification abhi complete karein."},
        headers=session_headers(),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["meta"]["ai_used"] is False
    assert body["meta"]["verification_performed"] is False
    assert body["scam_analysis"] is not None
    assert len(body["semantic_patterns"]) >= 1
    top = body["semantic_patterns"][0]
    assert top["pattern_id"] == "fake_kyc_verification"
    assert top["pattern_title"] == "Fake KYC verification"
    assert top["match_strength"] == "high"
    assert len(top["common_characteristics"]) >= 2
    assert "bank's official channels" in top["guidance"]


async def test_semantic_match_returns_empty_for_benign_bill_and_rejects_blank(api):
    headers = session_headers()
    benign = await api.post(
        SEMANTIC_URL,
        json={
            "text": (
                "Your electricity bill of INR 499 is due on 20 December. "
                "Pay through the official app."
            )
        },
        headers=headers,
    )
    assert benign.status_code == 200
    assert benign.json()["semantic_patterns"] == []

    blank = await api.post(SEMANTIC_URL, json={"text": "   "}, headers=headers)
    assert blank.status_code == 422


async def test_text_analysis_endpoint_includes_semantic_patterns(api):
    sample = next(f.samples[0] for f in load_fixtures() if f.id == "urgent_electricity_bill_499")
    response = await api.post(
        ANALYSIS_URL,
        json={"text": sample},
        headers=session_headers(),
    )
    assert response.status_code == 201
    patterns = response.json()["result"]["semantic_patterns"]
    assert any(p["pattern_id"] == "electricity_disconnection_scare" for p in patterns)
