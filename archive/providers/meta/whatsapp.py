"""Small wrappers for Meta WhatsApp Cloud API calls."""

from typing import Any

import config
from meta.client import MetaClientError, meta_post


def send_text_message(to_phone: str, text: str, number_key: str = "number_1") -> dict[str, Any]:
    """Send a text message through Meta under the configured safety mode."""
    config.reload_config()
    phone_id = config.META_WHATSAPP_PHONE_IDS.get(number_key, "")
    if not phone_id:
        raise MetaClientError("Phone ID is not configured for the selected WhatsApp number.")

    clean_phone = "".join(character for character in to_phone if character.isdigit())
    if not clean_phone:
        raise MetaClientError("Recipient phone number is invalid.")

    return meta_post(
        f"{phone_id}/messages",
        config.META_WHATSAPP_TOKEN,
        {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": clean_phone,
            "type": "text",
            "text": {"preview_url": False, "body": text},
        },
    )
