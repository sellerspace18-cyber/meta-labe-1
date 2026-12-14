"""Coordinate local reply rules with safety-guarded WhatsApp delivery."""

from typing import Any

import config
from bot.rules import suggest_reply
from meta.client import MetaClientError
from meta.whatsapp import send_text_message


def process_incoming_messages(payload: dict[str, Any]) -> dict[str, int]:
    """Prepare local replies without logging or sending message content to AI."""
    received = 0
    sent = 0
    simulated = 0
    for sender, message_text in _extract_incoming_messages(payload):
        received += 1
        reply, _source = suggest_reply(message_text)
        mode = config.get_effective_mode()
        if mode == "DRY_RUN":
            simulated += 1
        elif mode == "LIVE":
            try:
                send_text_message(sender, reply, number_key="number_1")
                sent += 1
            except MetaClientError:
                continue
    return {"received": received, "sent": sent, "simulated": simulated}


def _extract_incoming_messages(payload: dict[str, Any]) -> list[tuple[str, str]]:
    messages: list[tuple[str, str]] = []
    for entry in payload.get("entry", []):
        if not isinstance(entry, dict):
            continue
        for change in entry.get("changes", []):
            if not isinstance(change, dict):
                continue
            value = change.get("value", {})
            if not isinstance(value, dict):
                continue
            for message in value.get("messages", []):
                if not isinstance(message, dict) or message.get("type") != "text":
                    continue
                sender = str(message.get("from") or "")
                text = message.get("text", {})
                body = str(text.get("body") or "") if isinstance(text, dict) else ""
                if sender and body:
                    messages.append((sender, body))
    return messages
