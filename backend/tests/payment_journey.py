"""A complete customer journey over HTTP, normalised so two backends can be compared."""

import re

from tests.conftest import SESSION_A, SESSION_B, session_headers
from tests.image_helpers import fixture_bytes
from tests.payment_helpers import FIXTURES

UUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
TIME_RE = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|\+00:00)")


class Normaliser:
    """Replaces identifiers by their order of first appearance, and times and request ids."""

    def __init__(self) -> None:
        self.ids: dict[str, str] = {}

    def __call__(self, value):
        if isinstance(value, dict):
            return {k: ("<request-id>" if k == "request_id" else self(v)) for k, v in value.items()}
        if isinstance(value, list):
            return [self(v) for v in value]
        if isinstance(value, str):
            value = TIME_RE.sub("<time>", value)
            return UUID_RE.sub(
                lambda m: self.ids.setdefault(m.group(), f"<id{len(self.ids)}>"), value
            )
        return value


async def run_journey(api) -> list[tuple[str, int, object]]:
    norm = Normaliser()
    steps: list[tuple[str, int, object]] = []

    def record(label, response):
        steps.append((label, response.status_code, norm(response.json())))
        return response.json()

    def payment(analysis_id, amount, merchant=None, **extra):
        body = {
            "analysis_id": analysis_id,
            "proposed_payment": {"amount": amount, "currency": "INR"},
        }
        if merchant:
            body["proposed_payment"]["recipient"] = {"merchant_id": merchant}
        return {**body, **extra}

    headers = session_headers(SESSION_A)
    record("merchants", await api.get("/api/v1/demo/merchants"))

    text = FIXTURES["pay_electricity_499_pending"].samples[0]
    created = (await api.post("/api/v1/analysis/text", json={"text": text}, headers=headers)).json()
    text_id = created["analysis_id"]
    assessed = record(
        "text overpayment",
        await api.post(
            "/api/v1/payments/assess",
            json=payment(text_id, "4999.00", "mch_sunrise_power"),
            headers=headers,
        ),
    )
    record(
        "text overpayment (saved)",
        await api.get(f"/api/v1/payments/assessments/{assessed['assessment_id']}", headers=headers),
    )
    record(
        "text other session",
        await api.get(
            f"/api/v1/payments/assessments/{assessed['assessment_id']}",
            headers=session_headers(SESSION_B),
        ),
    )

    image = (
        await api.post(
            "/api/v1/analysis/image",
            files={
                "file": (
                    "a.png",
                    fixture_bytes("hi_electricity_1200.png"),
                    "image/png",
                )
            },
            headers=headers,
        )
    ).json()
    image_id = image["analysis_id"]
    confirm_url = f"/api/v1/analysis/{image_id}/confirm"
    pay = lambda amount, **extra: payment(image_id, amount, "mch_ujala_vidyut", **extra)  # noqa: E731
    record(
        "image before confirmation",
        await api.post("/api/v1/payments/assess", json=pay("12000.00"), headers=headers),
    )
    record(
        "invalid candidate",
        await api.post(
            confirm_url, json={"action": "confirm", "candidate_id": "c9"}, headers=headers
        ),
    )
    first = record(
        "confirm c1",
        await api.post(
            confirm_url, json={"action": "confirm", "candidate_id": "c1"}, headers=headers
        ),
    )
    record(
        "confirm c1 again",
        await api.post(
            confirm_url, json={"action": "confirm", "candidate_id": "c1"}, headers=headers
        ),
    )
    pinned = record(
        "image after confirmation",
        await api.post(
            "/api/v1/payments/assess",
            json=pay("12000.00", confirmation_id=first["confirmation_id"], language="hi"),
            headers=headers,
        ),
    )
    record(
        "correct to 12000",
        await api.post(
            confirm_url,
            json={"action": "correct", "amount": "12000.00", "currency": "INR"},
            headers=headers,
        ),
    )
    record(
        "significant correction",
        await api.post("/api/v1/payments/assess", json=pay("12000.00"), headers=headers),
    )
    record(
        "stale pin",
        await api.post(
            "/api/v1/payments/assess",
            json=pay("12000.00", confirmation_id=first["confirmation_id"]),
            headers=headers,
        ),
    )
    record(
        "historical assessment after correction",
        await api.get(f"/api/v1/payments/assessments/{pinned['assessment_id']}", headers=headers),
    )
    record(
        "other session confirm",
        await api.post(
            confirm_url,
            json={"action": "confirm", "candidate_id": "c1"},
            headers=session_headers(SESSION_B),
        ),
    )

    ambiguous = (
        await api.post(
            "/api/v1/analysis/text",
            json={"text": FIXTURES["multiple_amounts_ambiguous"].samples[0]},
            headers=headers,
        )
    ).json()["analysis_id"]
    record(
        "competing amounts",
        await api.post(
            "/api/v1/payments/assess", json=payment(ambiguous, "500.00"), headers=headers
        ),
    )
    record(
        "choose c2",
        await api.post(
            f"/api/v1/analysis/{ambiguous}/confirm",
            json={"action": "confirm", "candidate_id": "c2"},
            headers=headers,
        ),
    )
    record(
        "competing amounts resolved",
        await api.post(
            "/api/v1/payments/assess", json=payment(ambiguous, "1000.00"), headers=headers
        ),
    )

    done = (
        await api.post(
            "/api/v1/analysis/text",
            json={"text": FIXTURES["pay_confirmation_water"].samples[0]},
            headers=headers,
        )
    ).json()["analysis_id"]
    record(
        "completed payment",
        await api.post(
            "/api/v1/payments/assess",
            json=payment(done, "1250.00", "mch_greenfield_water"),
            headers=headers,
        ),
    )
    record(
        "missing recipient",
        await api.post("/api/v1/payments/assess", json=payment(text_id, "499.00"), headers=headers),
    )
    return steps
