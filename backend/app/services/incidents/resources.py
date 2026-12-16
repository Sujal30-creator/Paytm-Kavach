"""The official resource registry (``app/core/protection_resources.json``), loaded and checked.

Only entries with verification ``verified`` are ever returned to a customer. The loader fails fast
on a phone number or URL that is not backed by a source, so a contact detail cannot be invented.
There are no runtime lookups: the file is read once and cached.
"""

import json
import re
from collections.abc import Iterable
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from app.schemas.incident import (
    IncidentCategory,
    Language,
    PaymentMethod,
    PaymentStatus,
    ResourceKind,
    ResourceView,
    Verification,
)

RESOURCES_FILE = Path(__file__).resolve().parents[2] / "core" / "protection_resources.json"
_PHONE = re.compile(r"^[0-9]{3,12}$")
_HTTPS = re.compile(r"^https://[^\s]+$")


class RegistryError(ValueError):
    """The registry file is not valid. Raised at load time so the app never serves bad contacts."""


class Localised(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    en: str = Field(min_length=1)
    hi: str = Field(min_length=1)

    def get(self, language: Language) -> str:
        return self.hi if language is Language.HI else self.en


class AppliesTo(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    categories: list[IncidentCategory]
    payment_statuses: list[PaymentStatus]
    payment_methods: list[PaymentMethod]


class SupportedClaim(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    claim: str = Field(min_length=1)
    source_url: str

    @field_validator("source_url")
    @classmethod
    def _https(cls, value: str) -> str:
        if not _HTTPS.match(value):
            raise ValueError("source_url must be an https URL")
        return value


class ResourceEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    organisation: Localised
    kind: ResourceKind
    title: Localised
    url: str | None = None
    phone: str | None = None
    scope: Localised
    limitations: Localised
    applies_to: AppliesTo
    source_url: str
    supported_by: list[SupportedClaim]
    direct_page_readable: bool
    last_checked: date
    verification: Verification
    notes: str = ""

    @field_validator("url", "source_url")
    @classmethod
    def _https(cls, value: str | None) -> str | None:
        if value is not None and not _HTTPS.match(value):
            raise ValueError("URLs must be https")
        return value

    @field_validator("phone")
    @classmethod
    def _phone(cls, value: str | None) -> str | None:
        if value is not None and not _PHONE.match(value):
            raise ValueError("phone must be digits only")
        return value

    @model_validator(mode="after")
    def _only_verified_entries_carry_contacts(self) -> "ResourceEntry":
        verified = self.verification is Verification.VERIFIED
        if not verified and (self.phone or self.url):
            raise ValueError(f"{self.id}: a phone or url is allowed only on a verified entry")
        if verified and not self.supported_by:
            raise ValueError(f"{self.id}: a verified entry needs at least one supported claim")
        if verified and not (self.phone or self.url):
            raise ValueError(f"{self.id}: a verified entry needs a url or a phone")
        if verified and not (
            self.applies_to.categories
            and self.applies_to.payment_statuses
            and self.applies_to.payment_methods
        ):
            raise ValueError(f"{self.id}: a verified entry needs a non-empty applies_to")
        return self


class Registry(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    version: str
    hindi_note: str
    resources: list[ResourceEntry]

    @model_validator(mode="after")
    def _unique_ids(self) -> "Registry":
        ids = [r.id for r in self.resources]
        if len(set(ids)) != len(ids):
            raise ValueError("resource ids must be unique")
        return self

    def entry(self, resource_id: str) -> ResourceEntry | None:
        return next((r for r in self.resources if r.id == resource_id), None)

    def returnable(self, resource_id: str) -> ResourceEntry | None:
        """The entry if it may be shown to a customer (fully verified), else ``None``."""
        entry = self.entry(resource_id)
        if entry is not None and entry.verification is Verification.VERIFIED:
            return entry
        return None

    def has_unverified_channels(self) -> bool:
        return any(r.verification is not Verification.VERIFIED for r in self.resources)


def load_registry(raw: dict[str, Any]) -> Registry:
    try:
        return Registry.model_validate(raw)
    except ValidationError as exc:
        raise RegistryError(str(exc)) from exc


@lru_cache(maxsize=1)
def get_registry() -> Registry:
    return load_registry(json.loads(RESOURCES_FILE.read_text(encoding="utf-8")))


def applies(
    entry: ResourceEntry,
    categories: Iterable[IncidentCategory],
    status: PaymentStatus,
    method: PaymentMethod,
) -> bool:
    scope = entry.applies_to
    return (
        bool(set(categories) & set(scope.categories))
        and status in scope.payment_statuses
        and method in scope.payment_methods
    )


def resource_view(entry: ResourceEntry, language: Language) -> ResourceView:
    return ResourceView(
        id=entry.id,
        organisation=entry.organisation.get(language),
        kind=entry.kind,
        title=entry.title.get(language),
        url=entry.url,
        phone=entry.phone,
        scope=entry.scope.get(language),
        limitations=entry.limitations.get(language),
        source_url=entry.source_url,
        last_checked=entry.last_checked,
    )
