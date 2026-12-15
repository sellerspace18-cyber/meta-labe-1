"""Persistence operations for historical Meta sync snapshots."""

import json
from contextlib import contextmanager
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Iterator

from mysql.connector import Error as MySQLError

from database.database import (
    _close_connection,
    _close_cursor,
    _connect,
    _cursor,
    _raise_database_error,
    _rollback,
)
from logger import ErrorCode


_ITEM_COLUMNS = (
    "campaign_id", "campaign_name", "adset_id", "ad_id", "ad_name", "status",
    "objective", "daily_budget", "spend", "impressions", "clicks", "reach",
    "frequency", "cpc", "cpm", "ctr", "conversions", "roas", "user_note",
)
_ITEM_COLUMN_SET = set(_ITEM_COLUMNS)
_DATE_PRESETS = {"today", "yesterday", "last_7d", "last_30d"}
_CLASSIFIED_LEVELS = {
    "campaigns": {
        "table": "snapshot_campaigns",
        "columns": {
            "campaign_id", "name", "status", "objective", "daily_budget",
            "lifetime_budget", "spend", "impressions", "clicks", "reach",
            "frequency", "cpc", "cpm", "ctr", "conversions", "roas", "user_note",
        },
        "editable": {
            "name", "status", "objective", "daily_budget", "lifetime_budget",
            "spend", "impressions", "clicks", "reach", "frequency", "cpc", "cpm",
            "ctr", "conversions", "roas", "user_note",
        },
        "key": "campaign_id",
    },
    "adsets": {
        "table": "snapshot_adsets",
        "columns": {
            "adset_id", "campaign_id", "name", "status", "optimization_goal",
            "daily_budget", "age_min", "age_max", "genders", "countries",
            "platforms", "targeting_summary", "spend", "impressions", "clicks",
            "reach", "frequency", "cpc", "cpm", "ctr", "conversions", "roas",
        },
        "editable": set(),
        "key": "adset_id",
    },
    "ads": {
        "table": "snapshot_ads",
        "columns": {
            "ad_id", "adset_id", "campaign_id", "name", "status", "creative_id",
            "creative_type", "creative_title", "creative_body", "call_to_action",
            "image_url", "thumbnail_url", "video_id", "spend", "impressions",
            "clicks", "reach", "frequency", "cpc", "cpm", "ctr", "conversions",
            "roas", "video_p25", "video_p50", "video_p75", "user_note",
        },
        "editable": {
            "name", "status", "creative_title", "creative_body", "call_to_action",
            "user_note",
        },
        "key": "ad_id",
    },
    "breakdowns": {
        "table": "snapshot_breakdowns",
        "columns": {
            "campaign_id", "breakdown_type", "dimension_1", "dimension_2",
            "spend", "impressions", "clicks", "reach", "cpc", "cpm", "ctr",
            "conversions", "roas",
        },
        "editable": set(),
        "key": None,
    },
}
_JSON_COLUMNS = {"genders", "countries", "platforms"}
_CREATIVE_TYPES = {"IMAGE", "VIDEO", "CAROUSEL", "LINK", "OTHER"}


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f UTC")


@contextmanager
def _snapshot_cursor() -> Iterator[tuple[Any, Any]]:
    connection = _connect()
    cursor = None
    try:
        cursor = _cursor(connection, dictionary=True)
        yield connection, cursor
        connection.commit()
    except MySQLError:
        _rollback(connection)
        _raise_database_error(
            ErrorCode.DB_QUERY_ERR,
            "database.snapshots",
            "MySQL snapshot operation failed.",
        )
    except Exception:
        _rollback(connection)
        raise
    finally:
        if cursor is not None:
            _close_cursor(cursor)
        _close_connection(connection)


def _validate_item(item: dict[str, Any]) -> None:
    if not isinstance(item, dict) or not item.keys() <= _ITEM_COLUMN_SET:
        raise ValueError("Snapshot item contains an unknown column.")


def _insert_item(
    cursor: Any,
    snapshot_id: int,
    account_id: str,
    item: dict[str, Any],
) -> int:
    _validate_item(item)
    row = {
        **item,
        "snapshot_id": snapshot_id,
        "account_id": account_id,
        "updated_at": _now_iso(),
    }
    columns = list(row)
    column_names = ", ".join(f"`{column}`" for column in columns)
    placeholders = ", ".join(["%s"] * len(columns))
    cursor.execute(
        f"INSERT INTO ads_snapshot_items ({column_names}) VALUES ({placeholders})",
        [row[column] for column in columns],
    )
    return int(cursor.lastrowid)


def _validate_date_preset(date_preset: str) -> None:
    if date_preset not in _DATE_PRESETS:
        raise ValueError("Unsupported date preset.")


def _validate_classified_rows(classified_data: dict[str, Any]) -> None:
    if not isinstance(classified_data, dict) or not classified_data.keys() <= set(_CLASSIFIED_LEVELS):
        raise ValueError("Classified snapshot data contains an unknown level.")
    for level, rows in classified_data.items():
        if not isinstance(rows, list):
            raise ValueError("Classified snapshot level must be a list.")
        allowed_columns = _CLASSIFIED_LEVELS[level]["columns"]
        for row in rows:
            if not isinstance(row, dict) or not row.keys() <= allowed_columns:
                raise ValueError("Classified snapshot row contains an unknown column.")
            row_key = _CLASSIFIED_LEVELS[level]["key"]
            if row_key is not None and row_key not in row:
                raise ValueError("Classified snapshot row is missing its identifier.")
            if level == "ads" and row.get("creative_type", "OTHER") not in _CREATIVE_TYPES:
                raise ValueError("Classified ad has an unsupported creative type.")
            if level == "breakdowns" and row.get("breakdown_type") not in {
                "age_gender", "platform_device",
            }:
                raise ValueError("Classified breakdown has an unsupported type.")


def _insert_classified_rows(
    cursor: Any,
    snapshot_id: int,
    account_id: str,
    classified_data: dict[str, list[dict[str, Any]]],
) -> None:
    for level, rows in classified_data.items():
        table = _CLASSIFIED_LEVELS[level]["table"]
        for item in rows:
            row = {
                "snapshot_id": snapshot_id,
                "account_id": account_id,
                **item,
            }
            for column in _JSON_COLUMNS.intersection(row):
                if isinstance(row[column], (list, dict)):
                    row[column] = json.dumps(row[column], separators=(",", ":"))
            columns = list(row)
            column_names = ", ".join(f"`{column}`" for column in columns)
            placeholders = ", ".join(["%s"] * len(columns))
            cursor.execute(
                f"INSERT INTO {table} ({column_names}) VALUES ({placeholders})",
                [row[column] for column in columns],
            )


def create_snapshot(
    account_id: str,
    items: list[dict[str, Any]],
    *,
    source: str = "manual",
    total_campaigns: int | None = None,
    total_spend: Decimal | int | float | str | None = None,
    notes: str | None = None,
    date_preset: str = "last_30d",
    classified_data: dict[str, list[dict[str, Any]]] | None = None,
) -> int:
    """Create one immutable sync batch and return its generated snapshot ID."""
    if not account_id:
        raise ValueError("Account ID is required.")
    _validate_date_preset(date_preset)
    if not isinstance(items, list):
        raise ValueError("Snapshot items must be a list.")
    for item in items:
        _validate_item(item)
    if classified_data is not None:
        _validate_classified_rows(classified_data)

    campaign_ids = {str(item.get("campaign_id") or "") for item in items}
    campaign_ids.discard("")
    campaigns_count = len(campaign_ids) if total_campaigns is None else total_campaigns
    spend_total = (
        sum((Decimal(str(item.get("spend") or 0)) for item in items), Decimal("0"))
        if total_spend is None
        else total_spend
    )

    with _snapshot_cursor() as (_, cursor):
        cursor.execute(
            """
            INSERT INTO sync_snapshots
                (account_id, synced_at, source, date_preset, total_campaigns,
                 total_spend, notes)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            """,
            (
                account_id, _now_iso(), source, date_preset, campaigns_count,
                spend_total, notes,
            ),
        )
        snapshot_id = int(cursor.lastrowid)
        for item in items:
            _insert_item(cursor, snapshot_id, account_id, item)
        if classified_data:
            _insert_classified_rows(cursor, snapshot_id, account_id, classified_data)
    return snapshot_id


def list_snapshots(account_id: str | None = None) -> list[dict[str, Any]]:
    with _snapshot_cursor() as (_, cursor):
        query = "SELECT * FROM sync_snapshots"
        parameters: tuple[Any, ...] = ()
        if account_id is not None:
            query += " WHERE account_id = %s"
            parameters = (account_id,)
        cursor.execute(query + " ORDER BY synced_at DESC, id DESC", parameters)
        return cursor.fetchall()


def get_snapshot(snapshot_id: int) -> dict[str, Any] | None:
    with _snapshot_cursor() as (_, cursor):
        cursor.execute("SELECT * FROM sync_snapshots WHERE id = %s", (snapshot_id,))
        return cursor.fetchone()


def get_latest_snapshot(date_preset: str | None = None) -> dict[str, Any] | None:
    if date_preset is not None:
        _validate_date_preset(date_preset)
    query = "SELECT * FROM sync_snapshots"
    parameters: tuple[Any, ...] = ()
    if date_preset is not None:
        query += " WHERE date_preset = %s"
        parameters = (date_preset,)
    with _snapshot_cursor() as (_, cursor):
        cursor.execute(query + " ORDER BY synced_at DESC, id DESC LIMIT 1", parameters)
        return cursor.fetchone()


def get_snapshot_items(snapshot_id: int) -> list[dict[str, Any]]:
    with _snapshot_cursor() as (_, cursor):
        cursor.execute(
            "SELECT * FROM ads_snapshot_items WHERE snapshot_id = %s ORDER BY id ASC",
            (snapshot_id,),
        )
        return cursor.fetchall()


def get_classified_rows(
    level: str,
    snapshot_id: int,
    campaign_id: str | None = None,
) -> list[dict[str, Any]]:
    specification = _CLASSIFIED_LEVELS.get(level)
    if specification is None:
        raise ValueError("Unknown classified snapshot level.")
    query = f"SELECT * FROM {specification['table']} WHERE snapshot_id = %s"
    parameters: tuple[Any, ...] = (snapshot_id,)
    if campaign_id is not None:
        query += " AND campaign_id = %s"
        parameters += (campaign_id,)
    order_column = specification["key"] or "id"
    query += f" ORDER BY `{order_column}` ASC, id ASC"
    with _snapshot_cursor() as (_, cursor):
        cursor.execute(query, parameters)
        rows = cursor.fetchall()
        for row in rows:
            for column in _JSON_COLUMNS.intersection(row):
                if isinstance(row[column], str):
                    row[column] = json.loads(row[column])
        return rows


def _get_classified_item(
    level: str,
    snapshot_id: int,
    item_key: str,
) -> dict[str, Any] | None:
    specification = _CLASSIFIED_LEVELS[level]
    key = specification["key"]
    if key is None:
        raise ValueError("Classified level does not support item lookup.")
    with _snapshot_cursor() as (_, cursor):
        cursor.execute(
            f"SELECT * FROM {specification['table']} "
            f"WHERE snapshot_id = %s AND `{key}` = %s",
            (snapshot_id, item_key),
        )
        return cursor.fetchone()


def _edit_classified_item(
    level: str,
    snapshot_id: int,
    item_key: str,
    updates: dict[str, Any],
) -> dict[str, Any] | None:
    specification = _CLASSIFIED_LEVELS[level]
    if not updates or not updates.keys() <= specification["editable"]:
        raise ValueError("Classified item updates contain no fields or an unknown column.")
    key = specification["key"]
    if key is None:
        raise ValueError("Classified level does not support item updates.")
    assignments = ", ".join(f"`{column}` = %s" for column in updates)
    with _snapshot_cursor() as (_, cursor):
        cursor.execute(
            f"UPDATE {specification['table']} SET {assignments} "
            f"WHERE snapshot_id = %s AND `{key}` = %s",
            [*updates.values(), snapshot_id, item_key],
        )
        if not cursor.rowcount:
            cursor.execute(
                f"SELECT id FROM {specification['table']} "
                f"WHERE snapshot_id = %s AND `{key}` = %s",
                (snapshot_id, item_key),
            )
            if cursor.fetchone() is None:
                return None
    return _get_classified_item(level, snapshot_id, item_key)


def _delete_classified_item(level: str, snapshot_id: int, item_key: str) -> bool:
    specification = _CLASSIFIED_LEVELS[level]
    key = specification["key"]
    if key is None:
        raise ValueError("Classified level does not support item deletion.")
    with _snapshot_cursor() as (_, cursor):
        cursor.execute(
            f"DELETE FROM {specification['table']} "
            f"WHERE snapshot_id = %s AND `{key}` = %s",
            (snapshot_id, item_key),
        )
        return cursor.rowcount > 0


def add_classified_campaign(snapshot_id: int, item: dict[str, Any]) -> bool:
    return _add_classified_item("campaigns", snapshot_id, item)


def add_classified_ad(snapshot_id: int, item: dict[str, Any]) -> bool:
    return _add_classified_item("ads", snapshot_id, item)


def _add_classified_item(level: str, snapshot_id: int, item: dict[str, Any]) -> bool:
    classified = {level: [item]}
    _validate_classified_rows(classified)
    with _snapshot_cursor() as (_, cursor):
        cursor.execute("SELECT account_id FROM sync_snapshots WHERE id = %s", (snapshot_id,))
        snapshot = cursor.fetchone()
        if snapshot is None:
            return False
        _insert_classified_rows(cursor, snapshot_id, str(snapshot["account_id"]), classified)
        return True


def get_classified_campaign(snapshot_id: int, campaign_id: str) -> dict[str, Any] | None:
    return _get_classified_item("campaigns", snapshot_id, campaign_id)


def get_classified_ad(snapshot_id: int, ad_id: str) -> dict[str, Any] | None:
    return _get_classified_item("ads", snapshot_id, ad_id)


def update_classified_campaign(
    snapshot_id: int,
    campaign_id: str,
    updates: dict[str, Any],
) -> dict[str, Any] | None:
    return _edit_classified_item("campaigns", snapshot_id, campaign_id, updates)


def update_classified_ad(
    snapshot_id: int,
    ad_id: str,
    updates: dict[str, Any],
) -> dict[str, Any] | None:
    return _edit_classified_item("ads", snapshot_id, ad_id, updates)


def delete_classified_campaign(snapshot_id: int, campaign_id: str) -> bool:
    return _delete_classified_item("campaigns", snapshot_id, campaign_id)


def delete_classified_ad(snapshot_id: int, ad_id: str) -> bool:
    return _delete_classified_item("ads", snapshot_id, ad_id)


def get_creative_summary(
    snapshot_id: int,
    campaign_id: str | None = None,
) -> list[dict[str, Any]]:
    ads = get_classified_rows("ads", snapshot_id, campaign_id)
    summary = []
    for creative_type in ("IMAGE", "VIDEO", "CAROUSEL"):
        matching = [ad for ad in ads if ad.get("creative_type") == creative_type]
        count = len(matching)
        spend = sum(float(ad.get("spend") or 0) for ad in matching)
        summary.append({
            "creative_type": creative_type,
            "spend": round(spend, 4),
            "clicks": sum(int(ad.get("clicks") or 0) for ad in matching),
            "impressions": sum(int(ad.get("impressions") or 0) for ad in matching),
            "avg_ctr": round(
                sum(float(ad.get("ctr") or 0) for ad in matching) / count, 4
            ) if count else 0.0,
            "avg_cpc": round(
                sum(float(ad.get("cpc") or 0) for ad in matching) / count, 4
            ) if count else 0.0,
            "avg_cpm": round(
                sum(float(ad.get("cpm") or 0) for ad in matching) / count, 4
            ) if count else 0.0,
            "conversions": round(
                sum(float(ad.get("conversions") or 0) for ad in matching), 4
            ),
            "roas": round(
                sum(
                    float(ad.get("spend") or 0) * float(ad.get("roas") or 0)
                    for ad in matching
                ) / spend,
                4,
            ) if spend else 0.0,
        })
    return summary


def compare_snapshots(old_snapshot_id: int, new_snapshot_id: int) -> dict[str, list[dict[str, Any]]]:
    return {
        "old": get_snapshot_items(old_snapshot_id),
        "new": get_snapshot_items(new_snapshot_id),
    }


def add_snapshot_item(snapshot_id: int, item: dict[str, Any]) -> int:
    _validate_item(item)
    with _snapshot_cursor() as (_, cursor):
        cursor.execute(
            "SELECT account_id FROM sync_snapshots WHERE id = %s",
            (snapshot_id,),
        )
        snapshot = cursor.fetchone()
        if snapshot is None:
            raise ValueError("Snapshot does not exist.")
        return _insert_item(cursor, snapshot_id, str(snapshot["account_id"]), item)


def get_snapshot_item(item_id: int) -> dict[str, Any] | None:
    with _snapshot_cursor() as (_, cursor):
        cursor.execute("SELECT * FROM ads_snapshot_items WHERE id = %s", (item_id,))
        return cursor.fetchone()


def update_snapshot_item(item_id: int, updates: dict[str, Any]) -> bool:
    if not updates or not updates.keys() <= _ITEM_COLUMN_SET:
        raise ValueError("Snapshot item updates contain no fields or an unknown column.")
    row = {**updates, "updated_at": _now_iso()}
    assignments = ", ".join(f"`{column}` = %s" for column in row)
    values = [*row.values(), item_id]
    with _snapshot_cursor() as (_, cursor):
        cursor.execute(
            f"UPDATE ads_snapshot_items SET {assignments} WHERE id = %s",
            values,
        )
        if cursor.rowcount:
            return True
        cursor.execute("SELECT id FROM ads_snapshot_items WHERE id = %s", (item_id,))
        return cursor.fetchone() is not None


def delete_snapshot_item(item_id: int) -> bool:
    with _snapshot_cursor() as (_, cursor):
        cursor.execute("DELETE FROM ads_snapshot_items WHERE id = %s", (item_id,))
        return cursor.rowcount > 0


def set_snapshot_item_note(item_id: int, user_note: str | None) -> bool:
    return update_snapshot_item(item_id, {"user_note": user_note})
