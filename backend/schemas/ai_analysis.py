"""Contracts for the shared read-only AI analysis endpoint."""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class AIAnalysisRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scope: str = Field(min_length=1, max_length=80)
    title: str = Field(min_length=1, max_length=120)
    data: Any = Field(default_factory=dict)
    question: str | None = Field(default=None, max_length=1200)
    provider_id: int | None = Field(default=None, ge=1)


class AIAnalysisResult(BaseModel):
    summary: str
    whats_good: list[str]
    whats_bad: list[str]
    suggestions: list[str]


class AIAnalysisResponse(BaseModel):
    scope: str
    provider_name: str
    result: AIAnalysisResult
    raw_text: str
