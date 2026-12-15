"""Synchronize read-only Meta ads data into MySQL."""

from typing import Any

import config
from database.database import upsert_rows
from database.snapshots_repo import create_snapshot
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

    def __init__(
        self,
        message: str = "Meta sync is blocked while emergency stop is active.",
    ) -> None:
        super().__init__(message)


def _ensure_sync_allowed() -> None:
    config.reload_config()
    if config.EMERGENCY_STOP or get_system_state("emergency_stop", "false") == "true":
        raise EmergencyStopError()


def sync_enabled_accounts(
    date_preset: str = "last_30d",
    *,
    source: str = "manual",
) -> dict[str, Any]:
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
        }, date_preset, before_request=_ensure_sync_allowed)
        upsert_ad_account_info(payload["account"])
        campaign_rows = [
            {
                column: value
                for column, value in campaign.items()
                if column != "conversions"
            }
            for campaign in payload["campaigns"]
        ]
        campaign_count += upsert_campaigns(campaign_rows)
        upsert_ad_sets(payload["ad_sets"])
        upsert_ads_creatives(payload["ads"])
        upsert_rows("daily_ad_insights", payload["daily_insights"])
        upsert_rows("platform_insights", payload["platform_insights"])
        upsert_rows("audience_insights", payload["audience_insights"])
        snapshot_items = [
            {
                "campaign_id": campaign.get("campaign_id", ""),
                "campaign_name": campaign.get("name", ""),
                "status": campaign.get("status", ""),
                "objective": campaign.get("objective", ""),
                "daily_budget": campaign.get("daily_budget", 0),
                "spend": campaign.get("spend", 0),
                "impressions": campaign.get("impressions", 0),
                "clicks": campaign.get("clicks", 0),
                "reach": campaign.get("reach", 0),
                "frequency": campaign.get("frequency", 0),
                "cpc": campaign.get("cpc", 0),
                "cpm": campaign.get("cpm", 0),
                "ctr": campaign.get("ctr", 0),
                "conversions": campaign.get("conversions", campaign.get("results", 0)),
                "roas": campaign.get("roas", 0),
            }
            for campaign in payload["campaigns"]
        ]
        create_snapshot(
            payload["account"]["account_id"],
            snapshot_items,
            source=source,
            total_campaigns=len(snapshot_items),
            date_preset=date_preset,
            classified_data=payload.get("classified", {}),
        )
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
