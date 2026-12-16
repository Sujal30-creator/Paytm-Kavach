"""The protection guidance catalogue (``app/core/protection_guidance.json``), loaded and checked.

The file holds wording, priority, basis, order and the resource ids each action cites, in English
and Hindi. *When an action applies is decided in Python (``plan.py``). Resource-bearing texts use
``{url}`` and ``{phone}`` placeholders, so contact details come only from the verified registry.
"""

import json
import re
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from app.schemas.incident import ActionBasis, ActionPriority, LimitationCode
from app.services.incidents.resources import Localised, Registry

GUIDANCE_FILE = Path(__file__).resolve().parents[2] / "core" / "protection_guidance.json"
_PLACEHOLDER = re.compile(r"\{([a-z_]+)\}")
CONTACT_PLACEHOLDERS = frozenset({"url", "phone"})
SITUATION_KEYS = frozenset(
    {
        "not_made",
        "not_made_with_proposal",
        "made_by_customer",
        "made_by_customer_amounts",
        "made_by_customer_paid_only",
        "made_without_customer_authorisation",
        "made_without_customer_authorisation_amount",
        "unknown",
        "sensitive_headline",
    }
)


class GuidanceError(ValueError):
    """The guidance file is not valid. Raised at load time."""


class ActionEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    code: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    priority: ActionPriority
    basis: ActionBasis
    resource_ids: list[str]
    text: Localised

    @model_validator(mode="after")
    def _basis_matches_resources(self) -> "ActionEntry":
        if self.basis is ActionBasis.OFFICIAL_GUIDANCE and not self.resource_ids:
            raise ValueError(f"{self.code}: an official_guidance action needs a resource")
        if self.basis is ActionBasis.GENERAL_PRACTICE and self.resource_ids:
            raise ValueError(f"{self.code}: a general_practice action carries no resource")
        return self


class SituationText(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    headline: str = Field(min_length=1)
    summary: str = Field(min_length=1)


class SituationEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    en: SituationText
    hi: SituationText


class Guidance(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    version: str
    hindi_note: str
    actions: list[ActionEntry]
    situations: dict[str, SituationEntry]
    sensitive_shared_note: Localised
    limitations: dict[str, Localised]

    @model_validator(mode="after")
    def _complete(self) -> "Guidance":
        codes = [a.code for a in self.actions]
        if len(set(codes)) != len(codes):
            raise ValueError("action codes must be unique")
        if set(self.situations) != SITUATION_KEYS:
            raise ValueError("situations do not match the expected keys")
        if set(self.limitations) != {c.value for c in LimitationCode}:
            raise ValueError("limitations do not match the limitation codes")
        for action in self.actions:
            if placeholders(action.text.en) != placeholders(action.text.hi):
                raise ValueError(f"{action.code}: English and Hindi placeholders differ")
            unknown = placeholders(action.text.en) - CONTACT_PLACEHOLDERS
            if unknown:
                raise ValueError(f"{action.code}: unknown placeholders {sorted(unknown)}")
            if placeholders(action.text.en) and not action.resource_ids:
                raise ValueError(f"{action.code}: placeholders need a resource")
        for key, entry in self.situations.items():
            for part in ("headline", "summary"):
                if placeholders(getattr(entry.en, part)) != placeholders(getattr(entry.hi, part)):
                    raise ValueError(f"{key}.{part}: English and Hindi placeholders differ")
        return self

    def action(self, code: str) -> ActionEntry:
        return next(a for a in self.actions if a.code == code)

    def order(self, code: str) -> int:
        return [a.code for a in self.actions].index(code)

    def check_resources(self, registry: Registry) -> None:
        """Every cited resource exists in the registry, so the plan engine cannot dangle."""
        for action in self.actions:
            for rid in action.resource_ids:
                if registry.entry(rid) is None:
                    raise GuidanceError(f"{action.code}: unknown resource {rid}")


def placeholders(text: str) -> set[str]:
    return set(_PLACEHOLDER.findall(text))


def load_guidance(raw: dict) -> Guidance:
    try:
        return Guidance.model_validate(raw)
    except ValidationError as exc:
        raise GuidanceError(str(exc)) from exc


@lru_cache(maxsize=1)
def get_guidance() -> Guidance:
    return load_guidance(json.loads(GUIDANCE_FILE.read_text(encoding="utf-8")))
