"""Schemas for synthetic customer profiles and personalised payment anomaly detection.

All monetary values and ratios use ``Decimal`` (serialised as decimal strings), never ``float``.
"""

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.payment import MoneyString, _amount_validator, _currency_code


class AnomalyConcernLevel(StrEnum):
    NONE = "NONE"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


class AnomalyMethod(StrEnum):
    ISOLATION_FOREST_AND_BASELINE = "isolation_forest_and_baseline"
    STATISTICAL_BASELINE = "statistical_baseline"
    INSUFFICIENT_HISTORY = "insufficient_history"


class AnomalyStatus(StrEnum):
    EVALUATED = "evaluated"
    INSUFFICIENT_HISTORY = "insufficient_history"


class PersonaHistoryItem(BaseModel):
    transaction_id: str
    occurred_at: datetime
    amount: Decimal
    currency: str
    category: str
    merchant_id: str | None = None
    recipient_label: str


class PersonaSummary(BaseModel):
    profile_id: str
    display_name: str
    display_name_hi: str
    typical_behaviour: str
    typical_behaviour_hi: str
    transaction_count: int
    categories: list[str]
    history_preview: list[PersonaHistoryItem]


class ProfileDirectoryResponse(BaseModel):
    directory_version: str = "1"
    synthetic: Literal[True] = True
    notice: str
    profiles: list[PersonaSummary]


class PaymentAnomalyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    profile_id: Annotated[str, Field(min_length=1, max_length=64)]
    amount: MoneyString
    currency: str = "INR"
    merchant_id: Annotated[str, Field(min_length=1, max_length=64)] | None = None
    category: Annotated[str, Field(min_length=1, max_length=64)] | None = None
    hour: Annotated[int, Field(ge=0, le=23)] | None = None
    language: Literal["en", "hi"] = "en"

    @field_validator("amount", mode="before")
    @classmethod
    def _amount(cls, value: Any) -> Any:
        return _amount_validator(value)

    @field_validator("currency", mode="before")
    @classmethod
    def _currency(cls, value: Any) -> Any:
        return _currency_code(value)


class DeviationIndicatorView(BaseModel):
    code: str
    severity: Literal["info", "medium", "high"]
    label: str
    detail: str


class AnomalyBaselineView(BaseModel):
    scope: Literal["category_and_recipient", "category", "recipient", "overall", "none"]
    sample_count: int
    min_amount: Decimal | None = None
    max_amount: Decimal | None = None
    median_amount: Decimal | None = None
    mad_amount: Decimal | None = None
    ratio_to_median: Decimal | None = None


class AnomalyMeta(BaseModel):
    synthetic_history: Literal[True] = True
    ai_used: Literal[False] = False
    payment_executed: Literal[False] = False
    verification_performed: Literal[False] = False
    request_id: str


class PaymentAnomalyResponse(BaseModel):
    profile_id: str
    profile_name: str
    proposed_amount: Decimal
    currency: str
    category: str | None = None
    merchant_id: str | None = None
    status: AnomalyStatus
    concern_level: AnomalyConcernLevel
    method: AnomalyMethod
    isolation_forest_used: bool
    baseline: AnomalyBaselineView
    indicators: list[DeviationIndicatorView] = Field(default_factory=list)
    features_evaluated: list[str] = Field(default_factory=list)
    headline: str
    body: str
    guidance: str
    language: Literal["en", "hi"] = "en"
    meta: AnomalyMeta
