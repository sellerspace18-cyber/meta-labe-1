"""Editable MySQL storage for AI chat messages."""

from datetime import datetime, timezone
from typing import Any

from database.database import run_transaction


ROLES = {"user", "assistant", "system"}
STATUSES = {"SENT", "RECEIVED", "EDITED", "FAILED"}


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def create_message(
    provider_slug: str,
    model_name: str,
    role: str,
    content: str,
    status: str = "SENT",
    error_detail: str | None = None,
) -> dict[str, Any]:
    provider_slug = str(provider_slug or "").strip()
    model_name = str(model_name or "").strip()
    role = str(role or "").strip()
    content = str(content or "")
    status = str(status or "").strip().upper()
    if not provider_slug:
        raise ValueError("Provider slug is required.")
    if not model_name:
        raise ValueError("Model name is required.")
    if role not in ROLES:
        raise ValueError("AI message role is invalid.")
    if status not in STATUSES:
        raise ValueError("AI message status is invalid.")
    timestamp = _now()

    def persist(cursor: Any) -> dict[str, Any]:
        cursor.execute(
            """
            INSERT INTO ai_chat_messages
                (provider_slug, model_name, role, content, status, error_detail,
                 created_at, updated_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                provider_slug,
                model_name,
                role,
                content,
                status,
                error_detail,
                timestamp,
                timestamp,
            ),
        )
        cursor.execute(
            "SELECT * FROM ai_chat_messages WHERE id = %s",
            (cursor.lastrowid,),
        )
        saved = cursor.fetchone()
        if saved is None:
            raise RuntimeError("The saved AI message could not be loaded.")
        return dict(saved)

    return run_transaction(persist)


def list_messages() -> list[dict[str, Any]]:
    def read(cursor: Any) -> list[dict[str, Any]]:
        cursor.execute(
            "SELECT * FROM ai_chat_messages "
            "ORDER BY created_at ASC, id ASC"
        )
        return [dict(row) for row in cursor.fetchall()]

    return run_transaction(read)


def get_message(message_id: int) -> dict[str, Any] | None:
    def read(cursor: Any) -> dict[str, Any] | None:
        cursor.execute(
            "SELECT * FROM ai_chat_messages WHERE id = %s",
            (message_id,),
        )
        row = cursor.fetchone()
        return dict(row) if row else None

    return run_transaction(read)


def update_message(
    message_id: int,
    content: str | dict[str, Any],
) -> dict[str, Any] | None:
    if isinstance(content, dict):
        content = content.get("content")
    if content is None:
        raise ValueError("Message content is required.")
    content = str(content)
    timestamp = _now()

    def persist(cursor: Any) -> dict[str, Any] | None:
        cursor.execute(
            "SELECT id FROM ai_chat_messages WHERE id = %s FOR UPDATE",
            (message_id,),
        )
        if cursor.fetchone() is None:
            return None
        cursor.execute(
            """
            UPDATE ai_chat_messages
            SET content = %s, status = 'EDITED', updated_at = %s
            WHERE id = %s
            """,
            (content, timestamp, message_id),
        )
        cursor.execute(
            "SELECT * FROM ai_chat_messages WHERE id = %s",
            (message_id,),
        )
        row = cursor.fetchone()
        return dict(row) if row else None

    return run_transaction(persist)


def delete_message(message_id: int) -> bool:
    def persist(cursor: Any) -> bool:
        cursor.execute(
            "DELETE FROM ai_chat_messages WHERE id = %s",
            (message_id,),
        )
        return cursor.rowcount > 0

    return run_transaction(persist)
