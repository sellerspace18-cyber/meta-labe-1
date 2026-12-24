"""Action extraction, currency-safe performance views, and data diagnostics."""

import json
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from typing import Any

from database import meta_hierarchy_repo


_ACTION_PRIORITIES = {
    "messaging_conversations_started": (
        "onsite_conversion.messaging_conversation_started_7d",
        "onsite_conversion.messaging_conversation_started",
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
    environment: str = "production",
    entity_level: str = "campaign",
    business_id: str | None = None,
    ad_account_id: str | None = None,
    date_start: str | None = None,
    date_stop: str | None = None,
    owner_user_id: int | None = None,
    source_rows: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    if entity_level not in meta_hierarchy_repo.ENTITY_LEVELS:
        raise ValueError("entity_level must be account, campaign, adset, or ad")
    if source_rows is None:
        source_rows = meta_hierarchy_repo.list_insights(
            environment,
            entity_level=entity_level,
            business_id=business_id,
            ad_account_id=ad_account_id,
            date_start=date_start,
            date_stop=date_stop,
            **({"owner_user_id": owner_user_id} if owner_user_id is not None else {}),
        )
    else:
        source_rows = [
            row for row in source_rows
            if row.get("entity_level") == entity_level
            and (business_id is None or row.get("business_id") == business_id)
            and (ad_account_id is None or row.get("ad_account_id") == ad_account_id)
            and (date_start is None or str(row.get("date_start")) >= date_start)
            and (date_stop is None or str(row.get("date_stop")) <= date_stop)
        ]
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
        impressions = _decimal(combined["impressions"])
        clicks = _decimal(combined["clicks"])
        results_count = sum(
            (
                Decimal(str(combined[field]))
                for field in (
                    "messaging_conversations_started",
                    "purchases",
                )
                if combined[field] is not None
            ),
            Decimal(0),
        )
        single = rows[0] if len(rows) == 1 else {}
        derived_rates = {
            "ctr": (
                Decimal(str(clicks)) / Decimal(str(impressions)) * 100
                if clicks is not None and impressions not in (None, Decimal(0))
                else None
            ),
            "cpc": (
                Decimal(str(spend)) / Decimal(str(clicks))
                if spend is not None and clicks not in (None, Decimal(0))
                else None
            ),
            "cpm": (
                Decimal(str(spend)) / Decimal(str(impressions)) * 1000
                if spend is not None and impressions not in (None, Decimal(0))
                else None
            ),
            "cost_per_result": (
                Decimal(str(spend)) / results_count
                if spend is not None and results_count > 0
                else None
            ),
        }
        for field in ("ctr", "cpc", "cpm", "cost_per_result"):
            explicit = _decimal(single.get(field))
            combined[field] = _number(
                explicit if explicit is not None else derived_rates[field]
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
    source_rows: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    if breakdown_group not in meta_hierarchy_repo.BREAKDOWN_GROUPS:
        raise ValueError("Unsupported Meta Insights breakdown group.")
    if entity_level not in meta_hierarchy_repo.ENTITY_LEVELS:
        raise ValueError("entity_level must be account, campaign, adset, or ad")
    if source_rows is None:
        rows = meta_hierarchy_repo.list_insight_breakdowns(
            environment,
            breakdown_group=breakdown_group,
            entity_level=entity_level,
            entity_id=entity_id,
            business_id=business_id,
            ad_account_id=ad_account_id,
            **({"owner_user_id": owner_user_id} if owner_user_id is not None else {}),
        )
    else:
        rows = [
            row for row in source_rows
            if row.get("breakdown_group") == breakdown_group
            and (entity_level is None or row.get("entity_level") == entity_level)
            and (entity_id is None or row.get("entity_id") == entity_id)
            and (business_id is None or row.get("business_id") == business_id)
            and (ad_account_id is None or row.get("ad_account_id") == ad_account_id)
        ]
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
        message_values = [
            row.get("messages")
            if row.get("messages") is not None
            else _selected_action_value(
                _action_rows(row.get("actions_json"), "actions_json"),
                _ACTION_PRIORITIES["messaging_conversations_started"],
            )
            for row in source_rows
        ]
        purchase_values = [
            row.get("purchases")
            if row.get("purchases") is not None
            else _selected_action_value(
                _action_rows(row.get("actions_json"), "actions_json"),
                _ACTION_PRIORITIES["purchases"],
            )
            for row in source_rows
        ]
        messages = (
            sum((Decimal(str(value)) for value in message_values), Decimal(0))
            if message_values and all(value is not None for value in message_values)
            else None
        )
        purchases = (
            sum((Decimal(str(value)) for value in purchase_values), Decimal(0))
            if purchase_values and all(value is not None for value in purchase_values)
            else None
        )
        result_count = sum(
            (value for value in (messages, purchases) if value is not None),
            Decimal(0),
        )
        frequency_values = [
            _decimal(row.get("frequency"))
            for row in source_rows
            if row.get("frequency") is not None
        ]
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
            "messages": messages,
            "purchases": purchases,
            "cost_per_result": (
                spend / result_count
                if spend is not None and result_count > 0 else None
            ),
            "frequency": max(frequency_values) if frequency_values else None,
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
    environment: str = "production",
    owner_user_id: int | None = None,
    source_rows: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    owner_filter = (
        {"owner_user_id": owner_user_id}
        if owner_user_id is not None else {}
    )
    rows = (
        source_rows
        if source_rows is not None
        else meta_hierarchy_repo.list_insights(environment, **owner_filter)
    )
    active = _active_entity_keys(environment, owner_user_id)
    alerts: list[dict[str, Any]] = []
    entity_names: dict[tuple[str, str], str] = {}
    for level, list_method, id_field in (
        ("business", meta_hierarchy_repo.list_businesses, "business_id"),
        ("account", meta_hierarchy_repo.list_ad_accounts, "ad_account_id"),
        ("campaign", meta_hierarchy_repo.list_campaigns, "campaign_id"),
        ("adset", meta_hierarchy_repo.list_adsets, "adset_id"),
        ("ad", meta_hierarchy_repo.list_ads, "ad_id"),
    ):
        entities = (
            list_method(environment, **owner_filter)
            if owner_filter else list_method(environment)
        )
        entity_names.update({
            (level, str(entity.get(id_field))): str(
                entity.get("name") or entity.get(id_field)
            )
            for entity in entities
            if entity.get(id_field) is not None
        })
    insight_keys: set[tuple[str, str]] = set()
    account_rollups: dict[tuple[str, str, str], Decimal] = {}
    campaign_rollups: dict[tuple[str, str, str], Decimal] = defaultdict(Decimal)
    conversion_rollups: dict[tuple[str, str, str, str], dict[str, Any]] = {}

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

        rollup_key = (
            level,
            entity_id,
            str(row.get("ad_account_id") or ""),
            str(row.get("currency") or ""),
        )
        rollup = conversion_rollups.setdefault(
            rollup_key,
            {
                "business_id": row.get("business_id"),
                "spend": Decimal(0),
                "messages": Decimal(0),
                "purchases": Decimal(0),
                "actions_complete": True,
                "dates": set(),
                "seen": set(),
            },
        )
        date_key = (
            str(row.get("date_start") or ""),
            str(row.get("date_stop") or ""),
        )
        if date_key not in rollup["seen"]:
            rollup["seen"].add(date_key)
            spend = _decimal(row.get("spend"))
            if spend is not None:
                rollup["spend"] += spend
            rollup["dates"].add(date_key)
            if row.get("actions_json") is None:
                rollup["actions_complete"] = False
            else:
                actions = extract_actions(
                    row.get("actions_json"),
                    row.get("cost_per_action_json"),
                    row.get("spend"),
                )
                for field in ("messaging_conversations_started", "purchases"):
                    value = _decimal(actions[field])
                    if value is None:
                        rollup["actions_complete"] = False
                    elif field == "messaging_conversations_started":
                        rollup["messages"] += value
                    else:
                        rollup["purchases"] += value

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

    for (level, entity_id, account_id, currency), rollup in conversion_rollups.items():
        if (
            rollup["spend"] <= 0
            or not rollup["actions_complete"]
            or rollup["messages"] + rollup["purchases"] > 0
        ):
            continue
        dates = sorted(rollup["dates"])
        alerts.append({
            "type": "zero_conversion_spend",
            "severity": "warning",
            "business_id": rollup["business_id"],
            "ad_account_id": account_id or None,
            "entity_level": level,
            "entity_id": entity_id,
            "name": entity_names.get((level, entity_id), entity_id),
            "id": entity_id,
            "level": level,
            "date_start": dates[0][0] if dates else None,
            "date_stop": dates[-1][1] if dates else None,
            "currency": currency or None,
            "spend": rollup["spend"],
            "message": "Positive spend has no messaging conversations or purchases.",
        })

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
            "name": entity_names.get((level, entity_id), entity_id),
            "id": entity_id,
            "level": level,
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

    unique_alerts: list[dict[str, Any]] = []
    seen_alerts: set[str] = set()
    for alert in alerts:
        level = str(alert.get("entity_level") or "")
        entity_id = alert.get("entity_id")
        if not level and alert.get("ad_account_id") is not None:
            level = "account"
            entity_id = alert["ad_account_id"]
        elif not level and alert.get("business_id") is not None:
            level = "business"
            entity_id = alert["business_id"]
        if level and entity_id is not None:
            alert.setdefault("level", level)
            alert.setdefault("id", str(entity_id))
            alert.setdefault(
                "name",
                entity_names.get((level, str(entity_id)), str(entity_id)),
            )
        identity = json.dumps(alert, sort_keys=True, default=str)
        if identity not in seen_alerts:
            seen_alerts.add(identity)
            unique_alerts.append(alert)
    return {
        "environment": environment,
        "alerts": unique_alerts,
        "alert_count": len(unique_alerts),
    }
