"""MySQL repository for encrypted AI provider connections and history."""

import os
from datetime import datetime, timezone
from typing import Any

import config
from database.crypto import decrypt_secret, encrypt_secret
from database.database import fetch_all, run_transaction


_PROVIDERS = {"GEMINI", "OPENAI", "ANTHROPIC", "OPENROUTER", "CUSTOM"}
_STATUSES = {"ACTIVE", "FAILED", "RATE_LIMITED", "PAUSED"}
_FIELDS = {
    "owner_user_id",
    "provider_name",
    "token_name",
    "model_name",
    "base_url",
    "status",
    "enabled",
    "is_default",
}
_ENV_KEYS = {
    "GEMINI_API_KEY": ("GEMINI", "Gemini API Key", "gemini"),
    "OPENAI_API_KEY": ("OPENAI", "OpenAI API Key", "openai"),
    "ANTHROPIC_API_KEY": ("ANTHROPIC", "Anthropic API Key", "claude"),
}
_PROVIDER_ALIASES = {
    "CLAUDE": "ANTHROPIC",
    "GEMINI": "GEMINI",
    "OPENAI": "OPENAI",
    "ANTHROPIC": "ANTHROPIC",
    "OPENROUTER": "OPENROUTER",
    "CUSTOM": "CUSTOM",
}


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _public_connection(row: dict[str, Any]) -> dict[str, Any]:
    return {
        key: value
        for key, value in {
            **row,
            "key_last4": str(row.get("key_last4") or ""),
            "has_api_key": bool(row.get("api_key_encrypted")),
            "enabled": bool(row.get("enabled")),
            "is_default": bool(row.get("is_default")),
        }.items()
        if key != "api_key_encrypted"
    }


def _validate_connection(values: dict[str, Any]) -> None:
    if not values.keys() <= _FIELDS:
        raise ValueError("AI connection contains an unsupported field.")
    if "provider_name" in values and values["provider_name"] not in _PROVIDERS:
        raise ValueError("AI provider name is invalid.")
    if "status" in values and values["status"] not in _STATUSES:
        raise ValueError("AI connection status is invalid.")


def _archive_connection(
    cursor: Any,
    row: dict[str, Any],
    *,
    change_reason: str,
    last_error: str | None,
    changed_by: str | None,
    timestamp: datetime,
) -> None:
    cursor.execute(
        """
        INSERT INTO ai_connection_history
            (connection_id, provider_name, token_name, model_name, base_url,
             api_key_encrypted, key_last4, status, change_reason, last_error,
             changed_by, created_at)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (
            row["id"],
            row["provider_name"],
            row["token_name"],
            row.get("model_name") or "",
            row.get("base_url"),
            row["api_key_encrypted"],
            row.get("key_last4") or "",
            row["status"],
            change_reason,
            last_error,
            changed_by,
            timestamp,
        ),
    )


def _unset_default_connections(
    cursor: Any,
    *,
    excluded_id: int | None,
    timestamp: datetime,
    changed_by: str | None,
    owner_user_id: int | None = None,
) -> None:
    sql = "SELECT * FROM ai_connections WHERE is_default = TRUE"
    parameters: tuple[Any, ...] = ()
    if owner_user_id is not None:
        sql += " AND owner_user_id = %s"
        parameters = (owner_user_id,)
    if excluded_id is not None:
        sql += " AND id != %s"
        parameters += (excluded_id,)
    cursor.execute(sql + " FOR UPDATE", parameters)
    for row in cursor.fetchall():
        _archive_connection(
            cursor,
            row,
            change_reason="Default AI connection replaced.",
            last_error=None,
            changed_by=changed_by,
            timestamp=timestamp,
        )
    cursor.execute(
        "UPDATE ai_connections SET is_default = FALSE WHERE is_default = TRUE"
        + (" AND owner_user_id = %s" if owner_user_id is not None else "")
        + (" AND id != %s" if excluded_id is not None else ""),
        parameters,
    )


def list_ai_connections(owner_user_id: int | None = None) -> list[dict[str, Any]]:
    return [
        _public_connection(row)
        for row in fetch_all(
            "ai_connections",
            {"owner_user_id": owner_user_id} if owner_user_id is not None else None,
            order_by="created_at DESC, id DESC",
        )
    ]


def get_ai_connection(
    connection_id: int,
    owner_user_id: int | None = None,
) -> dict[str, Any] | None:
    filters: dict[str, Any] = {"id": connection_id}
    if owner_user_id is not None:
        filters["owner_user_id"] = owner_user_id
    rows = fetch_all("ai_connections", filters, limit=1)
    return _public_connection(rows[0]) if rows else None


def get_default_active_ai_connection(
    owner_user_id: int | None = None,
) -> dict[str, Any] | None:
    filters: dict[str, Any] = {
        "status": "ACTIVE",
        "enabled": True,
        "is_default": True,
    }
    if owner_user_id is not None:
        filters["owner_user_id"] = owner_user_id
    rows = fetch_all(
        "ai_connections",
        filters,
        order_by="updated_at DESC, id DESC",
        limit=1,
    )
    return rows[0] if rows else None


def create_ai_connection(
    values: dict[str, Any],
    owner_user_id: int | None = None,
) -> dict[str, Any]:
    data = dict(values)
    data["owner_user_id"] = owner_user_id
    api_key = str(data.pop("api_key", "") or "")
    if not api_key:
        raise ValueError("An AI provider API key is required.")
    _validate_connection(data)
    if not data.get("provider_name") or not data.get("token_name"):
        raise ValueError("AI provider name and token name are required.")
    data.setdefault("model_name", "")
    data.setdefault("base_url", None)
    data.setdefault("status", "ACTIVE")
    data.setdefault("enabled", True)
    data.setdefault("is_default", False)
    if data["is_default"] and (
        not data["enabled"] or data["status"] != "ACTIVE"
    ):
        raise ValueError("Only an enabled active AI connection can be the default.")
    timestamp = _now()
    data["api_key_encrypted"] = encrypt_secret(api_key)
    data["key_last4"] = api_key[-4:]
    data["created_at"] = timestamp
    data["updated_at"] = timestamp

    def persist(cursor: Any) -> dict[str, Any]:
        if data["is_default"]:
            _unset_default_connections(
                cursor,
                excluded_id=None,
                timestamp=timestamp,
                changed_by=None,
                owner_user_id=owner_user_id,
            )
        columns = list(data)
        cursor.execute(
            "INSERT INTO ai_connections "
            f"({', '.join(f'`{column}`' for column in columns)}) "
            f"VALUES ({', '.join(['%s'] * len(columns))})",
            [data[column] for column in columns],
        )
        cursor.execute("SELECT * FROM ai_connections WHERE id = %s", (cursor.lastrowid,))
        saved = cursor.fetchone()
        if saved is None:
            raise RuntimeError("The saved AI connection could not be loaded.")
        return _public_connection(saved)

    return run_transaction(persist)


def update_ai_connection(
    connection_id: int,
    values: dict[str, Any],
    *,
    change_reason: str | None = None,
    changed_by: str | None = None,
    owner_user_id: int | None = None,
) -> dict[str, Any] | None:
    data = dict(values)
    api_key = data.pop("api_key", None)
    if api_key:
        data["api_key_encrypted"] = encrypt_secret(str(api_key))
        data["key_last4"] = str(api_key)[-4:]
    _validate_connection({
        key: value for key, value in data.items()
        if key in _FIELDS
    })
    allowed = _FIELDS | {"api_key_encrypted", "key_last4"}
    if not data.keys() <= allowed:
        raise ValueError("AI connection contains an unsupported field.")
    timestamp = _now()

    def persist(cursor: Any) -> dict[str, Any] | None:
        where = "id = %s"
        parameters: tuple[Any, ...] = (connection_id,)
        if owner_user_id is not None:
            where += " AND owner_user_id = %s"
            parameters += (owner_user_id,)
        cursor.execute(f"SELECT * FROM ai_connections WHERE {where} FOR UPDATE", parameters)
        current = cursor.fetchone()
        if current is None:
            return None
        next_enabled = bool(data.get("enabled", current["enabled"]))
        next_status = str(data.get("status", current["status"]))
        next_default = bool(data.get("is_default", current["is_default"]))
        if next_default and (not next_enabled or next_status != "ACTIVE"):
            raise ValueError("Only an enabled active AI connection can be the default.")
        if not next_enabled or next_status != "ACTIVE":
            data["is_default"] = False
        _archive_connection(
            cursor,
            current,
            change_reason=change_reason or "AI connection updated.",
            last_error=None,
            changed_by=changed_by,
            timestamp=timestamp,
        )
        if data.get("is_default"):
            _unset_default_connections(
                cursor,
                excluded_id=connection_id,
                timestamp=timestamp,
                changed_by=changed_by,
                owner_user_id=owner_user_id,
            )
        if data:
            data["updated_at"] = timestamp
            assignments = ", ".join(f"`{key}` = %s" for key in data)
            cursor.execute(
                f"UPDATE ai_connections SET {assignments} WHERE {where}",
                [*data.values(), *parameters],
            )
        cursor.execute(f"SELECT * FROM ai_connections WHERE {where}", parameters)
        updated = cursor.fetchone()
        return _public_connection(updated) if updated else None

    return run_transaction(persist)


def delete_ai_connection(
    connection_id: int,
    *,
    changed_by: str | None = None,
    owner_user_id: int | None = None,
) -> bool:
    timestamp = _now()

    def persist(cursor: Any) -> bool:
        where = "id = %s"
        parameters: tuple[Any, ...] = (connection_id,)
        if owner_user_id is not None:
            where += " AND owner_user_id = %s"
            parameters += (owner_user_id,)
        cursor.execute(f"SELECT * FROM ai_connections WHERE {where} FOR UPDATE", parameters)
        current = cursor.fetchone()
        if current is None:
            return False
        _archive_connection(
            cursor,
            current,
            change_reason="AI connection deleted.",
            last_error=None,
            changed_by=changed_by,
            timestamp=timestamp,
        )
        cursor.execute(f"DELETE FROM ai_connections WHERE {where}", parameters)
        return True

    return run_transaction(persist)


def reveal_ai_connection(
    connection_id: int,
    owner_user_id: int | None = None,
) -> dict[str, str] | None:
    filters: dict[str, Any] = {"id": connection_id}
    if owner_user_id is not None:
        filters["owner_user_id"] = owner_user_id
    rows = fetch_all("ai_connections", filters, limit=1)
    if not rows:
        return None
    row = rows[0]
    return {
        "api_key": decrypt_secret(str(row["api_key_encrypted"])),
    }


def list_ai_connection_history(connection_id: int) -> list[dict[str, Any]]:
    rows = fetch_all(
        "ai_connection_history",
        {"connection_id": connection_id},
        order_by="created_at DESC, id DESC",
    )
    return [
        {
            key: value
            for key, value in row.items()
            if key != "api_key_encrypted"
        }
        for row in rows
    ]


def import_env_ai_connections(
    *,
    changed_by: str | None = None,
    owner_user_id: int | None = None,
) -> list[dict[str, Any]]:
    config.reload_config()
    requested_default = _PROVIDER_ALIASES.get(
        os.getenv("AI_PROVIDER", "").strip().upper(),
    )
    model_name = os.getenv("AI_MODEL", "").strip()
    imported: list[dict[str, Any]] = []
    for env_key, (provider_name, token_name, config_provider) in _ENV_KEYS.items():
        api_key = os.getenv(env_key, "").strip()
        if not api_key:
            continue
        base_url = config.AI_ENDPOINTS.get(config_provider)
        values = {
            "owner_user_id": owner_user_id,
            "provider_name": provider_name,
            "token_name": token_name,
            "model_name": model_name,
            "base_url": base_url,
            "api_key": api_key,
            "status": "ACTIVE",
            "enabled": True,
            "is_default": provider_name == requested_default,
        }
        rows = fetch_all(
            "ai_connections",
            {
                "provider_name": provider_name,
                "token_name": token_name,
                **(
                    {"owner_user_id": owner_user_id}
                    if owner_user_id is not None else {}
                ),
            },
            order_by="id ASC",
            limit=1,
        )
        if not rows:
            imported.append(
                create_ai_connection(values)
                if owner_user_id is None
                else create_ai_connection(values, owner_user_id)
            )
            continue
        current = rows[0]
        comparable = {
            "provider_name": current["provider_name"],
            "token_name": current["token_name"],
            "model_name": current.get("model_name") or "",
            "base_url": current.get("base_url"),
            "api_key": decrypt_secret(str(current["api_key_encrypted"])),
            "is_default": bool(current["is_default"]),
        }
        should_be_default = (
            provider_name == requested_default
            and bool(current.get("enabled"))
            and current["status"] == "ACTIVE"
        )
        desired = {
            "provider_name": values["provider_name"],
            "token_name": values["token_name"],
            "model_name": values["model_name"],
            "base_url": values["base_url"],
            "api_key": api_key,
            "is_default": (
                should_be_default
                if requested_default is not None
                else bool(current["is_default"])
            ),
        }
        if comparable != desired:
            updates = {
                key: value
                for key, value in values.items()
                if key not in {"api_key", "status", "enabled", "is_default"}
            }
            if requested_default is not None:
                updates["is_default"] = should_be_default
            update_values = (
                {**updates, "api_key": api_key}
                if comparable["api_key"] != api_key
                else updates
            )
            updated = (
                update_ai_connection(
                    int(current["id"]),
                    update_values,
                    change_reason="Updated from environment import.",
                    changed_by=changed_by,
                )
                if owner_user_id is None
                else update_ai_connection(
                    int(current["id"]),
                    update_values,
                    change_reason="Updated from environment import.",
                    changed_by=changed_by,
                    owner_user_id=owner_user_id,
                )
            )
            if updated is not None:
                imported.append(updated)
        else:
            imported.append(_public_connection(current))
    return imported
