"""Backend operations for encrypted configuration and AI provider settings."""

from typing import Any

import config
from database.vault_repo import (
    get_vault_value,
    list_vault_history,
    list_vault_items,
    reveal_vault_item,
    save_vault_item as save_vault_item_row,
    update_vault_status as update_vault_status_row,
)
from logger import redact


_AI_KEY_NAMES = {
    "claude": "ANTHROPIC_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "openai": "OPENAI_API_KEY",
    "deepseek": "DEEPSEEK_API_KEY",
    "qwen": "QWEN_API_KEY",
}


def save_vault_item(
    config_key: str,
    value: str,
    *,
    category: str,
    is_secret: bool,
    note: str | None,
    change_reason: str | None,
    changed_by: str,
) -> dict[str, Any]:
    return save_vault_item_row(
        config_key,
        value,
        category=category,
        is_secret=is_secret,
        note=redact(note) if note else None,
        change_reason=redact(change_reason) if change_reason else None,
        changed_by=changed_by,
    )


def update_vault_status(
    config_key: str,
    status: str,
    *,
    last_error: str | None,
    changed_by: str,
) -> dict[str, Any] | None:
    return update_vault_status_row(
        config_key,
        status,
        last_error=redact(last_error) if last_error else None,
        changed_by=changed_by,
    )


def resolve_ai_settings() -> dict[str, str]:
    config.reload_config()
    provider = (get_vault_value("AI_PROVIDER") or config.AI_PROVIDER).strip().lower()
    if provider not in config.VALID_AI_PROVIDERS:
        provider = config.AI_PROVIDER
    model = get_vault_value("AI_MODEL") or config.AI_MODEL
    key_name = _AI_KEY_NAMES.get(provider, "")
    api_key = get_vault_value(key_name) if key_name else None
    return {
        "provider": provider,
        "model": model,
        "api_key": api_key or "",
    }


__all__ = [
    "list_vault_history",
    "list_vault_items",
    "resolve_ai_settings",
    "reveal_vault_item",
    "save_vault_item",
    "update_vault_status",
]
