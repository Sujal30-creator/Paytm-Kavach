"""Task 12.2: nothing sensitive reaches logs (INFO and DEBUG), and the AI request is minimal."""

import re

import pytest

from tests.ai.fakes import SYNTHETIC_KEY
from tests.conftest import SESSION_A, SESSION_B, session_headers
from tests.incident_api_helpers import (
    AI,
    INCIDENTS,
    PLAN,
    TEMPLATE,
    api,
    build_app,
    create_body,
    create_incident,
    draft_url,
    facts_body,
    gemini_app,
    narrative,
)

A, B = session_headers(SESSION_A), session_headers(SESSION_B)
DESCRIPTION = "SENTINEL-DESC-5521 my OTP 482913, PIN 4455, CVV 913, pay mr.sharma@oksbi 9876543210"
DB_PASSWORD = "SENTINEL-DBPASS-8830"
MODEL_OUTPUT = "SENTINEL-MODEL-OUTPUT-6642"
FORBIDDEN = (
    "SENTINEL-DESC-5521",
    "482913",
    "4455",
    "mr.sharma@oksbi",
    "9876543210",
    SESSION_A,
    SESSION_B,
    DB_PASSWORD,
    SYNTHETIC_KEY,
    MODEL_OUTPUT,
)


def assert_clean(text: str, *extra: str) -> None:
    for value in (*FORBIDDEN, *extra):
        assert value not in text, value


@pytest.mark.parametrize("level", ["INFO", "DEBUG"])
async def test_a_full_mock_journey_logs_no_description_session_draft_or_request_body(
    make_settings, scan_log_text, level
):
    settings = {
        "log_level": level,
        "database_url": f"postgresql+asyncpg://kavach:{DB_PASSWORD}@127.0.0.1:5432/example",
    }
    app = build_app(make_settings, settings=settings)
    async with api(app) as c:
        created = await create_incident(c, description=DESCRIPTION)
        iid = created["incident_id"]
        await c.post(PLAN, json=facts_body(description=DESCRIPTION), headers=A)
        template = (await c.post(draft_url(iid), json=TEMPLATE, headers=A)).json()
        ai = (await c.post(draft_url(iid), json={**AI, "language": "hi"}, headers=A)).json()
        await c.patch(
            f"{INCIDENTS}/{iid}",
            json={
                "action": "update_facts",
                "customer_confirmed": True,
                "facts": facts_body(description=DESCRIPTION, reported_amount="5999.00"),
            },
            headers=A,
        )
        await c.get(f"{INCIDENTS}/{iid}", headers=A)
        await c.get(f"{INCIDENTS}/{iid}", headers=B)  # a 404 path
        await c.post(INCIDENTS, json=create_body(reported_amount="abc"), headers=A)  # a 422 path
        await c.patch(f"{INCIDENTS}/{iid}", json={"action": "close"}, headers=A)
    logged = scan_log_text()
    assert_clean(logged)
    draft_texts = []
    for body in (template, ai):
        d = body["draft"]
        draft_texts += [d["subject"], d["summary"], d["requested_assistance"], d["copy_text"][:80]]
    for text in draft_texts:
        assert text not in logged
    for body_marker in ('"reported_amount"', "customer_confirmed", "4999.00", "499.00", "₹4,999"):
        assert body_marker not in logged, body_marker
    assert "incident.created" in logged  # the safe fields are still there


@pytest.mark.parametrize("level", ["INFO", "DEBUG"])
async def test_gemini_mode_logs_no_key_prompt_or_raw_model_output(
    make_settings, monkeypatch, scan_log_text, level
):
    bad = narrative(summary=f"I am writing to request help. {MODEL_OUTPUT} 4999")
    app, client = gemini_app(make_settings, monkeypatch, bad, bad, narrative())
    app.state.container.settings = app.state.container.settings.model_copy(
        update={"log_level": level}
    )
    async with api(app) as c:
        created = await create_incident(c, description=DESCRIPTION)
        failed = await c.post(draft_url(created["incident_id"]), json=AI, headers=A)
        ok = await c.post(draft_url(created["incident_id"]), json=AI, headers=A)
    assert failed.status_code == 502 and ok.status_code == 200
    logged = scan_log_text()
    assert_clean(logged)
    assert MODEL_OUTPUT not in failed.text and MODEL_OUTPUT not in ok.text
    assert "ai_output_invalid" in logged or "draft_invalid" in logged or "attempt_failed" in logged
    assert len(client.calls) == 3


async def test_the_complaint_prompt_holds_exactly_the_four_approved_labels(
    make_settings, monkeypatch
):
    app, client = gemini_app(make_settings, monkeypatch, narrative())
    async with api(app) as c:
        created = await create_incident(
            c, description=DESCRIPTION, incident_date="2026-12-14", payment_method="card"
        )
        await c.post(draft_url(created["incident_id"]), json=AI, headers=A)
    sent = client.calls[0]["contents"]
    assert len(sent) == 1  # one text part: no image, no second document
    prompt = sent[0]
    labelled = dict(re.findall(r"^([a-z_]+): (.+)$", prompt, flags=re.M))
    assert set(labelled) == {
        "language",
        "incident_category",
        "draft_kind",
        "available_placeholders",
    }
    assert labelled["language"] == "en"
    assert labelled["incident_category"] == "incorrect_amount"
    assert labelled["draft_kind"] == "payment_complaint"
    assert set(re.findall(r"\[\[([a-z_]+)\]\]", labelled["available_placeholders"])) == {
        "reported_amount",
        "intended_amount",
        "difference",
        "incident_date",
        "payment_method",
    }
    for value in (
        "4999",
        "499",
        "2026",
        "card",
        "upi",
        "₹",
        "@",
        created["incident_id"],
        created["demo_reference"],
        SESSION_A,
        "SENTINEL",
        "482913",
    ):
        assert value not in prompt, value
    assert "{{" not in prompt and "http" not in prompt.lower()


async def test_approved_facts_are_inserted_by_the_server_after_the_model_answers(
    make_settings, monkeypatch
):
    app, _ = gemini_app(make_settings, monkeypatch, narrative())
    async with api(app) as c:
        created = await create_incident(c)
        r = await c.post(draft_url(created["incident_id"]), json=AI, headers=A)
    draft = r.json()["draft"]
    assert "[[" not in draft["copy_text"] and "[[" not in draft["discrepancy"]["text"]
    assert "₹499" in draft["discrepancy"]["text"] and "₹4,999" in draft["discrepancy"]["text"]
    assert "₹4,500" in draft["discrepancy"]["text"]
    rows = {row["code"]: row for row in draft["confirmed_details"]}
    assert rows["reported_amount"]["amount"] == "4999.00"
    assert rows["intended_amount"]["amount"] == "499.00"
