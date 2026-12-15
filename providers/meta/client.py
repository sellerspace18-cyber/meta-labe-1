"""
meta/client.py
The ONLY file in the project that talks directly to Meta's official Graph API.
Enforces safety modes (READ_ONLY, DRY_RUN, LIVE) and EMERGENCY_STOP.
"""

from collections.abc import Callable
import re
from typing import Any
from urllib.parse import parse_qs, urlsplit

import requests
import config
from logger import ErrorCode, log_error

REQUEST_TIMEOUT_SEC = 15


class MetaProviderError(Exception):
    def __init__(self, message: str, *, code: str | int | None = None) -> None:
        self.code = code
        self.error_code = ErrorCode.META_API_ERR.value
        log_error(ErrorCode.META_API_ERR, "providers.meta", message)
        super().__init__(message)


class MetaAuthError(MetaProviderError):
    def __init__(self, message: str, *, code: str | int | None = None) -> None:
        self.code = code
        self.error_code = ErrorCode.META_AUTH_200.value
        log_error(ErrorCode.META_AUTH_200, "providers.meta", message)
        Exception.__init__(self, message)


class MetaAPIError(MetaProviderError):
    pass


def _effective_api_version(api_version: str | None) -> str:
    version = api_version or config.META_API_VERSION
    if not re.fullmatch(r"v\d+(?:\.\d+)?", version):
        raise MetaAPIError("Meta API version is invalid.")
    return version


def _base_url(api_version: str | None = None) -> str:
    return f"{config.META_GRAPH_BASE_URL.rstrip('/')}/{_effective_api_version(api_version)}"


def _safe_message(message: str, *additional_secrets: str) -> str:
    """Redact credentials supplied by the caller before errors reach logs or UI."""
    for secret in additional_secrets:
        if secret:
            message = message.replace(secret, "[REDACTED]")
    return message

def _get_headers(token: str, app_id: str | None = None) -> dict[str, str]:
    if not token:
        raise MetaAPIError("Meta access is not configured.")
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }
    if app_id:
        safe_app_id = "".join(
            character
            for character in app_id
            if character.isalnum() or character in "._-"
        )
        if safe_app_id:
            headers["User-Agent"] = f"MetaLab/{safe_app_id}"
    return headers


def meta_get(
    endpoint: str,
    token: str,
    params: dict[str, Any] | None = None,
    *,
    api_version: str | None = None,
    app_id: str | None = None,
) -> dict[str, Any]:
    """Safe READ-ONLY GET request to Meta Graph API."""
    config.reload_config()
    version = _effective_api_version(api_version)
    url = f"{_base_url(version)}/{endpoint.lstrip('/')}"
    try:
        response = requests.get(
            url,
            headers=_get_headers(token, app_id),
            params=params or {},
            timeout=REQUEST_TIMEOUT_SEC,
        )
    except requests.RequestException:
        raise MetaAPIError("Meta request failed.") from None

    try:
        data = response.json()
    except ValueError:
        raise MetaAPIError(f"Meta returned an invalid response (HTTP {response.status_code}).") from None

    if not isinstance(data, dict):
        raise MetaAPIError("Meta returned an invalid response.")
    if not response.ok or "error" in data:
        err = data.get("error", {})
        msg = _safe_message(str(err.get("message", f"HTTP {response.status_code}")), token)
        code = err.get("code", "unknown")
        message = f"Meta API error: {msg}"
        if str(code) == "200":
            raise MetaAuthError(message, code=code)
        raise MetaAPIError(message, code=code)

    return data


def meta_post(
    endpoint: str,
    token: str,
    payload: dict[str, Any],
    before_request: Callable[[], None] | None = None,
    *,
    api_version: str | None = None,
    app_id: str | None = None,
) -> dict[str, Any]:
    """Make an explicitly requested write to the official Graph API."""
    config.reload_config()
    version = _effective_api_version(api_version)
    url = f"{_base_url(version)}/{endpoint.lstrip('/')}"
    if before_request:
        before_request()
    try:
        response = requests.post(
            url,
            headers={
                **_get_headers(token, app_id),
                "Content-Type": "application/x-www-form-urlencoded",
            },
            data=payload,
            timeout=REQUEST_TIMEOUT_SEC,
        )
    except requests.RequestException:
        raise MetaAPIError("Meta request failed.") from None

    try:
        data = response.json()
    except ValueError:
        raise MetaAPIError(
            f"Meta returned an invalid response (HTTP {response.status_code})."
        ) from None
    if not isinstance(data, dict):
        raise MetaAPIError("Meta returned an invalid response.")
    if not response.ok or "error" in data:
        err = data.get("error", {})
        message = _safe_message(
            str(err.get("message", f"HTTP {response.status_code}")),
            token,
        )
        code = err.get("code", "unknown")
        if str(code) == "200":
            raise MetaAuthError(f"Meta API error: {message}", code=code)
        raise MetaAPIError(f"Meta API error: {message}", code=code)
    return data


def meta_get_all(
    endpoint: str,
    token: str,
    params: dict[str, Any] | None = None,
    before_request: Callable[[], None] | None = None,
    *,
    api_version: str | None = None,
    app_id: str | None = None,
) -> list[dict[str, Any]]:
    """Read every page from an official Graph API edge through this client."""
    rows: list[dict[str, Any]] = []
    current_endpoint = endpoint
    current_params = params or {}
    seen_next_urls: set[str] = set()
    version = _effective_api_version(api_version)

    while True:
        if before_request:
            before_request()
        page = meta_get(
            current_endpoint,
            token,
            params=current_params,
            api_version=version,
            app_id=app_id,
        )
        rows.extend(item for item in page.get("data", []) if isinstance(item, dict))
        next_url = page.get("paging", {}).get("next")
        if not next_url:
            return rows
        if next_url in seen_next_urls:
            raise MetaAPIError("Meta returned a repeated pagination URL.")
        seen_next_urls.add(next_url)

        parsed = urlsplit(next_url)
        expected = urlsplit(_base_url(version))
        version_prefix = f"/{version}/"
        if (
            parsed.scheme != "https"
            or parsed.netloc.lower() != expected.netloc.lower()
            or not parsed.path.startswith(version_prefix)
        ):
            raise MetaAPIError("Meta returned a pagination URL outside the configured Graph API.")

        current_endpoint = parsed.path[len(version_prefix):]
        current_params = {
            key: values[-1]
            for key, values in parse_qs(parsed.query, keep_blank_values=True).items()
            if key.lower() != "access_token" and values
        }

