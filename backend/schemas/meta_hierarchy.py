"""Contracts for Meta hierarchy query and demo operations."""

from datetime import date
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


MetaEnvironment = Literal["production", "sandbox", "demo"]
MetaEntityLevel = Literal["account", "campaign", "adset", "ad"]
MetaBreakdownGroup = Literal[
    "demographics", "geo", "placement", "device", "hourly",
]
MetaSyncStatus = Literal["synced", "partial", "failed", "skipped"]
MetaNodeType = Literal[
    "profile", "business", "ad_account", "page",
    "campaign", "adset", "ad", "creative",
]
MetaCrudNodeType = Literal[
    "business", "ad_account", "campaign", "adset", "ad",
]
MetaExtractionStatus = Literal["ok", "partial", "blocked", "failed"]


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


class MetaHierarchySyncRequest(BaseModel):
    environment: MetaEnvironment = "production"
    business_ids: list[str] | None = None
    provider_id: int | None = Field(default=None, ge=1)
    date_preset: str = Field(default="last_7d", min_length=1, max_length=32)
    levels: list[MetaEntityLevel] | None = None
    breakdown_groups: list[MetaBreakdownGroup] | None = None


class MetaHierarchySyncBusinessResult(BaseModel):
    business_id: str | None
    status: MetaSyncStatus
    message: str | None = None
    counts: dict[str, int] = Field(default_factory=dict)
    throttle_usage: dict[str, Any] = Field(default_factory=dict)


class MetaHierarchySyncResponse(BaseModel):
    environment: MetaEnvironment
    businesses: list[MetaHierarchySyncBusinessResult]
    status: MetaSyncStatus = "synced"
    synced: int = 0
    partial: int = 0
    failed: int = 0
    skipped: int = 0
    breakdowns: int = 0
    throttle_usage: dict[str, Any] = Field(default_factory=dict)


class MetaBreakdownExtractRequest(BaseModel):
    environment: MetaEnvironment = "production"
    ad_account_id: str | None = Field(default=None, min_length=1, max_length=128)
    entity_id: str | None = Field(default=None, min_length=1, max_length=128)
    entity_level: MetaEntityLevel | None = None
    breakdown_groups: list[MetaBreakdownGroup] = Field(
        default_factory=lambda: [
            "demographics", "geo", "placement", "device", "hourly",
        ]
    )
    provider_id: int | None = Field(default=None, ge=1)
    date_preset: str = Field(default="last_30d", min_length=1, max_length=32)


class MetaBreakdownExtractionResponse(BaseModel):
    status: MetaExtractionStatus
    counts: dict[str, int]
    throttle_usage: dict[str, Any]
    errors: list[dict[str, Any]]


class MetaTreeExtractRequest(BaseModel):
    node_type: MetaNodeType
    target_id: str | int | None = None
    provider_id: int | None = Field(default=None, ge=1)
    environment: MetaEnvironment = "production"
    include_children: bool = False
    include_insights: bool = False
    date_preset: str = Field(default="last_7d", min_length=1, max_length=32)


class MetaTreeExtractionResponse(BaseModel):
    status: MetaExtractionStatus
    counts: dict[str, int]
    data: dict[str, Any] | list[dict[str, Any]] | None = None
    extracted_node: dict[str, Any] | list[dict[str, Any]] | None = None
    errors: list[dict[str, Any]]


class MetaLocalNodeCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    environment: MetaEnvironment = "production"
    name: str = Field(min_length=1, max_length=255)
    parent_id: str | None = Field(default=None, min_length=1, max_length=128)
    currency: str | None = Field(default=None, max_length=8)
    status: str | None = Field(default=None, max_length=64)
    effective_status: str | None = Field(default=None, max_length=64)
    objective: str | None = Field(default=None, max_length=64)
    daily_budget: Decimal | None = Field(
        default=None,
        ge=Decimal("0"),
        max_digits=20,
        decimal_places=8,
    )
    lifetime_budget: Decimal | None = Field(
        default=None,
        ge=Decimal("0"),
        max_digits=20,
        decimal_places=8,
    )


class MetaLocalNodeUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=255)
    currency: str | None = Field(default=None, max_length=8)
    status: str | None = Field(default=None, max_length=64)
    effective_status: str | None = Field(default=None, max_length=64)
    objective: str | None = Field(default=None, max_length=64)
    daily_budget: Decimal | None = Field(
        default=None,
        ge=Decimal("0"),
        max_digits=20,
        decimal_places=8,
    )
    lifetime_budget: Decimal | None = Field(
        default=None,
        ge=Decimal("0"),
        max_digits=20,
        decimal_places=8,
    )


class MetaLocalNodeDuplicate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    include_children: bool = True


class MetaPerformanceRow(BaseModel):
    business_id: str | None
    ad_account_id: str | None
    entity_level: MetaEntityLevel
    entity_id: str
    currency: str | None
    date_start: date
    date_stop: date
    spend: int | float | None
    impressions: int | float | None
    reach: int | float | None
    clicks: int | float | None
    messaging_conversations_started: int | float | None
    purchases: int | float | None
    link_clicks: int | float | None
    leads: int | float | None
    cost_per_message: int | float | None
    cost_per_purchase: int | float | None


class MetaBreakdownAnalyticsRow(BaseModel):
    breakdown_group: MetaBreakdownGroup
    dimension_key: str
    currency: str | None
    spend: str | None
    impressions: int | None
    reach: int | None
    clicks: int | None
    ctr: str | None
    cpc: str | None
    cpm: str | None


class MetaAnalyticsDiagnosticsResponse(BaseModel):
    environment: MetaEnvironment
    alerts: list[dict[str, Any]]
    alert_count: int
