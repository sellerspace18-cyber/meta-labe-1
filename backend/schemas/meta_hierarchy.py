"""Contracts for Meta hierarchy query and demo operations."""

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel


MetaEnvironment = Literal["production", "sandbox", "demo"]
MetaEntityLevel = Literal["account", "campaign", "adset", "ad"]


class MetaHierarchySummary(BaseModel):
    business_id: str
    currency: str | None
    spend: Decimal | None
    impressions: int | None
    clicks: int | None


class MetaDemoSeedResponse(BaseModel):
    environment: Literal["demo"] = "demo"
    counts: dict[str, int]


class MetaDemoResetResponse(BaseModel):
    environment: Literal["demo"] = "demo"
    deleted_rows: int
