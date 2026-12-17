"""Persistence operations for time-series Meta metric snapshots."""

import json
from datetime import datetime, timezone
from typing import Any

from database.database import run_query, run_transaction


ENVIRONMENTS = frozenset({"production", "sandbox", "demo"})
ENTITY_LEVELS = frozenset({"business", "account", "campaign", "adset", "ad"})
_SNAPSHOT_TABLE = "meta_metric_snapshots"
_SNAPSHOT_FIELDS = (
    "environment", "entity_level", "entity_id", "business_id", "ad_account_id",
    "currency", "bucket_label", "captured_at", "window_start", "window_stop",
    "spend", "impressions", "reach", "clicks", "link_clicks", "ctr", "cpc",
    "cpm", "frequency", "messaging_conversations", "purchases", "leads",
    "cost_per_result", "actions_json", "raw_json", "source",
)
_JSON_FIELDS = frozenset({"actions_json", "raw_json"})


def _validate_identity(environment: Any, entity_level: Any) -> tuple[str, str]:
    environment_value = str(environment)
    level_value = str(entity_level)
    if environment_value not in ENVIRONMENTS:
        raise ValueError("environment must be production, sandbox, or demo")
    if level_value not in ENTITY_LEVELS:
        raise ValueError("entity_level must be business, account, campaign, adset, or ad")
    return environment_value, level_value


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _json_value(value: Any) -> str | None:
    if value is None or isinstance(value, str):
        return value
    return json.dumps(value, separators=(",", ":"), default=str)


def _prepare_snapshot(snapshot: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(snapshot, dict):
        raise TypeError("Each metric snapshot must be a mapping.")
    if not snapshot.keys() <= set(_SNAPSHOT_FIELDS):
        raise ValueError("Metric snapshot contains an unknown field.")
    environment, entity_level = _validate_identity(
        snapshot.get("environment"),
        snapshot.get("entity_level"),
    )
    entity_id = snapshot.get("entity_id")
    bucket_label = snapshot.get("bucket_label")
    if entity_id is None or not str(entity_id).strip():
        raise ValueError("entity_id is required.")
    if bucket_label is None or not str(bucket_label).strip():
        raise ValueError("bucket_label is required.")

    row = {field: snapshot.get(field) for field in _SNAPSHOT_FIELDS}
    row["environment"] = environment
    row["entity_level"] = entity_level
    row["entity_id"] = str(entity_id).strip()
    row["bucket_label"] = str(bucket_label).strip()
    row["captured_at"] = row["captured_at"] or _now()
    row["source"] = str(row["source"] or "manual")
    for field in ("business_id", "ad_account_id", "currency"):
        if row[field] is not None:
            row[field] = str(row[field])
    for field in _JSON_FIELDS:
        row[field] = _json_value(row[field])
    return row


def _decode_snapshot(row: dict[str, Any]) -> dict[str, Any]:
    decoded = dict(row)
    for field in _JSON_FIELDS:
        value = decoded.get(field)
        if isinstance(value, str):
            decoded[field] = json.loads(value)
    return decoded


def insert_metric_snapshots_bulk(snapshots: list[dict[str, Any]]) -> int:
    """Insert snapshots in one transaction without coercing optional metrics."""
    if not isinstance(snapshots, list):
        raise TypeError("snapshots must be a list.")
    rows = [_prepare_snapshot(snapshot) for snapshot in snapshots]
    if not rows:
        return 0

    columns = ", ".join(f"`{field}`" for field in _SNAPSHOT_FIELDS)
    placeholders = ", ".join(["%s"] * len(_SNAPSHOT_FIELDS))

    def insert(cursor: Any) -> int:
        for row in rows:
            cursor.execute(
                f"INSERT INTO `{_SNAPSHOT_TABLE}` ({columns}) VALUES ({placeholders})",
                tuple(row[field] for field in _SNAPSHOT_FIELDS),
            )
        return len(rows)

    return run_transaction(insert)


def insert_metric_snapshot(snapshot: dict[str, Any]) -> int:
    """Insert one immutable metric snapshot and return the inserted row count."""
    return insert_metric_snapshots_bulk([snapshot])


def list_snapshots(
    environment: str,
    entity_level: str | None = None,
    entity_id: str | None = None,
    business_id: str | None = None,
    ad_account_id: str | None = None,
    bucket_label: str | None = None,
    since: datetime | str | None = None,
    until: datetime | str | None = None,
    limit: int = 200,
) -> list[dict[str, Any]]:
    environment_value, _ = _validate_identity(environment, "business")
    if entity_level is not None and entity_level not in ENTITY_LEVELS:
        raise ValueError("Unsupported entity_level.")
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise ValueError("limit must be a positive integer.")
    query = f"SELECT * FROM `{_SNAPSHOT_TABLE}` WHERE `environment` = %s"
    parameters: list[Any] = [environment_value]
    for column, value in (
        ("entity_level", entity_level),
        ("entity_id", entity_id),
        ("business_id", business_id),
        ("ad_account_id", ad_account_id),
        ("bucket_label", bucket_label),
    ):
        if value is not None:
            query += f" AND `{column}` = %s"
            parameters.append(value)
    if since is not None:
        query += " AND `captured_at` >= %s"
        parameters.append(since)
    if until is not None:
        query += " AND `captured_at` <= %s"
        parameters.append(until)
    query += " ORDER BY `captured_at` DESC, `id` DESC LIMIT %s"
    parameters.append(limit)
    return [_decode_snapshot(row) for row in run_query(query, parameters)]


def get_latest_snapshot_pair(
    environment: str,
    entity_level: str,
    entity_id: str,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    environment_value, level_value = _validate_identity(environment, entity_level)
    rows = run_query(
        f"""
        SELECT * FROM `{_SNAPSHOT_TABLE}`
        WHERE `environment` = %s AND `entity_level` = %s AND `entity_id` = %s
        ORDER BY `captured_at` DESC, `id` DESC
        LIMIT 2
        """,
        (environment_value, level_value, entity_id),
    )
    decoded = [_decode_snapshot(row) for row in rows]
    if not decoded:
        return None, None
    latest = decoded[0]
    previous = decoded[1] if len(decoded) > 1 else None
    return previous, latest


def delete_demo_snapshots() -> int:
    """Delete snapshots for the demo environment only."""
    return int(run_query(
        f"DELETE FROM `{_SNAPSHOT_TABLE}` WHERE `environment` = %s",
        ("demo",),
        fetch=False,
    ))
