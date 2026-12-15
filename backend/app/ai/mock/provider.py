"""Deterministic, offline mock provider.

Fixture selection is by exact match only: the submitted text is reduced to a match key
(Unicode NFC, case-folded, whitespace collapsed) and compared with the registered sample
messages. There is no keyword or heuristic matching. Images are matched by the SHA-256 of the
original upload bytes (never the filename). Any other input receives the documented
``unmatched`` result. Identical input always returns identical extracted content.
"""

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from app.ai.errors import ProviderError
from app.ai.mock.draft_narratives import mock_draft
from app.ai.provider import DraftInput, ImageInput, TextInput
from app.ai.wire import ModelDraft, ModelExtraction
from app.core.textutil import match_key
from app.schemas.analysis import ExecutionMode

FIXTURE_DIR = Path(__file__).parent / "fixtures"
UNMATCHED_ID = "unmatched"


@dataclass(frozen=True)
class Fixture:
    id: str
    description: str
    samples: tuple[str, ...]
    extraction: ModelExtraction
    image_sha256: tuple[str, ...] = ()


@lru_cache
def load_fixtures() -> tuple[Fixture, ...]:
    fixtures: list[Fixture] = []
    for path in sorted(FIXTURE_DIR.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        fixtures.append(
            Fixture(
                id=data["id"],
                description=data["description"],
                samples=tuple(data["samples"]),
                extraction=ModelExtraction.model_validate(data["extraction"]),
                image_sha256=tuple(data.get("image_sha256", [])),
            )
        )
    return tuple(fixtures)


class MockProvider:
    name = "mock"
    execution_mode = ExecutionMode.MOCK
    model: str | None = None
    external_processing = False

    def __init__(self, *, fail_with: ProviderError | type[ProviderError] | None = None) -> None:
        """``fail_with`` is for tests only. It is not reachable from settings or any endpoint."""
        self._fail_with = fail_with
        self._by_text: dict[str, Fixture] = {}
        self._by_image: dict[str, Fixture] = {}
        self._unmatched: Fixture | None = None
        for fixture in load_fixtures():
            if fixture.id == UNMATCHED_ID:
                self._unmatched = fixture
            for sample in fixture.samples:
                key = match_key(sample)
                if key in self._by_text:
                    raise ValueError(f"duplicate mock sample in fixture {fixture.id}")
                self._by_text[key] = fixture
            for digest in fixture.image_sha256:
                if digest in self._by_image:
                    raise ValueError(f"duplicate mock image digest in fixture {fixture.id}")
                self._by_image[digest] = fixture
        if self._unmatched is None:
            raise ValueError("the unmatched fixture is missing")

    def _maybe_fail(self) -> None:
        if self._fail_with is None:
            return
        raise self._fail_with() if isinstance(self._fail_with, type) else self._fail_with

    def select_text_fixture(self, text: str) -> Fixture:
        assert self._unmatched is not None
        return self._by_text.get(match_key(text), self._unmatched)

    def select_image_fixture(self, source_sha256: str) -> Fixture:
        assert self._unmatched is not None
        return self._by_image.get(source_sha256, self._unmatched)

    async def analyse_text(self, input: TextInput, *, timeout_seconds: float) -> ModelExtraction:
        self._maybe_fail()
        return self.select_text_fixture(input.text).extraction.model_copy(deep=True)

    async def analyse_image(self, input: ImageInput, *, timeout_seconds: float) -> ModelExtraction:
        # Matched by the SHA-256 of the original upload (never by filename or content guesses).
        self._maybe_fail()
        return self.select_image_fixture(input.source_sha256).extraction.model_copy(deep=True)

    async def draft_complaint(self, input: DraftInput, *, timeout_seconds: float) -> ModelDraft:
        """A deterministic narrative from the enum inputs only. Customer text cannot reach it."""
        self._maybe_fail()
        return mock_draft(input)

    async def aclose(self) -> None:
        return None
