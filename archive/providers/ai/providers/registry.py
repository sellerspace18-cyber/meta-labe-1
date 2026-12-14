"""AI provider registry; add an adapter here to enable another provider."""

from collections.abc import Callable

from ai.providers import anthropic, gemini, openai_compatible
from ai.providers.base import ProviderResponse

ProviderFunction = Callable[..., ProviderResponse]

DEFAULT_MODELS = {
    "claude": "claude-haiku-5-5",
    "gemini": "gemini-3.5-flash-lite",
    "openai": "gpt-6-luna",
    "deepseek": "deepseek-flash",
    "qwen": "qwen3.8-flash",
}
# USD per million tokens. Rates use standard paid pricing and round up where
# regional prices or provider peak/off-peak rates vary, keeping spend checks safe.
TOKEN_RATES_PER_MILLION = {
    "claude": (0.10, 0.50),
    "gemini": (0.30, 2.50),
    "openai": (0.10, 0.50),
    "deepseek": (0.30, 1.32),
    # Qwen is billed in CNY on the configured international endpoint. These
    # USD estimates round up from the published regional prices and current FX.
    "qwen": (0.20, 0.60),
}
PROVIDERS: dict[str, ProviderFunction] = {
    "claude": anthropic.generate,
    "gemini": gemini.generate,
    "openai": openai_compatible.generate,
    "deepseek": openai_compatible.generate,
    "qwen": openai_compatible.generate,
}
