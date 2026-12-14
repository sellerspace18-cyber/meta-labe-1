"""Adapter for Google's Gemini generateContent API."""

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
    url = f"{config.AI_ENDPOINTS['gemini'].rstrip('/')}/models/{model}:generateContent"
    response = requests.post(
        url,
        params={"key": api_key},
        json={
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"maxOutputTokens": 1024},
        },
        timeout=25,
    )
    try:
        data = response.json()
        if not response.ok or "error" in data:
            raise ValueError
        usage = data.get("usageMetadata", {})
        text = "".join(
            str(part.get("text", ""))
            for part in data["candidates"][0]["content"]["parts"]
        ).strip()
        return ProviderResponse(
            text=text,
            prompt_tokens=int(usage.get("promptTokenCount", 0)),
            completion_tokens=int(usage.get("candidatesTokenCount", 0)),
        )
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise RuntimeError("AI provider response was not valid.") from exc
