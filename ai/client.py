"""Provider-agnostic AI API interface."""

import re
from dataclasses import dataclass

import requests

import config
from ai.providers.registry import DEFAULT_MODELS, PROVIDERS, TOKEN_RATES_PER_MILLION

MODEL_NAME_PATTERN = re.compile(r"[A-Za-z0-9._-]{1,128}\Z")
SENSITIVE_TEXT_PATTERNS = (
    re.compile(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b"),
    re.compile(r"(?<!\w)\+?\d[\d\s().-]{7,}\d(?!\w)"),
    re.compile(r"\b(?:sk-[A-Za-z0-9_-]{16,}|EA[A-Za-z0-9]{24,}|AIza[A-Za-z0-9_-]{24,})\b"),
    re.compile(r"\bBearer\s+\S+", re.IGNORECASE),
)
SYSTEM_PROMPT = (
    "You are a business performance analyst. Use only supplied anonymized aggregate "
    "advertising numbers. Never request or infer customer names, phone numbers, "
    "account identifiers, tokens, or other personal data. Recommend analysis only; "
    "do not make changes to advertising campaigns."
)


class AIClientError(Exception):
    """Safe, user-facing error raised when an AI provider cannot answer."""


@dataclass(frozen=True)
class AIResult:
    text: str
    provider: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    estimated_cost_usd: float


def generate(
    prompt: str,
    *,
    provider: str | None = None,
    model: str | None = None,
    aggregate_only: bool = False,
) -> AIResult:
    """Send a prompt through one registered provider and return usage metadata."""
    config.reload_config()
    provider_name = (provider or config.AI_PROVIDER).strip().lower()
    model_name = (model or config.AI_MODEL or DEFAULT_MODELS.get(provider_name, "")).strip()
    if provider_name not in PROVIDERS:
        raise AIClientError("The configured AI provider is not supported.")
    if not MODEL_NAME_PATTERN.fullmatch(model_name):
        raise AIClientError("No valid model name is configured for the selected AI provider.")
    sensitive_patterns = SENSITIVE_TEXT_PATTERNS
    if aggregate_only:
        sensitive_patterns = (
            SENSITIVE_TEXT_PATTERNS[0],
            *SENSITIVE_TEXT_PATTERNS[2:],
        )
    if any(pattern.search(prompt) for pattern in sensitive_patterns):
        raise AIClientError("The AI request contains text resembling personal data or a credential.")
    api_key = config.get_ai_key(provider_name)
    if not api_key:
        raise AIClientError(f"The API key for {provider_name} is not configured.")

    try:
        adapter = PROVIDERS[provider_name]
        if provider_name in {"openai", "deepseek", "qwen"}:
            response = adapter(
                provider=provider_name,
                api_key=api_key,
                model=model_name,
                prompt=prompt,
                system_prompt=SYSTEM_PROMPT,
            )
        else:
            response = adapter(
                api_key=api_key,
                model=model_name,
                prompt=prompt,
                system_prompt=SYSTEM_PROMPT,
            )
    except (requests.RequestException, RuntimeError, ValueError, KeyError) as exc:
        raise AIClientError("The AI provider request failed. Check its configuration and connection.") from exc

    input_rate, output_rate = TOKEN_RATES_PER_MILLION[provider_name]
    cost = (
        response.prompt_tokens * input_rate
        + response.completion_tokens * output_rate
    ) / 1_000_000
    return AIResult(
        text=response.text,
        provider=provider_name,
        model=model_name,
        prompt_tokens=response.prompt_tokens,
        completion_tokens=response.completion_tokens,
        estimated_cost_usd=round(cost, 8),
    )


def maximum_estimated_cost(provider: str, prompt_characters: int) -> float:
    """Return a conservative cost ceiling for the fixed 1,024-token response limit."""
    if provider not in TOKEN_RATES_PER_MILLION:
        raise AIClientError("The configured AI provider is not supported.")
    input_rate, output_rate = TOKEN_RATES_PER_MILLION[provider]
    input_character_ceiling = max(1, prompt_characters) + len(SYSTEM_PROMPT)
    estimated = (input_character_ceiling * input_rate + 1024 * output_rate) / 1_000_000
    return round(estimated, 8)
