"""MySQL repository for Meta connections and their operational event log."""

import json
import os
from datetime import datetime, timezone
from typing import Any

import config
from database.crypto import decrypt_secret, encrypt_secret
from database.database import fetch_all, insert_row, run_query, run_transaction


_CONNECTION_FIELDS = {
    "owner_user_id",
    "token_name",
    "business_name",
    "account_id",
    "account_type",
    "app_id",
    "api_version",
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
            "token_name": str(row.get("token_name") or ""),
            "api_version": str(row.get("api_version") or "v21.0"),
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


def list_connections(owner_user_id: int | None = None) -> list[dict[str, Any]]:
    return [
        _public_connection(row)
        for row in fetch_all(
            "meta_connections",
            {"owner_user_id": owner_user_id} if owner_user_id is not None else None,
            order_by="created_at DESC, id DESC",
        )
    ]


def get_connection(
    connection_id: int,
    owner_user_id: int | None = None,
) -> dict[str, Any] | None:
    filters: dict[str, Any] = {"id": connection_id}
    if owner_user_id is not None:
        filters["owner_user_id"] = owner_user_id
    rows = fetch_all("meta_connections", filters, limit=1)
    return _public_connection(rows[0]) if rows else None


def get_connection_by_account(
    account_id: str,
    *,
    account_type: str | None = None,
    enabled: bool | None = None,
    owner_user_id: int | None = None,
) -> dict[str, Any] | None:
    filters: dict[str, Any] = {"account_id": account_id}
    if account_type is not None:
        filters["account_type"] = account_type
    if enabled is not None:
        filters["enabled"] = enabled
    if owner_user_id is not None:
        filters["owner_user_id"] = owner_user_id
    rows = fetch_all("meta_connections", filters, order_by="id DESC", limit=1)
    return _public_connection(rows[0]) if rows else None


def get_connection_by_type(
    account_type: str,
    *,
    enabled: bool | None = None,
    owner_user_id: int | None = None,
) -> dict[str, Any] | None:
    filters: dict[str, Any] = {"account_type": account_type}
    if enabled is not None:
        filters["enabled"] = enabled
    if owner_user_id is not None:
        filters["owner_user_id"] = owner_user_id
    rows = fetch_all("meta_connections", filters, order_by="id DESC", limit=1)
    return _public_connection(rows[0]) if rows else None


def create_connection(
    values: dict[str, Any],
    owner_user_id: int | None = None,
) -> dict[str, Any]:
    data = dict(values)
    data["owner_user_id"] = owner_user_id
    token = str(data.pop("access_token", "") or "")
    app_secret = str(data.pop("app_secret", "") or "")
    if not token:
        raise ValueError("An access token is required.")
    data.setdefault("token_name", "Meta Access Token")
    data.setdefault("api_version", "v21.0")
    _validate_connection_fields(data)
    data.update({
        "access_token_encrypted": encrypt_secret(token),
        "app_secret_encrypted": encrypt_secret(app_secret) if app_secret else None,
        "token_last4": token[-4:],
    })
    insert_row("meta_connections", data)
    account_id = str(data["account_id"])
    row = fetch_all(
        "meta_connections",
        {
            "account_id": account_id,
            "account_type": data["account_type"],
            **({"owner_user_id": owner_user_id} if owner_user_id is not None else {}),
        },
        limit=1,
    )
    if not row:
        raise RuntimeError("The saved Meta connection could not be loaded.")
    return _public_connection(row[0])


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
        INSERT INTO meta_connection_history
            (connection_id, token_name, business_name, account_id, account_type,
             app_id, api_version, access_token_encrypted, app_secret_encrypted,
             token_last4, status, change_reason, last_error, changed_by, created_at)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (
            row["id"],
            row.get("token_name") or "",
            row["business_name"],
            row["account_id"],
            row["account_type"],
            row.get("app_id") or "",
            row.get("api_version") or "v21.0",
            row["access_token_encrypted"],
            row.get("app_secret_encrypted"),
            row.get("token_last4") or "",
            row["status"],
            change_reason,
            last_error,
            changed_by,
            timestamp,
        ),
    )


def update_connection(
    connection_id: int,
    values: dict[str, Any],
    *,
    change_reason: str | None = None,
    changed_by: str | None = None,
    owner_user_id: int | None = None,
) -> dict[str, Any] | None:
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
    timestamp = _now()

    def persist(cursor: Any) -> dict[str, Any] | None:
        where = "id = %s"
        parameters: tuple[Any, ...] = (connection_id,)
        if owner_user_id is not None:
            where += " AND owner_user_id = %s"
            parameters += (owner_user_id,)
        cursor.execute(f"SELECT * FROM meta_connections WHERE {where} FOR UPDATE", parameters)
        current = cursor.fetchone()
        if current is None:
            return None
        _archive_connection(
            cursor,
            current,
            change_reason=change_reason or "Meta connection updated.",
            last_error=None,
            changed_by=changed_by,
            timestamp=timestamp,
        )
        if data:
            assignments = ", ".join(f"`{key}` = %s" for key in data)
            cursor.execute(
                f"UPDATE meta_connections SET {assignments} WHERE {where}",
                [*data.values(), *parameters],
            )
        cursor.execute(f"SELECT * FROM meta_connections WHERE {where}", parameters)
        updated = cursor.fetchone()
        return _public_connection(updated) if updated else None

    return run_transaction(persist)


def delete_connection(
    connection_id: int,
    owner_user_id: int | None = None,
) -> bool:
    filters: dict[str, Any] = {"id": connection_id}
    if owner_user_id is not None:
        filters["owner_user_id"] = owner_user_id
    if not fetch_all("meta_connections", filters, limit=1):
        return False
    query = "DELETE FROM meta_connections WHERE id = %s"
    parameters: tuple[Any, ...] = (connection_id,)
    if owner_user_id is not None:
        query += " AND owner_user_id = %s"
        parameters += (owner_user_id,)
    run_query(query, parameters, fetch=False)
    return True


def get_access_token(
    connection_id: int,
    owner_user_id: int | None = None,
) -> str:
    filters: dict[str, Any] = {"id": connection_id}
    if owner_user_id is not None:
        filters["owner_user_id"] = owner_user_id
    rows = fetch_all("meta_connections", filters, limit=1)
    if not rows or not rows[0].get("access_token_encrypted"):
        raise ValueError("The connection does not have a stored access token.")
    return decrypt_secret(str(rows[0]["access_token_encrypted"]))


def reveal_connection_credentials(
    connection_id: int,
    owner_user_id: int | None = None,
) -> dict[str, str] | None:
    filters: dict[str, Any] = {"id": connection_id}
    if owner_user_id is not None:
        filters["owner_user_id"] = owner_user_id
    rows = fetch_all("meta_connections", filters, limit=1)
    if not rows:
        return None
    row = rows[0]
    return {
        "access_token": decrypt_secret(str(row["access_token_encrypted"])),
        "app_secret": (
            decrypt_secret(str(row["app_secret_encrypted"]))
            if row.get("app_secret_encrypted")
            else ""
        ),
    }


def list_connection_history(connection_id: int) -> list[dict[str, Any]]:
    rows = fetch_all(
        "meta_connection_history",
        {"connection_id": connection_id},
        order_by="created_at DESC, id DESC",
    )
    return [
        {
            **{
                key: value
                for key, value in row.items()
                if key not in {"access_token_encrypted", "app_secret_encrypted"}
            },
            "token_last4": str(row.get("token_last4") or ""),
            "has_app_secret": bool(row.get("app_secret_encrypted")),
        }
        for row in rows
    ]


def update_verification(
    connection_id: int,
    *,
    status: str,
    permissions: list[dict[str, Any]],
    token_expires_at: datetime | None = None,
    owner_user_id: int | None = None,
) -> dict[str, Any] | None:
    if status not in _STATUSES:
        raise ValueError("Connection status is invalid.")
    timestamp = _now()

    def persist(cursor: Any) -> dict[str, Any] | None:
        where = "id = %s"
        parameters: tuple[Any, ...] = (connection_id,)
        if owner_user_id is not None:
            where += " AND owner_user_id = %s"
            parameters += (owner_user_id,)
        cursor.execute(f"SELECT * FROM meta_connections WHERE {where} FOR UPDATE", parameters)
        current = cursor.fetchone()
        if current is None:
            return None
        _archive_connection(
            cursor,
            current,
            change_reason="Meta connection verification updated.",
            last_error=None,
            changed_by=None,
            timestamp=timestamp,
        )
        cursor.execute(
            """
            UPDATE meta_connections
            SET status = %s, permissions_json = %s,
                token_expires_at = COALESCE(%s, token_expires_at),
                last_verified_at = %s
            WHERE id = %s
            """ + (" AND owner_user_id = %s" if owner_user_id is not None else ""),
            (
                status,
                json.dumps(permissions),
                token_expires_at,
                timestamp,
                *parameters,
            ),
        )
        cursor.execute(f"SELECT * FROM meta_connections WHERE {where}", parameters)
        updated = cursor.fetchone()
        return _public_connection(updated) if updated else None

    return run_transaction(persist)


def update_status_for_account(
    account_id: str,
    status: str,
    *,
    account_type: str | None = None,
    last_error: str | None = None,
    change_reason: str | None = None,
    changed_by: str | None = None,
) -> None:
    if status not in _STATUSES:
        raise ValueError("Connection status is invalid.")
    timestamp = _now()

    def persist(cursor: Any) -> None:
        where_sql = "account_id = %s"
        parameters: list[Any] = [account_id]
        if account_type is not None:
            where_sql += " AND account_type = %s"
            parameters.append(account_type)
        if owner_user_id is not None:
            where_sql += " AND owner_user_id = %s"
            parameters.append(owner_user_id)
        cursor.execute(f"SELECT * FROM meta_connections WHERE {where_sql} FOR UPDATE", parameters)
        for row in cursor.fetchall():
            _archive_connection(
                cursor,
                row,
                change_reason=change_reason or f"Meta connection status changed to {status}.",
                last_error=last_error,
                changed_by=changed_by,
                timestamp=timestamp,
            )
        cursor.execute(
            f"UPDATE meta_connections SET status = %s WHERE {where_sql}",
            [status, *parameters],
        )

    run_transaction(persist)


def import_env_meta_connections(
    *,
    changed_by: str | None = None,
    owner_user_id: int | None = None,
) -> list[dict[str, Any]]:
    config.reload_config()
    account_id = os.getenv("META_AD_ACCOUNT_ID", "").strip()
    sandbox_account_id = (
        os.getenv("META_SANDBOX_AD_ACCOUNT_ID", "").strip()
        or os.getenv("META_SANDBOX_ADS_ACCOUNT_ID", "").strip()
        or account_id
    )
    app_id = os.getenv("META_APP_ID", "").strip()
    app_secret = os.getenv("META_APP_SECRET", "").strip()
    api_version = os.getenv("META_API_VERSION", "").strip() or "v21.0"
    page_id = os.getenv("META_PAGE_ID", "").strip()
    sandbox_page_id = os.getenv("META_SANDBOX_PAGE_ID", "").strip() or page_id
    env_connections = (
        (
            "Primary Production Token",
            "PRODUCTION",
            os.getenv("META_ACCESS_TOKEN", "").strip(),
            account_id,
            page_id,
        ),
        (
            "Sandbox Ads Token",
            "SANDBOX",
            os.getenv("META_SANDBOX_ADS_TOKEN", "").strip(),
            sandbox_account_id,
            sandbox_page_id,
        ),
    )
    imported: list[dict[str, Any]] = []
    for token_name, account_type, token, current_account_id, current_page_id in env_connections:
        if not token:
            continue
        if account_type == "PRODUCTION" and not current_account_id:
            accounts = fetch_all(
                "accounts",
                {
                    "enabled": True,
                    **(
                        {"owner_user_id": owner_user_id}
                        if owner_user_id is not None else {}
                    ),
                },
                order_by="name ASC, account_id ASC",
                limit=1,
            )
            current_account_id = (
                str(accounts[0].get("account_id") or "").strip() if accounts else ""
            )
        values = {
            "token_name": token_name,
            "business_name": token_name,
            "account_id": current_account_id,
            "account_type": account_type,
            "app_id": app_id,
            "api_version": api_version,
            "page_id": current_page_id,
            "access_token": token,
            "app_secret": app_secret or None,
            "enabled": True,
            "rate_limit_per_hour": 30,
        }
        if owner_user_id is not None:
            values["owner_user_id"] = owner_user_id
        rows = fetch_all(
            "meta_connections",
            {
                "token_name": token_name,
                "account_type": account_type,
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
                create_connection(values)
                if owner_user_id is None
                else create_connection(values, owner_user_id)
            )
            continue
        current = rows[0]
        comparable = {
            "business_name": current["business_name"],
            "account_id": current["account_id"],
            "account_type": current["account_type"],
            "app_id": current.get("app_id") or "",
            "api_version": current.get("api_version") or "v21.0",
            "page_id": current.get("page_id") or "",
            "access_token": (
                get_access_token(int(current["id"]))
                if owner_user_id is None
                else get_access_token(int(current["id"]), owner_user_id)
            ),
        }
        if app_secret:
            comparable["app_secret"] = (
                decrypt_secret(str(current["app_secret_encrypted"]))
                if current.get("app_secret_encrypted")
                else None
            )
        desired = {
            key: value
            for key, value in values.items()
            if key not in {"token_name", "enabled", "rate_limit_per_hour"}
        }
        if not app_secret:
            desired.pop("app_secret", None)
        if comparable != desired:
            updates = {
                key: value
                for key, value in values.items()
                if key not in {"enabled", "rate_limit_per_hour"}
                and (key != "app_secret" or app_secret)
            }
            imported_row = (
                update_connection(
                    int(current["id"]),
                    updates,
                    change_reason="Updated from environment import.",
                    changed_by=changed_by,
                )
                if owner_user_id is None
                else update_connection(
                    int(current["id"]),
                    updates,
                    change_reason="Updated from environment import.",
                    changed_by=changed_by,
                    owner_user_id=owner_user_id,
                )
            )
            if imported_row is not None:
                imported.append(imported_row)
        else:
            imported.append(_public_connection(current))
    return imported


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
