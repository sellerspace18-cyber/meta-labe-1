"""Request contracts for the Data Noyau API."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


DataNoyauEnvironment = Literal["production", "sandbox", "demo"]
DataNoyauEntityLevel = Literal["business", "account", "campaign", "adset", "ad"]


class SnapshotCaptureRequest(BaseModel):
    environment: DataNoyauEnvironment = "production"
    entity_level: DataNoyauEntityLevel = "campaign"
    bucket_label: str = Field(default="manual", min_length=1, max_length=32)
    business_id: str | None = Field(default=None, min_length=1, max_length=128)
    ad_account_id: str | None = Field(default=None, min_length=1, max_length=128)


class DemoTimelineResponse(BaseModel):
    environment: Literal["demo"] = "demo"
    entities: int | None = None
    snapshots: int | None = None
    checkpoints: list[str] = Field(default_factory=list)
    deleted_snapshots: int | None = None


class SnapshotDeltaResponse(BaseModel):
    environment: DataNoyauEnvironment
    entity_level: DataNoyauEntityLevel
    entity_id: str
    previous: dict[str, Any] | None
    latest: dict[str, Any]
    delta: dict[str, Any] | None
