"""Official DeepSeek chat completion client."""

import httpx

from database.providers_repo import get_provider_runtime_config
from logger import ErrorCode, log_error


REQUEST_TIMEOUT_SEC = 30


class DeepSeekProviderError(Exception):
    def __init__(
        self,
        message: str,
        *,
        error_code: ErrorCode = ErrorCode.META_API_ERR,
        code: str | int | None = None,
    ) -> None:
        self.code = code
        self.error_code = error_code.value
        log_error(error_code, "providers.deepseek", message)
        super().__init__(message)


class DeepSeekConfigurationError(DeepSeekProviderError):
    def __init__(self, message: str) -> None:
        super().__init__(message, error_code=ErrorCode.CONFIG_ERR)


class DeepSeekAPIError(DeepSeekProviderError):
    pass


def _resolve_config(model: str | None = None) -> tuple[str, str, str]:
    registry = get_provider_runtime_config("deepseek-ai")
    if (
        registry is None
        or registry.get("enabled") is False
        or registry.get("status") == "DISABLED"
    ):
        raise DeepSeekConfigurationError(
            "The deepseek-ai provider is disabled or unavailable."
        )

    api_key = str(registry.get("DEEPSEEK_API_KEY") or "").strip()
    if not api_key:
        raise DeepSeekConfigurationError(
            "DEEPSEEK_API_KEY is missing in the active deepseek-ai provider."
        )

    base_url = str(
        registry.get("DEEPSEEK_API_URL")
        or registry.get("base_url")
        or "https://api.deepseek.com"
    ).strip().rstrip("/")
    resolved_model = str(model or "").strip()
    if not resolved_model:
        resolved_model = str(
            registry.get("DEEPSEEK_MODEL")
            or registry.get("model_name")
            or "deepseek-flash"
        ).strip() or "deepseek-flash"
    return api_key, base_url, resolved_model


def send_chat_completion(
    messages: list[dict[str, str]],
    model: str | None = None,
    temperature: float = 0.3,
) -> dict[str, str]:
    api_key, base_url, resolved_model = _resolve_config(model)
    url = f"{base_url}/chat/completions"
    try:
        response = httpx.post(
            url,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": resolved_model,
                "messages": messages,
                "temperature": temperature,
            },
            timeout=REQUEST_TIMEOUT_SEC,
        )
        response.raise_for_status()
        data = response.json()
    except httpx.HTTPStatusError as error:
        status_code = error.response.status_code
        error_code = (
            ErrorCode.META_AUTH_200
            if status_code in {401, 403}
            else ErrorCode.META_API_ERR
        )
        raise DeepSeekProviderError(
            f"DeepSeek API request failed (HTTP {status_code}).",
            error_code=error_code,
            code=status_code,
        ) from None
    except httpx.RequestError:
        raise DeepSeekAPIError("DeepSeek request failed.") from None
    except ValueError:
        raise DeepSeekAPIError("DeepSeek returned an invalid JSON response.") from None

    if not isinstance(data, dict):
        raise DeepSeekAPIError("DeepSeek returned an invalid response.")
    choices = data.get("choices")
    if not isinstance(choices, list) or not choices:
        raise DeepSeekAPIError("DeepSeek returned no chat completion.")
    choice = choices[0]
    if not isinstance(choice, dict):
        raise DeepSeekAPIError("DeepSeek returned an invalid chat completion.")
    message = choice.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if not isinstance(content, str) or not content.strip():
        raise DeepSeekAPIError("DeepSeek returned an empty chat completion.")
    return {"reply": content, "model": resolved_model}
