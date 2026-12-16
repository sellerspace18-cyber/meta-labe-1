"""Client for the isolated WhatsApp Web bridge."""

from providers.whatsapp_web.client import (
    WhatsAppWebBridgeError,
    check_bridge_health,
    fetch_bridge_media,
    get_bridge_session_status,
    list_bridge_sessions,
    logout_bridge_session,
    send_bridge_message,
    start_bridge_session,
)

__all__ = [
    "WhatsAppWebBridgeError",
    "check_bridge_health",
    "fetch_bridge_media",
    "list_bridge_sessions",
    "start_bridge_session",
    "get_bridge_session_status",
    "logout_bridge_session",
    "send_bridge_message",
]
