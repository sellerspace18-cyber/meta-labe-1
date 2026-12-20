"""Action extraction, currency-safe performance views, and data diagnostics."""

import json
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from typing import Any

from database import meta_hierarchy_repo


_ACTION_PRIORITIES = {
    "messaging_conversations_started": (
        "onsite_conversion.messaging_conversation_started_7d",
        "onsite_conversion.total_messaging_connection",
    ),
    "purchases": (
        "purchase",
        "offsite_conversion.fb_pixel_purchase",
        "omni_purchase",
    ),
    "link_clicks": ("link_click",),
    "leads": ("lead", "onsite_conversion.lead_grouped"),
}
_METRIC_SUM_FIELDS = ("spend", "impressions", "clicks")


def _action_rows(value: Any, field_name: str) -> list[dict[str, Any]] | None:
    if value is None:
        return None
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError as error:
            raise ValueError(f"{field_name} must contain valid JSON.") from error
    if not isinstance(value, list):
        raise ValueError(f"{field_name} must be a list or null.")
    if any(not isinstance(item, dict) for item in value):
        raise ValueError(f"{field_name} entries must be mappings.")
    return value


def _decimal(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def _selected_action_value(
    rows: list[dict[str, Any]] | None,
    aliases: tuple[str, ...],
) -> Decimal | None:
    if rows is None:
        return None
    values: dict[str, Decimal] = {}
    for row in rows:
        action_type = row.get("action_type")
        if action_type is None or str(action_type) in values:
            continue
        value = _decimal(row.get("value"))
        if value is not None:
            values[str(action_type)] = value
    for action_type in aliases:
        if action_type in values:
            return values[action_type]
    return Decimal(0)


def _number(value: Decimal | None) -> int | float | None:
    if value is None:
        return None
    if value == value.to_integral_value():
        return int(value)
    return float(value)


def extract_actions(
    actions_json: Any,
    cost_per_action_json: Any = None,
    spend: Any = None,
) -> dict[str, int | float | None]:
    """Extract canonical action counts without adding duplicate aliases."""
    action_rows = _action_rows(actions_json, "actions_json")
    cost_rows = _action_rows(cost_per_action_json, "cost_per_action_json")
    counts = {
        name: _number(_selected_action_value(action_rows, aliases))
        for name, aliases in _ACTION_PRIORITIES.items()
    }
    spend_value = _decimal(spend)

    def unit_cost(action_name: str) -> int | float | None:
        count = counts[action_name]
        if spend_value is None or count is None or count <= 0:
            return None
        return _number(spend_value / Decimal(str(count)))

    costs = {
        "cost_per_message": unit_cost("messaging_conversations_started"),
        "cost_per_purchase": unit_cost("purchases"),
    }
    canonical_costs = {
        "cost_per_message_meta": None,
        "cost_per_purchase_meta": None,
    }
    for output, aliases in (
        ("cost_per_message_meta", _ACTION_PRIORITIES["messaging_conversations_started"]),
        ("cost_per_purchase_meta", _ACTION_PRIORITIES["purchases"]),
    ):
        selected = _selected_action_value(cost_rows, aliases)
        canonical_costs[output] = _number(selected)
    return {**counts, **costs, **canonical_costs}


def _aggregate_optional(values: list[Any]) -> int | float | None:
    if not values or any(value is None for value in values):
        return None
    normalized = [_decimal(value) for value in values]
    if any(value is None for value in normalized):
        return None
    total = sum(value for value in normalized if value is not None)
    return _number(total)


def get_performance_breakdown(
    environment: str = "demo",
    entity_level: str = "campaign",
    business_id: str | None = None,
    ad_account_id: str | None = None,
    date_start: str | None = None,
    date_stop: str | None = None,
    owner_user_id: int | None = None,
) -> list[dict[str, Any]]:
    if entity_level not in meta_hierarchy_repo.ENTITY_LEVELS:
        raise ValueError("entity_level must be account, campaign, adset, or ad")
    source_rows = meta_hierarchy_repo.list_insights(
        environment,
        entity_level=entity_level,
        business_id=business_id,
        ad_account_id=ad_account_id,
        date_start=date_start,
        date_stop=date_stop,
        **({"owner_user_id": owner_user_id} if owner_user_id is not None else {}),
    )
    grouped: dict[tuple[Any, ...], list[dict[str, Any]]] = defaultdict(list)
    for row in source_rows:
        key = (
            row.get("business_id"),
            row.get("ad_account_id"),
            row.get("entity_level"),
            row.get("entity_id"),
            row.get("currency"),
            row.get("date_start"),
            row.get("date_stop"),
        )
        grouped[key].append(row)

    result: list[dict[str, Any]] = []
    for key, rows in grouped.items():
        actions_values = [
            extract_actions(
                row.get("actions_json"),
                row.get("cost_per_action_json"),
                row.get("spend"),
            )
            for row in rows
        ]
        combined: dict[str, int | float | None] = {}
        for field in _METRIC_SUM_FIELDS:
            combined[field] = _aggregate_optional([row.get(field) for row in rows])
        combined["reach"] = (
            rows[0].get("reach")
            if len(rows) == 1
            else None
        )
        for action in _ACTION_PRIORITIES:
            values = [item[action] for item in actions_values]
            combined[action] = (
                _aggregate_optional(values)
                if all(value is not None for value in values)
                else None
            )
        spend = combined["spend"]
        for cost_name, action_name in (
            ("cost_per_message", "messaging_conversations_started"),
            ("cost_per_purchase", "purchases"),
        ):
            count = combined[action_name]
            if spend is None or count is None or count <= 0:
                combined[cost_name] = None
            else:
                combined[cost_name] = _number(
                    Decimal(str(spend)) / Decimal(str(count))
                )
        result.append({
            "business_id": key[0],
            "ad_account_id": key[1],
            "entity_level": key[2],
            "entity_id": key[3],
            "currency": key[4],
            "date_start": key[5],
            "date_stop": key[6],
            **combined,
        })
    return sorted(
        result,
        key=lambda row: (
            str(row["business_id"]),
            str(row["ad_account_id"]),
            str(row["currency"]),
            str(row["entity_level"]),
            str(row["entity_id"]),
            str(row["date_start"]),
            str(row["date_stop"]),
        ),
    )


def get_breakdown_summary(
    environment: str,
    breakdown_group: str,
    entity_level: str = "campaign",
    entity_id: str | None = None,
    business_id: str | None = None,
    ad_account_id: str | None = None,
    owner_user_id: int | None = None,
) -> list[dict[str, Any]]:
    if breakdown_group not in meta_hierarchy_repo.BREAKDOWN_GROUPS:
        raise ValueError("Unsupported Meta Insights breakdown group.")
    if entity_level not in meta_hierarchy_repo.ENTITY_LEVELS:
        raise ValueError("entity_level must be account, campaign, adset, or ad")
    rows = meta_hierarchy_repo.list_insight_breakdowns(
        environment,
        breakdown_group=breakdown_group,
        entity_level=entity_level,
        entity_id=entity_id,
        business_id=business_id,
        ad_account_id=ad_account_id,
        **({"owner_user_id": owner_user_id} if owner_user_id is not None else {}),
    )
    grouped: dict[tuple[str, Any], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[(str(row.get("dimension_key") or ""), row.get("currency"))].append(row)

    def decimal_sum(
        source_rows: list[dict[str, Any]],
        field: str,
    ) -> Decimal | None:
        values = [_decimal(row.get(field)) for row in source_rows]
        if not values or any(value is None for value in values):
            return None
        return sum((value for value in values if value is not None), Decimal(0))

    def integer_sum(
        source_rows: list[dict[str, Any]],
        field: str,
    ) -> int | None:
        values = [row.get(field) for row in source_rows]
        if not values or any(value is None for value in values):
            return None
        return sum(int(value) for value in values)

    results: list[dict[str, Any]] = []
    for (dimension_key, currency), source_rows in grouped.items():
        spend = decimal_sum(source_rows, "spend")
        impressions = integer_sum(source_rows, "impressions")
        clicks = integer_sum(source_rows, "clicks")
        reach = source_rows[0].get("reach") if len(source_rows) == 1 else None
        ctr = (
            Decimal(clicks) * Decimal(100) / Decimal(impressions)
            if clicks is not None and impressions not in (None, 0)
            else None
        )
        cpc = (
            spend / Decimal(clicks)
            if spend is not None and clicks not in (None, 0)
            else None
        )
        cpm = (
            spend * Decimal(1000) / Decimal(impressions)
            if spend is not None and impressions not in (None, 0)
            else None
        )
        results.append({
            "breakdown_group": breakdown_group,
            "dimension_key": dimension_key,
            "currency": currency,
            "spend": spend,
            "impressions": impressions,
            "reach": reach,
            "clicks": clicks,
            "ctr": ctr,
            "cpc": cpc,
            "cpm": cpm,
        })
    return sorted(
        results,
        key=lambda row: (
            row["dimension_key"],
            str(row["currency"] or ""),
        ),
    )


def _active_entity_keys(
    environment: str,
    owner_user_id: int | None = None,
) -> set[tuple[str, str]]:
    keys: set[tuple[str, str]] = set()
    owner_filter = (
        {"owner_user_id": owner_user_id}
        if owner_user_id is not None else {}
    )
    for row in meta_hierarchy_repo.list_ad_accounts(environment, **owner_filter):
        status = row.get("account_status")
        if str(status).upper() in {"1", "ACTIVE"}:
            keys.add(("account", str(row["ad_account_id"])))
    for level, rows, id_field in (
        (
            "campaign",
            meta_hierarchy_repo.list_campaigns(environment, **owner_filter),
            "campaign_id",
        ),
        (
            "adset",
            meta_hierarchy_repo.list_adsets(environment, **owner_filter),
            "adset_id",
        ),
        ("ad", meta_hierarchy_repo.list_ads(environment, **owner_filter), "ad_id"),
    ):
        for row in rows:
            status = row.get("effective_status", row.get("status"))
            if str(status).upper() in {"ACTIVE", "IN_PROCESS"}:
                keys.add((level, str(row[id_field])))
    return keys


def _normalized_account_id(account_id: str) -> str:
    return account_id if account_id.startswith("act_") else f"act_{account_id}"


def diagnose_hierarchy_data(
    environment: str = "demo",
    owner_user_id: int | None = None,
) -> dict[str, Any]:
    owner_filter = (
        {"owner_user_id": owner_user_id}
        if owner_user_id is not None else {}
    )
    rows = meta_hierarchy_repo.list_insights(environment, **owner_filter)
    active = _active_entity_keys(environment, owner_user_id)
    alerts: list[dict[str, Any]] = []
    insight_keys: set[tuple[str, str]] = set()
    account_rollups: dict[tuple[str, str, str], Decimal] = {}
    campaign_rollups: dict[tuple[str, str, str], Decimal] = defaultdict(Decimal)

    for row in rows:
        level = str(row.get("entity_level"))
        entity_id = str(row.get("entity_id"))
        key = (
            level,
            _normalized_account_id(entity_id) if level == "account" else entity_id,
        )
        insight_keys.add(key)
        if key in active:
            if row.get("actions_json") is None:
                alerts.append({
                    "type": "missing_actions",
                    "severity": "warning",
                    "business_id": row.get("business_id"),
                    "ad_account_id": row.get("ad_account_id"),
                    "entity_level": level,
                    "entity_id": entity_id,
                    "date_start": row.get("date_start"),
                    "date_stop": row.get("date_stop"),
                    "message": "Active entity has no actions_json.",
                })
            if row.get("spend") is None:
                alerts.append({
                    "type": "null_spend",
                    "severity": "warning",
                    "business_id": row.get("business_id"),
                    "ad_account_id": row.get("ad_account_id"),
                    "entity_level": level,
                    "entity_id": entity_id,
                    "date_start": row.get("date_start"),
                    "date_stop": row.get("date_stop"),
                    "message": "Active entity has NULL spend.",
                })

        if row.get("spend") is not None and row.get("actions_json") is not None:
            actions = extract_actions(
                row.get("actions_json"),
                row.get("cost_per_action_json"),
                row.get("spend"),
            )
            spend = _decimal(row.get("spend"))
            if (
                spend is not None
                and spend > 0
                and actions["messaging_conversations_started"] == 0
                and actions["purchases"] == 0
            ):
                alerts.append({
                    "type": "zero_conversion_spend",
                    "severity": "warning",
                    "business_id": row.get("business_id"),
                    "ad_account_id": row.get("ad_account_id"),
                    "entity_level": level,
                    "entity_id": entity_id,
                    "date_start": row.get("date_start"),
                    "date_stop": row.get("date_stop"),
                    "currency": row.get("currency"),
                    "spend": row.get("spend"),
                    "message": "Positive spend has no messaging conversations or purchases.",
                })

        account_key = (
            str(row.get("ad_account_id")),
            str(row.get("date_start")),
            str(row.get("date_stop")),
        )
        spend_value = _decimal(row.get("spend"))
        if spend_value is not None and level == "account":
            account_rollups[account_key] = spend_value
        elif spend_value is not None and level == "campaign":
            campaign_rollups[account_key] += spend_value

    for account_key, account_spend in account_rollups.items():
        campaign_spend = campaign_rollups.get(account_key)
        if campaign_spend is None or abs(account_spend - campaign_spend) > Decimal("0.01"):
            alerts.append({
                "type": "account_campaign_spend_mismatch",
                "severity": "warning",
                "ad_account_id": account_key[0],
                "date_start": account_key[1],
                "date_stop": account_key[2],
                "account_spend": _number(account_spend),
                "campaign_spend": _number(campaign_spend),
                "message": "Account spend differs from summed campaign spend.",
            })

    active_without_insights = active - insight_keys
    for level, entity_id in sorted(active_without_insights):
        alerts.append({
            "type": "missing_insights",
            "severity": "warning",
            "entity_level": level,
            "entity_id": entity_id,
            "message": "Active entity has no hierarchy insight rows.",
        })

    currencies_by_business: dict[str, set[str]] = defaultdict(set)
    for account in meta_hierarchy_repo.list_ad_accounts(environment, **owner_filter):
        currency = account.get("currency")
        if currency:
            currencies_by_business[str(account["business_id"])].add(str(currency))
    for business_id, currencies in currencies_by_business.items():
        if len(currencies) > 1:
            alerts.append({
                "type": "multi_currency_business",
                "severity": "info",
                "business_id": business_id,
                "currencies": sorted(currencies),
                "message": "Business has ad accounts using multiple currencies.",
            })

    return {"environment": environment, "alerts": alerts, "alert_count": len(alerts)}
