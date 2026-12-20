"""Read-only AI Agent summaries built from MySQL ads data."""

from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote

import httpx
from backend.schemas import AIAgentChatResponse
from backend.services.capability_hub import (
    CapabilityHubError,
    resolve_provider_runtime,
)
from database import ai_messages_repo
from backend.services.gateway import execute_external_call


class AIAgentProviderError(RuntimeError):
    pass


def _send_runtime_chat(
    runtime: dict[str, Any],
    message: str,
    model: str,
    *,
    system_prompt: str | None = None,
) -> str:
    preset = str(runtime["preset"])
    base_url = str(runtime["base_url"]).rstrip("/")
    headers = dict(runtime["headers"])
    if preset == "anthropic-claude":
        url = f"{base_url}/v1/messages"
        payload = {
            "model": model,
            "max_tokens": 1024,
            **({"system": system_prompt} if system_prompt else {}),
            "messages": [{"role": "user", "content": message}],
        }
    elif preset == "google-gemini":
        url = f"{base_url}/models/{quote(model, safe='')}:generateContent"
        payload = {
            **(
                {"systemInstruction": {"parts": [{"text": system_prompt}]}}
                if system_prompt else {}
            ),
            "contents": [{"role": "user", "parts": [{"text": message}]}],
        }
    else:
        url = f"{base_url}/chat/completions"
        payload = {
            "model": model,
            "messages": [
                *([{"role": "system", "content": system_prompt}] if system_prompt else []),
                {"role": "user", "content": message},
            ],
            "temperature": 0.3,
        }
    try:
        response = httpx.post(
            url,
            headers=headers,
            params=runtime.get("params") or {},
            json=payload,
            timeout=30.0,
        )
        response.raise_for_status()
        data = response.json()
    except httpx.HTTPStatusError as error:
        raise AIAgentProviderError(
            f"{runtime['name']} returned HTTP {error.response.status_code}. Check its credential and access in Noyau Connections."
        ) from None
    except httpx.RequestError:
        raise AIAgentProviderError(
            f"Could not reach {runtime['name']}. Check its endpoint and connection status in Noyau Connections."
        ) from None
    except ValueError:
        raise AIAgentProviderError(
            f"{runtime['name']} returned an invalid response."
        ) from None

    if preset == "anthropic-claude":
        content = data.get("content") if isinstance(data, dict) else None
        text = next(
            (
                item.get("text")
                for item in content or []
                if isinstance(item, dict) and item.get("type") == "text"
            ),
            None,
        )
    elif preset == "google-gemini":
        candidates = data.get("candidates") if isinstance(data, dict) else None
        parts = (
            candidates[0].get("content", {}).get("parts", [])
            if candidates and isinstance(candidates[0], dict)
            else []
        )
        text = next(
            (item.get("text") for item in parts if isinstance(item, dict)),
            None,
        )
    else:
        choices = data.get("choices") if isinstance(data, dict) else None
        first = choices[0] if choices and isinstance(choices[0], dict) else {}
        text = (first.get("message") or {}).get("content")
    if not isinstance(text, str) or not text.strip():
        raise AIAgentProviderError(f"{runtime['name']} returned no chat response.")
    return text.strip()


def chat(
    message: str,
    account_id: str | None = None,
    *,
    owner_user_id: int,
    provider_id: int | None = None,
) -> AIAgentChatResponse:
    runtime = resolve_provider_runtime(owner_user_id, "ai_chat", provider_id)
    variables = runtime["decrypted_vars"]
    model = str(
        variables.get("AI_MODEL_NAME")
        or variables.get("DEEPSEEK_MODEL")
        or {
            "openai": "gpt-4o-mini",
            "deepseek": "deepseek-chat",
            "anthropic-claude": "claude-3-5-sonnet-latest",
            "google-gemini": "gemini-2.5-flash",
            "qwen-dashscope": "qwen-plus",
        }.get(runtime["preset"], "")
    ).strip()
    if not model:
        raise CapabilityHubError(
            "missing_secret",
            "Set a model name for this provider in Noyau Connections.",
            capability="ai_chat",
            provider_id=runtime["provider_id"],
        )

    user_row = ai_messages_repo.create_message(
        runtime["slug"],
        model,
        "user",
        message,
        status="SENT",
    )
    try:
        reply = execute_external_call(
            runtime["slug"],
            "chat_completion",
            lambda: _send_runtime_chat(runtime, message, model),
            account_or_session=account_id,
        )
    except AIAgentProviderError as error:
        ai_messages_repo.create_message(
            runtime["slug"],
            model,
            "assistant",
            "",
            status="FAILED",
            error_detail=str(error),
        )
        raise

    assistant_row = ai_messages_repo.create_message(
        runtime["slug"],
        model,
        "assistant",
        str(reply),
        status="RECEIVED",
    )
    return AIAgentChatResponse(
        reply=str(reply),
        mode="deepseek" if runtime["preset"] == "deepseek" else "external_llm",
        account_id=account_id,
        metrics_used={},
        model=model,
        user_message_id=int(user_row["id"]),
        assistant_message_id=int(assistant_row["id"]),
        timestamp=datetime.now(timezone.utc),
    )
