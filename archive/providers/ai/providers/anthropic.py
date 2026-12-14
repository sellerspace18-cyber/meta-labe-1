"""Adapter for the Anthropic Messages API."""

import requests

import config
from ai.providers.base import ProviderResponse


def generate(
    *,
    api_key: str,
    model: str,
    prompt: str,
    system_prompt: str,
) -> ProviderResponse:
    response = requests.post(
        config.AI_ENDPOINTS["claude"],
        headers={"x-api-key": api_key, "anthropic-version": "2023-06-01"},
        json={
            "model": model,
            "max_tokens": 1024,
            "system": system_prompt,
            "messages": [{"role": "user", "content": prompt}],
        },
        timeout=25,
    )
    try:
        data = response.json()
        if not response.ok or "error" in data:
            raise ValueError
        usage = data.get("usage", {})
        text = "".join(
            str(block.get("text", ""))
            for block in data["content"]
            if block.get("type") == "text"
        ).strip()
        return ProviderResponse(
            text=text,
            prompt_tokens=int(usage.get("input_tokens", 0)),
            completion_tokens=int(usage.get("output_tokens", 0)),
        )
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise RuntimeError("AI provider response was not valid.") from exc
