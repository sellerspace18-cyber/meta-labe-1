"""Saved snapshot listing, comparison, and item maintenance routes."""

from typing import Any

from fastapi import APIRouter, HTTPException, Path, Query

from backend.schemas import (
    ClassifiedAdUpdate,
    ClassifiedCampaignUpdate,
    DatePreset,
    SnapshotItemUpdate,
)
from backend.services.snapshots import (
    classified_snapshot,
    compare_saved_snapshots,
    edit_classified_ad,
    edit_classified_campaign,
    edit_snapshot_item,
    remove_classified_ad,
    remove_classified_campaign,
    remove_snapshot_item,
    saved_snapshots,
)

router = APIRouter(tags=["snapshots"])


@router.get("/snapshots/classified")
def classified(
    snapshot_id: int | None = Query(default=None, ge=1),
    compare_snapshot_id: int | None = Query(default=None, ge=1),
    campaign_id: str | None = Query(default=None, min_length=1, max_length=64),
    date_preset: DatePreset | None = None,
) -> dict[str, Any]:
    result = classified_snapshot(
        snapshot_id=snapshot_id,
        compare_snapshot_id=compare_snapshot_id,
        campaign_id=campaign_id,
        date_preset=date_preset,
    )
    if result is None or result["snapshot"] is None:
        raise HTTPException(status_code=404, detail="Snapshot was not found.")
    return result


@router.get("/snapshots")
def snapshots(
    account_id: str | None = Query(default=None, min_length=1, max_length=64),
) -> list[dict[str, Any]]:
    return saved_snapshots(account_id)


@router.get("/snapshots/compare")
def compare(
    old_snapshot_id: int | None = Query(default=None, ge=1),
    new_snapshot_id: int | None = Query(default=None, ge=1),
    account_id: str | None = Query(default=None, min_length=1, max_length=64),
) -> dict[str, Any]:
    return compare_saved_snapshots(old_snapshot_id, new_snapshot_id, account_id)


@router.patch("/snapshots/items/{item_id}")
def patch_snapshot_item(
    update: SnapshotItemUpdate,
    item_id: int = Path(..., ge=1),
) -> dict[str, Any]:
    item = edit_snapshot_item(
        item_id,
        update.model_dump(exclude_unset=True),
    )
    if item is None:
        raise HTTPException(status_code=404, detail="Snapshot item was not found.")
    return item


@router.delete("/snapshots/items/{item_id}")
def delete_snapshot_item(item_id: int = Path(..., ge=1)) -> dict[str, bool]:
    if not remove_snapshot_item(item_id):
        raise HTTPException(status_code=404, detail="Snapshot item was not found.")
    return {"deleted": True}


@router.patch("/snapshots/classified/campaigns/{snapshot_id}/{campaign_id}")
def patch_classified_campaign(
    update: ClassifiedCampaignUpdate,
    snapshot_id: int = Path(..., ge=1),
    campaign_id: str = Path(..., min_length=1, max_length=64),
) -> dict[str, Any]:
    item = edit_classified_campaign(
        snapshot_id,
        campaign_id,
        update.model_dump(exclude_unset=True),
    )
    if item is None:
        raise HTTPException(status_code=404, detail="Classified campaign was not found.")
    return item


@router.delete("/snapshots/classified/campaigns/{snapshot_id}/{campaign_id}")
def delete_classified_campaign_item(
    snapshot_id: int = Path(..., ge=1),
    campaign_id: str = Path(..., min_length=1, max_length=64),
) -> dict[str, bool]:
    if not remove_classified_campaign(snapshot_id, campaign_id):
        raise HTTPException(status_code=404, detail="Classified campaign was not found.")
    return {"deleted": True}


@router.patch("/snapshots/classified/ads/{snapshot_id}/{ad_id}")
def patch_classified_ad(
    update: ClassifiedAdUpdate,
    snapshot_id: int = Path(..., ge=1),
    ad_id: str = Path(..., min_length=1, max_length=64),
) -> dict[str, Any]:
    item = edit_classified_ad(
        snapshot_id,
        ad_id,
        update.model_dump(exclude_unset=True),
    )
    if item is None:
        raise HTTPException(status_code=404, detail="Classified ad was not found.")
    return item


@router.delete("/snapshots/classified/ads/{snapshot_id}/{ad_id}")
def delete_classified_ad_item(
    snapshot_id: int = Path(..., ge=1),
    ad_id: str = Path(..., min_length=1, max_length=64),
) -> dict[str, bool]:
    if not remove_classified_ad(snapshot_id, ad_id):
        raise HTTPException(status_code=404, detail="Classified ad was not found.")
    return {"deleted": True}
