"""Pydantic request and response contracts for the public API."""

from typing import Any, Literal

from pydantic import BaseModel, Field

DatePreset = Literal["today", "yesterday", "last_7d", "last_30d"]


class HealthResponse(BaseModel):
    status: Literal["ok"]
    service: str


class SafetyStatus(BaseModel):
    safety_mode: Literal["READ_ONLY", "DRY_RUN", "LIVE"]
    configured_safety_mode: Literal["READ_ONLY", "DRY_RUN", "LIVE"]
    emergency_stop: bool
    database: dict[str, Any]
    secrets: dict[str, bool]


class EmergencyStopResponse(BaseModel):
    emergency_stop: bool
    safety_mode: Literal["READ_ONLY", "DRY_RUN", "LIVE"]


class AdDataResponse(BaseModel):
    date_preset: DatePreset
    campaigns: list[dict[str, Any]]
    ad_sets: list[dict[str, Any]]
    ads: list[dict[str, Any]]


class SummaryResponse(BaseModel):
    date_preset: DatePreset
    campaigns: dict[str, Any]
    ad_sets: dict[str, Any]
    ads: dict[str, Any]
    campaign_count: int
    ad_set_count: int
    ad_count: int
    campaign_rows: list[dict[str, Any]]
    ad_set_rows: list[dict[str, Any]]
    ad_rows: list[dict[str, Any]]


class OverviewResponse(BaseModel):
    summary: SummaryResponse
    alerts: list[dict[str, Any]]


class DiscoveryResponse(BaseModel):
    accounts: list[dict[str, Any]]
    new_accounts: int


class SyncResponse(BaseModel):
    accounts_synced: int
    campaigns_saved: int
    message: str


class CodWasteResponse(BaseModel):
    date_preset: DatePreset
    cod_tracking_available: bool
    cod_note: str
    wasted_spend: float
    waste_alerts: list[dict[str, Any]]
    other_alerts: list[dict[str, Any]]


class AIAnalysisRequest(BaseModel):
    date_preset: DatePreset = "last_7d"
    account_id: str | None = Field(default=None, max_length=64)


class AIAnalysisResponse(BaseModel):
    analysis: str
    provider: str
    model: str
    estimated_cost_usd: float
    date_preset: DatePreset


class SettingsResponse(BaseModel):
    safety_mode: Literal["READ_ONLY", "DRY_RUN", "LIVE"]
    emergency_stop: bool
    ai_provider: str
    ai_monthly_cap_usd: float
    alert_max_cpa: float
    alert_min_spend: float
    alert_max_frequency: float
    low_data_clicks: int
    secret_status: dict[str, bool]
    accounts: list[dict[str, Any]]
    database_connected: bool
