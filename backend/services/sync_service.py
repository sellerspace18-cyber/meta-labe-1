"""Synchronize read-only Meta ads data into MySQL."""

from typing import Any

import config
from database.database import upsert_rows
from database.repo import (
    add_log,
    get_system_state,
    upsert_ad_account_info,
    upsert_ad_sets,
    upsert_ads_creatives,
    upsert_campaigns,
)
from providers.meta.ads import fetch_ad_account
from backend.services.accounts import enabled_accounts


class EmergencyStopError(RuntimeError):
    error_code = "CONFIG_ERR"

    def __init__(self) -> None:
        super().__init__("Meta sync is blocked while emergency stop is active.")


def _ensure_sync_allowed() -> None:
    config.reload_config()
    if config.EMERGENCY_STOP or get_system_state("emergency_stop", "false") == "true":
        raise EmergencyStopError()


def sync_enabled_accounts(date_preset: str) -> dict[str, Any]:
    _ensure_sync_allowed()
    accounts = enabled_accounts()
    if not accounts:
        return {
            "accounts_synced": 0,
            "campaigns_saved": 0,
            "message": "No enabled ad accounts are configured.",
        }

    synced = 0
    campaign_count = 0
    for account in accounts:
        _ensure_sync_allowed()
        payload = fetch_ad_account({
            "id": account["account_id"],
            "name": account["name"],
            "rate_limit_per_hour": account["rate_limit_per_hour"],
        }, date_preset)
        upsert_ad_account_info(payload["account"])
        campaign_count += upsert_campaigns(payload["campaigns"])
        upsert_ad_sets(payload["ad_sets"])
        upsert_ads_creatives(payload["ads"])
        upsert_rows("daily_ad_insights", payload["daily_insights"])
        upsert_rows("platform_insights", payload["platform_insights"])
        upsert_rows("audience_insights", payload["audience_insights"])
        add_log(
            "INFO",
            "sync_service",
            f"Synced read-only Meta insights for {payload['account_name']} ({date_preset}).",
        )
        synced += 1
    return {
        "accounts_synced": synced,
        "campaigns_saved": campaign_count,
        "message": "Meta sync completed.",
    }
