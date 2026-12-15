"""One incident journey over HTTP, normalised so memory and PostgreSQL can be compared."""

import json
import re

from tests.conftest import SESSION_A, SESSION_B, session_headers
from tests.incident_api_helpers import AI, INCIDENTS, PLAN, TEMPLATE, draft_url, facts_body
from tests.payment_journey import Normaliser

REFERENCE = re.compile(r"KVC-DEMO-[A-Z2-7]{8}")
DIGEST = re.compile(r"[0-9a-f]{64}")


async def run_incident_journey(c, clock=None) -> list[tuple[str, int, object]]:
    norm = Normaliser()
    steps: list[tuple[str, int, object]] = []
    a, b = session_headers(SESSION_A), session_headers(SESSION_B)

    def record(label, response):
        text = json.dumps(norm(response.json()))
        text = REFERENCE.sub("<reference>", DIGEST.sub("<digest>", text))
        steps.append((label, response.status_code, json.loads(text)))
        return response.json()

    def tick():
        if clock is not None:
            clock.advance(minutes=1)

    record("plan", await c.post(PLAN, json=facts_body(), headers=a))
    created = record(
        "create",
        await c.post(INCIDENTS, json={**facts_body(), "customer_confirmed": True}, headers=a),
    )
    iid = created["incident_id"]
    url = f"{INCIDENTS}/{iid}"
    record("get", await c.get(url, headers=a))
    tick()
    record("template draft", await c.post(draft_url(iid), json=TEMPLATE, headers=a))
    tick()
    record("hindi ai draft", await c.post(draft_url(iid), json={**AI, "language": "hi"}, headers=a))
    tick()
    record(
        "update facts",
        await c.patch(
            url,
            json={
                "action": "update_facts",
                "customer_confirmed": True,
                "facts": facts_body(reported_amount="5999.00"),
            },
            headers=a,
        ),
    )
    record("get stale", await c.get(url, headers=a))
    tick()
    record("regenerate", await c.post(draft_url(iid), json=TEMPLATE, headers=a))
    tick()
    record("review", await c.patch(url, json={"action": "mark_reviewed"}, headers=a))
    tick()
    record("close", await c.patch(url, json={"action": "close"}, headers=a))
    record("other session", await c.get(url, headers=b))
    record("closed mutation", await c.patch(url, json={"action": "close"}, headers=a))
    record("closed draft", await c.post(draft_url(iid), json=TEMPLATE, headers=a))
    return steps
