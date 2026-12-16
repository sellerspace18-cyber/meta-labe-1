"""Synchronize read-only Meta ads data into MySQL."""

from datetime import datetime, timezone
from threading import Lock
from typing import Any

import config
from backend.services.accounts import enabled_accounts
from backend.services.connections import record_meta_error, resolve_meta_credentials
from backend.services.providers_registry import record_provider_api_error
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
from backend.services.gateway import execute_external_call
from providers.meta.client import MetaProviderError
from providers.meta.ads import fetch_ad_account


class EmergencyStopError(RuntimeError):
    error_code = "CONFIG_ERR"

    def __init__(
        self,
        message: str = "Meta sync is blocked while emergency stop is active.",
    ) -> None:
        super().__init__(message)


class SyncInProgressError(RuntimeError):
    """Raised when a manual sync overlaps another sync."""


_SYNC_STAGES = {
    1: "Checking safety controls & active accounts",
    2: "Fetching Meta Campaigns, Ad Sets & Creatives",
    3: "Fetching Meta Audience & Placement Breakdowns",
    4: "Saving classified snapshot to MySQL",
    5: "Sync completed",
}
_sync_lock = Lock()
_progress_lock = Lock()
_sync_progress: dict[str, Any] = {
    "in_progress": False,
    "step": 0,
    "total_steps": 5,
    "stage": "Idle",
    "detail": "",
    "started_at": None,
    "completed_at": None,
    "error": None,
}


def _set_sync_progress(
    *,
    step: int,
    detail: str,
    in_progress: bool = True,
    completed_at: datetime | None = None,
    error: str | None = None,
) -> None:
    with _progress_lock:
        _sync_progress.update({
            "in_progress": in_progress,
            "step": step,
            "stage": _SYNC_STAGES[step],
            "detail": detail,
            "completed_at": completed_at,
            "error": error,
        })


def get_sync_progress() -> dict[str, Any]:
    with _progress_lock:
        return _sync_progress.copy()


def _ensure_sync_allowed() -> None:
    config.reload_config()
    if config.EMERGENCY_STOP or get_system_state("emergency_stop", "false") == "true":
        raise EmergencyStopError()


def sync_enabled_accounts(
    date_preset: str = "last_30d",
    *,
    source: str = "manual",
) -> dict[str, Any]:
    if not _sync_lock.acquire(blocking=False):
        if source == "auto":
            return {
                "accounts_synced": 0,
                "campaigns_saved": 0,
                "message": "Automatic sync skipped because another sync is in progress.",
            }
        raise SyncInProgressError("A Meta sync is already in progress.")

    started_at = datetime.now(timezone.utc)
    with _progress_lock:
        _sync_progress.update({
            "in_progress": True,
            "step": 1,
            "total_steps": 5,
            "stage": _SYNC_STAGES[1],
            "detail": "Checking safety controls and active accounts.",
            "started_at": started_at,
            "completed_at": None,
            "error": None,
        })

    try:
        _ensure_sync_allowed()
        accounts = enabled_accounts()
        if not accounts:
            _set_sync_progress(
                step=5,
                detail="No enabled ad accounts are configured.",
                in_progress=False,
                completed_at=datetime.now(timezone.utc),
            )
            return {
                "accounts_synced": 0,
                "campaigns_saved": 0,
                "message": "No enabled ad accounts are configured.",
            }

        synced = 0
        campaign_count = 0
        for account_number, account in enumerate(accounts, start=1):
            _ensure_sync_allowed()
            _set_sync_progress(
                step=2,
                detail=f"Fetching campaign and creative data for account {account_number} of {len(accounts)}.",
            )

            def mark_breakdowns_started() -> None:
                _set_sync_progress(
                    step=3,
                    detail=f"Fetching audience and placement breakdowns for account {account_number} of {len(accounts)}.",
                )

            try:
                credentials = resolve_meta_credentials(str(account["account_id"]))
                payload = execute_external_call(
                    "meta_ads",
                    "fetch_ad_account",
                    lambda: fetch_ad_account(
                        {
                            "id": account["account_id"],
                            "name": account["name"],
                            "rate_limit_per_hour": (
                                credentials["rate_limit_per_hour"]
                                or account["rate_limit_per_hour"]
                            ),
                        },
                        date_preset,
                        access_token=credentials["access_token"],
                        api_version=str(credentials["api_version"]),
                        app_id=str(credentials["app_id"] or ""),
                        before_request=_ensure_sync_allowed,
                        on_breakdowns_started=mark_breakdowns_started,
                    ),
                    account_or_session=str(account["account_id"]),
                )
            except MetaProviderError as error:
                record_meta_error(str(account["account_id"]), error)
                record_provider_api_error(
                    "meta-production",
                    error,
                    source_layer="backend.services.sync_service",
                )
                raise
            _set_sync_progress(
                step=4,
                detail=f"Saving classified snapshot for account {account_number} of {len(accounts)}.",
            )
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

        _set_sync_progress(
            step=5,
            detail=f"Synced {synced} account(s) and saved {campaign_count} campaigns.",
            in_progress=False,
            completed_at=datetime.now(timezone.utc),
        )
        return {
            "accounts_synced": synced,
            "campaigns_saved": campaign_count,
            "message": "Meta sync completed.",
        }
    except Exception:
        _set_sync_progress(
            step=get_sync_progress()["step"],
            detail="The sync failed.",
            in_progress=False,
            completed_at=datetime.now(timezone.utc),
            error="Sync failed. Check the API error response for details.",
        )
        raise
    finally:
        _sync_lock.release()
