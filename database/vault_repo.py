"""MySQL repository for encrypted application configuration and its history."""

import re
from datetime import datetime, timezone
from typing import Any

import config
from database.crypto import decrypt_secret, encrypt_secret
from database.database import fetch_all, run_transaction


_CATEGORIES = {"META", "AI", "APP"}
_STATUSES = {"ACTIVE", "FAILED", "ROTATED", "REVOKED"}
_CONFIG_KEY = re.compile(r"^[A-Z][A-Z0-9_]{0,127}$")


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _validate_item(config_key: str, category: str, status: str | None = None) -> None:
    if not _CONFIG_KEY.fullmatch(config_key):
        raise ValueError("Configuration key is invalid.")
    if category not in _CATEGORIES:
        raise ValueError("Configuration category is invalid.")
    if status is not None and status not in _STATUSES:
        raise ValueError("Configuration status is invalid.")


def _masked(last4: Any) -> str:
    return f"••••{str(last4 or '')}"


def _public_item(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": int(row["id"]),
        "config_key": str(row["config_key"]),
        "category": str(row["category"]),
        "value": _masked(row.get("last4")),
        "last4": str(row.get("last4") or ""),
        "is_secret": bool(row.get("is_secret", True)),
        "status": str(row["status"]),
        "note": row.get("note"),
        "updated_by": row.get("updated_by"),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _public_history(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": int(row["id"]),
        "config_key": str(row["config_key"]),
        "category": str(row["category"]),
        "value": _masked(row.get("last4")),
        "last4": str(row.get("last4") or ""),
        "status": str(row["status"]),
        "change_reason": row.get("change_reason"),
        "last_error": row.get("last_error"),
        "changed_by": row.get("changed_by"),
        "created_at": row["created_at"],
    }


def list_vault_items() -> list[dict[str, Any]]:
    return [
        _public_item(row)
        for row in fetch_all(
            "config_vault",
            order_by="category ASC, config_key ASC",
        )
    ]


def save_vault_item(
    config_key: str,
    value: str,
    *,
    category: str,
    is_secret: bool = True,
    note: str | None = None,
    change_reason: str | None = None,
    changed_by: str | None = None,
) -> dict[str, Any]:
    _validate_item(config_key, category)
    if not value:
        raise ValueError("Configuration value must not be empty.")
    encrypted_value = encrypt_secret(value)
    last4 = value[-4:]
    timestamp = _now()

    def persist(cursor: Any) -> dict[str, Any]:
        cursor.execute(
            "SELECT * FROM config_vault WHERE config_key = %s FOR UPDATE",
            (config_key,),
        )
        previous = cursor.fetchone()
        if previous:
            cursor.execute(
                """
                INSERT INTO config_vault_history
                    (config_key, category, encrypted_value, last4, status,
                     change_reason, changed_by, created_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    previous["config_key"],
                    previous["category"],
                    previous["encrypted_value"],
                    previous["last4"],
                    "ROTATED",
                    change_reason or "Configuration value rotated.",
                    changed_by,
                    timestamp,
                ),
            )
            cursor.execute(
                """
                UPDATE config_vault
                SET category = %s, encrypted_value = %s, last4 = %s,
                    is_secret = %s, status = 'ACTIVE', note = %s,
                    updated_by = %s, updated_at = %s
                WHERE config_key = %s
                """,
                (
                    category,
                    encrypted_value,
                    last4,
                    is_secret,
                    note,
                    changed_by,
                    timestamp,
                    config_key,
                ),
            )
        else:
            cursor.execute(
                """
                INSERT INTO config_vault
                    (config_key, category, encrypted_value, last4, is_secret,
                     status, note, updated_by, created_at, updated_at)
                VALUES (%s, %s, %s, %s, %s, 'ACTIVE', %s, %s, %s, %s)
                """,
                (
                    config_key,
                    category,
                    encrypted_value,
                    last4,
                    is_secret,
                    note,
                    changed_by,
                    timestamp,
                    timestamp,
                ),
            )
        cursor.execute(
            "SELECT * FROM config_vault WHERE config_key = %s",
            (config_key,),
        )
        saved = cursor.fetchone()
        if saved is None:
            raise RuntimeError("The saved configuration item could not be loaded.")
        return _public_item(saved)

    return run_transaction(persist)


def reveal_vault_item(config_key: str) -> dict[str, str] | None:
    rows = fetch_all("config_vault", {"config_key": config_key}, limit=1)
    if not rows:
        return None
    row = rows[0]
    return {
        "config_key": str(row["config_key"]),
        "value": decrypt_secret(str(row["encrypted_value"])),
    }


def list_vault_history(config_key: str) -> list[dict[str, Any]]:
    _validate_item(config_key, "APP")
    return [
        _public_history(row)
        for row in fetch_all(
            "config_vault_history",
            {"config_key": config_key},
            order_by="created_at DESC, id DESC",
        )
    ]


def reveal_history_item(history_id: int) -> dict[str, str] | None:
    rows = fetch_all("config_vault_history", {"id": history_id}, limit=1)
    if not rows:
        return None
    row = rows[0]
    return {
        "config_key": str(row["config_key"]),
        "value": decrypt_secret(str(row["encrypted_value"])),
    }


def update_vault_status(
    config_key: str,
    status: str,
    *,
    last_error: str | None = None,
    changed_by: str | None = None,
) -> dict[str, Any] | None:
    _validate_item(config_key, "APP", status)
    timestamp = _now()

    def persist(cursor: Any) -> dict[str, Any] | None:
        cursor.execute(
            "SELECT * FROM config_vault WHERE config_key = %s FOR UPDATE",
            (config_key,),
        )
        current = cursor.fetchone()
        if current is None:
            return None
        cursor.execute(
            """
            INSERT INTO config_vault_history
                (config_key, category, encrypted_value, last4, status,
                 change_reason, last_error, changed_by, created_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                current["config_key"],
                current["category"],
                current["encrypted_value"],
                current["last4"],
                current["status"],
                f"Status changed to {status}.",
                last_error,
                changed_by,
                timestamp,
            ),
        )
        cursor.execute(
            """
            UPDATE config_vault
            SET status = %s, updated_by = %s, updated_at = %s
            WHERE config_key = %s
            """,
            (status, changed_by, timestamp, config_key),
        )
        cursor.execute(
            "SELECT * FROM config_vault WHERE config_key = %s",
            (config_key,),
        )
        updated = cursor.fetchone()
        return _public_item(updated) if updated else None

    return run_transaction(persist)


def get_vault_value(config_key: str) -> str | None:
    """Read an active vault value, otherwise use its environment-backed config."""
    _validate_item(config_key, "APP")
    rows = fetch_all("config_vault", {"config_key": config_key}, limit=1)
    if rows:
        row = rows[0]
        if row["status"] == "REVOKED":
            return None
        if row["status"] == "ACTIVE":
            return decrypt_secret(str(row["encrypted_value"]))

    config.reload_config()
    if not hasattr(config, config_key):
        return None
    value = getattr(config, config_key)
    return str(value) if value is not None else None
