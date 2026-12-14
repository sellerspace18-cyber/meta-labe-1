"""Coordinate read-only Meta API calls with MySQL persistence."""

from datetime import datetime, timezone
from typing import Any

import config
from database.database import upsert_rows
from database.repo import add_log, upsert_ad_sets, upsert_ad_account_info, upsert_ads_creatives, upsert_campaigns
from meta.ads import discover_ad_accounts as fetch_discovered_ad_accounts
from meta.ads import fetch_ad_account
from services.accounts import add_discovered_ad_accounts, enabled_ad_accounts


def discover_accounts() -> dict[str, Any]:
    discovered = fetch_discovered_ad_accounts()
    updated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    rows = []
    for account in discovered:
        raw_id = str(account.get("id") or "").strip()
        if not raw_id:
            continue
        account_id = raw_id if raw_id.startswith("act_") else f"act_{raw_id}"
        rows.append({
            "account_id": account_id,
            "account_name": str(account.get("name") or account_id),
            "account_status": account.get("account_status", ""),
            "currency": account.get("currency", ""),
            "amount_spent": _minor_units(account.get("amount_spent")),
            "balance": _minor_units(account.get("balance")),
            "spend_cap": _minor_units(account.get("spend_cap")),
            "timezone_name": account.get("timezone_name", ""),
            "business_name": str(account.get("business_name") or ""),
            "updated_at": updated_at,
        })
    if rows:
        upsert_rows("ad_accounts_info", rows)
    added = add_discovered_ad_accounts(discovered)
    add_log("INFO", "meta_sync", f"Meta account discovery completed; {added} new accounts added disabled.")
    return {"accounts": discovered, "new_accounts": added}


def sync_enabled_accounts(date_preset: str) -> dict[str, Any]:
    config.reload_config()
    accounts = enabled_ad_accounts()
    if not accounts:
        return {"accounts_synced": 0, "campaigns_saved": 0, "message": "No enabled ad accounts are configured."}

    synced = 0
    campaign_count = 0
    for account in accounts:
        payload = fetch_ad_account(account, date_preset)
        upsert_ad_account_info(payload["account"])
        campaign_count += upsert_campaigns(payload["campaigns"])
        upsert_ad_sets(payload["ad_sets"])
        upsert_ads_creatives(payload["ads"])
        upsert_rows("daily_ad_insights", payload["daily_insights"])
        upsert_rows("platform_insights", payload["platform_insights"])
        upsert_rows("audience_insights", payload["audience_insights"])
        add_log(
            "INFO",
            "meta_sync",
            f"Synced read-only Meta insights for {payload['account_name']} ({date_preset}).",
        )
        synced += 1
    return {"accounts_synced": synced, "campaigns_saved": campaign_count, "message": "Meta sync completed."}


def _minor_units(value: Any) -> float:
    try:
        return round(float(value or 0) / 100.0, 2)
    except (TypeError, ValueError):
        return 0.0
