"""Request and response models for the supported API."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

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


class AIAgentChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=2000)
    account_id: str | None = Field(default=None, min_length=1, max_length=64)

    @field_validator("message")
    @classmethod
    def message_must_not_be_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Message must not be empty.")
        return cleaned

    @field_validator("account_id")
    @classmethod
    def account_id_must_not_be_blank(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Account ID must not be empty.")
        return cleaned


class AIAgentChatResponse(BaseModel):
    reply: str
    mode: Literal["mysql_summary", "external_llm"]
    account_id: str | None
    metrics_used: dict[str, Any]
    timestamp: datetime
