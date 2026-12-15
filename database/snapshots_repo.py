"""Persistence operations for historical Meta sync snapshots."""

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


def create_snapshot(
    account_id: str,
    items: list[dict[str, Any]],
    *,
    source: str = "manual",
    total_campaigns: int | None = None,
    total_spend: Decimal | int | float | str | None = None,
    notes: str | None = None,
) -> int:
    """Create one immutable sync batch and return its generated snapshot ID."""
    if not account_id:
        raise ValueError("Account ID is required.")
    if not isinstance(items, list):
        raise ValueError("Snapshot items must be a list.")
    for item in items:
        _validate_item(item)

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
                (account_id, synced_at, source, total_campaigns, total_spend, notes)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (account_id, _now_iso(), source, campaigns_count, spend_total, notes),
        )
        snapshot_id = int(cursor.lastrowid)
        for item in items:
            _insert_item(cursor, snapshot_id, account_id, item)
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


def get_snapshot_items(snapshot_id: int) -> list[dict[str, Any]]:
    with _snapshot_cursor() as (_, cursor):
        cursor.execute(
            "SELECT * FROM ads_snapshot_items WHERE snapshot_id = %s ORDER BY id ASC",
            (snapshot_id,),
        )
        return cursor.fetchall()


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
