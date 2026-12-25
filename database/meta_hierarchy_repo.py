"""Persistence operations for the isolated Meta hierarchy data layer."""

import json
import copy
from contextvars import ContextVar, Token
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any
from uuid import uuid4

from database.database import (
    fetch_all,
    insert_row,
    run_query,
    run_transaction,
    upsert_rows,
)


ENVIRONMENTS = frozenset({"production", "sandbox", "demo"})
ENTITY_LEVELS = frozenset({"account", "campaign", "adset", "ad"})
BREAKDOWN_GROUPS = frozenset({
    "demographics", "geo", "placement", "device", "hourly",
})
_ZERO_DECIMAL_CURRENCIES = frozenset({
    "BIF", "CLP", "DJF", "GNF", "ISK", "JPY", "KMF", "KRW", "PYG",
    "RWF", "UGX", "VND", "VUV", "XAF", "XOF", "XPF",
})
_THREE_DECIMAL_CURRENCIES = frozenset({"BHD", "IQD", "JOD", "KWD", "LYD", "OMR", "TND"})
_ACTIVE_EXTRACT_RUN_ID: ContextVar[str | None] = ContextVar(
    "meta_extract_run_id",
    default=None,
)
_TABLE_FIELDS: dict[str, tuple[str, ...]] = {
    "meta_businesses": (
        "owner_user_id", "extract_run_id", "environment", "business_id", "name", "status", "provider_id",
        "raw_json", "synced_at",
    ),
    "meta_ad_accounts": (
        "owner_user_id", "extract_run_id", "environment", "ad_account_id", "business_id", "name", "currency",
        "timezone_name", "account_status", "amount_spent", "balance",
        "raw_json", "synced_at",
    ),
    "meta_hierarchy_pages": (
        "owner_user_id", "extract_run_id", "environment", "page_id", "business_id", "name", "category",
        "fan_count", "followers_count", "raw_json", "synced_at",
    ),
    "meta_campaigns": (
        "owner_user_id", "extract_run_id", "environment", "campaign_id", "ad_account_id", "business_id", "name",
        "objective", "status", "effective_status", "daily_budget",
        "lifetime_budget", "buying_type", "raw_json", "synced_at",
    ),
    "meta_adsets": (
        "owner_user_id", "extract_run_id", "environment", "adset_id", "campaign_id", "ad_account_id",
        "business_id", "name", "status", "effective_status",
        "optimization_goal", "billing_event", "daily_budget", "lifetime_budget",
        "targeting_json", "raw_json", "synced_at",
    ),
    "meta_ads": (
        "owner_user_id", "extract_run_id", "environment", "ad_id", "adset_id", "campaign_id", "ad_account_id",
        "business_id", "creative_id", "name", "status", "effective_status",
        "creative_title", "creative_body", "call_to_action_type",
        "thumbnail_url", "raw_json", "synced_at",
    ),
    "meta_insights_daily": (
        "owner_user_id", "extract_run_id", "environment", "entity_level", "entity_id", "business_id",
        "ad_account_id", "date_start", "date_stop", "currency", "spend",
        "impressions", "reach", "clicks", "ctr", "cpc", "cpm",
        "actions_json", "action_values_json", "cost_per_action_json",
        "attribution_setting", "raw_json", "synced_at",
    ),
    "meta_insights_breakdowns": (
        "owner_user_id", "extract_run_id", "environment", "breakdown_group", "entity_level", "entity_id",
        "business_id", "ad_account_id", "date_start", "date_stop", "currency",
        "dimension_key", "dimensions_json", "spend", "impressions", "reach",
        "clicks", "ctr", "cpc", "cpm", "actions_json", "action_values_json",
        "messages", "purchases", "cost_per_result", "frequency",
        "cost_per_action_json", "attribution_setting", "raw_json", "synced_at",
    ),
    "meta_extracted_nodes": (
        "owner_user_id", "extract_run_id", "environment", "node_type", "node_id", "provider_id", "raw_json",
        "synced_at",
    ),
}
_IDENTIFIERS = {
    "meta_businesses": ("business_id",),
    "meta_ad_accounts": ("ad_account_id", "business_id"),
    "meta_hierarchy_pages": ("page_id", "business_id"),
    "meta_campaigns": ("campaign_id", "ad_account_id", "business_id"),
    "meta_adsets": ("adset_id", "campaign_id", "ad_account_id", "business_id"),
    "meta_ads": (
        "ad_id", "adset_id", "campaign_id", "ad_account_id", "business_id",
    ),
    "meta_insights_daily": (
        "entity_level", "entity_id", "business_id", "ad_account_id",
        "date_start", "date_stop",
    ),
    "meta_insights_breakdowns": (
        "breakdown_group", "entity_level", "entity_id", "business_id",
        "ad_account_id", "date_start", "date_stop", "dimension_key",
    ),
    "meta_extracted_nodes": ("node_type", "node_id"),
}

LOCAL_NODE_SPECS: dict[str, dict[str, str | None]] = {
    "business": {
        "table": "meta_businesses",
        "id_field": "business_id",
        "parent_type": None,
        "parent_field": None,
    },
    "ad_account": {
        "table": "meta_ad_accounts",
        "id_field": "ad_account_id",
        "parent_type": "business",
        "parent_field": "business_id",
    },
    "campaign": {
        "table": "meta_campaigns",
        "id_field": "campaign_id",
        "parent_type": "ad_account",
        "parent_field": "ad_account_id",
    },
    "adset": {
        "table": "meta_adsets",
        "id_field": "adset_id",
        "parent_type": "campaign",
        "parent_field": "campaign_id",
    },
    "ad": {
        "table": "meta_ads",
        "id_field": "ad_id",
        "parent_type": "adset",
        "parent_field": "adset_id",
    },
}
_LOCAL_NODE_FIELDS: dict[str, dict[str, str]] = {
    "business": {"name": "name", "status": "status"},
    "ad_account": {
        "name": "name",
        "currency": "currency",
        "status": "account_status",
    },
    "campaign": {
        "name": "name",
        "objective": "objective",
        "status": "status",
        "effective_status": "effective_status",
        "daily_budget": "daily_budget",
        "lifetime_budget": "lifetime_budget",
    },
    "adset": {
        "name": "name",
        "status": "status",
        "effective_status": "effective_status",
        "daily_budget": "daily_budget",
        "lifetime_budget": "lifetime_budget",
    },
    "ad": {
        "name": "name",
        "status": "status",
        "effective_status": "effective_status",
    },
}
_LOCAL_CHILDREN: dict[str, tuple[str, str]] = {
    "business": ("ad_account", "business_id"),
    "ad_account": ("campaign", "ad_account_id"),
    "campaign": ("adset", "campaign_id"),
    "adset": ("ad", "adset_id"),
}
_LOCAL_DELETE_ORDER = ("ad", "adset", "campaign", "ad_account", "business")


class MetaHierarchyNodeNotFoundError(LookupError):
    """Raised when a node or its parent is outside the requested workspace."""


def _local_spec(node_type: str) -> dict[str, str | None]:
    aliases = {
        "adaccount": "ad_account",
        "ad-account": "ad_account",
    }
    node_type = aliases.get(str(node_type).strip().lower(), str(node_type).strip().lower())
    try:
        return LOCAL_NODE_SPECS[node_type]
    except KeyError as error:
        raise ValueError("Unsupported local Meta hierarchy node type.") from error


def _normalize_local_node_type(node_type: str) -> str:
    spec = _local_spec(node_type)
    for normalized, candidate in LOCAL_NODE_SPECS.items():
        if candidate is spec:
            return normalized
    raise ValueError("Unsupported local Meta hierarchy node type.")


def _select_local_node(
    cursor: Any,
    node_type: str,
    node_id: str,
    environment: str,
    owner_user_id: int,
    *,
    lock: bool = False,
) -> dict[str, Any] | None:
    normalized_type = _normalize_local_node_type(node_type)
    spec = _local_spec(normalized_type)
    suffix = " FOR UPDATE" if lock else ""
    cursor.execute(
        f"SELECT * FROM `{spec['table']}` "
        f"WHERE `owner_user_id` = %s AND `environment` = %s "
        f"AND `{spec['id_field']}` = %s{suffix}",
        (owner_user_id, _validate_environment(environment), node_id),
    )
    row = cursor.fetchone()
    if row is None:
        cursor.execute(
            f"SELECT * FROM `{spec['table']}` "
            f"WHERE `owner_user_id` = %s AND `environment` = %s "
            f"AND `id` = %s{suffix}",
            (owner_user_id, _validate_environment(environment), node_id),
        )
        row = cursor.fetchone()
    if row is None:
        extracted = _select_extracted_node(
            cursor,
            normalized_type,
            node_id,
            environment,
            owner_user_id,
            lock=lock,
        )
        if extracted is not None:
            local = _extracted_local_row(normalized_type, extracted)
            external_id = str(local[str(spec["id_field"])])
            cursor.execute(
                f"SELECT * FROM `{spec['table']}` "
                f"WHERE `owner_user_id` = %s AND `environment` = %s "
                f"AND `{spec['id_field']}` = %s",
                (owner_user_id, _validate_environment(environment), external_id),
            )
            if cursor.fetchone() is None:
                _insert_local_row(cursor, normalized_type, local)
            cursor.execute(
                f"SELECT * FROM `{spec['table']}` "
                f"WHERE `owner_user_id` = %s AND `environment` = %s "
                f"AND `{spec['id_field']}` = %s{suffix}",
                (owner_user_id, _validate_environment(environment), external_id),
            )
            row = cursor.fetchone()
    if row is None:
        return None
    decoded = _decode_rows([dict(row)])
    return decoded[0]


def _select_local_children(
    cursor: Any,
    parent_type: str,
    parent_id: str,
    environment: str,
    owner_user_id: int,
    *,
    lock: bool = False,
) -> list[dict[str, Any]]:
    child_type, parent_field = _LOCAL_CHILDREN[parent_type]
    spec = _local_spec(child_type)
    suffix = " FOR UPDATE" if lock else ""
    cursor.execute(
        f"SELECT * FROM `{spec['table']}` "
        f"WHERE `owner_user_id` = %s AND `environment` = %s "
        f"AND `{parent_field}` = %s{suffix}",
        (owner_user_id, _validate_environment(environment), parent_id),
    )
    return _decode_rows([dict(row) for row in cursor.fetchall()])


def _decode_extracted_row(row: dict[str, Any]) -> dict[str, Any]:
    decoded = dict(row)
    raw = decoded.get("raw_json")
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError:
            raw = {}
    decoded["raw_json"] = raw if isinstance(raw, dict) else {}
    return decoded


def _select_extracted_node(
    cursor: Any,
    node_type: str,
    node_id: str,
    environment: str,
    owner_user_id: int,
    *,
    lock: bool = False,
) -> dict[str, Any] | None:
    normalized_type = _normalize_local_node_type(node_type)
    suffix = " FOR UPDATE" if lock else ""
    cursor.execute(
        "SELECT * FROM `meta_extracted_nodes` "
        "WHERE `owner_user_id` = %s AND `environment` = %s "
        "AND `node_type` = %s AND `node_id` = %s" + suffix,
        (owner_user_id, _validate_environment(environment), normalized_type, node_id),
    )
    row = cursor.fetchone()
    if row is None:
        cursor.execute(
            "SELECT * FROM `meta_extracted_nodes` "
            "WHERE `owner_user_id` = %s AND `environment` = %s "
            "AND `node_type` = %s" + suffix,
            (owner_user_id, _validate_environment(environment), normalized_type),
        )
        for candidate in cursor.fetchall():
            if str(candidate.get("id") or "") == str(node_id):
                row = candidate
                break
    return _decode_extracted_row(dict(row)) if row is not None else None


def _extracted_id(node_type: str, raw: dict[str, Any], row: dict[str, Any]) -> str:
    id_field = _local_spec(node_type)["id_field"]
    value = raw.get(str(id_field)) or row.get("node_id")
    if value is None:
        value = raw.get("id")
    return str(value).strip()


def _extracted_local_row(
    node_type: str,
    extracted: dict[str, Any],
) -> dict[str, Any]:
    raw = dict(extracted.get("raw_json") or {})
    owner_user_id = extracted.get("owner_user_id")
    environment = extracted.get("environment")
    node_id = _extracted_id(node_type, raw, extracted)
    spec = _local_spec(node_type)
    row: dict[str, Any] = {
        "owner_user_id": owner_user_id,
        "environment": environment,
        str(spec["id_field"]): node_id,
        "name": raw.get("name") or node_id,
        "status": raw.get("status") or raw.get("effective_status"),
        "raw_json": raw,
        "synced_at": extracted.get("synced_at") or _now(),
    }
    if node_type == "business":
        row.pop("status", None)
    if node_type == "ad_account":
        business = raw.get("business")
        row["business_id"] = (
            str(raw.get("business_id") or business.get("id"))
            if isinstance(business, dict)
            else str(raw.get("business_id") or "")
        )
        row["currency"] = raw.get("currency")
        row["account_status"] = raw.get("account_status") or raw.get("status")
    if node_type == "campaign":
        row["business_id"] = str(raw.get("business_id") or "")
        row["ad_account_id"] = str(raw.get("ad_account_id") or raw.get("account_id") or "")
        row["objective"] = raw.get("objective")
        row["effective_status"] = raw.get("effective_status")
        row["daily_budget"] = raw.get("daily_budget")
        row["lifetime_budget"] = raw.get("lifetime_budget")
    if node_type == "adset":
        row["business_id"] = str(raw.get("business_id") or "")
        row["ad_account_id"] = str(raw.get("ad_account_id") or raw.get("account_id") or "")
        row["campaign_id"] = str(raw.get("campaign_id") or "")
        row["effective_status"] = raw.get("effective_status")
        row["daily_budget"] = raw.get("daily_budget")
        row["lifetime_budget"] = raw.get("lifetime_budget")
    if node_type == "ad":
        row["business_id"] = str(raw.get("business_id") or "")
        row["ad_account_id"] = str(raw.get("ad_account_id") or raw.get("account_id") or "")
        row["campaign_id"] = str(raw.get("campaign_id") or "")
        row["adset_id"] = str(raw.get("adset_id") or "")
        row["effective_status"] = raw.get("effective_status")
    return row


def _extracted_parent_id(node_type: str, raw: dict[str, Any]) -> str | None:
    if node_type == "ad_account":
        business = raw.get("business")
        return str(raw.get("business_id") or (business.get("id") if isinstance(business, dict) else "") or "")
    if node_type == "campaign":
        return str(raw.get("ad_account_id") or raw.get("account_id") or "")
    if node_type == "adset":
        return str(raw.get("campaign_id") or "")
    if node_type == "ad":
        return str(raw.get("adset_id") or "")
    return None


def _select_extracted_children(
    cursor: Any,
    parent_type: str,
    parent_id: str,
    environment: str,
    owner_user_id: int,
) -> list[dict[str, Any]]:
    if parent_type not in _LOCAL_CHILDREN:
        return []
    child_type, _ = _LOCAL_CHILDREN[parent_type]
    cursor.execute(
        "SELECT * FROM `meta_extracted_nodes` "
        "WHERE `owner_user_id` = %s AND `environment` = %s "
        "AND `node_type` = %s",
        (owner_user_id, _validate_environment(environment), child_type),
    )
    children = []
    for candidate in cursor.fetchall():
        row = _decode_extracted_row(dict(candidate))
        raw = row["raw_json"]
        if _extracted_parent_id(child_type, raw) == str(parent_id):
            children.append(row)
    return children


def _materialize_extracted_subtree(
    cursor: Any,
    node_type: str,
    extracted: dict[str, Any],
    environment: str,
    owner_user_id: int,
) -> dict[str, Any]:
    local = _extracted_local_row(node_type, extracted)
    if _select_local_node(
        cursor,
        node_type,
        str(local[str(_local_spec(node_type)["id_field"])]),
        environment,
        owner_user_id,
    ) is None:
        _insert_local_row(cursor, node_type, local)
    local = _select_local_node(
        cursor,
        node_type,
        str(local[str(_local_spec(node_type)["id_field"])]),
        environment,
        owner_user_id,
    ) or local
    if node_type in _LOCAL_CHILDREN:
        parent_id = str(local[str(_local_spec(node_type)["id_field"])])
        for child in _select_extracted_children(
            cursor,
            node_type,
            parent_id,
            environment,
            owner_user_id,
        ):
            _materialize_extracted_subtree(
                cursor,
                _LOCAL_CHILDREN[node_type][0],
                child,
                environment,
                owner_user_id,
            )
    return local


def _validated_budget(value: Any, field: str) -> Decimal | None:
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError(f"{field} must be a non-negative decimal or null.")
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError) as error:
        raise ValueError(
            f"{field} must be a non-negative decimal or null."
        ) from error
    if (
        not amount.is_finite()
        or amount < 0
        or amount >= Decimal("1000000000000")
        or amount.scaleb(8) != amount.scaleb(8).to_integral_value()
    ):
        raise ValueError(f"{field} cannot be stored exactly as DECIMAL(20,8).")
    return amount


def _normalize_local_fields(
    node_type: str,
    fields: dict[str, Any],
    *,
    require_name: bool = False,
) -> dict[str, Any]:
    allowed = _LOCAL_NODE_FIELDS[node_type]
    if not fields.keys() <= allowed.keys():
        raise ValueError("One or more fields are not editable for this node type.")
    normalized: dict[str, Any] = {}
    for field, value in fields.items():
        if field in {"name", "currency"}:
            if value is None:
                raise ValueError(f"{field} cannot be null.")
            text = str(value).strip()
            if not text:
                raise ValueError(f"{field} cannot be empty.")
            maximum = 8 if field == "currency" else 255
            if len(text) > maximum:
                raise ValueError(f"{field} exceeds its maximum length.")
            normalized[allowed[field]] = text.upper() if field == "currency" else text
        elif field in {"daily_budget", "lifetime_budget"}:
            normalized[allowed[field]] = _validated_budget(value, field)
        else:
            if value is not None and len(str(value)) > 64:
                raise ValueError(f"{field} exceeds its maximum length.")
            normalized[allowed[field]] = value
    if require_name and not normalized.get("name"):
        raise ValueError("name is required.")
    if node_type == "ad_account" and require_name and not normalized.get("currency"):
        raise ValueError("currency is required for an ad_account.")
    return normalized


def _insert_local_row(
    cursor: Any,
    node_type: str,
    row: dict[str, Any],
) -> None:
    spec = _local_spec(node_type)
    columns = list(row)
    cursor.execute(
        f"INSERT INTO `{spec['table']}` "
        f"({', '.join(f'`{column}`' for column in columns)}) "
        f"VALUES ({', '.join(['%s'] * len(columns))})",
        tuple(
            json.dumps(row[column], separators=(",", ":"))
            if isinstance(row[column], (dict, list))
            else row[column]
            for column in columns
        ),
    )


def _new_local_row(
    node_type: str,
    owner_user_id: int,
    environment: str,
    fields: dict[str, Any],
    parent: dict[str, Any] | None,
) -> dict[str, Any]:
    spec = _local_spec(node_type)
    normalized = _normalize_local_fields(
        node_type,
        fields,
        require_name=True,
    )
    if node_type == "business":
        if parent is not None:
            raise ValueError("A business node cannot have a parent.")
    elif parent is None:
        raise MetaHierarchyNodeNotFoundError("A valid parent node is required.")
    row: dict[str, Any] = {
        "owner_user_id": owner_user_id,
        "environment": _validate_environment(environment),
        str(spec["id_field"]): f"local_{node_type}_{uuid4().hex[:8]}",
        **normalized,
        "raw_json": {"local_crud": True},
        "synced_at": _now(),
    }
    if parent is not None:
        row[str(spec["parent_field"])] = parent[str(_local_spec(str(spec["parent_type"]))["id_field"])]
        if node_type == "campaign":
            row["business_id"] = parent["business_id"]
        elif node_type == "adset":
            row["ad_account_id"] = parent["ad_account_id"]
            row["business_id"] = parent["business_id"]
        elif node_type == "ad":
            row["campaign_id"] = parent["campaign_id"]
            row["ad_account_id"] = parent["ad_account_id"]
            row["business_id"] = parent["business_id"]
    return row


def get_local_node(
    node_type: str,
    node_id: str,
    environment: str,
    owner_user_id: int,
) -> dict[str, Any] | None:
    normalized_type = _normalize_local_node_type(node_type)
    spec = _local_spec(normalized_type)
    environment = _validate_environment(environment)
    rows = fetch_all(
        str(spec["table"]),
        {
            "owner_user_id": owner_user_id,
            "environment": environment,
            str(spec["id_field"]): node_id,
        },
    )
    decoded = _decode_rows(rows)
    if decoded:
        return decoded[0]
    rows = fetch_all(
        str(spec["table"]),
        {
            "owner_user_id": owner_user_id,
            "environment": environment,
        },
    )
    for row in _decode_rows(rows):
        if str(row.get("id") or "") == str(node_id):
            return row
    environment = _validate_environment(environment)
    extracted_rows = fetch_all(
        "meta_extracted_nodes",
        {
            "owner_user_id": owner_user_id,
            "environment": environment,
            "node_type": normalized_type,
        },
    )
    for row in extracted_rows:
        extracted = _decode_extracted_row(dict(row))
        local = _extracted_local_row(normalized_type, extracted)
        external_id = str(local[str(_local_spec(normalized_type)["id_field"])])
        if external_id == str(node_id) or str(extracted.get("id") or "") == str(node_id):
            return local
    snapshot_match = _get_snapshot_node(
        owner_user_id,
        environment,
        normalized_type,
        node_id,
    )
    if snapshot_match is not None:
        return {
            "owner_user_id": owner_user_id,
            "environment": environment,
            str(spec["id_field"]): node_id,
            "name": snapshot_match.get("name"),
            "status": snapshot_match.get("status"),
        }
    return None


def node_exists_local(
    node_type: str,
    node_id: str,
    environment: str,
) -> bool:
    spec = _local_spec(node_type)
    environment = _validate_environment(environment)
    rows = fetch_all(
        str(spec["table"]),
        {"environment": environment},
    )
    for row in _decode_rows(rows):
        if str(row.get(spec["id_field"]) or "") == str(node_id):
            return True
        if str(row.get("id") or "") == str(node_id):
            return True
    extracted_rows = fetch_all(
        "meta_extracted_nodes",
        {"environment": environment, "node_type": node_type},
    )
    for row in extracted_rows:
        extracted = _decode_extracted_row(dict(row))
        local = _extracted_local_row(node_type, extracted)
        if str(local.get(spec["id_field"]) or "") == str(node_id):
            return True
        if str(extracted.get("id") or "") == str(node_id):
            return True
    for run in fetch_all("meta_extract_runs", {"environment": environment}):
        snapshot = run.get("snapshot_json")
        if isinstance(snapshot, str):
            try:
                snapshot = json.loads(snapshot)
            except (TypeError, ValueError):
                continue
        if isinstance(snapshot, dict) and _snapshot_contains_node(snapshot, node_type, node_id):
            return True
    return False


def create_local_node(
    node_type: str,
    environment: str,
    owner_user_id: int,
    parent_id: str | None,
    fields: dict[str, Any],
) -> dict[str, Any]:
    spec = _local_spec(node_type)

    def operation(cursor: Any) -> dict[str, Any]:
        parent = None
        if spec["parent_type"] is None:
            if parent_id is not None:
                raise ValueError("A business node cannot have a parent.")
        else:
            if not parent_id:
                raise ValueError("parent_id is required for this node type.")
            parent_spec = _local_spec(str(spec["parent_type"]))
            parent = _select_local_node(
                cursor,
                str(spec["parent_type"]),
                parent_id,
                environment,
                owner_user_id,
                lock=True,
            )
            if parent is None:
                raise MetaHierarchyNodeNotFoundError(
                    "The parent node was not found in this workspace."
                )
            if parent_spec["id_field"] is None:
                raise ValueError("The parent type is not valid.")
        row = _new_local_row(
            node_type,
            owner_user_id,
            environment,
            fields,
            parent,
        )
        _insert_local_row(cursor, node_type, row)
        return row

    return run_transaction(operation)


def update_local_node(
    node_type: str,
    node_id: str,
    environment: str,
    owner_user_id: int,
    fields: dict[str, Any],
) -> dict[str, Any] | None:
    node_type = _normalize_local_node_type(node_type)
    def operation(cursor: Any) -> dict[str, Any] | None:
        snapshot_match = _get_snapshot_node(
            owner_user_id,
            environment,
            node_type,
            node_id,
            lock=True,
            cursor=cursor,
        )
        extracted = _select_extracted_node(
            cursor,
            node_type,
            node_id,
            environment,
            owner_user_id,
            lock=True,
        )
        if extracted is not None:
            _materialize_extracted_subtree(
                cursor,
                node_type,
                extracted,
                environment,
                owner_user_id,
            )
        current = _select_local_node(
            cursor,
            node_type,
            node_id,
            environment,
            owner_user_id,
            lock=True,
        )
        if current is None:
            if snapshot_match is None:
                return None
            changes = _normalize_local_fields(node_type, fields)
            if not changes:
                raise ValueError("At least one editable field is required.")
            snapshot_match["node"].update({
                field: value
                for field, value in changes.items()
                if field != "synced_at"
            })
            cursor.execute(
                "UPDATE `meta_extract_runs` SET `snapshot_json` = %s "
                "WHERE `id` = %s AND `owner_user_id` = %s",
                (
                    json.dumps(snapshot_match["snapshot"], separators=(",", ":"), default=str),
                    snapshot_match["run_id"],
                    owner_user_id,
                ),
            )
            return snapshot_match["node"]
        changes = _normalize_local_fields(node_type, fields)
        if not changes:
            raise ValueError("At least one editable field is required.")
        changes["synced_at"] = _now()
        spec = _local_spec(node_type)
        external_id = str(current[str(spec["id_field"])])
        assignments = ", ".join(f"`{field}` = %s" for field in changes)
        cursor.execute(
            f"UPDATE `{spec['table']}` SET {assignments} "
            f"WHERE `owner_user_id` = %s AND `environment` = %s "
            f"AND `{spec['id_field']}` = %s",
            (
                *(
                    json.dumps(value, separators=(",", ":"))
                    if isinstance(value, (dict, list))
                    else value
                    for value in changes.values()
                ),
                owner_user_id,
                _validate_environment(environment),
                external_id,
            ),
        )
        return _select_local_node(
            cursor,
            node_type,
            external_id,
            environment,
            owner_user_id,
        )

    updated = run_transaction(operation)
    if updated is not None:
        _mirror_normalized_node_to_extracted(
            node_type,
            updated,
            environment,
            owner_user_id,
        )
    return updated


def _copyable_fields(node_type: str, source: dict[str, Any]) -> dict[str, Any]:
    fields: dict[str, Any] = {}
    for api_field, db_field in _LOCAL_NODE_FIELDS[node_type].items():
        if db_field in source:
            fields[api_field] = source[db_field]
    return fields


def _mirror_normalized_node_to_extracted(
    node_type: str,
    local: dict[str, Any],
    environment: str,
    owner_user_id: int,
    *,
    create: bool = False,
) -> None:
    spec = _local_spec(node_type)
    external_id = str(local[str(spec["id_field"])])
    existing_rows = fetch_all(
        "meta_extracted_nodes",
        {
            "owner_user_id": owner_user_id,
            "environment": environment,
            "node_type": node_type,
            "node_id": external_id,
        },
    )
    existing = _decode_extracted_row(dict(existing_rows[0])) if existing_rows else {}
    if not existing_rows and not create:
        return
    raw = dict(existing.get("raw_json") or {})
    raw.update({
        "id": external_id,
        str(spec["id_field"]): external_id,
        "name": local.get("name"),
    })
    if "status" in local:
        raw["status"] = local["status"]
    if "account_status" in local:
        raw["account_status"] = local["account_status"]
    if "effective_status" in local:
        raw["effective_status"] = local["effective_status"]
    for field in (
        "currency", "objective", "daily_budget", "lifetime_budget",
        "business_id", "ad_account_id", "campaign_id", "adset_id",
    ):
        if field in local:
            raw[field] = local[field]
    upsert_extracted_node({
        "owner_user_id": owner_user_id,
        "environment": environment,
        "node_type": node_type,
        "node_id": external_id,
        "provider_id": existing.get("provider_id"),
        "raw_json": raw,
        "synced_at": _now(),
        **(
            {"extract_run_id": existing["extract_run_id"]}
            if existing.get("extract_run_id") else {}
        ),
    })


def _mirror_normalized_subtree_to_extracted(
    node_type: str,
    local: dict[str, Any],
    environment: str,
    owner_user_id: int,
) -> None:
    _mirror_normalized_node_to_extracted(
        node_type,
        local,
        environment,
        owner_user_id,
        create=True,
    )
    if node_type not in _LOCAL_CHILDREN:
        return
    child_type, parent_field = _LOCAL_CHILDREN[node_type]
    child_spec = _local_spec(child_type)
    parent_id = str(local[str(_local_spec(node_type)["id_field"])])
    children = fetch_all(
        str(child_spec["table"]),
        {
            "owner_user_id": owner_user_id,
            "environment": environment,
            parent_field: parent_id,
        },
    )
    for child in _decode_rows(children):
        _mirror_normalized_subtree_to_extracted(
            child_type,
            child,
            environment,
            owner_user_id,
        )


def _clone_subtree(
    cursor: Any,
    node_type: str,
    source: dict[str, Any],
    new_parent: dict[str, Any] | None,
    environment: str,
    owner_user_id: int,
    counts: dict[str, int],
) -> dict[str, Any]:
    fields = _copyable_fields(node_type, source)
    original_name = fields.get("name") or node_type.replace("_", " ").title()
    fields["name"] = f"{original_name} (Copy)"
    if "status" in _LOCAL_NODE_FIELDS[node_type]:
        fields["status"] = "PAUSED"
    cloned = _new_local_row(
        node_type,
        owner_user_id,
        environment,
        fields,
        new_parent,
    )
    _insert_local_row(cursor, node_type, cloned)
    counts[node_type] += 1
    child_definition = _LOCAL_CHILDREN.get(node_type)
    if child_definition is None:
        return cloned
    child_type, _ = child_definition
    for child in _select_local_children(
        cursor,
        node_type,
        str(source[str(_local_spec(node_type)["id_field"])]),
        environment,
        owner_user_id,
        lock=True,
    ):
        _clone_subtree(
            cursor,
            child_type,
            child,
            cloned,
            environment,
            owner_user_id,
            counts,
        )
    return cloned


def duplicate_local_node(
    node_type: str,
    node_id: str,
    environment: str,
    owner_user_id: int,
    include_children: bool = True,
) -> tuple[dict[str, Any] | None, dict[str, int]]:
    node_type = _normalize_local_node_type(node_type)
    def operation(cursor: Any) -> tuple[dict[str, Any] | None, dict[str, int]]:
        snapshot_match = _get_snapshot_node(
            owner_user_id,
            environment,
            node_type,
            node_id,
            lock=True,
            cursor=cursor,
        )
        extracted = _select_extracted_node(
            cursor,
            node_type,
            node_id,
            environment,
            owner_user_id,
            lock=True,
        )
        if extracted is not None:
            _materialize_extracted_subtree(
                cursor,
                node_type,
                extracted,
                environment,
                owner_user_id,
            )
        source = _select_local_node(
            cursor,
            node_type,
            node_id,
            environment,
            owner_user_id,
            lock=True,
        )
        counts = {key: 0 for key in LOCAL_NODE_SPECS}
        if source is None:
            if snapshot_match is None:
                return None, counts
            source_node = snapshot_match["node"]
            cloned_node = copy.deepcopy(source_node)
            id_field = str(_local_spec(node_type)["id_field"])
            old_id = str(cloned_node.get(id_field) or cloned_node.get("id") or node_id)
            new_id = f"local_{old_id}_{str(uuid4())[:8]}"
            cloned_node[id_field] = new_id
            cloned_node["id"] = new_id
            cloned_node["name"] = f"{cloned_node.get('name') or node_type} (Copy)"
            if "status" in _LOCAL_NODE_FIELDS[node_type]:
                cloned_node["status"] = "PAUSED"
            parent_list = snapshot_match["parent_list"]
            parent_list.append(cloned_node)
            counts[node_type] = 1
            if include_children:
                _duplicate_snapshot_children(cloned_node, node_type, counts)
            cursor.execute(
                "UPDATE `meta_extract_runs` SET `snapshot_json` = %s "
                "WHERE `id` = %s AND `owner_user_id` = %s",
                (
                    json.dumps(snapshot_match["snapshot"], separators=(",", ":"), default=str),
                    snapshot_match["run_id"],
                    owner_user_id,
                ),
            )
            return cloned_node, counts
        parent_type = _local_spec(node_type)["parent_type"]
        parent = None
        if parent_type is not None:
            parent_id = source.get(str(_local_spec(node_type)["parent_field"]))
            parent = _select_local_node(
                cursor,
                str(parent_type),
                str(parent_id),
                environment,
                owner_user_id,
                lock=True,
            )
            if parent is None:
                raise MetaHierarchyNodeNotFoundError(
                    "The parent node was not found in this workspace."
                )
        if include_children:
            cloned = _clone_subtree(
                cursor,
                node_type,
                source,
                parent,
                environment,
                owner_user_id,
                counts,
            )
        else:
            fields = _copyable_fields(node_type, source)
            fields["name"] = f"{fields.get('name') or node_type} (Copy)"
            if "status" in _LOCAL_NODE_FIELDS[node_type]:
                fields["status"] = "PAUSED"
            cloned = _new_local_row(
                node_type,
                owner_user_id,
                environment,
                fields,
                parent,
            )
            _insert_local_row(cursor, node_type, cloned)
            counts[node_type] = 1
        return cloned, counts

    result = run_transaction(operation)
    cloned, counts = result
    extracted_source = [
        row for row in fetch_all(
            "meta_extracted_nodes",
            {
                "owner_user_id": owner_user_id,
                "environment": environment,
                "node_type": node_type,
            },
        )
        if str(row.get("node_id") or "") == str(node_id)
        or str(row.get("id") or "") == str(node_id)
    ]
    if cloned is not None and extracted_source:
        _mirror_normalized_subtree_to_extracted(
            node_type,
            cloned,
            environment,
            owner_user_id,
        )
    return cloned, counts


def delete_local_node(
    node_type: str,
    node_id: str,
    environment: str,
    owner_user_id: int,
) -> dict[str, int] | None:
    node_type = _normalize_local_node_type(node_type)

    def operation(cursor: Any) -> dict[str, int] | None:
        snapshot_match = _get_snapshot_node(
            owner_user_id,
            environment,
            node_type,
            node_id,
            lock=True,
            cursor=cursor,
        )
        extracted_root = _select_extracted_node(
            cursor,
            node_type,
            node_id,
            environment,
            owner_user_id,
            lock=True,
        )
        if extracted_root is not None:
            _materialize_extracted_subtree(
                cursor,
                node_type,
                extracted_root,
                environment,
                owner_user_id,
            )
        root = _select_local_node(
            cursor,
            node_type,
            node_id,
            environment,
            owner_user_id,
            lock=True,
        )
        if root is None and extracted_root is None:
            if snapshot_match is None:
                return None
            counts = {key: 0 for key in LOCAL_NODE_SPECS}
            counts[node_type] = 1
            _count_snapshot_subtree(snapshot_match["node"], node_type, counts)
            parent_list = snapshot_match["parent_list"]
            parent_list[:] = [
                item for item in parent_list
                if item is not snapshot_match["node"]
            ]
            cursor.execute(
                "UPDATE `meta_extract_runs` SET `snapshot_json` = %s "
                "WHERE `id` = %s AND `owner_user_id` = %s",
                (
                    json.dumps(snapshot_match["snapshot"], separators=(",", ":"), default=str),
                    snapshot_match["run_id"],
                    owner_user_id,
                ),
            )
            return counts
        selected: dict[str, list[dict[str, Any]]] = {
            key: [] for key in LOCAL_NODE_SPECS
        }
        selected_extracted: dict[str, list[dict[str, Any]]] = {
            key: [] for key in LOCAL_NODE_SPECS
        }
        if extracted_root is not None:
            def collect_extracted(current_type: str, current: dict[str, Any]) -> None:
                selected_extracted[current_type].append(current)
                if current_type not in _LOCAL_CHILDREN:
                    return
                current_id = str(
                    current["node_id"]
                    if current.get("node_id") is not None
                    else _extracted_id(
                        current_type,
                        _decode_extracted_row(dict(current)).get("raw_json", {}),
                        current,
                    )
                )
                for child in _select_extracted_children(
                    cursor,
                    current_type,
                    current_id,
                    environment,
                    owner_user_id,
                ):
                    collect_extracted(_LOCAL_CHILDREN[current_type][0], child)
            collect_extracted(node_type, extracted_root)

        def collect(current_type: str, current: dict[str, Any]) -> None:
            selected[current_type].append(current)
            if current_type not in _LOCAL_CHILDREN:
                return
            current_id = str(current[str(_local_spec(current_type)["id_field"])])
            for child in _select_local_children(
                cursor,
                current_type,
                current_id,
                environment,
                owner_user_id,
                lock=True,
            ):
                collect(_LOCAL_CHILDREN[current_type][0], child)

        if root is not None:
            collect(node_type, root)
        counts = {key: 0 for key in LOCAL_NODE_SPECS}
        for current_type in _LOCAL_DELETE_ORDER:
            rows = selected[current_type]
            if not rows:
                continue
            spec = _local_spec(current_type)
            ids = [
                row[str(spec["id_field"])]
                for row in rows
            ]
            placeholders = ", ".join(["%s"] * len(ids))
            cursor.execute(
                f"DELETE FROM `{spec['table']}` "
                f"WHERE `owner_user_id` = %s AND `environment` = %s "
                f"AND `{spec['id_field']}` IN ({placeholders})",
                (owner_user_id, _validate_environment(environment), *ids),
            )
            counts[current_type] = int(cursor.rowcount)
        for current_type in _LOCAL_DELETE_ORDER:
            rows = selected_extracted[current_type]
            if not rows:
                continue
            ids: set[str] = set()
            for row in rows:
                decoded = _decode_extracted_row(dict(row))
                ids.add(str(row.get("node_id") or "").strip())
                ids.add(str(row.get("id") or "").strip())
                ids.add(_extracted_id(
                    current_type,
                    decoded["raw_json"],
                    decoded,
                ))
            ids.discard("")
            placeholders = ", ".join(["%s"] * len(ids))
            cursor.execute(
                "DELETE FROM `meta_extracted_nodes` "
                "WHERE `owner_user_id` = %s AND `environment` = %s "
                "AND `node_type` = %s AND `node_id` IN (" + placeholders + ")",
                (owner_user_id, _validate_environment(environment), current_type, *sorted(ids)),
            )
        for current_type in LOCAL_NODE_SPECS:
            logical_ids: set[str] = set()
            for row in selected_extracted[current_type]:
                decoded = _decode_extracted_row(dict(row))
                logical_ids.add(_extracted_id(
                    current_type,
                    decoded["raw_json"],
                    decoded,
                ))
            for row in selected[current_type]:
                spec = _local_spec(current_type)
                logical_ids.add(str(row[str(spec["id_field"])]))
            counts[current_type] = len(logical_ids)
        return counts

    return run_transaction(operation)
def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _validate_environment(environment: Any) -> str:
    value = str(environment)
    if value not in ENVIRONMENTS:
        raise ValueError("environment must be production, sandbox, or demo")
    return value


def minor_to_major(value: Any, currency: Any) -> int | float | None:
    """Convert Meta's minor-unit money values using the ISO currency exponent."""
    if value is None or isinstance(value, bool) or currency is None:
        return None
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    code = str(currency).strip().upper()
    exponent = (
        0 if code in _ZERO_DECIMAL_CURRENCIES
        else 3 if code in _THREE_DECIMAL_CURRENCIES
        else 2
    )
    converted = amount / (Decimal(10) ** exponent)
    if converted == converted.to_integral_value():
        return int(converted)
    return float(converted)


def _upsert(table: str, values: dict[str, Any] | list[dict[str, Any]]) -> int:
    records = [values] if isinstance(values, dict) else values
    fields = _TABLE_FIELDS[table]
    required = _IDENTIFIERS[table]
    synced_at = _now()
    rows = []
    for source in records:
        if not isinstance(source, dict):
            raise TypeError("Each Meta hierarchy row must be a mapping.")
        row = {
            field: source.get(field)
            for field in fields
            if field != "owner_user_id" or "owner_user_id" in source
        }
        row["extract_run_id"] = (
            source.get("extract_run_id") or _ACTIVE_EXTRACT_RUN_ID.get()
        )
        row["environment"] = _validate_environment(source.get("environment"))
        for field in required:
            value = source.get(field)
            if value is None or str(value).strip() == "":
                raise ValueError(f"{field} is required for {table}.")
            row[field] = str(value).strip() if field.endswith("_id") else value
        if table == "meta_insights_daily" and row["entity_level"] not in ENTITY_LEVELS:
            raise ValueError("entity_level must be account, campaign, adset, or ad")
        if table == "meta_insights_breakdowns":
            if row["entity_level"] not in ENTITY_LEVELS:
                raise ValueError("entity_level must be account, campaign, adset, or ad")
            if row["breakdown_group"] not in BREAKDOWN_GROUPS:
                raise ValueError("Unsupported Meta Insights breakdown group.")
            for field in (
                "spend", "ctr", "cpc", "cpm", "messages", "purchases",
                "cost_per_result", "frequency",
            ):
                value = source.get(field)
                if value is not None:
                    if isinstance(value, bool):
                        raise ValueError(f"{field} must be a decimal or null.")
                    try:
                        decimal_value = Decimal(str(value))
                    except (InvalidOperation, ValueError) as error:
                        raise ValueError(f"{field} must be a decimal or null.") from error
                    if not decimal_value.is_finite():
                        raise ValueError(f"{field} must be a finite decimal or null.")
                    scaled_value = decimal_value.scaleb(8)
                    if (
                        decimal_value.copy_abs() >= Decimal("1000000000000")
                        or scaled_value != scaled_value.to_integral_value()
                    ):
                        raise ValueError(
                            f"{field} cannot be stored exactly as DECIMAL(20,8)."
                        )
                    row[field] = decimal_value
            for field in ("impressions", "reach", "clicks"):
                value = source.get(field)
                if value is not None:
                    if isinstance(value, bool):
                        raise ValueError(f"{field} must be an integer or null.")
                    try:
                        exact = Decimal(str(value))
                    except (InvalidOperation, ValueError) as error:
                        raise ValueError(f"{field} must be an integer or null.") from error
                    if not exact.is_finite() or exact != exact.to_integral_value():
                        raise ValueError(f"{field} must be an integer or null.")
                    if exact < -(2 ** 63) or exact > (2 ** 63) - 1:
                        raise ValueError(f"{field} exceeds the BIGINT range.")
                    row[field] = int(exact)
            if len(str(row["dimension_key"])) > 191:
                raise ValueError("dimension_key exceeds the maximum length of 191.")
        if row["raw_json"] is None:
            row["raw_json"] = source
        if row["synced_at"] is None:
            row["synced_at"] = synced_at
        rows.append(row)
    return upsert_rows(table, rows)


def upsert_businesses(rows: dict[str, Any] | list[dict[str, Any]]) -> int:
    return _upsert("meta_businesses", rows)


def upsert_ad_accounts(rows: dict[str, Any] | list[dict[str, Any]]) -> int:
    return _upsert("meta_ad_accounts", rows)


def upsert_pages(rows: dict[str, Any] | list[dict[str, Any]]) -> int:
    return _upsert("meta_hierarchy_pages", rows)


def upsert_campaigns(rows: dict[str, Any] | list[dict[str, Any]]) -> int:
    return _upsert("meta_campaigns", rows)


def upsert_adsets(rows: dict[str, Any] | list[dict[str, Any]]) -> int:
    return _upsert("meta_adsets", rows)


def upsert_ads(rows: dict[str, Any] | list[dict[str, Any]]) -> int:
    return _upsert("meta_ads", rows)


def upsert_insights(rows: dict[str, Any] | list[dict[str, Any]]) -> int:
    return _upsert("meta_insights_daily", rows)


def upsert_insight(row: dict[str, Any]) -> int:
    return _upsert("meta_insights_daily", row)


def upsert_insight_breakdown(
    rows: dict[str, Any] | list[dict[str, Any]],
) -> int:
    return _upsert("meta_insights_breakdowns", rows)


def upsert_extracted_node(row: dict[str, Any]) -> int:
    return _upsert("meta_extracted_nodes", row)


def begin_extract_run_context(extract_run_id: str) -> Token[str | None]:
    return _ACTIVE_EXTRACT_RUN_ID.set(extract_run_id)


def end_extract_run_context(token: Token[str | None]) -> None:
    _ACTIVE_EXTRACT_RUN_ID.reset(token)


def create_extract_run(
    owner_user_id: int,
    environment: str,
    provider_id: int | None,
    node_type: str,
    target_id: str | None,
    label: str | None = None,
) -> str:
    extract_run_id = str(uuid4())
    insert_row("meta_extract_runs", {
        "id": extract_run_id,
        "owner_user_id": owner_user_id,
        "environment": _validate_environment(environment),
        "provider_id": provider_id,
        "node_type": node_type,
        "target_id": target_id,
        "label": label,
        "status": "in_progress",
        "summary_counts_json": {},
        "started_at": _now(),
        "finished_at": None,
    })
    return extract_run_id


def finish_extract_run(
    extract_run_id: str,
    owner_user_id: int,
    status: str,
    summary_counts: dict[str, Any],
    snapshot: dict[str, Any] | None = None,
) -> None:
    run_query(
        """
        UPDATE `meta_extract_runs`
        SET `status` = %s, `summary_counts_json` = %s,
            `snapshot_json` = %s, `finished_at` = %s
        WHERE `id` = %s AND `owner_user_id` = %s
        """,
        (
            status,
            json.dumps(summary_counts, separators=(",", ":")),
            json.dumps(snapshot, separators=(",", ":"), default=str)
            if snapshot is not None else None,
            _now(),
            extract_run_id,
            owner_user_id,
        ),
        fetch=False,
    )


def get_extract_run(
    extract_run_id: str,
    owner_user_id: int,
) -> dict[str, Any] | None:
    rows = run_query(
        """
        SELECT * FROM `meta_extract_runs`
        WHERE `id` = %s AND `owner_user_id` = %s
        LIMIT 1
        """,
        (extract_run_id, owner_user_id),
    )
    if not rows:
        return None
    row = dict(rows[0])
    for field in ("summary_counts_json", "snapshot_json"):
        value = row.get(field)
        if isinstance(value, str):
            row[field] = json.loads(value)
    return row


def list_extract_runs(
    owner_user_id: int,
    environment: str | None = None,
) -> list[dict[str, Any]]:
    query = """
        SELECT `id`, `owner_user_id`, `environment`, `provider_id`, `node_type`, `target_id`,
               `label`,
               `status`, `summary_counts_json`, `started_at`, `finished_at`,
               `is_local_copy`, `source_run_id`
        FROM `meta_extract_runs`
        WHERE `owner_user_id` = %s
    """
    parameters: list[Any] = [owner_user_id]
    if environment is not None:
        query += " AND `environment` = %s"
        parameters.append(_validate_environment(environment))
    query += " ORDER BY `started_at` DESC, `id` DESC"
    rows = run_query(query, parameters)
    labels = {
        "profile": "Profile",
        "business": "Business",
        "ad_account": "Ad Account",
        "page": "Page",
        "campaign": "Campaign",
        "adset": "Ad Set",
        "ad": "Ad",
        "creative": "Creative",
        "breakdowns": "Breakdowns",
    }
    result = []
    for source in rows:
        row = dict(source)
        started = row.get("started_at")
        if isinstance(started, datetime):
            timestamp = started.strftime("%Y-%m-%d · %H:%M")
        else:
            timestamp = str(started or "")
        if not row.get("label"):
            row["label"] = (
                f"{timestamp} — "
                f"{labels.get(str(row.get('node_type')), str(row.get('node_type')))} "
                f"({row.get('status')})"
                f"{' (Local Copy)' if row.get('is_local_copy') else ''}"
            )
        value = row.get("summary_counts_json")
        if isinstance(value, str):
            row["summary_counts_json"] = json.loads(value)
        result.append(row)
    return result


def duplicate_extract_run(
    extract_run_id: str,
    owner_user_id: int,
    label: str | None = None,
) -> dict[str, Any] | None:
    def operation(cursor: Any) -> dict[str, Any] | None:
        cursor.execute(
            """
            SELECT `id`, `owner_user_id`, `environment`, `provider_id`,
                   `node_type`, `target_id`, `label`, `status`, `summary_counts_json`,
                   `snapshot_json`, `started_at`, `finished_at`
            FROM `meta_extract_runs`
            WHERE `id` = %s AND `owner_user_id` = %s
            LIMIT 1 FOR UPDATE
            """,
            (extract_run_id, owner_user_id),
        )
        source = cursor.fetchone()
        if source is None:
            return None
        source = dict(source)
        snapshot = source.get("snapshot_json")
        counts = source.get("summary_counts_json")
        if isinstance(snapshot, str):
            snapshot = json.loads(snapshot)
        if isinstance(counts, str):
            counts = json.loads(counts)
        duplicate_id = str(uuid4())
        now = _now()
        duplicate_label = label or (
            f"{source.get('label') or source.get('target_id') or source['node_type']} "
            f"· Local Copy · "
            f"{now.replace(tzinfo=timezone.utc).astimezone().strftime('%d %b %H:%M')}"
        )
        cursor.execute(
            """
            INSERT INTO `meta_extract_runs` (
                `id`, `owner_user_id`, `environment`, `provider_id`, `node_type`,
                `target_id`, `status`, `summary_counts_json`, `snapshot_json`,
                `is_local_copy`, `source_run_id`, `started_at`, `finished_at`, `label`
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 1, %s, %s, %s, %s)
            """,
            (
                duplicate_id,
                owner_user_id,
                source["environment"],
                source.get("provider_id"),
                source["node_type"],
                source.get("target_id"),
                source["status"],
                json.dumps(counts, separators=(",", ":"), default=str),
                json.dumps(snapshot, separators=(",", ":"), default=str),
                extract_run_id,
                now,
                now,
                duplicate_label,
            ),
        )
        return {
            **source,
            "id": duplicate_id,
            "owner_user_id": owner_user_id,
            "snapshot_json": snapshot,
            "summary_counts_json": counts,
            "is_local_copy": 1,
            "source_run_id": extract_run_id,
            "label": duplicate_label,
            "started_at": now,
            "finished_at": now,
        }

    return run_transaction(operation)


def rename_extract_run(
    extract_run_id: str,
    owner_user_id: int,
    label: str,
) -> dict[str, Any] | None:
    def operation(cursor: Any) -> dict[str, Any] | None:
        cursor.execute(
            """
            SELECT `id`, `owner_user_id`, `label`, `is_local_copy`
            FROM `meta_extract_runs`
            WHERE `id` = %s AND `owner_user_id` = %s
            LIMIT 1 FOR UPDATE
            """,
            (extract_run_id, owner_user_id),
        )
        row = cursor.fetchone()
        if row is None:
            return None
        cursor.execute(
            """
            UPDATE `meta_extract_runs`
            SET `label` = %s
            WHERE `id` = %s AND `owner_user_id` = %s
            """,
            (label, extract_run_id, owner_user_id),
        )
        return {**dict(row), "label": label}

    return run_transaction(operation)


def delete_extract_run(
    extract_run_id: str,
    owner_user_id: int,
    *,
    allow_real_snapshot: bool = False,
) -> bool | None:
    def operation(cursor: Any) -> bool | None:
        cursor.execute(
            """
            SELECT `is_local_copy` FROM `meta_extract_runs`
            WHERE `id` = %s AND `owner_user_id` = %s
            LIMIT 1 FOR UPDATE
            """,
            (extract_run_id, owner_user_id),
        )
        row = cursor.fetchone()
        if row is None:
            return None
        if not row.get("is_local_copy") and not allow_real_snapshot:
            return False
        cursor.execute(
            """
            DELETE FROM `meta_extract_runs`
            WHERE `id` = %s AND `owner_user_id` = %s
            """,
            (extract_run_id, owner_user_id),
        )
        return True

    return run_transaction(operation)


def update_extract_run_metrics(
    extract_run_id: str,
    owner_user_id: int,
    entity_level: str,
    entity_id: str,
    metrics: dict[str, Any],
) -> dict[str, Any] | None:
    def operation(cursor: Any) -> dict[str, Any] | None:
        cursor.execute(
            """
            SELECT `environment`, `snapshot_json`, `is_local_copy`
            FROM `meta_extract_runs`
            WHERE `id` = %s AND `owner_user_id` = %s
            LIMIT 1 FOR UPDATE
            """,
            (extract_run_id, owner_user_id),
        )
        run = cursor.fetchone()
        if run is None:
            return None
        snapshot_value = run.get("snapshot_json")
        if isinstance(snapshot_value, str):
            snapshot_value = json.loads(snapshot_value)
        if not isinstance(snapshot_value, dict):
            raise ValueError("The selected snapshot has no editable data.")
        snapshot = json.loads(json.dumps(snapshot_value, default=str))
        tree = snapshot.get("tree", {})
        target = _snapshot_entity(tree, entity_level, entity_id)
        target_raw = target.get("raw_json") if target else None
        if isinstance(target_raw, str):
            target_raw = json.loads(target_raw)
        if not run.get("is_local_copy") and not (
            target and isinstance(target_raw, dict) and target_raw.get("local_crud")
        ):
            raise ValueError(
                "Metrics can only be edited in a Local Copy or on local entities."
            )
        insight_rows = snapshot.setdefault("insights", [])
        matches = [
            row for row in insight_rows
            if isinstance(row, dict)
            and row.get("entity_level") == entity_level
            and str(row.get("entity_id")) == entity_id
        ]
        if matches:
            current = max(
                matches,
                key=lambda row: (
                    str(row.get("date_start") or ""),
                    str(row.get("date_stop") or ""),
                ),
            )
        elif target and isinstance(target_raw, dict) and target_raw.get("local_crud"):
            today = datetime.now(timezone.utc).date().isoformat()
            current = {
                "environment": run["environment"],
                "entity_level": entity_level,
                "entity_id": entity_id,
                "business_id": target.get("business_id"),
                "ad_account_id": target.get("ad_account_id"),
                "date_start": today,
                "date_stop": today,
                "currency": target.get("currency"),
                "actions_json": [],
                "raw_json": {"local_crud": True},
            }
            insight_rows.append(current)
        else:
            raise ValueError("No matching entity is stored in this snapshot.")

        current.update({
            key: value
            for key, value in metrics.items()
            if key not in {
                "messaging_conversations", "purchases", "cost_per_result",
            }
        })
        actions = current.get("actions_json")
        if isinstance(actions, str):
            actions = json.loads(actions)
        action_map = {
            "messaging_conversations": (
                "onsite_conversion.messaging_conversation_started_7d"
            ),
            "purchases": "purchase",
        }
        if any(key in metrics for key in action_map):
            preserved = [
                action for action in (actions or [])
                if isinstance(action, dict)
                and action.get("action_type") not in action_map.values()
            ]
            for field, action_type in action_map.items():
                value = metrics.get(field)
                if field in metrics and value is not None:
                    preserved.append({
                        "action_type": action_type,
                        "value": str(value),
                    })
            current["actions_json"] = preserved or None

        spend = _decimal_or_none(current.get("spend"))
        impressions = _decimal_or_none(current.get("impressions"))
        clicks = _decimal_or_none(current.get("clicks"))
        action_values = {
            str(action.get("action_type")): _decimal_or_none(action.get("value"))
            for action in (current.get("actions_json") or [])
            if isinstance(action, dict)
        }
        messages = next((
            action_values[key]
            for key in (
                "onsite_conversion.messaging_conversation_started_7d",
                "onsite_conversion.total_messaging_connection",
            )
            if key in action_values
        ), None)
        purchases = action_values.get("purchase")
        derived = {
            "ctr": clicks / impressions * 100 if clicks is not None and impressions else None,
            "cpc": spend / clicks if spend is not None and clicks else None,
            "cpm": spend / impressions * 1000 if spend is not None and impressions else None,
            "cost_per_result": (
                spend / (messages + purchases)
                if spend is not None
                and (messages is not None or purchases is not None)
                and (messages or Decimal(0)) + (purchases or Decimal(0)) > 0
                else None
            ),
        }
        for field in ("ctr", "cpc", "cpm"):
            if metrics.get(field) is None:
                current[field] = (
                    format(derived[field], "f")
                    if derived[field] is not None else None
                )
        current["cost_per_result"] = (
            str(metrics["cost_per_result"])
            if metrics.get("cost_per_result") is not None
            else (
                format(derived["cost_per_result"], "f")
                if derived["cost_per_result"] is not None else None
            )
        )
        cursor.execute(
            """
            UPDATE `meta_extract_runs`
            SET `snapshot_json` = %s
            WHERE `id` = %s AND `owner_user_id` = %s
            """,
            (
                json.dumps(snapshot, separators=(",", ":"), default=str),
                extract_run_id,
                owner_user_id,
            ),
        )
        return {
            "entity_level": entity_level,
            "entity_id": entity_id,
            "metrics": current,
        }

    return run_transaction(operation)


def _decimal_or_none(value: Any) -> Decimal | None:
    if value is None:
        return None
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return parsed if parsed.is_finite() else None


def _snapshot_contains_node(
    snapshot: dict[str, Any],
    node_type: str,
    node_id: str,
) -> bool:
    spec = _local_spec(node_type)
    id_field = str(spec["id_field"])
    tree = snapshot.get("tree")

    def visit(items: Any) -> bool:
        if not isinstance(items, list):
            return False
        for item in items:
            if not isinstance(item, dict):
                continue
            if str(item.get(id_field) or item.get("id") or "") == str(node_id):
                return True
            for child_key in ("ad_accounts", "campaigns", "adsets", "ads"):
                if visit(item.get(child_key)):
                    return True
        return False

    return visit(tree.get("businesses", []) if isinstance(tree, dict) else [])


def _snapshot_entity(
    tree: Any,
    entity_level: str,
    entity_id: str,
) -> dict[str, Any] | None:
    key_by_level = {
        "account": "ad_account_id",
        "campaign": "campaign_id",
        "adset": "adset_id",
        "ad": "ad_id",
    }
    key = key_by_level[entity_level]

    def visit(items: Any) -> dict[str, Any] | None:
        if not isinstance(items, list):
            return None
        for item in items:
            if not isinstance(item, dict):
                continue
            if str(item.get(key)) == entity_id:
                return item
            for child_key in ("ad_accounts", "campaigns", "adsets", "ads"):
                found = visit(item.get(child_key))
                if found is not None:
                    return found
        return None

    return visit(tree.get("businesses", []) if isinstance(tree, dict) else [])


def _get_snapshot_node(
    owner_user_id: int,
    environment: str,
    node_type: str,
    node_id: str,
    *,
    lock: bool = False,
    cursor: Any | None = None,
) -> dict[str, Any] | None:
    node_type = _normalize_local_node_type(node_type)
    spec = _local_spec(node_type)
    id_field = str(spec["id_field"])
    suffix = " FOR UPDATE" if lock else ""
    if cursor is not None:
        cursor.execute(
            """
            SELECT `id`, `snapshot_json`
            FROM `meta_extract_runs`
            WHERE `owner_user_id` = %s AND `environment` = %s
              AND `snapshot_json` IS NOT NULL
            ORDER BY `started_at` DESC
            LIMIT 1
            """ + suffix,
            (owner_user_id, _validate_environment(environment)),
        )
        run = cursor.fetchone()
    else:
        runs = list_extract_runs(owner_user_id, environment)
        run = runs[0] if runs else None
    if run is None:
        return None
    snapshot = run.get("snapshot_json")
    if isinstance(snapshot, str):
        snapshot = json.loads(snapshot)
    if not isinstance(snapshot, dict):
        return None
    tree = snapshot.get("tree")

    def visit(items: Any, parent_list: list[dict[str, Any]] | None = None) -> dict[str, Any] | None:
        if not isinstance(items, list):
            return None
        for item in items:
            if not isinstance(item, dict):
                continue
            if str(item.get(id_field) or item.get("id") or "") == str(node_id):
                return {
                    "snapshot": snapshot,
                    "run_id": str(run["id"]),
                    "node": item,
                    "parent_list": parent_list if parent_list is not None else items,
                }
            for child_key in ("ad_accounts", "campaigns", "adsets", "ads"):
                found = visit(item.get(child_key), item.get(child_key) if isinstance(item.get(child_key), list) else None)
                if found is not None:
                    return found
        return None

    return visit(tree.get("businesses", []) if isinstance(tree, dict) else [])


def _count_snapshot_subtree(node: dict[str, Any], node_type: str, counts: dict[str, int]) -> None:
    if node_type not in _LOCAL_CHILDREN:
        return
    child_type, _ = _LOCAL_CHILDREN[node_type]
    child_key = {
        "ad_account": "ad_accounts",
        "campaign": "campaigns",
        "adset": "adsets",
        "ad": "ads",
    }[child_type]
    children = node.get(child_key)
    if isinstance(children, list):
        counts[child_type] += len(children)
        for child in children:
            if isinstance(child, dict):
                _count_snapshot_subtree(child, child_type, counts)


def _duplicate_snapshot_children(source: dict[str, Any], node_type: str, counts: dict[str, int]) -> None:
    if node_type not in _LOCAL_CHILDREN:
        return
    child_type, _ = _LOCAL_CHILDREN[node_type]
    child_key = {
        "ad_account": "ad_accounts",
        "campaign": "campaigns",
        "adset": "adsets",
        "ad": "ads",
    }[child_type]
    children = source.get(child_key)
    if not isinstance(children, list):
        return
    duplicates: list[dict[str, Any]] = []
    child_spec = _local_spec(child_type)
    child_id_field = str(child_spec["id_field"])
    for child in children:
        if not isinstance(child, dict):
            continue
        cloned = copy.deepcopy(child)
        old_id = str(cloned.get(child_id_field) or cloned.get("id") or "")
        new_id = f"local_{old_id}_{str(uuid4())[:8]}"
        cloned[child_id_field] = new_id
        cloned["id"] = new_id
        cloned["name"] = f"{cloned.get('name') or child_type} (Copy)"
        if "status" in _LOCAL_NODE_FIELDS[child_type]:
            cloned["status"] = "PAUSED"
        counts[child_type] += 1
        _duplicate_snapshot_children(cloned, child_type, counts)
        duplicates.append(cloned)
    source[child_key] = duplicates


def _decode_rows(
    rows: list[dict[str, Any]],
    json_fields: tuple[str, ...] = ("raw_json",),
) -> list[dict[str, Any]]:
    decoded = []
    for source in rows:
        row = dict(source)
        for field in json_fields:
            value = row.get(field)
            if isinstance(value, str):
                row[field] = json.loads(value)
        decoded.append(row)
    return decoded


def _list(
    table: str,
    environment: str,
    filters: dict[str, Any],
    order_by: str,
    json_fields: tuple[str, ...] = ("raw_json",),
    owner_user_id: int | None = None,
) -> list[dict[str, Any]]:
    query_filters = {"environment": _validate_environment(environment)}
    if owner_user_id is not None:
        query_filters["owner_user_id"] = owner_user_id
    query_filters.update({
        key: value for key, value in filters.items() if value is not None
    })
    return _decode_rows(
        fetch_all(table, query_filters, order_by=order_by),
        json_fields,
    )


def list_businesses(
    environment: str,
    owner_user_id: int | None = None,
) -> list[dict[str, Any]]:
    return _list(
        "meta_businesses",
        environment,
        {},
        "name ASC, business_id ASC",
        owner_user_id=owner_user_id,
    )


def list_ad_accounts(
    environment: str,
    business_id: str | None = None,
    owner_user_id: int | None = None,
) -> list[dict[str, Any]]:
    return _list(
        "meta_ad_accounts",
        environment,
        {"business_id": business_id},
        "name ASC, ad_account_id ASC",
        owner_user_id=owner_user_id,
    )


def list_pages(
    environment: str,
    business_id: str | None = None,
    owner_user_id: int | None = None,
) -> list[dict[str, Any]]:
    return _list(
        "meta_hierarchy_pages",
        environment,
        {"business_id": business_id},
        "name ASC, page_id ASC",
        owner_user_id=owner_user_id,
    )


def list_campaigns(
    environment: str,
    business_id: str | None = None,
    ad_account_id: str | None = None,
    owner_user_id: int | None = None,
) -> list[dict[str, Any]]:
    return _list(
        "meta_campaigns",
        environment,
        {"business_id": business_id, "ad_account_id": ad_account_id},
        "name ASC, campaign_id ASC",
        owner_user_id=owner_user_id,
    )


def list_adsets(
    environment: str,
    campaign_id: str | None = None,
    ad_account_id: str | None = None,
    business_id: str | None = None,
    owner_user_id: int | None = None,
) -> list[dict[str, Any]]:
    return _list(
        "meta_adsets",
        environment,
        {
            "campaign_id": campaign_id,
            "ad_account_id": ad_account_id,
            "business_id": business_id,
        },
        "name ASC, adset_id ASC",
        ("raw_json", "targeting_json"),
        owner_user_id,
    )


def list_ads(
    environment: str,
    adset_id: str | None = None,
    campaign_id: str | None = None,
    ad_account_id: str | None = None,
    business_id: str | None = None,
    owner_user_id: int | None = None,
) -> list[dict[str, Any]]:
    return _list(
        "meta_ads",
        environment,
        {
            "adset_id": adset_id,
            "campaign_id": campaign_id,
            "ad_account_id": ad_account_id,
            "business_id": business_id,
        },
        "name ASC, ad_id ASC",
        owner_user_id=owner_user_id,
    )


def list_insights(
    environment: str,
    entity_level: str | None = None,
    entity_id: str | None = None,
    business_id: str | None = None,
    ad_account_id: str | None = None,
    date_start: str | None = None,
    date_stop: str | None = None,
    owner_user_id: int | None = None,
) -> list[dict[str, Any]]:
    query = "SELECT * FROM `meta_insights_daily` WHERE `environment` = %s"
    parameters: list[Any] = [_validate_environment(environment)]
    if owner_user_id is not None:
        query += " AND `owner_user_id` = %s"
        parameters.append(owner_user_id)
    for column, value in (
        ("entity_level", entity_level),
        ("entity_id", entity_id),
        ("business_id", business_id),
        ("ad_account_id", ad_account_id),
    ):
        if value is not None:
            query += f" AND `{column}` = %s"
            parameters.append(value)
    if date_start is not None:
        query += " AND `date_start` >= %s"
        parameters.append(date_start)
    if date_stop is not None:
        query += " AND `date_stop` <= %s"
        parameters.append(date_stop)
    query += " ORDER BY `date_start` DESC, `entity_level` ASC, `entity_id` ASC"
    return _decode_rows(
        run_query(query, parameters),
        (
            "raw_json", "actions_json", "action_values_json",
            "cost_per_action_json",
        ),
    )


def list_insight_breakdowns(
    environment: str,
    breakdown_group: str | None = None,
    entity_level: str | None = None,
    entity_id: str | None = None,
    business_id: str | None = None,
    ad_account_id: str | None = None,
    date_start: str | None = None,
    date_stop: str | None = None,
    limit: int = 500,
    owner_user_id: int | None = None,
) -> list[dict[str, Any]]:
    if limit < 1 or limit > 500:
        raise ValueError("limit must be between 1 and 500.")
    if breakdown_group is not None and breakdown_group not in BREAKDOWN_GROUPS:
        raise ValueError("Unsupported Meta Insights breakdown group.")
    if entity_level is not None and entity_level not in ENTITY_LEVELS:
        raise ValueError("entity_level must be account, campaign, adset, or ad")
    query = "SELECT * FROM `meta_insights_breakdowns` WHERE `environment` = %s"
    parameters: list[Any] = [_validate_environment(environment)]
    if owner_user_id is not None:
        query += " AND `owner_user_id` = %s"
        parameters.append(owner_user_id)
    for column, value in (
        ("breakdown_group", breakdown_group),
        ("entity_level", entity_level),
        ("entity_id", entity_id),
        ("business_id", business_id),
        ("ad_account_id", ad_account_id),
    ):
        if value is not None:
            query += f" AND `{column}` = %s"
            parameters.append(value)
    if date_start is not None:
        query += " AND `date_start` >= %s"
        parameters.append(date_start)
    if date_stop is not None:
        query += " AND `date_stop` <= %s"
        parameters.append(date_stop)
    query += (
        " ORDER BY `date_start` DESC, `dimension_key` ASC LIMIT %s"
    )
    parameters.append(limit)
    return _decode_rows(
        run_query(query, parameters),
        (
            "dimensions_json", "actions_json", "action_values_json",
            "cost_per_action_json", "raw_json",
        ),
    )


def count_insight_breakdowns(
    environment: str,
    breakdown_group: str | None = None,
    entity_level: str | None = None,
    entity_id: str | None = None,
    ad_account_id: str | None = None,
    owner_user_id: int | None = None,
) -> int:
    query = "SELECT COUNT(*) AS `count` FROM `meta_insights_breakdowns` WHERE `environment` = %s"
    parameters: list[Any] = [_validate_environment(environment)]
    if owner_user_id is not None:
        query += " AND `owner_user_id` = %s"
        parameters.append(owner_user_id)
    for column, value in (
        ("breakdown_group", breakdown_group),
        ("entity_level", entity_level),
        ("entity_id", entity_id),
        ("ad_account_id", ad_account_id),
    ):
        if value is not None:
            query += f" AND `{column}` = %s"
            parameters.append(value)
    rows = run_query(query, parameters)
    if not rows:
        return 0
    return int(rows[0].get("count") or 0)


def get_hierarchy_summary(
    environment: str,
    business_id: str | None = None,
    entity_level: str = "campaign",
    owner_user_id: int | None = None,
) -> list[dict[str, Any]]:
    if entity_level not in ENTITY_LEVELS:
        raise ValueError("entity_level must be account, campaign, adset, or ad")
    query = """
        SELECT business_id, currency, SUM(spend) AS spend,
               SUM(impressions) AS impressions, SUM(clicks) AS clicks
        FROM meta_insights_daily
        WHERE environment = %s AND entity_level = %s
    """
    parameters: list[Any] = [_validate_environment(environment), entity_level]
    if owner_user_id is not None:
        query += " AND owner_user_id = %s"
        parameters.append(owner_user_id)
    if business_id is not None:
        query += " AND business_id = %s"
        parameters.append(business_id)
    query += """
        GROUP BY business_id, currency
        ORDER BY business_id ASC, currency ASC
    """
    return run_query(query, parameters)


def rebuild_money_fields(
    dry_run: bool = True,
    owner_user_id: int | None = None,
) -> dict[str, Any]:
    """Rebuild stored Meta money fields from unchanged raw_json payloads."""
    rebuilt: dict[str, list[dict[str, Any]]] = {
        "meta_ad_accounts": [],
        "meta_campaigns": [],
        "meta_adsets": [],
    }
    for environment in sorted(ENVIRONMENTS - {"demo"}):
        accounts = (
            list_ad_accounts(environment)
            if owner_user_id is None
            else list_ad_accounts(environment, owner_user_id=owner_user_id)
        )
        currencies = {
            str(row["ad_account_id"]): row.get("currency")
            for row in accounts
        }
        for row in accounts:
            raw = row.get("raw_json")
            if not isinstance(raw, dict):
                continue
            updated = dict(row)
            currency = raw.get("currency", row.get("currency"))
            updated["amount_spent"] = minor_to_major(raw.get("amount_spent"), currency)
            updated["balance"] = minor_to_major(raw.get("balance"), currency)
            if (
                updated["amount_spent"] != row.get("amount_spent")
                or updated["balance"] != row.get("balance")
            ):
                rebuilt["meta_ad_accounts"].append(updated)

        for table_rows, table_key in (
            (
                (
                    list_campaigns(environment)
                    if owner_user_id is None
                    else list_campaigns(environment, owner_user_id=owner_user_id)
                ),
                "meta_campaigns",
            ),
            (
                (
                    list_adsets(environment)
                    if owner_user_id is None
                    else list_adsets(environment, owner_user_id=owner_user_id)
                ),
                "meta_adsets",
            ),
        ):
            for row in table_rows:
                raw = row.get("raw_json")
                if not isinstance(raw, dict):
                    continue
                account_id = str(row.get("ad_account_id") or "")
                currency = currencies.get(account_id)
                updated = dict(row)
                updated["daily_budget"] = minor_to_major(
                    raw.get("daily_budget"),
                    currency,
                )
                updated["lifetime_budget"] = minor_to_major(
                    raw.get("lifetime_budget"),
                    currency,
                )
                if (
                    updated["daily_budget"] != row.get("daily_budget")
                    or updated["lifetime_budget"] != row.get("lifetime_budget")
                ):
                    rebuilt[table_key].append(updated)

    counts = {table: len(rows) for table, rows in rebuilt.items()}
    if not dry_run:
        if rebuilt["meta_ad_accounts"]:
            upsert_ad_accounts(rebuilt["meta_ad_accounts"])
        if rebuilt["meta_campaigns"]:
            upsert_campaigns(rebuilt["meta_campaigns"])
        if rebuilt["meta_adsets"]:
            upsert_adsets(rebuilt["meta_adsets"])
    return {
        "dry_run": dry_run,
        "counts": counts,
        "updated": sum(counts.values()),
    }


def delete_demo_rows(owner_user_id: int | None = None) -> int:
    """Delete only hierarchy rows whose environment is exactly demo."""
    tables = (
        "meta_insights_daily",
        "meta_ads",
        "meta_adsets",
        "meta_campaigns",
        "meta_hierarchy_pages",
        "meta_ad_accounts",
        "meta_businesses",
    )

    def delete(cursor: Any) -> int:
        total = 0
        for table in tables:
            query = f"DELETE FROM `{table}` WHERE `environment` = %s"
            parameters: tuple[Any, ...] = ("demo",)
            if owner_user_id is not None:
                query += " AND `owner_user_id` = %s"
                parameters += (owner_user_id,)
            cursor.execute(query, parameters)
            total += max(cursor.rowcount, 0)
        return total

    return run_transaction(delete)
