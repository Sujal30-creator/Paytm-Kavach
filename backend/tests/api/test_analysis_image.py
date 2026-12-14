"""POST /api/v1/analysis/image in mock mode, and the multipart body limits (Tasks 22 and 24)."""

import json
import uuid

import pytest

from app.ai.mock.provider import MockProvider
from app.main import create_app
from app.schemas.analysis import AnalysisResponse
from tests.conftest import SESSION_B, make_client, session_headers
from tests.image_helpers import (
    IMAGES_DIR,
    animated_png,
    encode,
    fixture_bytes,
    jpeg_bytes,
    png_bytes,
    sample,
)

URL = "/api/v1/analysis/image"
MANIFEST = json.loads((IMAGES_DIR / "manifest.json").read_text(encoding="utf-8"))["images"]


def upload(data, name="shot.png", mime="image/png"):
    return {"file": (name, data, mime)}


async def post(client, data, mime="image/png", headers=None, **extra):
    return await client.post(
        URL,
        files=upload(data, mime=mime),
        headers=session_headers() if headers is None else headers,
        **extra,
    )


@pytest.mark.parametrize("entry", MANIFEST, ids=lambda e: e["id"])
@pytest.mark.parametrize("variant", ["png", "jpeg_q90"])
async def test_every_fixture_matches_its_manifest_expectations(client, entry, variant):
    name = entry["files"][variant]
    mime = "image/png" if variant == "png" else "image/jpeg"
    response = await post(client, fixture_bytes(name), mime)
    assert response.status_code == 201, response.text
    body = response.json()
    AnalysisResponse.model_validate(body)
    expected = entry["expected"]
    result = body["result"]
    assert body["input_type"] == "image"
    assert body["status"] == expected["status"]
    amount = result["requested_amount"]
    assert (amount["amount"] if amount else None) == expected["requested_amount"]
    assert result["requested_amount_grounding"] == expected["requested_amount_grounding"]
    assert result["amount_ambiguity"] is expected["amount_ambiguity"]
    assert [[a["amount"], a["role"]] for a in result["amounts"]] == expected["amounts"]
    assert all(a["grounding"] == "not_checkable" for a in result["amounts"])
    assert body["meta"]["provider"] == "mock" and body["meta"]["verification_performed"] is False
    assert body["meta"]["external_ai_processing"] is False


def test_manifest_digests_match_the_committed_files_and_both_are_registered():
    import hashlib

    from app.ai.mock.provider import load_fixtures

    registered = {d: f.id for f in load_fixtures() for d in f.image_sha256}
    for entry in MANIFEST:
        for variant, name in entry["files"].items():
            digest = hashlib.sha256(fixture_bytes(name)).hexdigest()
            assert digest == entry["sha256"][variant]
            assert registered[digest] == entry["fixture_id"]


def test_png_and_jpeg_variants_share_dimensions():
    from io import BytesIO

    from PIL import Image

    for entry in MANIFEST:
        with Image.open(BytesIO(fixture_bytes(entry["files"]["png"]))) as a:
            with Image.open(BytesIO(fixture_bytes(entry["files"]["jpeg_q90"]))) as b:
                assert a.size == b.size


async def test_response_headers_location_and_retrieval(client):
    data = fixture_bytes("en_electricity_499.png")
    response = await post(client, data)
    body = response.json()
    assert response.headers["Location"] == f"/api/v1/analysis/{body['analysis_id']}"
    assert response.headers["X-Request-ID"] == body["meta"]["request_id"]
    fetched = await client.get(response.headers["Location"], headers=session_headers())
    assert fetched.status_code == 200 and fetched.json()["result"] == body["result"]
    assert fetched.json()["input_type"] == "image"


async def test_other_session_cannot_read_the_analysis(client):
    response = await post(client, fixture_bytes("en_electricity_499.png"))
    other = await client.get(response.headers["Location"], headers=session_headers(SESSION_B))
    missing = await client.get(f"/api/v1/analysis/{uuid.uuid4()}", headers=session_headers())
    assert other.status_code == 404 and other.json()["error"]["code"] == "analysis_not_found"
    assert other.json()["error"]["message"] == missing.json()["error"]["message"]


async def test_expired_analysis_is_not_found(make_settings):
    from datetime import UTC, datetime, timedelta

    now = [datetime(2025, 1, 1, tzinfo=UTC)]
    app = create_app(make_settings(), clock=lambda: now[0])
    async with make_client(app) as c:
        response = await post(c, fixture_bytes("en_electricity_499.png"))
        now[0] += timedelta(hours=25)
        gone = await c.get(response.headers["Location"], headers=session_headers())
    assert gone.status_code == 404


async def test_unknown_image_gets_the_documented_unmatched_result(client):
    response = await post(client, png_bytes((80, 60)))
    body = response.json()
    assert response.status_code == 201 and body["status"] == "insufficient_input"
    assert body["result"]["amounts"] == [] and body["result"]["requested_amount"] is None


async def test_unreadable_screenshot_is_insufficient_not_an_error(client):
    body = (await post(client, fixture_bytes("unreadable_obscured.png"))).json()
    assert body["status"] == "insufficient_input"
    assert body["result"]["financial_intent"] == "cannot_determine"


async def test_matching_is_by_content_not_filename(client):
    data = fixture_bytes("en_electricity_499.png")
    response = await client.post(
        URL,
        files={"file": ("totally-different-name.png", data, "image/png")},
        headers=session_headers(),
    )
    assert response.json()["result"]["requested_amount"]["amount"] == "499.00"


async def test_text_and_image_responses_share_one_schema(client):
    image = (await post(client, fixture_bytes("en_electricity_499.png"))).json()
    text = (
        await client.post(
            "/api/v1/analysis/text",
            json={
                "text": "URGENT: Your electricity bill of Rs. 499 is overdue. Pay today or "
                "your power will be disconnected."
            },
            headers=session_headers(),
        )
    ).json()
    assert set(image) == set(text) and set(image["result"]) == set(text["result"])
    assert set(image["meta"]) == set(text["meta"])
    assert text["result"]["requested_amount_grounding"] == "grounded"
    assert image["result"]["requested_amount_grounding"] == "not_checkable"


async def test_extra_form_fields_are_ignored(client):
    response = await client.post(
        URL,
        files=upload(fixture_bytes("en_electricity_499.png")),
        data={"note": "ignore me", "amount": "99999"},
        headers=session_headers(),
    )
    assert response.status_code == 201
    assert response.json()["result"]["requested_amount"]["amount"] == "499.00"


async def test_missing_file_field_is_a_validation_error(client):
    response = await client.post(URL, data={"other": "x"}, headers=session_headers())
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


@pytest.mark.parametrize("headers", [{}, {"X-Demo-Session-Id": "not-a-uuid"}])
async def test_missing_or_invalid_session_is_rejected(client, headers):
    response = await post(client, png_bytes(), headers=headers)
    assert response.status_code == 422 and response.json()["error"]["code"] == "invalid_session"


@pytest.mark.parametrize(
    ("data", "mime", "status", "code"),
    [
        (b"", "image/png", 422, "validation_error"),
        (b"%PDF-1.4 ...", "image/png", 415, "unsupported_media_type"),
        (png_bytes(), "image/gif", 415, "unsupported_media_type"),
        (png_bytes(), "image/jpeg", 415, "unsupported_media_type"),
        (png_bytes()[:50], "image/png", 422, "invalid_image"),
        (animated_png(), "image/png", 422, "invalid_image"),
    ],
)
async def test_invalid_uploads_use_the_standard_envelope(client, data, mime, status, code):
    response = await post(client, data, mime)
    assert response.status_code == status
    error = response.json()["error"]
    assert error["code"] == code and error["request_id"] == response.headers["X-Request-ID"]


async def test_nothing_is_saved_when_an_upload_is_rejected(make_settings):
    app = create_app(make_settings())
    async with make_client(app) as c:
        await post(c, b"junk", "image/png")
    assert len(app.state.container.repository) == 0


async def test_oversized_image_over_the_configured_size(make_settings):
    app = create_app(make_settings(max_image_bytes=2048))
    async with make_client(app) as c:
        response = await post(c, b"\x89PNG\r\n\x1a\n" + b"0" * 5000)
    assert response.status_code == 413 and response.json()["error"]["code"] == "payload_too_large"


async def test_oversized_dimensions_are_rejected(make_settings):
    app = create_app(make_settings(max_image_width=64, max_image_height=64))
    async with make_client(app) as c:
        response = await post(c, png_bytes((65, 20)))
    assert response.status_code == 422 and response.json()["error"]["code"] == "invalid_image"


async def test_sensitive_content_never_reaches_logs_responses_or_storage(
    make_settings, raw_log_text
):
    from PIL.PngImagePlugin import PngInfo

    info = PngInfo()
    info.add_text("Comment", "SENTINEL-METADATA-7731")
    data = encode(sample(), "PNG", pnginfo=info)
    app = create_app(make_settings())
    async with make_client(app) as c:
        response = await client_post(c, data)
    stored = app.state.container.repository
    dump = response.text + raw_log_text() + repr(list(stored._records.values()))
    assert "SENTINEL-METADATA-7731" not in dump
    assert "secret-original-name" not in dump
    assert "iVBORw0KGgo" not in dump  # base64 of a PNG signature


async def client_post(c, data):
    return await c.post(
        URL,
        files={"file": ("secret-original-name.png", data, "image/png")},
        headers=session_headers(),
    )


async def test_mock_mode_uses_the_mock_provider_only(make_settings):
    app = create_app(make_settings())
    assert isinstance(app.state.container.provider, MockProvider)


async def test_health_stays_responsive(client):
    assert (await client.get("/health")).status_code == 200
    await post(client, fixture_bytes("en_electricity_499.png"))
    assert (await client.get("/health")).status_code == 200


async def test_jpeg_upload_with_exif_still_works(client):
    assert (await post(client, jpeg_bytes(), "image/jpeg")).status_code == 201


async def test_openapi_documents_the_image_endpoint(client):
    schema = (await client.get("/openapi.json")).json()
    operation = schema["paths"][URL]["post"]
    assert "multipart/form-data" in operation["requestBody"]["content"]
    assert {"201", "413", "415", "422"} <= set(operation["responses"])
    assert "not_checkable" in operation["description"] and "synthetic" in operation["description"]


# ---- Task 22: multipart body limits ------------------------------------------------------------

SMALL = 2048
ALLOWANCE = 64 * 1024


@pytest.fixture
def small_app(make_settings):
    return create_app(make_settings(max_image_bytes=SMALL))


async def test_valid_image_within_limits_passes(small_app):
    async with make_client(small_app) as c:
        response = await post(c, png_bytes((8, 8)))
    assert response.status_code == 201


async def test_declared_content_length_over_the_limit_is_413_with_request_id(small_app):
    async with make_client(small_app) as c:
        response = await post(c, b"0" * (SMALL + ALLOWANCE + 10))
    assert response.status_code == 413
    error = response.json()["error"]
    assert error["code"] == "payload_too_large"
    assert error["request_id"] == response.headers["X-Request-ID"]


async def test_streamed_body_without_content_length_is_stopped(small_app):
    boundary = "kavachboundary"
    consumed = 0

    async def body():
        nonlocal consumed
        head = (
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="a.png"\r\n'
            "Content-Type: image/png\r\n\r\n"
        ).encode()
        yield head
        for _ in range(40):
            consumed += 4096
            yield b"0" * 4096
        yield f"\r\n--{boundary}--\r\n".encode()

    async with make_client(small_app) as c:
        request = c.build_request(
            "POST",
            URL,
            content=body(),
            headers={
                **session_headers(),
                "Content-Type": f"multipart/form-data; boundary={boundary}",
            },
        )
        assert "content-length" not in request.headers
        response = await c.send(request)
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "payload_too_large"
    assert response.headers["X-Request-ID"]


async def test_file_over_max_image_bytes_but_inside_the_multipart_allowance(small_app):
    async with make_client(small_app) as c:
        response = await post(c, b"\x89PNG\r\n\x1a\n" + b"0" * (SMALL + 500))
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "payload_too_large"


async def test_text_endpoint_limits_still_apply(small_app):
    async with make_client(small_app) as c:
        response = await c.post(
            "/api/v1/analysis/text",
            content=b"x" * 200_000,
            headers={**session_headers(), "Content-Type": "application/json"},
        )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "payload_too_large"


async def test_the_image_limit_is_registered_beside_the_text_limit(small_app):
    middleware = small_app.user_middleware
    limits = next(m.kwargs["limits"] for m in middleware if "limits" in m.kwargs)
    assert limits[("POST", "/api/v1/analysis/image")] == SMALL + ALLOWANCE
    assert ("POST", "/api/v1/analysis/text") in limits
