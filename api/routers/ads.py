"""Ads data and manually triggered Meta synchronization routes."""

from fastapi import APIRouter, HTTPException, Query

from api.schemas import AdDataResponse, DatePreset, DiscoveryResponse, OverviewResponse, SummaryResponse, SyncResponse
from meta.client import MetaClientError
from meta.limits import RateLimitError
from services.meta_sync import discover_accounts, sync_enabled_accounts
from services.reporting import load_ads_data, report_bundle

router = APIRouter(tags=["ads and insights"])


@router.get("/ads", response_model=AdDataResponse)
def ads(
    date_preset: DatePreset = "last_7d",
    account_id: str | None = Query(default=None, max_length=64),
    status: str | None = Query(default=None, max_length=64),
) -> AdDataResponse:
    try:
        data = load_ads_data(date_preset=date_preset, account_id=account_id, status=status)
        return AdDataResponse(date_preset=date_preset, **data)
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Ads data could not be loaded from the database.") from exc


@router.get("/overview", response_model=OverviewResponse)
def overview(
    date_preset: DatePreset = "last_7d",
    account_id: str | None = Query(default=None, max_length=64),
) -> OverviewResponse:
    try:
        bundle = report_bundle(date_preset, account_id)
        return OverviewResponse(summary=SummaryResponse(**bundle["summary"]), alerts=bundle["alerts"])
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Overview data could not be loaded from the database.") from exc


@router.post("/meta/discover", response_model=DiscoveryResponse)
def discover() -> DiscoveryResponse:
    try:
        return DiscoveryResponse(**discover_accounts())
    except RateLimitError as exc:
        raise HTTPException(status_code=429, detail="Meta account discovery is rate-limited.") from exc
    except (MetaClientError, OSError, ValueError) as exc:
        raise HTTPException(status_code=502, detail="Meta account discovery failed.") from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Discovered accounts could not be saved.") from exc


@router.post("/meta/sync", response_model=SyncResponse)
def sync(date_preset: DatePreset = "last_7d") -> SyncResponse:
    try:
        return SyncResponse(**sync_enabled_accounts(date_preset))
    except RateLimitError as exc:
        raise HTTPException(status_code=429, detail="Meta sync is rate-limited.") from exc
    except MetaClientError as exc:
        raise HTTPException(status_code=502, detail="Meta sync failed. Check token status and account permissions.") from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Meta data could not be saved to the database.") from exc
