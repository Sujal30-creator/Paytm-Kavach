"""Generate the mock fixture catalogue and the frontend example JSON files.

Usage (from ``backend/``):

    # Catalogue from the mock provider and post-processing, no server needed:
    uv run python scripts/generate_handoff_docs.py --catalogue

    # Catalogue and example files from a RUNNING mock backend:
    uv run python scripts/generate_handoff_docs.py --base-url http://127.0.0.1:8000

Everything is synthetic. The script only talks to the URL it is given.
"""

import argparse
import asyncio
import hashlib
import json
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


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument(
        "--catalogue", action="store_true", help="write only the catalogue, in process"
    )
    parser.add_argument("--base-url", help="URL of a running mock backend")
    args = parser.parse_args()
    if args.base_url:
        rows = run_http(args.base_url)
    elif args.catalogue:
        rows = catalogue_rows_in_process()
    else:
        parser.error("choose --catalogue or --base-url")
    CATALOGUE_PATH.parent.mkdir(parents=True, exist_ok=True)
    CATALOGUE_PATH.write_text(render_catalogue(rows), encoding="utf-8")
    print(f"wrote {CATALOGUE_PATH.relative_to(REPO_ROOT)} ({len(rows)} fixtures)")


if __name__ == "__main__":
    main()
