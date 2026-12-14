"""The provider-independent AI contract.

Services depend only on this module and ``app.ai.errors``, never on a vendor SDK.
A provider makes one attempt per call. It does not retry, persist anything, or fill
server-controlled fields. It returns a validated ``ModelExtraction``.
"""

from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable

from app.ai.wire import ModelExtraction
from app.schemas.analysis import ExecutionMode


@dataclass(frozen=True)
class TextInput:
    text: str  # already normalised
    prompt_version: str


@dataclass(frozen=True)
class ImageInput:
    """A processed screenshot. The bytes are kept out of repr so logs never show them."""

    data: bytes = field(repr=False)  # re-encoded image bytes
    mime_type: str
    width: int
    height: int
    source_sha256: str  # digest of the ORIGINAL upload, computed before re-encoding
    prompt_version: str


@runtime_checkable
class AIProvider(Protocol):
    name: str
    execution_mode: ExecutionMode
    model: str | None
    external_processing: bool

    async def analyse_text(
        self, input: TextInput, *, timeout_seconds: float
    ) -> ModelExtraction: ...

    async def analyse_image(
        self, input: ImageInput, *, timeout_seconds: float
    ) -> ModelExtraction: ...

    async def aclose(self) -> None: ...
