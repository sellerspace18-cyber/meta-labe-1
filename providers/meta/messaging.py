"""Official Meta Graph API adapter for WhatsApp and Facebook/Instagram messaging."""

from typing import Any

from database.providers_repo import get_provider_runtime_config
from providers.meta.client import MetaAPIError, meta_get, meta_post


def _variables_map(registry: dict[str, Any]) -> dict[str, Any]:
    raw = registry.get("variables", {})
    if isinstance(raw, dict):
        items = {
            str(var_key): {"value": value}
            for var_key, value in raw.items()
        }
    elif isinstance(raw, list):
        items = {
            str(item["var_key"]): item
            for item in raw
            if isinstance(item, dict) and item.get("var_key")
        }
    else:
        items = {}

    variable_keys = set(items)
    variable_keys.update(
        key for key in registry if isinstance(key, str) and key.startswith("META_")
    )
    variables: dict[str, Any] = {}
    for var_key in variable_keys:
        value = registry.get(var_key)
        if value is None:
            value = items.get(var_key, {}).get("value")
        variables[var_key] = value
    return variables


def resolve_messaging_credentials(platform: str) -> dict[str, Any]:
    platform = str(platform).strip().upper()
    provider_keys = (
        ("meta-whatsapp", "META")
        if platform == "WHATSAPP"
        else ("meta-pages", "META")
    )
    token_keys = (
        ("META_WHATSAPP_TOKEN", "META_ACCESS_TOKEN")
        if platform == "WHATSAPP"
        else ("META_PAGE_TOKEN", "META_ACCESS_TOKEN")
    )
    for provider_key in provider_keys:
        registry = get_provider_runtime_config(provider_key)
        if not registry:
            continue
        variables = _variables_map(registry)
        token = next(
            (
                str(variables[key]).strip()
                for key in token_keys
                if variables.get(key)
            ),
            "",
        )
        provider = registry.get("provider", registry)
        if token and provider.get("id") is not None:
            return {
                "provider_id": int(provider["id"]),
                "access_token": token,
                "api_version": str(variables.get("META_API_VERSION") or "v21.0"),
                "app_id": str(variables.get("META_APP_ID") or ""),
                "phone_number_ids": [
                    str(variables[key]).strip()
                    for key in (
                        "META_WHATSAPP_PHONE_ID_1",
                        "META_WHATSAPP_PHONE_ID_2",
                        "META_WHATSAPP_PHONE_ID_3",
                    )
                    if variables.get(key)
                ],
                "verify_token": str(variables.get("META_WHATSAPP_VERIFY_TOKEN") or ""),
            }
    raise MetaAPIError(
        "An enabled Meta MySQL provider must contain messaging credentials."
    )


def verify_whatsapp_number(
    phone_number_id: str,
    token: str,
) -> dict[str, Any]:
    if not phone_number_id:
        raise MetaAPIError("A WhatsApp phone number ID is required.")
    if not token:
        raise MetaAPIError("Meta WhatsApp access is not configured.")
    return meta_get(str(phone_number_id), token)


def send_whatsapp_text(
    phone_number_id: str,
    to_number: str,
    text: str,
    token: str,
) -> dict[str, Any]:
    if not phone_number_id or not to_number or not text:
        raise MetaAPIError("WhatsApp recipient, phone number ID, and text are required.")
    return meta_post(
        f"{phone_number_id}/messages",
        token,
        {
            "messaging_product": "whatsapp",
            "to": to_number,
            "type": "text",
            "text": {"body": text},
        },
    )


def send_whatsapp_template(
    phone_number_id: str,
    to_number: str,
    template_name: str,
    language_code: str,
    token: str,
) -> dict[str, Any]:
    if not phone_number_id or not to_number or not template_name:
        raise MetaAPIError("WhatsApp template recipient, phone number ID, and name are required.")
    return meta_post(
        f"{phone_number_id}/messages",
        token,
        {
            "messaging_product": "whatsapp",
            "to": to_number,
            "type": "template",
            "template": {
                "name": template_name,
                "language": {"code": language_code or "en_US"},
            },
        },
    )


def send_page_message(
    recipient_id: str,
    text: str,
    page_token: str,
) -> dict[str, Any]:
    if not recipient_id or not text:
        raise MetaAPIError("Messenger recipient and text are required.")
    if not page_token:
        raise MetaAPIError("Meta Page access is not configured.")
    return meta_post(
        "me/messages",
        page_token,
        {
            "recipient": {"id": recipient_id},
            "message": {"text": text},
        },
    )
