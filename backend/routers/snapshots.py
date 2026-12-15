"""Saved snapshot listing, comparison, and item maintenance routes."""

from typing import Any

from fastapi import APIRouter, HTTPException, Path, Query

from backend.schemas import SnapshotItemUpdate
from backend.services.snapshots import (
    compare_saved_snapshots,
    edit_snapshot_item,
    remove_snapshot_item,
    saved_snapshots,
)

router = APIRouter(tags=["snapshots"])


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
