"""Backend operations for encrypted AI provider connections."""

from typing import Any

from database.ai_connections_repo import (
    create_ai_connection as create_ai_connection_row,
    delete_ai_connection as delete_ai_connection_row,
    get_ai_connection,
    get_default_active_ai_connection,
    import_env_ai_connections as import_env_ai_connections_row,
    list_ai_connection_history,
    list_ai_connections as list_ai_connection_rows,
    reveal_ai_connection,
    update_ai_connection as update_ai_connection_row,
)


def list_ai_connections() -> list[dict[str, Any]]:
    return list_ai_connection_rows()


def create_ai_connection(
    values: dict[str, Any],
) -> dict[str, Any]:
    return create_ai_connection_row(values)


def update_ai_connection(
    connection_id: int,
    values: dict[str, Any],
    *,
    changed_by: str,
) -> dict[str, Any] | None:
    data = dict(values)
    change_reason = data.pop("change_reason", None)
    return update_ai_connection_row(
        connection_id,
        data,
        change_reason=change_reason,
        changed_by=changed_by,
    )


def delete_ai_connection(connection_id: int, *, changed_by: str) -> bool:
    return delete_ai_connection_row(connection_id, changed_by=changed_by)


def reveal_ai_connection_secrets(connection_id: int) -> dict[str, str] | None:
    return reveal_ai_connection(connection_id)


def get_ai_connection_history(connection_id: int) -> list[dict[str, Any]] | None:
    if get_ai_connection(connection_id) is None:
        return None
    return list_ai_connection_history(connection_id)


def import_env_ai_connections(*, changed_by: str) -> list[dict[str, Any]]:
    return import_env_ai_connections_row(changed_by=changed_by)


def resolve_default_ai_connection() -> dict[str, str] | None:
    connection = get_default_active_ai_connection()
    if connection is None:
        return None
    credentials = reveal_ai_connection(int(connection["id"]))
    if credentials is None:
        return None
    return {
        "provider": str(connection["provider_name"]).lower(),
        "model": str(connection.get("model_name") or ""),
        "base_url": str(connection.get("base_url") or ""),
        "api_key": credentials["api_key"],
    }
