"""Account operations backed by MySQL."""

from typing import Any

from database.repo import get_accounts, set_account_enabled


def list_accounts(owner_user_id: int | None = None) -> list[dict[str, Any]]:
    return [
        {
            **account,
            "enabled": bool(account["enabled"]),
            "rate_limit_per_hour": int(account["rate_limit_per_hour"]),
        }
        for account in get_accounts(owner_user_id=owner_user_id)
    ]


def toggle_account(
    account_id: str,
    enabled: bool,
    owner_user_id: int | None = None,
) -> dict[str, Any] | None:
    if not set_account_enabled(account_id, enabled, owner_user_id):
        return None
    return {"account_id": account_id, "enabled": enabled}


def enabled_accounts(owner_user_id: int | None = None) -> list[dict[str, Any]]:
    return get_accounts(enabled=True, owner_user_id=owner_user_id)
