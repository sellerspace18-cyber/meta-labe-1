"""Request and response models for the supported API."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

DatePreset = Literal["today", "yesterday", "last_7d", "last_30d"]
SafetyMode = Literal["READ_ONLY", "DRY_RUN", "LIVE"]


class HealthResponse(BaseModel):
    status: Literal["ok"]
    service: str


class SafetyStatus(BaseModel):
    safety_mode: SafetyMode
    configured_safety_mode: SafetyMode
    emergency_stop: bool
    database: dict[str, Any]
    secrets: dict[str, bool]


class EmergencyStopResponse(BaseModel):
    emergency_stop: bool
    safety_mode: Literal["READ_ONLY"]


class AccountToggleRequest(BaseModel):
    enabled: bool


class AccountToggleResponse(BaseModel):
    account_id: str
    enabled: bool


class SyncResponse(BaseModel):
    accounts_synced: int
    campaigns_saved: int
    message: str


class SettingsResponse(BaseModel):
    safety_mode: SafetyMode
    emergency_stop: bool
    default_date_preset: DatePreset
    alert_max_cpa: float
    alert_min_spend: float
    alert_max_frequency: float
    low_data_clicks: int
    secret_status: dict[str, bool]


class SettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    default_date_preset: DatePreset | None = None
    alert_max_cpa: float | None = Field(default=None, ge=0)
    alert_min_spend: float | None = Field(default=None, ge=0)
    alert_max_frequency: float | None = Field(default=None, ge=0)
    low_data_clicks: int | None = Field(default=None, ge=0)


class ErrorResponse(BaseModel):
    error_code: str
    message: str
    layer: str
    endpoint: str
    timestamp: datetime


class APIEndpoint(BaseModel):
    path: str
    methods: list[str]


class MySQLDiagnostics(BaseModel):
    connected: bool
    table_counts: dict[str, int | None]


class AIAgentAvailability(BaseModel):
    available: bool
    external_llm: Literal["configured", "unconfigured"]


class AppInfoResponse(BaseModel):
    safety_mode: SafetyMode
    emergency_stop: bool
    mysql: MySQLDiagnostics
    active_providers: list[str]
    ai_agent: AIAgentAvailability
    endpoints: list[APIEndpoint]
