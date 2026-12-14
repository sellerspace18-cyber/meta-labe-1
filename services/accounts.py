"""Read and update local integration account configuration."""

import json
import os
import tempfile
from typing import Any

import config


def load_accounts() -> dict[str, Any]:
    if not config.ACCOUNTS_FILE.exists():
        return {"ad_accounts": [], "whatsapp_numbers": []}
    with config.ACCOUNTS_FILE.open("r", encoding="utf-8") as account_file:
        data = json.load(account_file)
    if not isinstance(data, dict):
        raise ValueError("Account configuration must be a JSON object.")
    ad_accounts = data.get("ad_accounts", [])
    whatsapp_numbers = data.get("whatsapp_numbers", [])
    if not isinstance(ad_accounts, list) or not isinstance(whatsapp_numbers, list):
        raise ValueError("Account configuration lists are invalid.")
    return {"ad_accounts": ad_accounts, "whatsapp_numbers": whatsapp_numbers}


def enabled_ad_accounts() -> list[dict[str, Any]]:
    accounts = load_accounts()["ad_accounts"]
    return [account for account in accounts if isinstance(account, dict) and account.get("enabled")]


def add_discovered_ad_accounts(accounts: list[dict[str, Any]]) -> int:
    """Add unknown accounts disabled while preserving configured account choices."""
    configuration = load_accounts()
    configured = configuration["ad_accounts"]
    known = {str(row.get("id", "")) for row in configured if isinstance(row, dict)}
    added = 0
    for account in accounts:
        account_id = str(account.get("id") or "").strip()
        if not account_id:
            continue
        normalized_id = account_id if account_id.startswith("act_") else f"act_{account_id}"
        if normalized_id in known:
            continue
        configured.append({
            "id": normalized_id,
            "name": str(account.get("name") or normalized_id),
            "enabled": False,
            "rate_limit_per_hour": 30,
        })
        known.add(normalized_id)
        added += 1
    if not added:
        return 0

    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=config.ACCOUNTS_FILE.parent,
            prefix=".accounts-",
            suffix=".tmp",
            delete=False,
        ) as account_file:
            temporary_path = account_file.name
            json.dump(configuration, account_file, ensure_ascii=False, indent=2)
            account_file.write("\n")
        os.replace(temporary_path, config.ACCOUNTS_FILE)
    finally:
        if temporary_path and os.path.exists(temporary_path):
            os.unlink(temporary_path)
    return added
