"""Persistence operations for the isolated Meta hierarchy data layer."""

import json
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any
from uuid import uuid4

from database.database import fetch_all, run_query, run_transaction, upsert_rows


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
_TABLE_FIELDS: dict[str, tuple[str, ...]] = {
    "meta_businesses": (
        "owner_user_id", "environment", "business_id", "name", "status", "provider_id",
        "raw_json", "synced_at",
    ),
    "meta_ad_accounts": (
        "owner_user_id", "environment", "ad_account_id", "business_id", "name", "currency",
        "timezone_name", "account_status", "amount_spent", "balance",
        "raw_json", "synced_at",
    ),
    "meta_hierarchy_pages": (
        "owner_user_id", "environment", "page_id", "business_id", "name", "category",
        "fan_count", "followers_count", "raw_json", "synced_at",
    ),
    "meta_campaigns": (
        "owner_user_id", "environment", "campaign_id", "ad_account_id", "business_id", "name",
        "objective", "status", "effective_status", "daily_budget",
        "lifetime_budget", "buying_type", "raw_json", "synced_at",
    ),
    "meta_adsets": (
        "owner_user_id", "environment", "adset_id", "campaign_id", "ad_account_id",
        "business_id", "name", "status", "effective_status",
        "optimization_goal", "billing_event", "daily_budget", "lifetime_budget",
        "targeting_json", "raw_json", "synced_at",
    ),
    "meta_ads": (
        "owner_user_id", "environment", "ad_id", "adset_id", "campaign_id", "ad_account_id",
        "business_id", "creative_id", "name", "status", "effective_status",
        "creative_title", "creative_body", "call_to_action_type",
        "thumbnail_url", "raw_json", "synced_at",
    ),
    "meta_insights_daily": (
        "owner_user_id", "environment", "entity_level", "entity_id", "business_id",
        "ad_account_id", "date_start", "date_stop", "currency", "spend",
        "impressions", "reach", "clicks", "ctr", "cpc", "cpm",
        "actions_json", "action_values_json", "cost_per_action_json",
        "attribution_setting", "raw_json", "synced_at",
    ),
    "meta_insights_breakdowns": (
        "owner_user_id", "environment", "breakdown_group", "entity_level", "entity_id",
        "business_id", "ad_account_id", "date_start", "date_stop", "currency",
        "dimension_key", "dimensions_json", "spend", "impressions", "reach",
        "clicks", "ctr", "cpc", "cpm", "actions_json", "action_values_json",
        "cost_per_action_json", "attribution_setting", "raw_json", "synced_at",
    ),
    "meta_extracted_nodes": (
        "owner_user_id", "environment", "node_type", "node_id", "provider_id", "raw_json",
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
    try:
        return LOCAL_NODE_SPECS[node_type]
    except KeyError as error:
        raise ValueError("Unsupported local Meta hierarchy node type.") from error


def _select_local_node(
    cursor: Any,
    node_type: str,
    node_id: str,
    environment: str,
    owner_user_id: int,
    *,
    lock: bool = False,
) -> dict[str, Any] | None:
    spec = _local_spec(node_type)
    suffix = " FOR UPDATE" if lock else ""
    cursor.execute(
        f"SELECT * FROM `{spec['table']}` "
        f"WHERE `owner_user_id` = %s AND `environment` = %s "
        f"AND `{spec['id_field']}` = %s{suffix}",
        (owner_user_id, _validate_environment(environment), node_id),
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
    spec = _local_spec(node_type)
    rows = fetch_all(
        str(spec["table"]),
        {
            "owner_user_id": owner_user_id,
            "environment": _validate_environment(environment),
            str(spec["id_field"]): node_id,
        },
    )
    decoded = _decode_rows(rows)
    return decoded[0] if decoded else None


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
    def operation(cursor: Any) -> dict[str, Any] | None:
        current = _select_local_node(
            cursor,
            node_type,
            node_id,
            environment,
            owner_user_id,
            lock=True,
        )
        if current is None:
            return None
        changes = _normalize_local_fields(node_type, fields)
        if not changes:
            raise ValueError("At least one editable field is required.")
        changes["synced_at"] = _now()
        spec = _local_spec(node_type)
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
                node_id,
            ),
        )
        return _select_local_node(
            cursor,
            node_type,
            node_id,
            environment,
            owner_user_id,
        )

    return run_transaction(operation)


def _copyable_fields(node_type: str, source: dict[str, Any]) -> dict[str, Any]:
    fields: dict[str, Any] = {}
    for api_field, db_field in _LOCAL_NODE_FIELDS[node_type].items():
        if db_field in source:
            fields[api_field] = source[db_field]
    return fields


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
    def operation(cursor: Any) -> tuple[dict[str, Any] | None, dict[str, int]]:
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
            return None, counts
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

    return run_transaction(operation)


def delete_local_node(
    node_type: str,
    node_id: str,
    environment: str,
    owner_user_id: int,
) -> dict[str, int] | None:
    def operation(cursor: Any) -> dict[str, int] | None:
        root = _select_local_node(
            cursor,
            node_type,
            node_id,
            environment,
            owner_user_id,
            lock=True,
        )
        if root is None:
            return None
        selected: dict[str, list[dict[str, Any]]] = {
            key: [] for key in LOCAL_NODE_SPECS
        }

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
            for field in ("spend", "ctr", "cpc", "cpm"):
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
