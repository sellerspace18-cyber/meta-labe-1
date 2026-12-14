"""Shared response shape for AI provider adapters."""

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class ProviderResponse:
    text: str
    prompt_tokens: int
    completion_tokens: int


class ProviderAdapter(Protocol):
    def generate(
        self,
        *,
        api_key: str,
        model: str,
        prompt: str,
        system_prompt: str,
    ) -> ProviderResponse: ...
