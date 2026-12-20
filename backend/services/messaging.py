"""Messaging orchestration with MySQL-backed channels and Meta provider adapters."""

import hmac
from typing import Any

import config
from backend.services.sync_service import EmergencyStopError
from backend.services.providers_registry import record_provider_api_error
from backend.services.capability_hub import (
    CapabilityHubError,
    resolve_provider_runtime,
)
from database.messaging_repo import (
    insert_message,
    list_channels,
    list_messages,
    upsert_channel,
)
from database.providers_repo import get_provider_runtime_config
from database.repo import get_system_state
from providers.meta.messaging import (
    resolve_messaging_credentials as resolve_legacy_messaging_credentials,
    send_page_message,
    send_whatsapp_template,
    send_whatsapp_text,
    verify_whatsapp_number,
)
from providers.meta.client import MetaAPIError, MetaProviderError
from backend.services.gateway import execute_external_call, record_inbound_traffic


def _ensure_messaging_allowed() -> None:
    config.reload_config()
    if (
        config.EMERGENCY_STOP
        or get_system_state("emergency_stop", "false") == "true"
    ):
        raise EmergencyStopError("Meta messaging is blocked while emergency stop is active.")


def _variables_map(registry: dict[str, Any]) -> dict[str, Any]:
    raw = registry.get("variables", {})
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, list):
        return {
            str(item["var_key"]): item.get("value")
            for item in raw
            if isinstance(item, dict) and item.get("var_key")
        }
    return {}


def _record_messaging_error(platform: str, error: MetaProviderError) -> None:
    provider_slug = "meta-whatsapp" if platform == "WHATSAPP" else "meta-pages"
    record_provider_api_error(
        provider_slug,
        error,
        source_layer="backend.services.messaging",
    )


def resolve_messaging_credentials(
    platform: str,
    owner_user_id: int | None = None,
) -> dict[str, Any]:
    if owner_user_id is None:
        return resolve_legacy_messaging_credentials(platform)
    platform = str(platform).strip().upper()
    capability = "whatsapp_cloud" if platform == "WHATSAPP" else "meta_pages"
    try:
        runtime = resolve_provider_runtime(owner_user_id, capability)
    except CapabilityHubError as error:
        raise MetaAPIError(str(error)) from error
    variables = runtime["decrypted_vars"]
    token = next(
        (
            str(variables[key]).strip()
            for key in (
                ("WHATSAPP_ACCESS_TOKEN", "META_WHATSAPP_TOKEN", "META_ACCESS_TOKEN")
                if platform == "WHATSAPP"
                else ("META_PAGE_TOKEN", "META_ACCESS_TOKEN", "META_ADS_TOKEN")
            )
            if variables.get(key)
        ),
        "",
    )
    if not token:
        raise MetaAPIError(
            "The enabled provider has no active messaging access token. "
            "Configure it in Noyau Connections."
        )
    phone_ids = [
        str(variables[key]).strip()
        for key in (
            "WHATSAPP_PHONE_NUMBER_ID",
            "META_WHATSAPP_PHONE_ID_1",
            "META_WHATSAPP_PHONE_ID_2",
            "META_WHATSAPP_PHONE_ID_3",
        )
        if variables.get(key)
    ] if platform == "WHATSAPP" else []
    return {
        "provider_id": int(runtime["provider_id"]),
        "access_token": token,
        "api_version": str(variables.get("META_API_VERSION") or "v26.0"),
        "app_id": str(variables.get("META_APP_ID") or ""),
        "phone_number_ids": phone_ids,
        "verify_token": str(
            variables.get("WHATSAPP_WEBHOOK_VERIFY_TOKEN")
            or variables.get("META_WHATSAPP_VERIFY_TOKEN")
            or ""
        ),
    }


def get_webhook_verify_token() -> str:
    registry = get_provider_runtime_config("meta-whatsapp")
    if registry:
        verify_token = str(
            _variables_map(registry).get("META_WHATSAPP_VERIFY_TOKEN") or ""
        ).strip()
        if verify_token:
            return verify_token
    registry = get_provider_runtime_config("META")
    if registry:
        return str(
            _variables_map(registry).get("META_WHATSAPP_VERIFY_TOKEN") or ""
        ).strip()
    return ""


def verify_webhook(mode: str, supplied_token: str, challenge: str) -> str | None:
    expected = get_webhook_verify_token()
    if (
        mode != "subscribe"
        or not expected
        or not hmac.compare_digest(str(supplied_token), expected)
    ):
        return None
    return challenge


def _channel_for_inbound(
    platform: str,
    *,
    provider_id: int | None,
    external_account_id: str | None,
    phone_number_id: str | None,
    display_name: str | None,
) -> dict[str, Any] | None:
    return upsert_channel({
        "provider_id": provider_id,
        "platform": platform,
        "external_account_id": external_account_id,
        "phone_number_id": phone_number_id,
        "display_name": display_name,
        "status": "ACTIVE",
        "raw_json": None,
    })


def process_inbound_webhook(payload: dict[str, Any]) -> dict[str, int]:
    stored = 0
    for entry in payload.get("entry", []) if isinstance(payload, dict) else []:
        if not isinstance(entry, dict):
            continue
        entry_id = str(entry.get("id") or "")

        for change in entry.get("changes", []) if isinstance(entry.get("changes"), list) else []:
            if not isinstance(change, dict):
                continue
            value = change.get("value")
            if not isinstance(value, dict):
                continue
            metadata = value.get("metadata") if isinstance(value.get("metadata"), dict) else {}
            phone_number_id = str(metadata.get("phone_number_id") or "")
            if value.get("messages") or phone_number_id:
                channel = _channel_for_inbound(
                    "WHATSAPP",
                    provider_id=None,
                    external_account_id=phone_number_id or None,
                    phone_number_id=phone_number_id or None,
                    display_name=None,
                )
                for message in value.get("messages", []):
                    if not isinstance(message, dict):
                        continue
                    message_id = str(message.get("id") or "")
                    sender_id = str(message.get("from") or "")
                    message_type = str(message.get("type") or "")
                    body = ""
                    text = message.get("text")
                    if isinstance(text, dict):
                        body = str(text.get("body") or "")
                    elif message_type == "button" and isinstance(message.get("button"), dict):
                        body = str(message["button"].get("text") or "")
                    stored_row = insert_message({
                        "channel_id": channel.get("id") if channel else None,
                        "platform": "WHATSAPP",
                        "direction": "INBOUND",
                        "external_message_id": message_id or None,
                        "sender_id": sender_id or None,
                        "recipient_id": phone_number_id or None,
                        "message_type": message_type or None,
                        "body": body or None,
                        "status": "RECEIVED",
                        "raw_json": message,
                    })
                    stored += 1 if stored_row else 0

        messaging_items = entry.get("messaging")
        if isinstance(messaging_items, list):
            for item in messaging_items:
                if not isinstance(item, dict):
                    continue
                message = item.get("message")
                if not isinstance(message, dict):
                    continue
                platform = "INSTAGRAM" if entry_id.startswith("ig") or "instagram" in str(item).lower() else "FACEBOOK"
                sender = item.get("sender") if isinstance(item.get("sender"), dict) else {}
                recipient = item.get("recipient") if isinstance(item.get("recipient"), dict) else {}
                external_account_id = str(recipient.get("id") or entry_id or "")
                channel = _channel_for_inbound(
                    platform,
                    provider_id=None,
                    external_account_id=external_account_id or None,
                    phone_number_id=None,
                    display_name=None,
                )
                stored_row = insert_message({
                    "channel_id": channel.get("id") if channel else None,
                    "platform": platform,
                    "direction": "INBOUND",
                    "external_message_id": str(message.get("mid") or "") or None,
                    "sender_id": str(sender.get("id") or "") or None,
                    "recipient_id": str(recipient.get("id") or "") or None,
                    "message_type": "text",
                    "body": str(message.get("text") or "") or None,
                    "status": "RECEIVED",
                    "raw_json": item,
                })
                stored += 1 if stored_row else 0
    record_inbound_traffic("whatsapp_cloud", "meta_webhook")
    return {"stored": stored}


def list_messaging_channels() -> list[dict[str, Any]]:
    return list_channels()


def list_messaging_messages(
    *,
    channel_id: int | None = None,
    platform: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    return list_messages(
        channel_id=channel_id,
        platform=platform,
        limit=limit,
    )


def verify_channel(
    values: dict[str, Any],
    owner_user_id: int | None = None,
) -> dict[str, Any]:
    _ensure_messaging_allowed()
    platform = str(values.get("platform") or "WHATSAPP").upper()
    if platform not in {"WHATSAPP", "FACEBOOK", "INSTAGRAM"}:
        raise ValueError("Messaging platform is invalid.")
    try:
        credentials = resolve_messaging_credentials(platform, owner_user_id)
    except MetaProviderError as error:
        _record_messaging_error(platform, error)
        raise
    external_account_id = values.get("external_account_id")
    phone_number_id = values.get("phone_number_id")
    status = "UNTESTED"
    raw_json: dict[str, Any] | None = None
    if platform == "WHATSAPP":
        selected_phone_id = str(phone_number_id or (external_account_id or "")).strip()
        if not selected_phone_id:
            phone_ids = credentials.get("phone_number_ids", [])
            selected_phone_id = str(phone_ids[0]).strip() if phone_ids else ""
        if selected_phone_id:
            try:
                raw_json = execute_external_call(
                    "whatsapp_cloud",
                    "verify_whatsapp_number",
                    lambda: verify_whatsapp_number(
                        selected_phone_id,
                        str(credentials["access_token"]),
                    ),
                    account_or_session=selected_phone_id,
                )
            except MetaProviderError as error:
                _record_messaging_error(platform, error)
                raise
            status = "ACTIVE"
            phone_number_id = selected_phone_id
            external_account_id = selected_phone_id
    else:
        status = "ACTIVE" if external_account_id else "UNTESTED"
    channel = upsert_channel({
        "provider_id": credentials["provider_id"],
        "platform": platform,
        "external_account_id": str(external_account_id).strip() if external_account_id else None,
        "phone_number_id": str(phone_number_id).strip() if phone_number_id else None,
        "display_name": values.get("display_name"),
        "status": status,
        "raw_json": raw_json,
    })
    return channel or {
        "provider_id": credentials["provider_id"],
        "platform": platform,
        "external_account_id": external_account_id,
        "phone_number_id": phone_number_id,
        "display_name": values.get("display_name"),
        "status": status,
        "raw_json": raw_json,
    }


def send_message(
    values: dict[str, Any],
    owner_user_id: int | None = None,
) -> dict[str, Any]:
    _ensure_messaging_allowed()
    platform = str(values.get("platform") or "").upper()
    if platform not in {"WHATSAPP", "FACEBOOK", "INSTAGRAM"}:
        raise ValueError("Messaging platform is invalid.")
    try:
        credentials = resolve_messaging_credentials(platform, owner_user_id)
    except MetaProviderError as error:
        _record_messaging_error(platform, error)
        raise
    text = str(values.get("text") or values.get("message") or "").strip()
    recipient_id = str(
        values.get("recipient_id") or values.get("to_number") or ""
    ).strip()
    if not recipient_id or not text:
        raise ValueError("Messaging recipient and text are required.")
    channel_id = values.get("channel_id")
    result: dict[str, Any]
    external_message_id: str | None = None
    try:
        if platform == "WHATSAPP":
            phone_number_id = str(values.get("phone_number_id") or "").strip()
            if not phone_number_id:
                phone_ids = credentials.get("phone_number_ids", [])
                phone_number_id = str(phone_ids[0]).strip() if phone_ids else ""
            if not phone_number_id:
                raise ValueError("A WhatsApp phone number ID is required.")
            template_name = str(values.get("template_name") or "").strip()
            if template_name:
                result = execute_external_call(
                    "whatsapp_cloud",
                    "send_whatsapp_template",
                    lambda: send_whatsapp_template(
                        phone_number_id,
                        recipient_id,
                        template_name,
                        str(values.get("language_code") or "en_US"),
                        str(credentials["access_token"]),
                    ),
                    account_or_session=phone_number_id,
                )
            else:
                result = execute_external_call(
                    "whatsapp_cloud",
                    "send_whatsapp_text",
                    lambda: send_whatsapp_text(
                        phone_number_id,
                        recipient_id,
                        text,
                        str(credentials["access_token"]),
                    ),
                    account_or_session=phone_number_id,
                )
        else:
            result = execute_external_call(
                "whatsapp_cloud",
                "send_page_message",
                lambda: send_page_message(
                    recipient_id,
                    text,
                    str(credentials["access_token"]),
                ),
                account_or_session=recipient_id,
            )
        messages = result.get("messages")
        if isinstance(messages, list) and messages:
            external_message_id = str(messages[0].get("id") or "") or None
        elif result.get("message_id"):
            external_message_id = str(result["message_id"])
        elif result.get("id"):
            external_message_id = str(result["id"])
        channel = upsert_channel({
            "provider_id": credentials["provider_id"],
            "platform": platform,
            "external_account_id": (
                str(values["external_account_id"]).strip()
                if values.get("external_account_id")
                else None
            ),
            "phone_number_id": (
                str(values["phone_number_id"]).strip()
                if values.get("phone_number_id")
                else None
            ),
            "status": "ACTIVE",
            "raw_json": None,
        })
        if channel and channel_id is None:
            channel_id = channel["id"]
        stored = insert_message({
            "channel_id": channel_id,
            "platform": platform,
            "direction": "OUTBOUND",
            "external_message_id": external_message_id,
            "sender_id": None,
            "recipient_id": recipient_id,
            "message_type": "template" if values.get("template_name") else "text",
            "body": text,
            "status": "SENT",
            "raw_json": result,
        })
        return {
            "channel_id": channel_id,
            "platform": platform,
            "message_id": external_message_id,
            "stored": stored is not None,
            "result": result,
        }
    except Exception as error:
        if isinstance(error, MetaProviderError):
            _record_messaging_error(platform, error)
        insert_message({
            "channel_id": channel_id,
            "platform": platform,
            "direction": "OUTBOUND",
            "external_message_id": None,
            "sender_id": None,
            "recipient_id": recipient_id,
            "message_type": "template" if values.get("template_name") else "text",
            "body": text,
            "status": "FAILED",
            "raw_json": {"error": type(error).__name__},
        })
        raise


send_messaging_message = send_message
process_incoming_messages = process_inbound_webhook
