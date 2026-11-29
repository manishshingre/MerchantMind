from datetime import time
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, model_validator

from .classification import Category


Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
Identifier = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9-]{0,63}$")]
Money = Annotated[int, Field(ge=0, le=2_000_000_000)]
BasisPoints = Annotated[int, Field(ge=0, le=10_000)]
Objective = Literal[
    "slow_hours", "basket_value", "repeat_visits", "reduce_waste",
    "revenue", "margins", "reactivation", "cross_selling", "retention",
]


class OfferLimits(BaseModel):
    max_discount_bps: BasisPoints = 1500
    min_margin_bps: BasisPoints = 2000
    budget_paise: Money = 50_000
    redemption_cap: Annotated[int, Field(ge=0, le=1_000_000)] = 20


class OperatingHours(BaseModel):
    weekday: Annotated[int, Field(ge=0, le=6)]
    opens_at: time
    closes_at: time
    capacity_per_hour: Annotated[int, Field(ge=1, le=100_000)]

    @model_validator(mode="after")
    def validate_window(self):
        if self.opens_at.tzinfo is not None or self.closes_at.tzinfo is not None:
            raise ValueError("Operating hours must be local times")
        if self.opens_at >= self.closes_at:
            raise ValueError("Closing time must follow opening time")
        return self


class CatalogueItem(BaseModel):
    id: Identifier
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    kind: Literal["product", "service"]
    price_paise: Money
    cost_paise: Money | None = None


class ProfileFields(BaseModel):
    objective: Objective
    operating_hours: Annotated[list[OperatingHours], Field(min_length=1, max_length=7)]
    catalogue: Annotated[list[CatalogueItem], Field(min_length=1, max_length=250)]
    guardrails: OfferLimits

    @model_validator(mode="after")
    def require_unique_entries(self):
        if len({row.weekday for row in self.operating_hours}) != len(self.operating_hours):
            raise ValueError("Enter at most one operating window for each day")
        if len({item.id for item in self.catalogue}) != len(self.catalogue):
            raise ValueError("Catalogue item IDs must be unique")
        return self


class ProfileEdit(ProfileFields):
    version: Annotated[int, Field(ge=0)]
    description: Text


class BusinessProfile(ProfileFields):
    merchant_id: str
    name: str
    timezone: str
    version: int
    description: str
    taxonomy_version: str | None
    category_id: str | None


class Taxonomy(BaseModel):
    version: str
    categories: list[Category]


class SuggestionRequest(BaseModel):
    version: Annotated[int, Field(gt=0)]


class CategorySuggestion(BaseModel):
    profile_version: int
    taxonomy_version: str
    category_id: str | None


class CategoryConfirmation(SuggestionRequest):
    taxonomy_version: str
    category_id: Identifier
