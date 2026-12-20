"""The provider-independent AI contract.

Services depend only on this module and ``app.ai.errors``, never on a vendor SDK.
A provider makes one attempt per call. It does not retry, persist anything, or fill
server-controlled fields. It returns a validated ``ModelExtraction``.
"""

from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable

from app.ai.wire import ModelDraft, ModelExtraction
from app.schemas.analysis import ExecutionMode
from app.schemas.incident import DraftKind, IncidentCategory, Language, Placeholder


@dataclass(frozen=True)
class TextInput:
    text: str  # already normalised
    prompt_version: str
    language: Language = Language.EN


@dataclass(frozen=True)
class ImageInput:
    """A processed screenshot. The bytes are kept out of repr so logs never show them."""

    data: bytes = field(repr=False)  # re-encoded image bytes
    mime_type: str
    width: int
    height: int
    source_sha256: str  # digest of the ORIGINAL upload, computed before re-encoding
    prompt_version: str
    language: Language = Language.EN


@dataclass(frozen=True)
class DraftInput:
    """Everything a provider may receive for a complaint narrative. It is an allow-list.

    Only enum values and placeholder names. No amount, date, name, handle, reference, description,
    identifier or any other customer text can be expressed by these types. Built by
    ``app.services.incident_drafting.build_draft_input``, never from a request object directly.
    """

    language: Language
    category: IncidentCategory
    draft_kind: DraftKind
    placeholders_available: tuple[Placeholder, ...]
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

    async def draft_complaint(self, input: DraftInput, *, timeout_seconds: float) -> ModelDraft: ...

    async def aclose(self) -> None: ...
