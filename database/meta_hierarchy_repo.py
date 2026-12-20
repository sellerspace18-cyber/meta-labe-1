"""Persistence operations for the isolated Meta hierarchy data layer."""

import json
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any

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
