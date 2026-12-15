"""MySQL repository for Meta connections and their operational event log."""

import json
from datetime import datetime, timezone
from typing import Any

from database.crypto import decrypt_secret, encrypt_secret
from database.database import fetch_all, insert_row, run_query


_CONNECTION_FIELDS = {
    "business_name",
    "account_id",
    "account_type",
    "app_id",
    "page_id",
    "status",
    "rate_limit_per_hour",
    "enabled",
    "token_expires_at",
    "permissions_json",
}
_STATUSES = {
    "ACTIVE",
    "TOKEN_EXPIRED",
    "PERMISSION_MISSING",
    "RATE_LIMITED",
    "BANNED_RISK",
    "PAUSED",
}
_SEVERITIES = {"INFO", "WARNING", "CRITICAL"}


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _decoded_json(value: Any) -> Any:
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return []
    return value if value is not None else []


def _public_connection(row: dict[str, Any]) -> dict[str, Any]:
    return {
        key: value
        for key, value in {
            **row,
            "permissions_json": _decoded_json(row.get("permissions_json")),
            "token_last4": str(row.get("token_last4") or ""),
            "has_token": bool(row.get("access_token_encrypted")),
            "has_app_secret": bool(row.get("app_secret_encrypted")),
            "enabled": bool(row.get("enabled")),
            "rate_limit_per_hour": int(row.get("rate_limit_per_hour") or 0),
        }.items()
        if key not in {"access_token_encrypted", "app_secret_encrypted"}
    }


def _validate_connection_fields(values: dict[str, Any]) -> None:
    if not values.keys() <= _CONNECTION_FIELDS:
        raise ValueError("Connection contains an unsupported field.")
    if "status" in values and values["status"] not in _STATUSES:
        raise ValueError("Connection status is invalid.")


def list_connections() -> list[dict[str, Any]]:
    return [
        _public_connection(row)
        for row in fetch_all("meta_connections", order_by="created_at DESC, id DESC")
    ]


def get_connection(connection_id: int) -> dict[str, Any] | None:
    rows = fetch_all("meta_connections", {"id": connection_id}, limit=1)
    return _public_connection(rows[0]) if rows else None


def get_connection_by_account(
    account_id: str,
    *,
    account_type: str | None = None,
    enabled: bool | None = None,
) -> dict[str, Any] | None:
    filters: dict[str, Any] = {"account_id": account_id}
    if account_type is not None:
        filters["account_type"] = account_type
    if enabled is not None:
        filters["enabled"] = enabled
    rows = fetch_all("meta_connections", filters, order_by="id DESC", limit=1)
    return _public_connection(rows[0]) if rows else None


def get_connection_by_type(
    account_type: str,
    *,
    enabled: bool | None = None,
) -> dict[str, Any] | None:
    filters: dict[str, Any] = {"account_type": account_type}
    if enabled is not None:
        filters["enabled"] = enabled
    rows = fetch_all("meta_connections", filters, order_by="id DESC", limit=1)
    return _public_connection(rows[0]) if rows else None


def create_connection(values: dict[str, Any]) -> dict[str, Any]:
    data = dict(values)
    token = str(data.pop("access_token", "") or "")
    app_secret = str(data.pop("app_secret", "") or "")
    if not token:
        raise ValueError("An access token is required.")
    _validate_connection_fields(data)
    data.update({
        "access_token_encrypted": encrypt_secret(token),
        "app_secret_encrypted": encrypt_secret(app_secret) if app_secret else None,
        "token_last4": token[-4:],
    })
    insert_row("meta_connections", data)
    account_id = str(data["account_id"])
    row = fetch_all("meta_connections", {"account_id": account_id}, limit=1)
    if not row:
        raise RuntimeError("The saved Meta connection could not be loaded.")
    return _public_connection(row[0])


def update_connection(connection_id: int, values: dict[str, Any]) -> dict[str, Any] | None:
    data = dict(values)
    token = data.pop("access_token", None)
    app_secret = data.pop("app_secret", None)
    if token:
        data["access_token_encrypted"] = encrypt_secret(str(token))
        data["token_last4"] = str(token)[-4:]
        data["status"] = "PAUSED"
        data["permissions_json"] = "[]"
        data["token_expires_at"] = None
        data["last_verified_at"] = None
    if app_secret:
        data["app_secret_encrypted"] = encrypt_secret(str(app_secret))
    _validate_connection_fields({
        key: value for key, value in data.items()
        if key in _CONNECTION_FIELDS
    })
    allowed = _CONNECTION_FIELDS | {
        "access_token_encrypted",
        "app_secret_encrypted",
        "last_verified_at",
        "token_last4",
    }
    if not data.keys() <= allowed:
        raise ValueError("Connection contains an unsupported field.")
    if not fetch_all("meta_connections", {"id": connection_id}, limit=1):
        return None
    if data:
        assignments = ", ".join(f"`{key}` = %s" for key in data)
        run_query(
            f"UPDATE meta_connections SET {assignments} WHERE id = %s",
            [*data.values(), connection_id],
            fetch=False,
        )
    return get_connection(connection_id)


def delete_connection(connection_id: int) -> bool:
    if not fetch_all("meta_connections", {"id": connection_id}, limit=1):
        return False
    run_query("DELETE FROM meta_connections WHERE id = %s", (connection_id,), fetch=False)
    return True


def get_access_token(connection_id: int) -> str:
    rows = fetch_all("meta_connections", {"id": connection_id}, limit=1)
    if not rows or not rows[0].get("access_token_encrypted"):
        raise ValueError("The connection does not have a stored access token.")
    return decrypt_secret(str(rows[0]["access_token_encrypted"]))


def update_verification(
    connection_id: int,
    *,
    status: str,
    permissions: list[dict[str, Any]],
    token_expires_at: datetime | None = None,
) -> dict[str, Any] | None:
    if status not in _STATUSES:
        raise ValueError("Connection status is invalid.")
    run_query(
        """
        UPDATE meta_connections
        SET status = %s, permissions_json = %s,
            token_expires_at = COALESCE(%s, token_expires_at),
            last_verified_at = %s
        WHERE id = %s
        """,
        (status, json.dumps(permissions), token_expires_at, _now(), connection_id),
        fetch=False,
    )
    return get_connection(connection_id)


def update_status_for_account(account_id: str, status: str) -> None:
    if status not in _STATUSES:
        raise ValueError("Connection status is invalid.")
    run_query(
        "UPDATE meta_connections SET status = %s WHERE account_id = %s",
        (status, account_id),
        fetch=False,
    )


def log_meta_event(
    account_id: str,
    event_type: str,
    severity: str,
    meta_error_code: str | int | None,
    message: str,
) -> None:
    if severity not in _SEVERITIES:
        raise ValueError("Event severity is invalid.")
    insert_row("meta_events_log", {
        "account_id": account_id,
        "event_type": event_type,
        "severity": severity,
        "meta_error_code": str(meta_error_code) if meta_error_code is not None else None,
        "message": message,
        "created_at": _now(),
    })


def list_meta_events(
    *,
    account_id: str | None = None,
    severity: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    if severity is not None and severity not in _SEVERITIES:
        raise ValueError("Event severity is invalid.")
    if isinstance(limit, bool) or not 1 <= int(limit) <= 500:
        raise ValueError("Event limit must be between 1 and 500.")
    filters = {}
    if account_id:
        filters["account_id"] = account_id
    if severity:
        filters["severity"] = severity
    return fetch_all(
        "meta_events_log",
        filters,
        order_by="created_at DESC, id DESC",
        limit=int(limit),
    )
