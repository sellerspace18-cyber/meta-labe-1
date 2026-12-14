"""
meta/client.py
The ONLY file in the project that talks directly to Meta's official Graph API.
Enforces safety modes (READ_ONLY, DRY_RUN, LIVE) and EMERGENCY_STOP.
"""

from collections.abc import Callable
from typing import Any
from urllib.parse import parse_qs, urlsplit
import requests
import config

REQUEST_TIMEOUT_SEC = 15


class MetaClientError(Exception):
    """Clear error raised when Meta API communication fails or is blocked by safety rules."""

    def __init__(self, message: str, code: str | int | None = None) -> None:
        super().__init__(message)
        self.code = code


def _base_url() -> str:
    return f"{config.META_GRAPH_BASE_URL.rstrip('/')}/{config.META_API_VERSION}"


def _safe_message(message: str, *additional_secrets: str) -> str:
    """Redact configured credentials before an API error can reach UI or logs."""
    secrets = [
        config.META_WHATSAPP_TOKEN,
        config.META_WHATSAPP_VERIFY_TOKEN,
        config.META_ADS_TOKEN,
        config.META_PAGE_TOKEN,
        config.META_APP_SECRET,
        config.MYSQL_PASSWORD,
        *config.AI_API_KEYS.values(),
        *additional_secrets,
    ]
    for secret in secrets:
        if secret:
            message = message.replace(secret, "[REDACTED]")
    return message

def _get_headers(token: str) -> dict[str, str]:
    if not token:
        raise MetaClientError(
            "ERROR [meta/client.py]: Meta token is empty in .env."
        )
    return {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }


def meta_get(endpoint: str, token: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    """Safe READ-ONLY GET request to Meta Graph API."""
    config.reload_config()
    url = f"{_base_url()}/{endpoint.lstrip('/')}"
    try:
        response = requests.get(
            url,
            headers=_get_headers(token),
            params=params or {},
            timeout=REQUEST_TIMEOUT_SEC,
        )
    except requests.RequestException as exc:
        raise MetaClientError(
            f"ERROR [meta/client.py]: Network error ({type(exc).__name__})."
        ) from exc

    try:
        data = response.json()
    except ValueError as exc:
        raise MetaClientError(
            f"ERROR [meta/client.py]: Invalid JSON response (HTTP {response.status_code})."
        ) from exc

    if not response.ok or "error" in data:
        err = data.get("error", {})
        msg = _safe_message(
            str(err.get("message", f"HTTP {response.status_code}")),
            token,
        )
        code = err.get("code", "unknown")
        raise MetaClientError(f"ERROR [meta/client.py]: Meta API error (code {code}): {msg}", code=code)

    return data


def meta_get_all(
    endpoint: str,
    token: str,
    params: dict[str, Any] | None = None,
    before_request: Callable[[], None] | None = None,
) -> list[dict[str, Any]]:
    """Read every page from an official Graph API edge through this client."""
    rows: list[dict[str, Any]] = []
    current_endpoint = endpoint
    current_params = params or {}
    seen_next_urls: set[str] = set()

    while True:
        if before_request:
            before_request()
        page = meta_get(current_endpoint, token, params=current_params)
        rows.extend(item for item in page.get("data", []) if isinstance(item, dict))
        next_url = page.get("paging", {}).get("next")
        if not next_url:
            return rows
        if next_url in seen_next_urls:
            raise MetaClientError("ERROR [meta/client.py]: Repeated pagination URL received.")
        seen_next_urls.add(next_url)

        parsed = urlsplit(next_url)
        expected = urlsplit(_base_url())
        version_prefix = f"/{config.META_API_VERSION}/"
        if (
            parsed.scheme != "https"
            or parsed.netloc.lower() != expected.netloc.lower()
            or not parsed.path.startswith(version_prefix)
        ):
            raise MetaClientError(
                "ERROR [meta/client.py]: Refusing pagination outside the configured Graph API."
            )

        current_endpoint = parsed.path[len(version_prefix):]
        current_params = {
            key: values[-1]
            for key, values in parse_qs(parsed.query, keep_blank_values=True).items()
            if key.lower() != "access_token" and values
        }


def meta_post(endpoint: str, token: str, payload: dict[str, Any]) -> dict[str, Any]:
    """
    Protected POST request to Meta Graph API.
    Blocked in READ_ONLY or EMERGENCY_STOP. Simulated in DRY_RUN.
    """
    config.reload_config()
    mode = config.get_effective_mode()

    if mode == "READ_ONLY":
        raise MetaClientError(
            "BLOCKED [meta/client.py]: Write action blocked because mode is READ_ONLY or EMERGENCY_STOP is ON."
        )

    if mode == "DRY_RUN":
        return {"dry_run": True, "endpoint": endpoint, "status": "simulated"}

    config.reload_config()
    url = f"{_base_url()}/{endpoint.lstrip('/')}"
    try:
        response = requests.post(
            url,
            headers=_get_headers(token),
            json=payload,
            timeout=REQUEST_TIMEOUT_SEC,
        )
        data = response.json()
    except (requests.RequestException, ValueError) as exc:
        raise MetaClientError(
            f"ERROR [meta/client.py]: POST failed ({type(exc).__name__})."
        ) from exc

    if not response.ok or "error" in data:
        err = data.get("error", {})
        msg = _safe_message(
            str(err.get("message", f"HTTP {response.status_code}")),
            token,
        )
        code = err.get("code", "unknown")
        raise MetaClientError(f"ERROR [meta/client.py]: Meta API error (code {code}): {msg}")

    return data


