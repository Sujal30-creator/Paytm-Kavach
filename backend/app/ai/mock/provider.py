"""Deterministic, offline mock provider.

Fixture selection is by exact match only: the submitted text is reduced to a match key
(Unicode NFC, case-folded, whitespace collapsed) and compared with the registered sample
messages. There is no keyword or heuristic matching. Any other input receives the documented
``unmatched`` result. Identical input always returns identical extracted content.
"""

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from app.ai.errors import ProviderError
from app.ai.provider import ImageInput, TextInput
from app.ai.wire import ModelExtraction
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
        self._unmatched: Fixture | None = None
        for fixture in load_fixtures():
            if fixture.id == UNMATCHED_ID:
                self._unmatched = fixture
            for sample in fixture.samples:
                key = match_key(sample)
                if key in self._by_text:
                    raise ValueError(f"duplicate mock sample in fixture {fixture.id}")
                self._by_text[key] = fixture
        if self._unmatched is None:
            raise ValueError("the unmatched fixture is missing")

    def _maybe_fail(self) -> None:
        if self._fail_with is None:
            return
        raise self._fail_with() if isinstance(self._fail_with, type) else self._fail_with

    def select_text_fixture(self, text: str) -> Fixture:
        assert self._unmatched is not None
        return self._by_text.get(match_key(text), self._unmatched)

    async def analyse_text(self, input: TextInput, *, timeout_seconds: float) -> ModelExtraction:
        self._maybe_fail()
        return self.select_text_fixture(input.text).extraction.model_copy(deep=True)

    async def analyse_image(self, input: ImageInput, *, timeout_seconds: float) -> ModelExtraction:
        # Image fixtures arrive with the image milestone. Until then every image is unmatched.
        self._maybe_fail()
        assert self._unmatched is not None
        return self._unmatched.extraction.model_copy(deep=True)

    async def aclose(self) -> None:
        return None
