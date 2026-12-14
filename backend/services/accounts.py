"""Account operations backed by MySQL."""

from typing import Any

from database.repo import get_accounts, set_account_enabled


def list_accounts() -> list[dict[str, Any]]:
    return [
        {
            **account,
            "enabled": bool(account["enabled"]),
            "rate_limit_per_hour": int(account["rate_limit_per_hour"]),
        }
        for account in get_accounts()
    ]


def toggle_account(account_id: str, enabled: bool) -> dict[str, Any] | None:
    if not set_account_enabled(account_id, enabled):
        return None
    return {"account_id": account_id, "enabled": enabled}


def enabled_accounts() -> list[dict[str, Any]]:
    return get_accounts(enabled=True)
