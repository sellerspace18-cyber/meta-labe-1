"""Adapter for OpenAI-compatible chat completion APIs."""

import requests

import config
from ai.providers.base import ProviderResponse


def generate(
    *,
    provider: str,
    api_key: str,
    model: str,
    prompt: str,
    system_prompt: str,
) -> ProviderResponse:
    provider_options = {"max_tokens": 1024}
    if provider == "openai":
        provider_options = {
            "max_completion_tokens": 1024,
            "reasoning_effort": "none",
        }
    elif provider == "qwen":
        provider_options["enable_thinking"] = False
    response = requests.post(
        config.AI_ENDPOINTS[provider],
        headers={"Authorization": f"Bearer {api_key}"},
        json={
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": prompt},
            ],
            **provider_options,
        },
        timeout=25,
    )
    try:
        data = response.json()
        if not response.ok or "error" in data:
            raise ValueError
        usage = data.get("usage", {})
        text = str(data["choices"][0]["message"]["content"]).strip()
        return ProviderResponse(
            text=text,
            prompt_tokens=int(usage.get("prompt_tokens", 0)),
            completion_tokens=int(usage.get("completion_tokens", 0)),
        )
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise RuntimeError("AI provider response was not valid.") from exc
