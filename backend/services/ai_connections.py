"""Backend operations for encrypted AI provider connections."""

import re
from typing import Any

from database.providers_repo import get_provider_runtime_config
from backend.services.capability_hub import list_active_for_capability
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


def _normalize_ai_connection_values(values: dict[str, Any]) -> dict[str, Any]:
    data = dict(values)
    if "api_key" in data and data["api_key"] is not None:
        data["api_key"] = re.sub(
            r"^Bearer\s+",
            "",
            str(data["api_key"]).strip(),
            count=1,
            flags=re.IGNORECASE,
        ).strip()
    for key in ("provider_name", "model_name", "base_url"):
        if isinstance(data.get(key), str):
            data[key] = data[key].strip()
    return data


def list_ai_connections(owner_user_id: int | None = None) -> list[dict[str, Any]]:
    return list_ai_connection_rows(owner_user_id)


def list_available_ai_providers(owner_user_id: int) -> list[dict[str, Any]]:
    providers = list_active_for_capability(owner_user_id, "ai_chat")
    if providers:
        return providers
    # Legacy rows are listed only when Noyau has no enabled AI socket.
    return [
        {
            "provider_id": int(connection["id"]),
            "slug": f"legacy-{str(connection.get('provider_name') or 'ai').lower()}",
            "name": str(connection.get("token_name") or connection.get("provider_name") or "AI provider"),
            "preset": "legacy-ai",
            "base_url": connection.get("base_url"),
            "auth_method": "BEARER_HEADER",
            "model": str(connection.get("model_name") or ""),
            "status": str(connection.get("status") or "ACTIVE"),
            "enabled": bool(connection.get("enabled")),
            "capabilities": ["ai_chat"],
            "readiness": "ready" if connection.get("has_api_key") else "missing_secret",
            "ready": bool(connection.get("enabled") and connection.get("has_api_key")),
            "message": None if connection.get("has_api_key") else "Add an API key in Noyau Connections.",
            "legacy": True,
        }
        for connection in list_ai_connection_rows(owner_user_id)
        if connection.get("enabled") and connection.get("status") == "ACTIVE"
    ]


def create_ai_connection(
    values: dict[str, Any],
    owner_user_id: int | None = None,
) -> dict[str, Any]:
    return create_ai_connection_row(
        _normalize_ai_connection_values(values),
        owner_user_id,
    )


def update_ai_connection(
    connection_id: int,
    values: dict[str, Any],
    *,
    changed_by: str,
    owner_user_id: int | None = None,
) -> dict[str, Any] | None:
    data = _normalize_ai_connection_values(values)
    change_reason = data.pop("change_reason", None)
    return update_ai_connection_row(
        connection_id,
        data,
        change_reason=change_reason,
        changed_by=changed_by,
        owner_user_id=owner_user_id,
    )


def delete_ai_connection(
    connection_id: int,
    *,
    changed_by: str,
    owner_user_id: int | None = None,
) -> bool:
    return delete_ai_connection_row(
        connection_id,
        changed_by=changed_by,
        owner_user_id=owner_user_id,
    )


def reveal_ai_connection_secrets(
    connection_id: int,
    owner_user_id: int | None = None,
) -> dict[str, str] | None:
    return reveal_ai_connection(connection_id, owner_user_id)


def get_ai_connection_history(
    connection_id: int,
    owner_user_id: int | None = None,
) -> list[dict[str, Any]] | None:
    if get_ai_connection(connection_id, owner_user_id) is None:
        return None
    return list_ai_connection_history(connection_id)


def import_env_ai_connections(
    *,
    changed_by: str,
    owner_user_id: int | None = None,
) -> list[dict[str, Any]]:
    return import_env_ai_connections_row(
        changed_by=changed_by,
        owner_user_id=owner_user_id,
    )


def resolve_default_ai_connection(
    owner_user_id: int | None = None,
) -> dict[str, str] | None:
    registry = (
        get_provider_runtime_config("ai-provider")
        if owner_user_id is None
        else get_provider_runtime_config("ai-provider", owner_user_id)
    )
    if registry:
        provider = str(registry.get("AI_PROVIDER") or "").strip().lower()
        model = str(registry.get("AI_MODEL") or "")
        key_names = {
            "claude": "ANTHROPIC_API_KEY",
            "anthropic": "ANTHROPIC_API_KEY",
            "gemini": "GEMINI_API_KEY",
            "openai": "OPENAI_API_KEY",
        }
        api_key = str(registry.get(key_names.get(provider, "")) or "")
        if not api_key:
            api_key = str(
                registry.get("GEMINI_API_KEY")
                or registry.get("OPENAI_API_KEY")
                or registry.get("ANTHROPIC_API_KEY")
                or ""
            )
        if api_key:
            return {
                "provider": provider,
                "model": model,
                "base_url": "",
                "api_key": api_key,
            }
    connection = get_default_active_ai_connection(owner_user_id)
    if connection is None:
        return None
    credentials = reveal_ai_connection(int(connection["id"]), owner_user_id)
    if credentials is None:
        return None
    return {
        "provider": str(connection["provider_name"]).lower(),
        "model": str(connection.get("model_name") or ""),
        "base_url": str(connection.get("base_url") or ""),
        "api_key": credentials["api_key"],
    }
