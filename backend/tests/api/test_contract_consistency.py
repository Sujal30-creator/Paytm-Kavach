"""The public contract is the same across providers, input types and repositories."""

import ast
import json
from pathlib import Path

import pytest

from app.ai.mock.provider import load_fixtures
from app.main import create_app
from app.repositories.memory import InMemoryRepository
from tests.ai.fakes import FakeGenAIClient, text_response
from tests.api.test_live_text_fake import gemini_app, same_structure
from tests.api.test_postgres_modes import StubRepository
from tests.conftest import make_client, session_headers
from tests.image_helpers import fixture_bytes

FIXTURES = {f.id: f for f in load_fixtures()}
TEXT = "/api/v1/analysis/text"
IMAGE = "/api/v1/analysis/image"
BILL = FIXTURES["urgent_electricity_bill_499"].samples[0]
PNG = fixture_bytes("en_electricity_499.png")


def wire_response(fixture_id):
    return text_response(json.dumps(FIXTURES[fixture_id].extraction.model_dump(mode="json")))


async def post_text(app, text=BILL):
    async with make_client(app) as client:
        return await client.post(TEXT, json={"text": text}, headers=session_headers())


async def post_image(app):
    async with make_client(app) as client:
        return await client.post(
            IMAGE, files={"file": ("a.png", PNG, "image/png")}, headers=session_headers()
        )


async def test_mock_and_fake_gemini_text_results_have_the_same_shape(make_settings, monkeypatch):
    live = gemini_app(
        make_settings, monkeypatch, FakeGenAIClient(wire_response("urgent_electricity_bill_499"))
    )
    mock = create_app(make_settings())
    a, b = (await post_text(live)).json(), (await post_text(mock)).json()
    same_structure(a, b)
    assert a["result"] == b["result"]
    assert a["meta"]["provider"] == "gemini" and b["meta"]["provider"] == "mock"


async def test_mock_and_fake_gemini_image_results_have_the_same_shape(make_settings, monkeypatch):
    live = gemini_app(
        make_settings, monkeypatch, FakeGenAIClient(wire_response("image_en_electricity_499"))
    )
    mock = create_app(make_settings())
    a, b = (await post_image(live)).json(), (await post_image(mock)).json()
    same_structure(a, b)
    assert a["result"] == b["result"] and a["input_type"] == b["input_type"] == "image"


async def test_text_and_image_responses_share_one_schema_with_image_grounding(make_settings):
    app = create_app(make_settings())
    text, image = (await post_text(app)).json(), (await post_image(app)).json()
    same_structure(text, image)
    assert set(text["result"]) == set(image["result"])
    assert text["result"]["requested_amount_grounding"] == "grounded"
    assert image["result"]["requested_amount_grounding"] == "not_checkable"
    assert all(a["grounding"] == "not_checkable" for a in image["result"]["amounts"])


@pytest.mark.parametrize("repository", [InMemoryRepository, StubRepository])
async def test_the_response_does_not_depend_on_the_repository(make_settings, repository):
    app = create_app(make_settings(), repository=repository())
    created = await post_text(app)
    async with make_client(app) as client:
        fetched = await client.get(created.headers["Location"], headers=session_headers())
    assert fetched.status_code == 200
    same_structure(created.json(), fetched.json())
    assert fetched.json()["result"] == created.json()["result"]
    assert fetched.json()["analysis_id"] == created.json()["analysis_id"]


def test_memory_and_postgres_repositories_run_the_same_contract_suite():
    """Both test modules must subclass the shared ``RepositoryContract`` (memory runs by default,
    PostgreSQL under the ``db`` marker, verified on the local test database)."""
    tests = Path(__file__).resolve().parents[1]
    for relative in ("unit/test_memory_repository.py", "db/test_postgres_repository.py"):
        tree = ast.parse((tests / relative).read_text("utf-8"))
        bases = {
            getattr(base, "id", "")
            for node in ast.walk(tree)
            if isinstance(node, ast.ClassDef)
            for base in node.bases
        }
        assert "RepositoryContract" in bases, relative


async def test_every_text_fixture_gives_a_schema_valid_public_response(client):
    from app.schemas.analysis import AnalysisResponse

    for fixture in FIXTURES.values():
        if fixture.samples:
            response = await client.post(
                TEXT, json={"text": fixture.samples[0]}, headers=session_headers()
            )
            body = AnalysisResponse.model_validate(response.json())
            assert body.meta.verification_performed is False
