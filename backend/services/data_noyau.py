"""Time-series snapshot capture, comparison, and compact analysis packs."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any

from backend.services import meta_analytics, meta_demo_seeder
from database import data_noyau_repo, meta_hierarchy_repo


ENVIRONMENTS = data_noyau_repo.ENVIRONMENTS
ENTITY_LEVELS = data_noyau_repo.ENTITY_LEVELS
_DELTA_METRICS = {
    "spend_delta": "spend",
    "impressions_delta": "impressions",
    "reach_delta": "reach",
    "clicks_delta": "clicks",
    "messages_delta": "messaging_conversations",
    "purchases_delta": "purchases",
    "ctr_delta": "ctr",
    "cpc_delta": "cpc",
    "cpm_delta": "cpm",
    "frequency_delta": "frequency",
    "cost_per_result_delta": "cost_per_result",
}
_ANALYSIS_RAW_FIELDS = (
    "account_id", "campaign_id", "adset_id", "ad_id", "date_start", "date_stop",
    "account_currency", "objective", "status", "effective_status",
    "optimization_goal", "billing_event",
)
_TIMELINE_LABELS = ("30m", "2h", "5h", "morning", "night", "24h")


def _validate_environment(environment: str) -> str:
    if environment not in ENVIRONMENTS:
        raise ValueError("environment must be production, sandbox, or demo")
    return environment


def _validate_entity_level(entity_level: str) -> str:
    if entity_level not in ENTITY_LEVELS:
        raise ValueError("Unsupported entity_level.")
    return entity_level


def _decimal(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def _number(value: Decimal | None) -> int | float | None:
    if value is None:
        return None
    if value == value.to_integral_value():
        return int(value)
    return float(value)


def _optional_sum(rows: list[dict[str, Any]], field: str) -> int | float | None:
    values = [_decimal(row.get(field)) for row in rows]
    if not values or any(value is None for value in values):
        return None
    return _number(sum((value for value in values if value is not None), Decimal(0)))


def _get_performance_rows(
    environment: str,
    entity_level: str,
    business_id: str | None,
    ad_account_id: str | None,
) -> list[dict[str, Any]]:
    source_level = "account" if entity_level == "business" else entity_level
    performance = meta_analytics.get_performance_breakdown(
        environment,
        source_level,
        business_id,
        ad_account_id,
    )
    if entity_level != "business":
        return performance

    grouped: dict[tuple[Any, ...], list[dict[str, Any]]] = {}
    for row in performance:
        key = (
            row.get("business_id"), row.get("currency"),
            row.get("date_start"), row.get("date_stop"),
        )
        grouped.setdefault(key, []).append(row)

    aggregated: list[dict[str, Any]] = []
    for (business, currency, date_start, date_stop), rows in grouped.items():
        combined = {
            field: _optional_sum(rows, field)
            for field in (
                "spend", "impressions", "clicks",
                "link_clicks", "messaging_conversations_started", "purchases", "leads",
            )
        }
        combined["reach"] = None
        impressions = _decimal(combined["impressions"])
        clicks = _decimal(combined["clicks"])
        spend = _decimal(combined["spend"])
        combined["ctr"] = (
            _number(clicks / impressions * Decimal(100))
            if clicks is not None and impressions is not None and impressions > 0
            else None
        )
        combined["cpc"] = (
            _number(spend / clicks)
            if spend is not None and clicks is not None and clicks > 0
            else None
        )
        combined["cpm"] = (
            _number(spend / impressions * Decimal(1000))
            if spend is not None and impressions is not None and impressions > 0
            else None
        )
        aggregated.append({
            "business_id": business,
            "ad_account_id": None,
            "entity_level": "business",
            "entity_id": business,
            "currency": currency,
            "date_start": date_start,
            "date_stop": date_stop,
            **combined,
        })
    return aggregated


def _matching_raw(
    environment: str,
    source_level: str,
    performance_row: dict[str, Any],
) -> dict[str, Any]:
    rows = meta_hierarchy_repo.list_insights(
        environment,
        entity_level=source_level,
        entity_id=performance_row.get("entity_id"),
        business_id=performance_row.get("business_id"),
        ad_account_id=performance_row.get("ad_account_id"),
        date_start=str(performance_row.get("date_start")),
        date_stop=str(performance_row.get("date_stop")),
    )
    for row in rows:
        if (
            row.get("date_start") == performance_row.get("date_start")
            and row.get("date_stop") == performance_row.get("date_stop")
        ):
            raw = row.get("raw_json")
            return raw if isinstance(raw, dict) else {}
    return {}


def _cost_per_result(row: dict[str, Any]) -> int | float | None:
    spend = _decimal(row.get("spend"))
    for field in (
        "messaging_conversations_started",
        "messaging_conversations",
        "purchases",
        "leads",
    ):
        count = _decimal(row.get(field))
        if spend is not None and count is not None and count > 0:
            return _number(spend / count)
    return None


def _canonical_actions(row: dict[str, Any]) -> dict[str, Any]:
    messaging = row.get("messaging_conversations_started")
    if messaging is None:
        messaging = row.get("messaging_conversations")
    return {
        "messaging_conversations_started": messaging,
        "purchases": row.get("purchases"),
        "link_clicks": row.get("link_clicks"),
        "leads": row.get("leads"),
    }


def capture_snapshot_from_hierarchy(
    environment: str = "production",
    entity_level: str = "campaign",
    bucket_label: str = "manual",
    business_id: str | None = None,
    ad_account_id: str | None = None,
) -> dict[str, Any]:
    """Capture stored hierarchy insights only; never calls Meta's external API."""
    environment = _validate_environment(environment)
    entity_level = _validate_entity_level(entity_level)
    performance = _get_performance_rows(
        environment,
        entity_level,
        business_id,
        ad_account_id,
    )
    source_level = "account" if entity_level == "business" else entity_level
    captured_at = datetime.now(timezone.utc).replace(tzinfo=None)
    snapshots = []
    for item in performance:
        if entity_level == "business":
            raw = {
                "date_start": item.get("date_start"),
                "date_stop": item.get("date_stop"),
                "account_currency": item.get("currency"),
                "source_account_count": len([
                    row for row in meta_hierarchy_repo.list_insights(
                        environment,
                        entity_level="account",
                        business_id=item.get("business_id"),
                        date_start=str(item.get("date_start")),
                        date_stop=str(item.get("date_stop")),
                    )
                    if row.get("currency") == item.get("currency")
                ]),
            }
        else:
            raw = _matching_raw(environment, source_level, item)
        action_rows = (
            raw.get("actions")
            if isinstance(raw.get("actions"), list)
            else _canonical_actions(item)
        )
        snapshots.append({
            "environment": environment,
            "entity_level": entity_level,
            "entity_id": item.get("entity_id"),
            "business_id": item.get("business_id"),
            "ad_account_id": item.get("ad_account_id"),
            "currency": item.get("currency"),
            "bucket_label": bucket_label,
            "captured_at": captured_at,
            "window_start": item.get("date_start"),
            "window_stop": item.get("date_stop"),
            "spend": item.get("spend"),
            "impressions": item.get("impressions"),
            "reach": item.get("reach"),
            "clicks": item.get("clicks"),
            "link_clicks": item.get("link_clicks"),
            "ctr": item.get("ctr", raw.get("ctr")),
            "cpc": item.get("cpc", raw.get("cpc")),
            "cpm": item.get("cpm", raw.get("cpm")),
            "frequency": raw.get("frequency"),
            "messaging_conversations": item.get("messaging_conversations_started"),
            "purchases": item.get("purchases"),
            "leads": item.get("leads"),
            "cost_per_result": _cost_per_result(item),
            "actions_json": action_rows,
            "raw_json": raw,
            "source": "manual",
        })
    inserted = data_noyau_repo.insert_metric_snapshots_bulk(snapshots)
    return {
        "environment": environment,
        "entity_level": entity_level,
        "bucket_label": bucket_label,
        "captured": inserted,
    }


def compute_snapshot_delta(
    before: dict[str, Any] | None,
    after: dict[str, Any] | None,
) -> dict[str, Any] | None:
    if before is None or after is None:
        return None
    deltas: dict[str, Any] = {}
    percentages: dict[str, float | None] = {}
    for output, field in _DELTA_METRICS.items():
        old_value = _decimal(before.get(field))
        new_value = _decimal(after.get(field))
        delta = (
            new_value - old_value
            if old_value is not None and new_value is not None
            else None
        )
        deltas[output] = _number(delta)
        percentages[field] = (
            float(delta / old_value * Decimal(100))
            if delta is not None and old_value is not None and old_value > 0
            else None
        )

    signals: list[str] = []
    spend = _decimal(after.get("spend"))
    messages = _decimal(after.get("messaging_conversations"))
    purchases = _decimal(after.get("purchases"))
    if (
        spend is not None and spend > 0
        and messages == 0 and purchases == 0
    ):
        signals.append("spend_with_zero_new_results")
    old_frequency = _decimal(before.get("frequency"))
    new_frequency = _decimal(after.get("frequency"))
    if (
        old_frequency is not None and old_frequency > 0
        and new_frequency is not None
        and new_frequency >= old_frequency * Decimal("1.5")
    ):
        signals.append("frequency_spike")
    old_ctr = _decimal(before.get("ctr"))
    new_ctr = _decimal(after.get("ctr"))
    if (
        old_ctr is not None and old_ctr > 0
        and new_ctr is not None
        and new_ctr <= old_ctr * Decimal("0.75")
    ):
        signals.append("ctr_drop")
    old_cost = _decimal(before.get("cost_per_result"))
    new_cost = _decimal(after.get("cost_per_result"))
    if (
        old_cost is not None and old_cost > 0
        and new_cost is not None and new_cost < old_cost
    ):
        signals.append("improving_cost_per_result")
    return {**deltas, "pct_change": percentages, "signals": signals}


def _latest_pair_for_entity(
    environment: str,
    entity_level: str,
    entity_id: str,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    return data_noyau_repo.get_latest_snapshot_pair(
        environment,
        entity_level,
        entity_id,
    )


def compare_entities(
    environment: str,
    entity_level: str,
    entity_ids: list[str],
) -> dict[str, Any]:
    environment = _validate_environment(environment)
    entity_level = _validate_entity_level(entity_level)
    if len(entity_ids) < 2 or any(not str(value).strip() for value in entity_ids):
        raise ValueError("At least two non-empty entity_ids are required.")
    entities = []
    for entity_id in entity_ids:
        previous, latest = _latest_pair_for_entity(
            environment,
            entity_level,
            str(entity_id),
        )
        entities.append({
            "entity_id": str(entity_id),
            "latest": latest,
            "recent_delta": compute_snapshot_delta(previous, latest),
        })

    currencies = {
        row["latest"].get("currency")
        for row in entities
        if row["latest"] is not None
    }
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in entities:
        latest = row["latest"]
        if latest is None:
            continue
        key = str(latest.get("currency") or "unknown")
        grouped.setdefault(key, []).append(row)
    rankings: dict[str, Any] = {}
    for currency, rows in grouped.items():
        costs = [
            row for row in rows
            if _decimal(row["latest"].get("cost_per_result")) is not None
        ]
        ctrs = [
            row for row in rows
            if _decimal(row["latest"].get("ctr")) is not None
        ]
        costs.sort(key=lambda row: _decimal(row["latest"]["cost_per_result"]))
        ctrs.sort(
            key=lambda row: _decimal(row["latest"]["ctr"]),
            reverse=True,
        )
        rankings[currency] = {
            "best_cost_per_result": costs[0]["entity_id"] if costs else None,
            "highest_ctr": ctrs[0]["entity_id"] if ctrs else None,
            "waste_warning": [],
        }
        for row in rows:
            spend = _decimal(row["latest"].get("spend"))
            if (
                spend is not None
                and spend > 0
                and row["latest"].get("messaging_conversations") == 0
                and row["latest"].get("purchases") == 0
            ):
                rankings[currency]["waste_warning"].append(row["entity_id"])
    return {
        "environment": environment,
        "entity_level": entity_level,
        "entities": entities,
        "currency_mismatch": len(currencies) > 1,
        "currency_rankings": rankings,
    }


def compare_windows(
    environment: str,
    entity_level: str,
    entity_id: str,
    bucket_a: str,
    bucket_b: str,
) -> dict[str, Any]:
    environment = _validate_environment(environment)
    entity_level = _validate_entity_level(entity_level)
    matches_a = data_noyau_repo.list_snapshots(
        environment,
        entity_level=entity_level,
        entity_id=entity_id,
        bucket_label=bucket_a,
        limit=1,
    )
    matches_b = data_noyau_repo.list_snapshots(
        environment,
        entity_level=entity_level,
        entity_id=entity_id,
        bucket_label=bucket_b,
        limit=1,
    )
    window_a = matches_a[0] if matches_a else None
    window_b = matches_b[0] if matches_b else None
    return {
        "environment": environment,
        "entity_level": entity_level,
        "entity_id": entity_id,
        "bucket_a": bucket_a,
        "snapshot_a": window_a,
        "bucket_b": bucket_b,
        "snapshot_b": window_b,
        "delta": compute_snapshot_delta(window_a, window_b),
    }


def _entity_identity(
    environment: str,
    entity_level: str,
    entity_id: str,
    snapshot: dict[str, Any],
) -> dict[str, Any]:
    if entity_level == "business":
        rows = meta_hierarchy_repo.list_businesses(environment)
        key = "business_id"
    elif entity_level == "account":
        rows = meta_hierarchy_repo.list_ad_accounts(environment)
        key = "ad_account_id"
    elif entity_level == "campaign":
        rows = meta_hierarchy_repo.list_campaigns(environment)
        key = "campaign_id"
    elif entity_level == "adset":
        rows = meta_hierarchy_repo.list_adsets(environment)
        key = "adset_id"
    else:
        rows = meta_hierarchy_repo.list_ads(environment)
        key = "ad_id"
    entity = next((row for row in rows if str(row.get(key)) == entity_id), {})
    parents: dict[str, Any] = {
        "business_id": snapshot.get("business_id"),
        "ad_account_id": snapshot.get("ad_account_id"),
    }
    if entity_level == "adset":
        parents["campaign_id"] = entity.get("campaign_id")
    if entity_level == "ad":
        parents.update({
            "adset_id": entity.get("adset_id"),
            "campaign_id": entity.get("campaign_id"),
        })
    return {
        "entity_level": entity_level,
        "entity_id": entity_id,
        "name": entity.get("name"),
        "parent_mapping": parents,
    }


def _pack_actions(snapshot: dict[str, Any]) -> dict[str, Any]:
    actions = snapshot.get("actions_json")
    if isinstance(actions, dict):
        return actions
    return meta_analytics.extract_actions(actions, spend=snapshot.get("spend"))


def build_analysis_pack(
    environment: str,
    entity_level: str,
    entity_id: str,
) -> dict[str, Any] | None:
    environment = _validate_environment(environment)
    entity_level = _validate_entity_level(entity_level)
    previous, latest = _latest_pair_for_entity(environment, entity_level, entity_id)
    if latest is None:
        return None
    raw = latest.get("raw_json")
    raw = raw if isinstance(raw, dict) else {}
    return {
        "version": 1,
        "environment": environment,
        "identity": _entity_identity(environment, entity_level, entity_id, latest),
        "currency": latest.get("currency"),
        "window": {
            "bucket_label": latest.get("bucket_label"),
            "captured_at": latest.get("captured_at"),
            "window_start": latest.get("window_start"),
            "window_stop": latest.get("window_stop"),
        },
        "latest_metrics": {
            field: latest.get(field)
            for field in (
                "spend", "impressions", "reach", "clicks", "link_clicks", "ctr",
                "cpc", "cpm", "frequency", "messaging_conversations",
                "purchases", "leads", "cost_per_result",
            )
        },
        "actions": _pack_actions(latest),
        "last_delta": {
            "from": previous.get("captured_at") if previous else None,
            "to": latest.get("captured_at"),
            "metrics": compute_snapshot_delta(previous, latest),
        },
        "signals": (
            compute_snapshot_delta(previous, latest) or {}
        ).get("signals", []),
        "raw_fields": {
            field: raw[field]
            for field in _ANALYSIS_RAW_FIELDS
            if field in raw
        },
    }


def _scaled(value: Any, factor: Decimal) -> int | float | None:
    number = _decimal(value)
    if number is None:
        return None
    return _number(number * factor)


def _scaled_count(value: Any, factor: Decimal) -> int | float | None:
    number = _decimal(value)
    if number is None:
        return None
    return int((number * factor).to_integral_value(rounding=ROUND_HALF_UP))


def _timeline_snapshot(
    entity_level: str,
    entity: dict[str, Any],
    base: dict[str, Any],
    checkpoint: int,
    captured_at: datetime,
    bucket_label: str,
) -> dict[str, Any]:
    entity_index = int(entity.get("_timeline_index", 0))
    deteriorating = entity_index % 2 == 1
    progress = Decimal(checkpoint) / Decimal(len(_TIMELINE_LABELS) - 1)
    spend_factor = (
        Decimal("0.65") + progress * Decimal("0.9")
        if deteriorating
        else Decimal("1.5") - progress * Decimal("0.9")
    )
    result_factor = (
        Decimal("1") - progress
        if deteriorating
        else Decimal("1") + progress
    )
    metrics: dict[str, Any] = {}
    for field in ("impressions", "reach", "clicks", "link_clicks"):
        metrics[field] = _scaled_count(base.get(field), spend_factor)
    spend = _decimal(base.get("spend"))
    if deteriorating and spend == 0:
        metrics["spend"] = _number(Decimal(12) * progress)
    else:
        metrics["spend"] = _scaled(base.get("spend"), spend_factor)
    for field in ("messaging_conversations", "purchases", "leads"):
        value = base.get(field)
        if value is None:
            metrics[field] = None
        else:
            number = _decimal(value)
            if number is None or number == 0:
                metrics[field] = value
            else:
                metrics[field] = _number(max(
                    Decimal(0),
                    (number * result_factor).to_integral_value(rounding=ROUND_HALF_UP),
                ))
    metrics["ctr"] = _scaled(
        base.get("ctr"),
        Decimal("1") - progress * Decimal("0.55")
        if deteriorating
        else Decimal("1") + progress * Decimal("0.55"),
    )
    metrics["cpc"] = _scaled(
        base.get("cpc"),
        Decimal("1") + progress * Decimal("0.8")
        if deteriorating
        else Decimal("1") - progress * Decimal("0.45"),
    )
    metrics["cpm"] = _scaled(
        base.get("cpm"),
        Decimal("1") + progress * Decimal("0.5")
        if deteriorating
        else Decimal("1") - progress * Decimal("0.3"),
    )
    metrics["frequency"] = _scaled(
        base.get("frequency"),
        Decimal("1") + progress * Decimal("0.8")
        if deteriorating
        else Decimal("1") - progress * Decimal("0.25"),
    )
    cost = _cost_per_result(metrics)
    actions = _canonical_actions(metrics)
    raw = dict(base.get("_raw") or {})
    raw.update({
        "timeline_checkpoint": bucket_label,
        "timeline_trajectory": "deteriorating" if deteriorating else "improving",
    })
    return {
        "environment": "demo",
        "entity_level": entity_level,
        "entity_id": entity.get("entity_id"),
        "business_id": entity.get("business_id"),
        "ad_account_id": entity.get("ad_account_id"),
        "currency": entity.get("currency"),
        "bucket_label": bucket_label,
        "captured_at": captured_at,
        "window_start": base.get("date_start"),
        "window_stop": base.get("date_stop"),
        **metrics,
        "cost_per_result": cost,
        "actions_json": actions,
        "raw_json": raw,
        "source": "demo",
    }


def seed_demo_timeline() -> dict[str, Any]:
    if not meta_hierarchy_repo.list_campaigns("demo"):
        meta_demo_seeder.seed_meta_demo_data()
    data_noyau_repo.delete_demo_snapshots()
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    offsets = (timedelta(hours=5), timedelta(hours=4), timedelta(hours=3),
               timedelta(hours=2), timedelta(hours=1), timedelta(0))
    snapshots = []
    entity_count = 0
    for entity_level, entities, key in (
        ("campaign", meta_hierarchy_repo.list_campaigns("demo"), "campaign_id"),
        ("adset", meta_hierarchy_repo.list_adsets("demo"), "adset_id"),
        ("ad", meta_hierarchy_repo.list_ads("demo"), "ad_id"),
    ):
        performances = _get_performance_rows("demo", entity_level, None, None)
        by_entity: dict[str, list[dict[str, Any]]] = {}
        for performance in performances:
            by_entity.setdefault(str(performance.get("entity_id")), []).append(performance)
        for index, entity in enumerate(entities):
            entity_id = str(entity[key])
            matching = by_entity.get(entity_id, [])
            if not matching:
                continue
            base_row = matching[0]
            raw = _matching_raw("demo", entity_level, base_row)
            base = {
                **base_row,
                "messaging_conversations": base_row.get("messaging_conversations_started"),
                "_raw": raw,
            }
            base["frequency"] = raw.get("frequency")
            entity_info = {
                "entity_id": entity_id,
                "business_id": entity.get("business_id"),
                "ad_account_id": entity.get("ad_account_id"),
                "currency": base_row.get("currency"),
                "_timeline_index": index,
            }
            for checkpoint, (label, offset) in enumerate(zip(_TIMELINE_LABELS, offsets)):
                snapshots.append(_timeline_snapshot(
                    entity_level,
                    entity_info,
                    base,
                    checkpoint,
                    now - offset,
                    label,
                ))
            entity_count += 1
    inserted = data_noyau_repo.insert_metric_snapshots_bulk(snapshots)
    return {
        "environment": "demo",
        "entities": entity_count,
        "snapshots": inserted,
        "checkpoints": list(_TIMELINE_LABELS),
    }


def reset_demo_timeline() -> dict[str, Any]:
    return {
        "environment": "demo",
        "deleted_snapshots": data_noyau_repo.delete_demo_snapshots(),
    }
