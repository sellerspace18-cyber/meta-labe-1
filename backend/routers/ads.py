"""Accounts, stored Meta ads data, and manual synchronization routes."""

from datetime import date, datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, HTTPException, Path, Query
from fastapi.responses import JSONResponse

from backend.schemas import (
    AccountToggleRequest,
    AccountToggleResponse,
    DatePreset,
    SyncProgressResponse,
    SyncResponse,
)
from backend.services.accounts import list_accounts, toggle_account
from backend.services.reporting import load_ads_data
from backend.services.sync_service import (
    SyncInProgressError,
    get_sync_progress,
    sync_enabled_accounts,
)
from database.repo import get_daily_insights

router = APIRouter(tags=["accounts and ads"])


@router.get("/accounts")
def accounts() -> dict[str, list[dict[str, Any]]]:
    return {"accounts": list_accounts()}


@router.patch("/accounts/{account_id}/toggle", response_model=AccountToggleResponse)
def account_toggle(
    request: AccountToggleRequest,
    account_id: str = Path(..., min_length=1, max_length=64),
) -> AccountToggleResponse:
    account = toggle_account(account_id, request.enabled)
    if account is None:
        raise HTTPException(status_code=404, detail="Account was not found.")
    return AccountToggleResponse(**account)


@router.get("/ads/campaigns")
def campaigns(
    date_preset: DatePreset = "last_7d",
    account_id: str | None = Query(default=None, max_length=64),
    status: str | None = Query(default=None, max_length=64),
) -> list[dict[str, Any]]:
    return load_ads_data(
        date_preset=date_preset,
        account_id=account_id,
        status=status,
    )["campaigns"]


@router.get("/ads/adsets")
def adsets(
    date_preset: DatePreset = "last_7d",
    account_id: str | None = Query(default=None, max_length=64),
) -> list[dict[str, Any]]:
    return load_ads_data(date_preset=date_preset, account_id=account_id)["ad_sets"]


@router.get("/ads/insights")
def insights(
    date_preset: DatePreset = "last_7d",
    account_id: str | None = Query(default=None, max_length=64),
    date_start: date | None = None,
    date_stop: date | None = None,
) -> list[dict[str, Any]]:
    today = date.today()
    preset_days = {
        "today": 1,
        "yesterday": 2,
        "last_7d": 7,
        "last_30d": 30,
    }
    if date_preset == "yesterday":
        default_start = today - timedelta(days=1)
        default_stop = default_start
    else:
        default_start = today - timedelta(days=preset_days[date_preset] - 1)
        default_stop = today
    start = date_start or default_start
    stop = date_stop or default_stop
    if start > stop:
        raise ValueError("The insight date range is invalid.")
    return get_daily_insights(account_id, start.isoformat(), stop.isoformat())


@router.post("/ads/sync", response_model=SyncResponse)
def sync(date_preset: DatePreset = "last_30d") -> SyncResponse | JSONResponse:
    try:
        return SyncResponse(**sync_enabled_accounts(date_preset))
    except SyncInProgressError:
        return JSONResponse(
            status_code=409,
            content={
                "error_code": "CONFIG_ERR",
                "message": "A Meta sync is already in progress.",
                "layer": "backend.sync",
                "endpoint": "/api/ads/sync",
                "timestamp": datetime.now(timezone.utc).isoformat(),
            },
        )


@router.get("/ads/sync/status", response_model=SyncProgressResponse)
def sync_status() -> SyncProgressResponse:
    return SyncProgressResponse(**get_sync_progress())
