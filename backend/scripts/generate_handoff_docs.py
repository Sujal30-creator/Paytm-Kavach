"""Generate the mock fixture catalogue and the frontend example JSON files.

Usage (from ``backend/``):

    # Catalogue from the mock provider and post-processing, no server needed:
    uv run python scripts/generate_handoff_docs.py --catalogue

    # Catalogue and example files from a RUNNING mock backend:
    uv run python scripts/generate_handoff_docs.py --base-url http://127.0.0.1:8000
    # Only the Phase 2 payment examples (docs/examples/payments/) from a RUNNING mock backend:
    uv run python scripts/generate_handoff_docs.py --base-url http://127.0.0.1:8000 --payments
    # Only the Phase 3 incident API captures (docs/examples/incidents/api/) from a RUNNING mock
    # backend (AI_PROVIDER=mock, PERSISTENCE_MODE=memory):
    uv run python scripts/generate_handoff_docs.py --base-url http://127.0.0.1:8000 --incidents

Everything is synthetic. The script only talks to the URL it is given.
"""

import argparse
import asyncio
import hashlib
import json
import re
import sys
import uuid
from decimal import Decimal
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND = REPO_ROOT / "backend"
DOCS = REPO_ROOT / "docs"
sys.path.insert(0, str(BACKEND))

from app.ai.mock.provider import MockProvider, load_fixtures  # noqa: E402
from app.ai.provider import ImageInput, TextInput  # noqa: E402
from app.core.errors import ERROR_SPECS  # noqa: E402
from app.schemas.analysis import InputType  # noqa: E402
from app.services.extraction_postprocess import postprocess  # noqa: E402
from app.services.text_input import normalise_text  # noqa: E402

SESSION_HEADER = "X-Demo-Session-Id"
CATALOGUE_PATH = DOCS / "mock-fixture-catalogue.md"
IMAGES_DIR = BACKEND / "tests" / "ai" / "eval" / "images"
IMAGE_MANIFEST = IMAGES_DIR / "manifest.json"
EXAMPLES = DOCS / "examples"


def analyse_in_process(text: str) -> tuple[str, dict]:
    normalised = normalise_text(text)
    wire = asyncio.run(MockProvider().analyse_text(TextInput(normalised, "v1"), timeout_seconds=5))
    result, status = postprocess(
        wire,
        input_type=InputType.TEXT,
        source_text=normalised,
        max_money_amount=Decimal("10000000"),
    )
    return status.value, json.loads(result.model_dump_json())


def load_image_manifest() -> list[dict]:
    return json.loads(IMAGE_MANIFEST.read_text(encoding="utf-8"))["images"]


def analyse_image_in_process(path: Path) -> tuple[str, dict]:
    """Run the mock provider and post-processing on a committed screenshot (no HTTP)."""
    image = ImageInput(b"", "image/jpeg", 1, 1, hashlib.sha256(path.read_bytes()).hexdigest(), "v1")
    wire = asyncio.run(MockProvider().analyse_image(image, timeout_seconds=5))
    result, status = postprocess(
        wire,
        input_type=InputType.IMAGE,
        source_text=None,
        max_money_amount=Decimal("10000000"),
    )
    return status.value, json.loads(result.model_dump_json())


def render_image_section() -> list[str]:
    out = [
        "## Screenshot fixtures",
        "",
        "`POST /api/v1/analysis/image` in mock mode matches an upload by the **SHA-256 digest",
        "of the uploaded file bytes** (never by file name). Each screenshot below exists as a",
        "lossless PNG and as a JPEG (quality 90) with the same pixels. Both files are registered.",
        "Any other image gets the `unmatched` result (HTTP 201, `status = insufficient_input`, no",
        "amounts). All screenshots are synthetic (fictional organisations). Every amount read from",
        "an image has grounding `not_checkable`, and `requested_amount_grounding` is",
        "`not_checkable` whenever a requested amount exists. Files live under",
        "`backend/tests/ai/eval/images/`. Regenerate them with",
        "`uv run python scripts/generate_screenshot_fixtures.py` (needs Google Chrome).",
        "",
        "| Fixture id | File (relative to repo root) | Scenario | Requested amount | Roles |"
        " Ambiguity | Status | Grounding |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for entry in load_image_manifest():
        status, result = analyse_image_in_process(IMAGES_DIR / entry["files"]["png"])
        roles = ", ".join(f"{a['amount']} {a['role']}" for a in result["amounts"]) or "none"
        base = "backend/tests/ai/eval/images/"
        files = f"`{base}{entry['files']['png']}`<br>`{base}{entry['files']['jpeg_q90']}`"
        out.append(
            f"| `{entry['fixture_id']}` | {files} | {entry['scenario']} | "
            f"{money(result['requested_amount'])} | {roles} | "
            f"`{str(result['amount_ambiguity']).lower()}` | `{status}` | "
            f"{code_or_null(result['requested_amount_grounding'])} |"
        )
    return out + [""]


def money(value: dict | None) -> str:
    return (
        "null"
        if value is None
        else f"{value['amount']} {value['currency'] or '(currency unknown)'}"
    )


def code_or_null(value: str | None) -> str:
    return "null" if value is None else f"`{value}`"


def indicators_line(result: dict) -> str:
    return ", ".join(f"`{i}`" for i in result["ambiguity_indicators"]) or "none"


def amounts_line(result: dict) -> str:
    if not result["amounts"]:
        return "none"
    return "; ".join(f"{a['amount']} {a['role']} ({a['grounding']})" for a in result["amounts"])


def render_catalogue(rows: list[tuple[object, str, dict]]) -> str:
    out = [
        "# Mock fixture catalogue",
        "",
        "Mock mode (`AI_PROVIDER=mock`) is deterministic and offline. It recognises only the exact",
        "messages listed here. Nothing is sent to any AI service. All data is synthetic.",
        "",
        "## How a message is matched",
        "",
        "1. The submitted text is normalised (Unicode NFC, control characters removed, runs of",
        "   spaces collapsed, trimmed).",
        "2. A match key is built from it: case-folded with whitespace collapsed.",
        "3. The key is compared for **exact equality** with the registered messages below. Letter",
        "   case and spacing do not matter. Any other difference does.",
        "4. There is no keyword or fuzzy matching. A message that is not listed gets the",
        "   `unmatched` result.",
        "",
        "Identical input always gives identical extracted content. Only `analysis_id`,",
        "`created_at`, `expires_at` and `meta.request_id` change between requests.",
        'Every mock response carries `meta.provider = "mock"`, `meta.execution_mode = "mock"` and',
        "`meta.external_ai_processing = false`.",
        "",
        "## Unmatched input",
        "",
        'Any text that is not listed below returns HTTP 201 with `status = "insufficient_input"`,',
        '`financial_intent = "cannot_determine"`, no amounts, and an explanation that says mock',
        "mode only recognises the documented samples. This is a normal successful response, not an",
        "error. Unmatched screenshots behave the same way (see the screenshot section below).",
        "",
        "## Fixtures",
        "",
    ]
    for fixture, status, result in rows:
        fid = fixture.id
        grounding = code_or_null(result["requested_amount_grounding"])
        out += [f"### `{fid}`", "", fixture.description, ""]
        if fixture.samples:
            for sample in fixture.samples:
                out += ["Message (copy exactly):", "", "```text", sample, "```", ""]
        else:
            out += ["Message: any input that is not listed in this catalogue.", ""]
        out += [
            "Expected result:",
            "",
            "| Field | Value |",
            "|---|---|",
            f"| `status` | `{status}` |",
            f"| `result.detected_language` | `{result['detected_language']}` |",
            f"| `result.financial_intent` | `{result['financial_intent']}` |",
            f"| `result.message_category` | `{result['message_category']}` |",
            f"| `result.requested_amount` | {money(result['requested_amount'])} |",
            f"| `result.requested_amount_grounding` | {grounding} |",
            f"| `result.amount_ambiguity` | `{str(result['amount_ambiguity']).lower()}` |",
            f"| `result.amounts` | {amounts_line(result)} |",
            f"| `result.ambiguity_indicators` | {indicators_line(result)} |",
            f"| `result.missing_information` | {len(result['missing_information'])} item(s) |",
            "",
        ]
    out += render_image_section()
    return "\n".join(out).rstrip() + "\n"


def write_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def catalogue_rows_in_process() -> list[tuple[object, str, dict]]:
    rows = []
    for fixture in load_fixtures():
        if fixture.image_sha256:
            continue
        sample = fixture.samples[0] if fixture.samples else "an unregistered message"
        status, result = analyse_in_process(sample)
        rows.append((fixture, status, result))
    return rows


def run_http(base_url: str) -> list[tuple[object, str, dict]]:
    import httpx

    session = str(uuid.uuid4())
    headers = {SESSION_HEADER: session}
    rows: list[tuple[object, str, dict]] = []
    with httpx.Client(base_url=base_url, timeout=10) as client:
        write_json(EXAMPLES / "health.json", client.get("/health").json())
        write_json(EXAMPLES / "readiness.json", client.get("/api/v1/health/ready").json())
        for fixture in load_fixtures():
            if fixture.image_sha256:
                continue
            sample = fixture.samples[0] if fixture.samples else "an unregistered message"
            response = client.post("/api/v1/analysis/text", json={"text": sample}, headers=headers)
            assert response.status_code == 201, response.text
            body = response.json()
            location = response.headers["Location"]
            fetched = client.get(location, headers=headers)
            assert fetched.status_code == 200 and fetched.json()["result"] == body["result"]
            write_json(EXAMPLES / "analysis" / f"{fixture.id}.json", body)
            rows.append((fixture, body["status"], body["result"]))
        for entry in load_image_manifest():
            data = (IMAGES_DIR / entry["files"]["png"]).read_bytes()
            files = {"file": (entry["files"]["png"], data, "image/png")}
            response = client.post("/api/v1/analysis/image", files=files, headers=headers)
            assert response.status_code == 201, response.text
            body = response.json()
            fetched = client.get(response.headers["Location"], headers=headers)
            assert fetched.status_code == 200 and fetched.json()["result"] == body["result"]
            other = client.get(
                response.headers["Location"], headers={SESSION_HEADER: str(uuid.uuid4())}
            )
            assert other.status_code == 404
            write_json(EXAMPLES / "analysis" / f"{entry['fixture_id']}.json", body)
        write_json(
            EXAMPLES / "analysis" / "request.json", {"text": "<one of the catalogue messages>"}
        )

        errors = EXAMPLES / "errors"
        first_png = (IMAGES_DIR / load_image_manifest()[0]["files"]["png"]).read_bytes()
        truncated_png = first_png[:200]
        cases = {
            "validation_error": client.post(
                "/api/v1/analysis/text", json={"text": "   "}, headers=headers
            ),
            "invalid_session": client.post("/api/v1/analysis/text", json={"text": "hello"}),
            "analysis_not_found": client.get(f"/api/v1/analysis/{uuid.uuid4()}", headers=headers),
            "payload_too_large": client.post(
                "/api/v1/analysis/text",
                content=b"x" * 200_000,
                headers={**headers, "Content-Type": "application/json"},
            ),
            "unsupported_media_type": client.post(
                "/api/v1/analysis/image",
                files={"file": ("note.png", b"not an image", "image/png")},
                headers=headers,
            ),
            "invalid_image": client.post(
                "/api/v1/analysis/image",
                files={"file": ("cut.png", truncated_png, "image/png")},
                headers=headers,
            ),
            "not_found": client.get("/api/v1/unknown-route"),
            "method_not_allowed": client.delete("/api/v1/health/ready"),
        }
        for code, response in cases.items():
            assert response.json()["error"]["code"] == code, (code, response.text)
            write_json(errors / f"{code}.json", response.json())
        # Failures that the mock backend cannot produce on purpose are written from the code
        # registry. They are illustrative and use the same envelope.
        illustrative = errors / "illustrative"
        produced = set(cases)
        for code, spec in ERROR_SPECS.items():
            if code in produced:
                continue
            write_json(
                illustrative / f"{code}.json",
                {
                    "error": {
                        "code": code,
                        "message": spec.message,
                        "details": None,
                        "request_id": "0123456789abcdef",
                    }
                },
            )
    return rows


# ---- Phase 2 payment examples -------------------------------------------------------------------
PAYMENT_EXAMPLES = EXAMPLES / "payments"
SESSION_A = "3f2b6c1e-8f1a-4d0e-9a52-6a0c0d6f2b11"  # synthetic demo sessions
SESSION_B = "9c1d2e3f-0a1b-4c2d-8e3f-4a5b6c7d8e9f"
_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
_TIME = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]00:00)")
EXAMPLE_NAMES = [
    "merchant_directory",
    "assess_exact_match",
    "assess_significant_overpayment",
    "assess_underpayment",
    "assess_recipient_mismatch",
    "assess_unknown_recipient",
    "assess_confirmation_required",
    "confirm_success",
    "confirm_correction",
    "assess_after_confirmation",
    "assess_significant_correction",
    "assess_ambiguous_candidates",
    "assess_completed_payment",
    "assess_combined_mismatch",
    "assess_insufficient_information",
    "assess_hindi_overpayment",
    "assess_hindi_confirmation_required",
    "get_saved_assessment",
    "error_stale_confirmation",
    "error_invalid_candidate",
    "error_unsupported_currency",
    "error_assessment_not_found_other_session",
]


class Deterministic:
    """Makes captured bodies stable: UUIDs by first appearance, fixed times, a fixed request id."""

    def __init__(self) -> None:
        self.ids: dict[str, str] = {}

    def text(self, value: str, key: str | None = None) -> str:
        if key in ("expires_at",) and _TIME.fullmatch(value):
            return "2026-12-15T10:00:00Z"
        value = _TIME.sub("2026-12-14T10:00:00Z", value)
        return _UUID.sub(
            lambda m: self.ids.setdefault(
                m.group(), f"00000000-0000-4000-8000-{len(self.ids) + 1:012d}"
            ),
            value,
        )

    def __call__(self, value, key: str | None = None):
        if isinstance(value, dict):
            return {
                k: "0123456789abcdef" if k == "request_id" else self(v, k) for k, v in value.items()
            }
        if isinstance(value, list):
            return [self(v) for v in value]
        if isinstance(value, str):
            return self.text(value, key)
        return value


async def build_payment_examples(client) -> dict[str, dict]:
    """Run the demonstration scenarios against a mock backend through ``client`` (an async httpx
    client) and return the captured request and response of each, keyed by example name."""
    fixtures = {f.id: f for f in load_fixtures()}
    det = Deterministic()
    out: dict[str, dict] = {}
    headers_a = {SESSION_HEADER: SESSION_A}

    def keep(name: str, description: str, method: str, path: str, body, response) -> dict:
        payload = response.json()
        out[name] = {
            "description": description,
            "request": {
                "method": method,
                "path": det.text(path),
                "headers": ["X-Demo-Session-Id"] if name != "merchant_directory" else [],
                "body": det(body) if body is not None else None,
            },
            "response": {
                "status": response.status_code,
                "location": det.text(response.headers["location"])
                if "location" in response.headers
                else None,
                "body": det(payload),
            },
        }
        return payload

    async def text_analysis(fixture_id: str, session: str = SESSION_A) -> str:
        sample = fixtures[fixture_id].samples[0]
        response = await client.post(
            "/api/v1/analysis/text", json={"text": sample}, headers={SESSION_HEADER: session}
        )
        assert response.status_code == 201, response.text
        return response.json()["analysis_id"]

    async def screenshot(name: str) -> str:
        data = (IMAGES_DIR / name).read_bytes()
        response = await client.post(
            "/api/v1/analysis/image",
            files={"file": (name, data, "image/png")},
            headers=headers_a,
        )
        assert response.status_code == 201, response.text
        return response.json()["analysis_id"]

    def proposal(analysis_id, amount, merchant=None, handle=None, currency="INR", **extra) -> dict:
        payment: dict = {"amount": amount, "currency": currency}
        if merchant:
            payment["recipient"] = {"merchant_id": merchant}
        if handle:
            payment["recipient"] = {"handle": handle}
        return {"analysis_id": analysis_id, "proposed_payment": payment, **extra}

    async def assess(name, description, body, expect=201, session=SESSION_A) -> dict:
        response = await client.post(
            "/api/v1/payments/assess", json=body, headers={SESSION_HEADER: session}
        )
        assert response.status_code == expect, (name, response.text)
        return keep(name, description, "POST", "/api/v1/payments/assess", body, response)

    response = await client.get("/api/v1/demo/merchants")
    assert response.status_code == 200
    keep(
        "merchant_directory",
        "The synthetic demo merchants (no session header).",
        "GET",
        "/api/v1/demo/merchants",
        None,
        response,
    )

    electricity = await text_analysis("pay_electricity_499_pending")
    await assess(
        "assess_exact_match",
        "Exact amount to the matching synthetic payee.",
        proposal(electricity, "499.00", "mch_sunrise_power"),
    )
    saved = await assess(
        "assess_significant_overpayment",
        "INR 499 requested, INR 4999 entered.",
        proposal(electricity, "4999.00", "mch_sunrise_power"),
    )
    await assess(
        "assess_underpayment",
        "INR 499 requested, INR 200 entered.",
        proposal(electricity, "200.00", "mch_sunrise_power"),
    )
    gas = await text_analysis("pay_gas_799_to_handle")
    await assess(
        "assess_recipient_mismatch",
        "Right amount, but a different synthetic payee.",
        proposal(gas, "799.00", "mch_greenfield_water"),
    )
    await assess(
        "assess_unknown_recipient",
        "A typed handle that is not in the demo directory.",
        proposal(electricity, "499.00", handle="someone@example"),
    )
    await assess(
        "assess_combined_mismatch",
        "Wrong amount and wrong payee together.",
        proposal(electricity, "4999.00", "mch_greenfield_water"),
    )

    image = await screenshot("hi_electricity_1200.png")
    required = await assess(
        "assess_confirmation_required",
        "A screenshot amount must be confirmed before it is compared.",
        proposal(image, "12000.00", "mch_ujala_vidyut"),
    )
    candidate = required["confirmation"]["candidates"][0]["candidate_id"]
    confirm_path = f"/api/v1/analysis/{image}/confirm"
    body = {"action": "confirm", "candidate_id": candidate}
    response = await client.post(confirm_path, json=body, headers=headers_a)
    assert response.status_code == 200, response.text
    confirmed = keep(
        "confirm_success",
        "Confirm the amount read from the screenshot.",
        "POST",
        confirm_path,
        body,
        response,
    )
    await assess(
        "assess_after_confirmation",
        "The same payment, now compared with the confirmed amount.",
        proposal(image, "12000.00", "mch_ujala_vidyut"),
    )
    body = {"action": "correct", "amount": "12000.00", "currency": "INR"}
    response = await client.post(confirm_path, json=body, headers=headers_a)
    assert response.status_code == 200, response.text
    keep(
        "confirm_correction",
        "Correct the amount by typing it. The original reading is kept.",
        "POST",
        confirm_path,
        body,
        response,
    )
    await assess(
        "assess_significant_correction",
        "A large correction stays visible as a review signal.",
        proposal(image, "12000.00", "mch_ujala_vidyut"),
    )
    stale = proposal(
        image, "12000.00", "mch_ujala_vidyut", confirmation_id=confirmed["confirmation_id"]
    )
    await assess(
        "error_stale_confirmation",
        "A pinned confirmation_id that has been replaced (the first confirmation).",
        stale,
        expect=409,
    )
    body = {"action": "confirm", "candidate_id": "c9"}
    response = await client.post(confirm_path, json=body, headers=headers_a)
    assert response.status_code == 422
    keep(
        "error_invalid_candidate",
        "A candidate_id that the analysis does not contain.",
        "POST",
        confirm_path,
        body,
        response,
    )

    ambiguous = await text_analysis("multiple_amounts_ambiguous")
    await assess(
        "assess_ambiguous_candidates",
        "Two competing amounts: the customer must choose.",
        proposal(ambiguous, "500.00"),
    )
    water = await text_analysis("pay_confirmation_water")
    await assess(
        "assess_completed_payment",
        "The message says the payment was already received.",
        proposal(water, "1250.00", "mch_greenfield_water"),
    )
    nothing = await text_analysis("not_financial")
    await assess(
        "assess_insufficient_information",
        "The message does not ask for a payment.",
        proposal(nothing, "100.00"),
    )
    await assess(
        "assess_hindi_overpayment",
        "Hindi warning text (language: hi).",
        proposal(electricity, "4999.00", "mch_sunrise_power", language="hi"),
    )
    hindi_image = await screenshot("hi_electricity_1200.png")
    await assess(
        "assess_hindi_confirmation_required",
        "Hindi text when confirmation is required.",
        proposal(hindi_image, "12000.00", "mch_ujala_vidyut", language="hi"),
    )
    await assess(
        "error_unsupported_currency",
        "Only INR can be assessed.",
        proposal(electricity, "499.00", currency="USD"),
        expect=422,
    )

    path = f"/api/v1/payments/assessments/{saved['assessment_id']}"
    response = await client.get(path, headers=headers_a)
    assert response.status_code == 200
    keep(
        "get_saved_assessment",
        "Retrieve an assessment exactly as it was saved.",
        "GET",
        path,
        None,
        response,
    )
    response = await client.get(path, headers={SESSION_HEADER: SESSION_B})
    assert response.status_code == 404
    keep(
        "error_assessment_not_found_other_session",
        "Another session gets the same 404 as a missing assessment.",
        "GET",
        path,
        None,
        response,
    )
    assert set(out) == set(EXAMPLE_NAMES)
    return out


def write_payment_examples(examples: dict[str, dict]) -> None:
    for name in EXAMPLE_NAMES:
        write_json(PAYMENT_EXAMPLES / f"{name}.json", examples[name])


def run_payments_http(base_url: str) -> int:
    import httpx

    async def go() -> dict[str, dict]:
        async with httpx.AsyncClient(base_url=base_url, timeout=10) as client:
            return await build_payment_examples(client)

    examples = asyncio.run(go())
    write_payment_examples(examples)
    return len(examples)


# ---- Phase 3 incident API captures (Task 13.2) -----------------------------------------------

INCIDENT_EXAMPLES = EXAMPLES / "incidents" / "api"
INCIDENT_EXAMPLE_NAMES = [
    "plan_unpaid_linked",
    "plan_sensitive_information_hindi",
    "plan_missing_information",
    "create_standalone_incorrect_amount",
    "create_linked_unpaid_request",
    "get_incident",
    "draft_template_english",
    "draft_ai_with_consent",
    "draft_ai_hindi_with_consent",
    "patch_update_facts_makes_draft_stale",
    "get_incident_with_stale_draft",
    "draft_regenerated_template",
    "patch_mark_reviewed",
    "patch_report_external_submission",
    "patch_close",
    "error_other_session",
    "error_closed_incident",
    "error_draft_limit_reached",
    "error_missing_consent",
    "error_invalid_transition",
    "error_unknown_field",
]
_REFERENCE = re.compile(r"KVC-DEMO-[A-Z2-7]{8}")
_EXPIRY_KEYS = ("expires_at", "source_expires_at")
_BASE_TIME = "2026-12-15T10:{:02d}:00Z"


def _walk(value, visit, key=None):
    if isinstance(value, dict):
        return {k: _walk(v, visit, k) for k, v in value.items()}
    if isinstance(value, list):
        return [_walk(v, visit, key) for v in value]
    return visit(value, key) if isinstance(value, str) else value


def stabilise_incident_example(example: dict) -> dict:
    """Deterministic bodies from a run on any clock.

    * identifiers become ``00000000-0000-4000-8000-00000000000N`` by first appearance;
    * the demo reference becomes ``KVC-DEMO-ABCDEFGH`` and the request id a fixed value;
    * ordinary timestamps keep their ORDER and become 10:00, 10:01, ... on 15 December 2026;
    * an expiry keeps its distance from the first timestamp, rounded to whole hours.
    """
    from datetime import datetime

    def parse(value: str) -> datetime:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))

    seen: list[tuple[datetime, bool]] = []

    def collect(value, key):
        if _TIME.fullmatch(value):
            seen.append((parse(value), key in _EXPIRY_KEYS))
        return value

    _walk(example, collect)
    ordinary = sorted({t for t, expiry in seen if not expiry})
    first = min((t for t, _ in seen), default=None)
    ordinal = {t: _BASE_TIME.format(i) for i, t in enumerate(ordinary)}
    ids: dict[str, str] = {}

    def replace(value, key):
        if _TIME.fullmatch(value):
            moment = parse(value)
            if key in _EXPIRY_KEYS:
                hours = round((moment - first).total_seconds() / 3600)
                return f"2026-12-{15 + hours // 24:02d}T{10 + hours % 24:02d}:00:00Z"
            return ordinal[moment]
        value = _REFERENCE.sub("KVC-DEMO-ABCDEFGH", value)
        return _UUID.sub(
            lambda m: ids.setdefault(m.group(), f"00000000-0000-4000-8000-{len(ids) + 1:012d}"),
            value,
        )

    def fixed(value, key=None):
        if isinstance(value, dict):
            return {
                k: "0123456789abcdef" if k == "request_id" else fixed(v, k)
                for k, v in value.items()
            }
        if isinstance(value, list):
            return [fixed(v, key) for v in value]
        return replace(value, key) if isinstance(value, str) else value

    return fixed(example)


async def build_incident_examples(client) -> dict[str, dict]:
    """Run the Phase 3 scenarios against a mock backend (memory storage) through ``client`` and
    return the captured request and response of each. The synthetic incident date is left out on
    purpose: it depends on the server's clock, and so would the facts digest."""
    fixtures = {f.id: f for f in load_fixtures()}
    out: dict[str, dict] = {}
    a, b = {SESSION_HEADER: SESSION_A}, {SESSION_HEADER: SESSION_B}

    def keep(name, description, method, path, body, response):
        payload = response.json()
        out[name] = stabilise_incident_example(
            {
                "description": description,
                "request": {
                    "method": method,
                    "path": path,
                    "headers": ["X-Demo-Session-Id"],
                    "body": body,
                },
                "response": {
                    "status": response.status_code,
                    "location": response.headers.get("location"),
                    "body": payload,
                },
            }
        )
        return payload

    async def send(name, description, method, path, body=None, headers=a, expect=200):
        kwargs = {} if body is None else {"json": body}
        response = await client.request(method, path, headers=headers, **kwargs)
        assert response.status_code == expect, (name, response.status_code, response.text[:200])
        return keep(name, description, method, path, body, response)

    sample = fixtures["pay_electricity_499_pending"].samples[0]
    analysis = (await client.post("/api/v1/analysis/text", json={"text": sample}, headers=a)).json()
    assessed = (
        await client.post(
            "/api/v1/payments/assess",
            json={
                "analysis_id": analysis["analysis_id"],
                "proposed_payment": {
                    "amount": "4999.00",
                    "currency": "INR",
                    "recipient": {"merchant_id": "mch_sunrise_power"},
                },
            },
            headers=a,
        )
    ).json()
    linked = {"analysis_id": analysis["analysis_id"], "assessment_id": assessed["assessment_id"]}
    plan = "/api/v1/protection/plan"
    incidents = "/api/v1/incidents"

    await send(
        "plan_unpaid_linked",
        "Scenario A: INR 4999 proposed for an INR 499 request, nothing paid. No loss is shown.",
        "POST",
        plan,
        {**linked, "payment_status": "not_made", "sensitive_info_shared": "no", "language": "en"},
    )
    await send(
        "plan_sensitive_information_hindi",
        "Scenario D and G: sensitive information possibly shared, Hindi guidance.",
        "POST",
        plan,
        {
            "payment_status": "not_made",
            "sensitive_info_shared": "yes",
            "shared_info_types": ["otp"],
            "language": "hi",
        },
    )
    await send(
        "plan_missing_information",
        "Scenario F: nothing is known yet, so the plan asks the first questions.",
        "POST",
        plan,
        {},
    )
    standalone = {
        "primary_category": "incorrect_amount",
        "payment_status": "made_by_customer",
        "sensitive_info_shared": "no",
        "reported_amount": "4999.00",
        "intended_amount": "499.00",
        "payment_method": "upi",
        "reported_problems": ["wrong_amount"],
        "language": "en",
        "customer_confirmed": True,
    }
    created = await send(
        "create_standalone_incorrect_amount",
        "Scenario B: the customer reports paying INR 4999 instead of INR 499. Difference 4500.00.",
        "POST",
        incidents,
        standalone,
        expect=201,
    )
    iid = created["incident_id"]
    url = f"{incidents}/{iid}"
    await send(
        "create_linked_unpaid_request",
        "An incident linked to a Phase 2 assessment. Nothing was paid, so there is no loss.",
        "POST",
        incidents,
        {
            **linked,
            "primary_category": "suspicious_payment_request",
            "payment_status": "not_made",
            "sensitive_info_shared": "no",
            "reported_problems": ["suspicious_request"],
            "language": "en",
            "customer_confirmed": True,
        },
        expect=201,
    )
    await send("get_incident", "Read the saved incident. Nothing is regenerated.", "GET", url)
    draft = f"{url}/draft"
    await send(
        "draft_template_english",
        "A deterministic template draft. No AI, no consent needed, no AI allowance used.",
        "POST",
        draft,
        {"mode": "template", "language": "en"},
    )
    consent = {"mode": "ai", "language": "en", "consent_external_ai": True}
    await send(
        "draft_ai_with_consent",
        "An AI-mode draft with explicit consent (the mock provider, labelled execution mock).",
        "POST",
        draft,
        consent,
    )
    await send(
        "draft_ai_hindi_with_consent",
        "A Hindi AI-mode draft. Amounts and meaning match the English draft.",
        "POST",
        draft,
        {**consent, "language": "hi"},
    )
    changed = {k: v for k, v in standalone.items() if k != "customer_confirmed"}
    changed["reported_amount"] = "5999.00"
    await send(
        "patch_update_facts_makes_draft_stale",
        "Changing the reported amount makes the earlier draft stale. draft is null.",
        "PATCH",
        url,
        {"action": "update_facts", "customer_confirmed": True, "facts": changed},
    )
    await send(
        "get_incident_with_stale_draft",
        "A stale draft is never returned as current content.",
        "GET",
        url,
    )
    await send(
        "draft_regenerated_template",
        "An explicit new draft for the changed facts (difference 5500.00).",
        "POST",
        draft,
        {"mode": "template", "language": "en"},
    )
    await send(
        "patch_mark_reviewed",
        "The customer declares they reviewed the current draft.",
        "PATCH",
        url,
        {"action": "mark_reviewed"},
    )
    await send(
        "patch_report_external_submission",
        "What the customer says they did elsewhere. Kavach has not verified it.",
        "PATCH",
        url,
        {"action": "report_external_submission", "channel": "bank"},
    )
    await send(
        "patch_close",
        "The customer closes the incident. It stays readable until it expires.",
        "PATCH",
        url,
        {"action": "close"},
    )
    await send(
        "error_other_session",
        "Another session gets the same 404 as a missing incident.",
        "GET",
        url,
        headers=b,
        expect=404,
    )
    await send(
        "error_closed_incident",
        "A closed incident rejects every change.",
        "PATCH",
        url,
        {"action": "close"},
        expect=409,
    )
    capped = (await client.post(incidents, json={**standalone}, headers=a)).json()["incident_id"]
    capped_draft = f"{incidents}/{capped}/draft"
    for _ in range(3):
        assert (await client.post(capped_draft, json=consent, headers=a)).status_code == 200
    await send(
        "error_draft_limit_reached",
        "The fourth AI draft is refused before any provider call. A template draft still works.",
        "POST",
        capped_draft,
        consent,
        expect=409,
    )
    await send(
        "error_missing_consent",
        "AI mode needs consent_external_ai true.",
        "POST",
        capped_draft,
        {"mode": "ai", "language": "en"},
        expect=422,
    )
    fresh = (await client.post(incidents, json={**standalone}, headers=a)).json()["incident_id"]
    await send(
        "error_invalid_transition",
        "There is no draft to review yet.",
        "PATCH",
        f"{incidents}/{fresh}",
        {"action": "mark_reviewed"},
        expect=409,
    )
    await send(
        "error_unknown_field",
        "Unknown request fields are rejected.",
        "POST",
        incidents,
        {**standalone, "status": "closed_by_customer"},
        expect=422,
    )
    assert set(out) == set(INCIDENT_EXAMPLE_NAMES)
    return out


def write_incident_examples(examples: dict[str, dict]) -> None:
    for name in INCIDENT_EXAMPLE_NAMES:
        write_json(INCIDENT_EXAMPLES / f"{name}.json", examples[name])


def run_incidents_http(base_url: str) -> int:
    import httpx

    async def go() -> dict[str, dict]:
        async with httpx.AsyncClient(base_url=base_url, timeout=10) as client:
            return await build_incident_examples(client)

    examples = asyncio.run(go())
    write_incident_examples(examples)
    return len(examples)


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument(
        "--catalogue", action="store_true", help="write only the catalogue, in process"
    )
    parser.add_argument("--base-url", help="URL of a running mock backend")
    parser.add_argument(
        "--payments", action="store_true", help="with --base-url: only the payment examples"
    )
    parser.add_argument(
        "--incidents",
        action="store_true",
        help="with --base-url: only the Phase 3 incident examples (docs/examples/incidents/api/)",
    )
    args = parser.parse_args()
    if args.base_url and args.incidents:
        count = run_incidents_http(args.base_url)
        print(f"wrote {count} incident examples to docs/examples/incidents/api/")
        return
    if args.base_url and args.payments:
        count = run_payments_http(args.base_url)
        print(f"wrote {count} payment examples to docs/examples/payments/")
        return
    if args.base_url:
        rows = run_http(args.base_url)
        count = run_payments_http(args.base_url)
        print(f"wrote {count} payment examples to docs/examples/payments/")
    elif args.catalogue:
        rows = catalogue_rows_in_process()
    else:
        parser.error("choose --catalogue or --base-url")
    CATALOGUE_PATH.parent.mkdir(parents=True, exist_ok=True)
    CATALOGUE_PATH.write_text(render_catalogue(rows), encoding="utf-8")
    print(f"wrote {CATALOGUE_PATH.relative_to(REPO_ROOT)} ({len(rows)} fixtures)")


if __name__ == "__main__":
    main()
