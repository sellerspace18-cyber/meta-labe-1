"""Read, compare, and edit saved Meta sync snapshots."""

from typing import Any

from database.snapshots_repo import (
    delete_snapshot_item,
    get_snapshot_item,
    get_snapshot_items,
    list_snapshots,
    update_snapshot_item,
)

_METRIC_FIELDS = (
    "spend", "impressions", "clicks", "reach", "frequency", "cpc", "cpm",
    "ctr", "conversions", "roas",
)


def saved_snapshots(account_id: str | None = None) -> list[dict[str, Any]]:
    fields = ("id", "account_id", "synced_at", "source", "total_campaigns", "total_spend")
    return [
        {field: snapshot[field] for field in fields}
        for snapshot in list_snapshots(account_id)
    ]


def _item_key(item: dict[str, Any]) -> str:
    for field in ("ad_id", "campaign_id"):
        value = item.get(field)
        if value:
            return f"{field}:{value}"
    return f"item:{item['id']}"


def _metric_deltas(
    old: dict[str, Any] | None,
    new: dict[str, Any] | None,
) -> dict[str, float]:
    deltas: dict[str, float] = {}
    for field in _METRIC_FIELDS:
        old_value = float((old or {}).get(field) or 0)
        new_value = float((new or {}).get(field) or 0)
        deltas[field] = round(new_value - old_value, 4)
    return deltas


def compare_saved_snapshots(
    old_snapshot_id: int | None = None,
    new_snapshot_id: int | None = None,
    account_id: str | None = None,
) -> dict[str, Any]:
    if old_snapshot_id is None and new_snapshot_id is None:
        batches = list_snapshots(account_id)
        if not batches:
            return {
                "old_snapshot_id": None,
                "new_snapshot_id": None,
                "items": [],
                "old_items": [],
                "new_items": [],
            }
        selected_id = int(batches[0]["id"])
        items = get_snapshot_items(selected_id)
        return {
            "old_snapshot_id": None,
            "new_snapshot_id": selected_id,
            "items": [
                {"key": _item_key(item), "old": None, "new": item,
                 "delta": _metric_deltas(None, item)}
                for item in items
            ],
            "old_items": [],
            "new_items": items,
        }

    if old_snapshot_id is None or new_snapshot_id is None:
        selected_id = old_snapshot_id if old_snapshot_id is not None else new_snapshot_id
        selected_items = get_snapshot_items(selected_id)
        return {
            "old_snapshot_id": old_snapshot_id,
            "new_snapshot_id": new_snapshot_id,
            "items": [
                {"key": _item_key(item), "old": None, "new": item,
                 "delta": _metric_deltas(None, item)}
                for item in selected_items
            ],
            "old_items": [],
            "new_items": selected_items,
        }

    old_items = get_snapshot_items(old_snapshot_id)
    new_items = get_snapshot_items(new_snapshot_id)
    old_by_key = {_item_key(item): item for item in old_items}
    new_by_key = {_item_key(item): item for item in new_items}
    compared_items = []
    for key in old_by_key.keys() | new_by_key.keys():
        old_item = old_by_key.get(key)
        new_item = new_by_key.get(key)
        compared_items.append({
            "key": key,
            "old": old_item,
            "new": new_item,
            "delta": _metric_deltas(old_item, new_item),
        })
    compared_items.sort(key=lambda item: item["key"])
    return {
        "old_snapshot_id": old_snapshot_id,
        "new_snapshot_id": new_snapshot_id,
        "items": compared_items,
        "old_items": old_items,
        "new_items": new_items,
    }


def edit_snapshot_item(item_id: int, updates: dict[str, Any]) -> dict[str, Any] | None:
    if not updates:
        raise ValueError("At least one snapshot item field must be provided.")
    if get_snapshot_item(item_id) is None:
        return None
    update_snapshot_item(item_id, updates)
    return get_snapshot_item(item_id)


def remove_snapshot_item(item_id: int) -> bool:
    return delete_snapshot_item(item_id)
