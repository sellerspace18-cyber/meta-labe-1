"""Read, compare, and edit saved Meta sync snapshots."""

from typing import Any

from database.snapshots_repo import (
    delete_classified_ad,
    delete_classified_campaign,
    delete_snapshot_item,
    get_classified_rows,
    get_creative_summary,
    get_latest_snapshot,
    get_snapshot,
    get_snapshot_item,
    get_snapshot_items,
    list_snapshots,
    update_classified_ad,
    update_classified_campaign,
    update_snapshot_item,
)

_METRIC_FIELDS = (
    "spend", "impressions", "clicks", "reach", "frequency", "cpc", "cpm",
    "ctr", "conversions", "roas",
)


def saved_snapshots(account_id: str | None = None) -> list[dict[str, Any]]:
    fields = (
        "id", "account_id", "synced_at", "source", "date_preset",
        "total_campaigns", "total_spend",
    )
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


def classified_snapshot(
    snapshot_id: int | None = None,
    compare_snapshot_id: int | None = None,
    campaign_id: str | None = None,
    date_preset: str | None = None,
) -> dict[str, Any] | None:
    snapshot = (
        get_snapshot(snapshot_id)
        if snapshot_id is not None
        else get_latest_snapshot(date_preset)
    )
    if snapshot is None or (
        date_preset is not None and snapshot.get("date_preset") != date_preset
    ):
        return None

    compare_snapshot = (
        get_snapshot(compare_snapshot_id)
        if compare_snapshot_id is not None
        else None
    )
    if compare_snapshot_id is not None and compare_snapshot is None:
        return {
            "snapshot": None,
            "compare_snapshot": None,
            "creative_summary": [],
            "campaigns": [],
            "adsets": [],
            "ads": [],
            "breakdowns": [],
        }

    selected_id = int(snapshot["id"])
    return {
        "snapshot": snapshot,
        "compare_snapshot": compare_snapshot,
        "creative_summary": get_creative_summary(selected_id, campaign_id),
        "campaigns": get_classified_rows("campaigns", selected_id, campaign_id),
        "adsets": get_classified_rows("adsets", selected_id, campaign_id),
        "ads": get_classified_rows("ads", selected_id, campaign_id),
        "breakdowns": get_classified_rows("breakdowns", selected_id, campaign_id),
    }


def edit_classified_campaign(
    snapshot_id: int,
    campaign_id: str,
    updates: dict[str, Any],
) -> dict[str, Any] | None:
    if not updates:
        raise ValueError("At least one classified campaign field must be provided.")
    return update_classified_campaign(snapshot_id, campaign_id, updates)


def remove_classified_campaign(snapshot_id: int, campaign_id: str) -> bool:
    return delete_classified_campaign(snapshot_id, campaign_id)


def edit_classified_ad(
    snapshot_id: int,
    ad_id: str,
    updates: dict[str, Any],
) -> dict[str, Any] | None:
    if not updates:
        raise ValueError("At least one classified ad field must be provided.")
    return update_classified_ad(snapshot_id, ad_id, updates)


def remove_classified_ad(snapshot_id: int, ad_id: str) -> bool:
    return delete_classified_ad(snapshot_id, ad_id)
