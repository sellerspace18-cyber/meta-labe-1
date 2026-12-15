"""MySQL repository for Meta messaging channels and message history."""

import json
from datetime import datetime, timezone
from typing import Any

from database.database import fetch_all, insert_row, upsert_rows


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _decode_json(value: Any) -> Any:
    return json.loads(value) if isinstance(value, str) else value


def upsert_channel(channel: dict[str, Any]) -> dict[str, Any] | None:
    platform = str(channel.get("platform") or "").strip().upper()
    if platform not in {"WHATSAPP", "FACEBOOK", "INSTAGRAM"}:
        raise ValueError("Messaging platform is invalid.")
    external_account_id = (
        str(channel["external_account_id"]).strip()
        if channel.get("external_account_id") is not None
        else None
    )
    phone_number_id = (
        str(channel["phone_number_id"]).strip()
        if channel.get("phone_number_id") is not None
        else None
    )
    row: dict[str, Any] = {
        "provider_id": channel.get("provider_id"),
        "platform": platform,
        "external_account_id": external_account_id,
        "phone_number_id": phone_number_id,
        "display_name": channel.get("display_name"),
        "status": str(channel.get("status") or "UNTESTED").upper(),
        "raw_json": channel.get("raw_json"),
        "updated_at": _now(),
    }
    if row["status"] not in {"ACTIVE", "UNTESTED", "FAILED"}:
        raise ValueError("Messaging channel status is invalid.")
    filters: dict[str, Any] = {"platform": platform}
    if external_account_id:
        filters["external_account_id"] = external_account_id
    elif phone_number_id:
        filters["phone_number_id"] = phone_number_id
    else:
        return None
    existing = fetch_all("messaging_channels", filters, limit=1)
    if existing:
        row["id"] = existing[0]["id"]
    upsert_rows("messaging_channels", [row])
    saved = fetch_all("messaging_channels", filters, limit=1)
    if not saved:
        return None
    saved_row = dict(saved[0])
    saved_row["raw_json"] = _decode_json(saved_row.get("raw_json"))
    return saved_row


def upsert_channels(channels: list[dict[str, Any]]) -> int:
    saved = 0
    for channel in channels:
        if upsert_channel(channel) is not None:
            saved += 1
    return saved


def list_channels() -> list[dict[str, Any]]:
    rows = fetch_all(
        "messaging_channels",
        order_by="display_name ASC, id ASC",
    )
    return [
        {**row, "raw_json": _decode_json(row.get("raw_json"))}
        for row in rows
    ]


def insert_message(message: dict[str, Any]) -> dict[str, Any] | None:
    platform = str(message.get("platform") or "").strip().upper()
    direction = str(message.get("direction") or "").strip().upper()
    status = str(message.get("status") or "").strip().upper()
    if platform not in {"WHATSAPP", "FACEBOOK", "INSTAGRAM"}:
        raise ValueError("Messaging platform is invalid.")
    if direction not in {"INBOUND", "OUTBOUND"}:
        raise ValueError("Message direction is invalid.")
    if status not in {"RECEIVED", "SENT", "FAILED"}:
        raise ValueError("Message status is invalid.")
    external_message_id = (
        str(message["external_message_id"]).strip()
        if message.get("external_message_id") is not None
        else None
    )
    if external_message_id:
        existing = fetch_all(
            "messaging_messages",
            {"external_message_id": external_message_id},
            limit=1,
        )
        if existing:
            row = dict(existing[0])
            row["raw_json"] = _decode_json(row.get("raw_json"))
            return row
    row: dict[str, Any] = {
        "channel_id": message.get("channel_id"),
        "platform": platform,
        "direction": direction,
        "external_message_id": external_message_id,
        "sender_id": message.get("sender_id"),
        "recipient_id": message.get("recipient_id"),
        "message_type": message.get("message_type"),
        "body": message.get("body"),
        "status": status,
        "raw_json": message.get("raw_json"),
        "created_at": message.get("created_at") or _now(),
    }
    message_id = insert_row("messaging_messages", row)
    saved = fetch_all("messaging_messages", {"id": message_id}, limit=1)
    if not saved:
        return {**row, "id": message_id}
    public = dict(saved[0])
    public["raw_json"] = _decode_json(public.get("raw_json"))
    return public


def insert_messages(messages: list[dict[str, Any]]) -> int:
    saved = 0
    for message in messages:
        if insert_message(message) is not None:
            saved += 1
    return saved


def list_messages(
    *,
    channel_id: int | None = None,
    platform: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    filters: dict[str, Any] = {}
    if channel_id is not None:
        filters["channel_id"] = channel_id
    if platform:
        filters["platform"] = str(platform).strip().upper()
    rows = fetch_all(
        "messaging_messages",
        filters or None,
        order_by="created_at DESC, id DESC",
        limit=max(0, min(int(limit), 1000)),
    )
    return [
        {**row, "raw_json": _decode_json(row.get("raw_json"))}
        for row in rows
    ]
