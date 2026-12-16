"""Thin HTTP client for the standalone Baileys bridge."""

import os
import re
from typing import Any
from urllib.parse import quote, urlsplit

import requests

import config
from logger import ErrorCode, log_error

REQUEST_TIMEOUT_SEC = 15
HEALTH_TIMEOUT_SEC = 3
_HTTP_SESSION = requests.Session()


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


def check_bridge_health() -> bool:
    config.reload_config()
    base_url = config.WA_BRIDGE_URL.strip().rstrip("/")
    parsed_url = urlsplit(base_url)
    if parsed_url.scheme not in {"http", "https"} or not parsed_url.netloc:
        return False
    try:
        response = _HTTP_SESSION.get(
            f"{base_url}/health",
            headers={"Accept": "application/json"},
            timeout=HEALTH_TIMEOUT_SEC,
        )
    except requests.RequestException:
        return False
    return response.ok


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
        response = _HTTP_SESSION.request(
            method,
            f"{base_url}{path}",
            headers=headers,
            json=payload,
            timeout=REQUEST_TIMEOUT_SEC,
        )
    except requests.RequestException:
        raise WhatsAppWebBridgeError("WhatsApp Web bridge request failed.") from None

    if not response.ok:
        message = f"WhatsApp Web bridge returned HTTP {response.status_code}."
        error_code = None
        try:
            error_response = response.json()
        except ValueError:
            error_response = None
        if isinstance(error_response, dict):
            error_code = error_response.get("error_code")
            bridge_message = error_response.get("message")
            if isinstance(bridge_message, str) and bridge_message.strip():
                message = bridge_message.strip()
        if error_code == "SEND_COOLDOWN":
            message = f"WhatsApp Web send cooldown: {message}"
        elif error_code == "SESSION_BANNED":
            message = f"WhatsApp Web session is banned or forbidden: {message}"
        raise WhatsAppWebBridgeError(
            message,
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


def fetch_bridge_media(filename: str) -> tuple[bytes, str]:
    if (
        not filename
        or os.path.basename(filename) != filename
        or not re.fullmatch(
            r"[A-Za-z0-9_-]{2,40}_[A-Za-z0-9._-]+\."
            r"(?:jpg|jpeg|png|webp|gif|ogg|mp3|m4a|wav|aac|opus)",
            filename,
            flags=re.IGNORECASE,
        )
    ):
        raise ValueError("Media filename is invalid.")
    config.reload_config()
    base_url = config.WA_BRIDGE_URL.strip().rstrip("/")
    parsed_url = urlsplit(base_url)
    if parsed_url.scheme not in {"http", "https"} or not parsed_url.netloc:
        raise WhatsAppWebBridgeError(
            "WA_BRIDGE_URL must be a valid HTTP or HTTPS URL.",
            error_code=ErrorCode.CONFIG_ERR,
        )
    headers = {"Accept": "application/octet-stream"}
    if config.WA_BRIDGE_SECRET:
        headers["X-Bridge-Secret"] = config.WA_BRIDGE_SECRET
    try:
        response = _HTTP_SESSION.get(
            f"{base_url}/media/{quote(filename, safe='')}",
            headers=headers,
            timeout=REQUEST_TIMEOUT_SEC,
        )
    except requests.RequestException:
        raise WhatsAppWebBridgeError("WhatsApp Web bridge media request failed.") from None
    if not response.ok:
        message = f"WhatsApp Web bridge returned HTTP {response.status_code}."
        try:
            error_response = response.json()
        except ValueError:
            error_response = None
        if isinstance(error_response, dict):
            bridge_message = error_response.get("message")
            if isinstance(bridge_message, str) and bridge_message.strip():
                message = bridge_message.strip()
        raise WhatsAppWebBridgeError(
            message,
            status_code=response.status_code,
        )
    return response.content, response.headers.get("Content-Type", "application/octet-stream")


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
    *,
    media_type: str | None = None,
    media_base64: str | None = None,
    mime_type: str | None = None,
    caption: str | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "session_id": session_id,
        "phone_number": phone_number,
        "text": text,
    }
    if media_type is not None:
        payload.update({
            "media_type": media_type,
            "media_base64": media_base64,
            "mime_type": mime_type,
            "caption": caption,
        })
    return _request(
        "POST",
        "/messages/send",
        payload=payload,
    )
