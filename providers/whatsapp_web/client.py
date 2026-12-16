"""Thin HTTP client for the standalone Baileys bridge."""

from typing import Any
from urllib.parse import quote, urlsplit

import requests

import config
from logger import ErrorCode, log_error

REQUEST_TIMEOUT_SEC = 15


class WhatsAppWebBridgeError(RuntimeError):
    def __init__(
        self,
        message: str,
        *,
        error_code: ErrorCode = ErrorCode.META_API_ERR,
        status_code: int | None = None,
    ) -> None:
        self.error_code = error_code.value
        self.status_code = status_code
        log_error(error_code, "providers.whatsapp_web", message)
        super().__init__(message)


def _request(method: str, path: str, *, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    config.reload_config()
    base_url = config.WA_BRIDGE_URL.strip().rstrip("/")
    parsed_url = urlsplit(base_url)
    if parsed_url.scheme not in {"http", "https"} or not parsed_url.netloc:
        raise WhatsAppWebBridgeError(
            "WA_BRIDGE_URL must be a valid HTTP or HTTPS URL.",
            error_code=ErrorCode.CONFIG_ERR,
        )

    headers = {"Accept": "application/json"}
    if config.WA_BRIDGE_SECRET:
        headers["X-Bridge-Secret"] = config.WA_BRIDGE_SECRET
    try:
        response = requests.request(
            method,
            f"{base_url}{path}",
            headers=headers,
            json=payload,
            timeout=REQUEST_TIMEOUT_SEC,
        )
    except requests.RequestException:
        raise WhatsAppWebBridgeError("WhatsApp Web bridge request failed.") from None

    if not response.ok:
        raise WhatsAppWebBridgeError(
            f"WhatsApp Web bridge returned HTTP {response.status_code}.",
            status_code=response.status_code,
        )
    try:
        result = response.json()
    except ValueError:
        raise WhatsAppWebBridgeError(
            "WhatsApp Web bridge returned invalid JSON.",
            status_code=response.status_code,
        ) from None
    if not isinstance(result, dict):
        raise WhatsAppWebBridgeError(
            "WhatsApp Web bridge returned an invalid response.",
            status_code=response.status_code,
        )
    return result


def list_bridge_sessions() -> list[dict[str, Any]]:
    result = _request("GET", "/sessions")
    sessions = result.get("sessions")
    if not isinstance(sessions, list) or any(not isinstance(item, dict) for item in sessions):
        raise WhatsAppWebBridgeError("WhatsApp Web bridge returned invalid session data.")
    return sessions


def start_bridge_session(session_id: str) -> dict[str, Any]:
    return _request("POST", f"/sessions/{quote(session_id, safe='')}/start")


def get_bridge_session_status(session_id: str) -> dict[str, Any]:
    return _request("GET", f"/sessions/{quote(session_id, safe='')}/status")


def logout_bridge_session(session_id: str) -> dict[str, Any]:
    return _request("POST", f"/sessions/{quote(session_id, safe='')}/logout")


def send_bridge_message(
    session_id: str,
    phone_number: str,
    text: str,
) -> dict[str, Any]:
    return _request(
        "POST",
        "/messages/send",
        payload={
            "session_id": session_id,
            "phone_number": phone_number,
            "text": text,
        },
    )
