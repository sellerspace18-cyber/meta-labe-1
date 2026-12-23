"""Service wrappers and Meta Insights parsing for the hierarchy data layer."""

from decimal import Decimal, InvalidOperation
from typing import Any

from backend.services.auth import assert_workspace_write_access
from database import meta_hierarchy_repo


_ENTITY_ID_FIELDS = {
    "account": "account_id",
    "campaign": "campaign_id",
    "adset": "adset_id",
    "ad": "ad_id",
}
_BREAKDOWN_DIMENSIONS = {
    "demographics": ("age", "gender"),
    "geo": ("region",),
    "placement": ("publisher_platform", "platform_position"),
    "device": ("device_platform",),
    "hourly": ("hourly_stats_aggregated_by_advertiser_time_zone",),
}


def _decimal_metric(value: Any, field: str) -> Decimal | None:
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError(f"{field} must be a decimal or null.")
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError) as error:
        raise ValueError(f"{field} must be a decimal or null.") from error
    if not parsed.is_finite():
        raise ValueError(f"{field} must be a finite decimal or null.")
    if (
        parsed.copy_abs() >= Decimal("1000000000000")
        or parsed.scaleb(8) != parsed.scaleb(8).to_integral_value()
    ):
        raise ValueError(f"{field} cannot be stored exactly as DECIMAL(20,8).")
    return parsed


def _integer_metric(value: Any, field: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError(f"{field} must be an integer or null.")
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError) as error:
        raise ValueError(f"{field} must be an integer or null.") from error
    if not parsed.is_finite() or parsed != parsed.to_integral_value():
        raise ValueError(f"{field} must be an integer or null.")
    return int(parsed)


def parse_meta_breakdown_row(
    raw_row: dict[str, Any],
    environment: str,
    breakdown_group: str,
    entity_level: str,
    business_id: str,
    ad_account_id: str,
    currency: str | None = None,
) -> dict[str, Any]:
    if not isinstance(raw_row, dict):
        raise TypeError("raw_row must be a mapping")
    if breakdown_group not in _BREAKDOWN_DIMENSIONS:
        raise ValueError("Unsupported Meta Insights breakdown group.")
    if entity_level not in _ENTITY_ID_FIELDS:
        raise ValueError("entity_level must be account, campaign, adset, or ad")
    entity_id = raw_row.get(_ENTITY_ID_FIELDS[entity_level])
    if entity_id is None and entity_level == "account":
        entity_id = raw_row.get("account_id")
    if entity_id is None or str(entity_id).strip() == "":
        raise ValueError(f"Meta breakdown row is missing its {entity_level} ID")
    dimensions = {
        key: raw_row[key]
        for key in _BREAKDOWN_DIMENSIONS[breakdown_group]
        if key in raw_row
    }
    dimension_key = "|".join(
        "" if dimensions.get(key) is None else str(dimensions[key])
        for key in _BREAKDOWN_DIMENSIONS[breakdown_group]
    )
    return {
        "environment": environment,
        "breakdown_group": breakdown_group,
        "entity_level": entity_level,
        "entity_id": str(entity_id),
        "business_id": business_id,
        "ad_account_id": ad_account_id,
        "date_start": raw_row.get("date_start"),
        "date_stop": raw_row.get("date_stop"),
        "currency": (
            raw_row.get("currency")
            or raw_row.get("account_currency")
            or currency
        ),
        "dimension_key": dimension_key,
        "dimensions_json": dimensions,
        "spend": _decimal_metric(raw_row.get("spend"), "spend"),
        "impressions": _integer_metric(raw_row.get("impressions"), "impressions"),
        "reach": _integer_metric(raw_row.get("reach"), "reach"),
        "clicks": _integer_metric(raw_row.get("clicks"), "clicks"),
        "ctr": _decimal_metric(raw_row.get("ctr"), "ctr"),
        "cpc": _decimal_metric(raw_row.get("cpc"), "cpc"),
        "cpm": _decimal_metric(raw_row.get("cpm"), "cpm"),
        "actions_json": raw_row.get("actions"),
        "action_values_json": raw_row.get("action_values"),
        "cost_per_action_json": raw_row.get("cost_per_action_type"),
        "attribution_setting": raw_row.get("attribution_setting"),
        "raw_json": dict(raw_row),
    }


def parse_meta_insight_row(
    raw_row: dict[str, Any],
    environment: str,
    entity_level: str,
    business_id: str | None = None,
    ad_account_id: str | None = None,
) -> dict[str, Any]:
    if entity_level not in _ENTITY_ID_FIELDS:
        raise ValueError("entity_level must be account, campaign, adset, or ad")
    if not isinstance(raw_row, dict):
        raise TypeError("raw_row must be a mapping")
    entity_id = raw_row.get(_ENTITY_ID_FIELDS[entity_level])
    if entity_id is None:
        entity_id = raw_row.get("id")
    if entity_id is None or str(entity_id).strip() == "":
        raise ValueError(f"Meta insight row is missing its {entity_level} ID")
    return {
        "environment": environment,
        "entity_level": entity_level,
        "entity_id": str(entity_id),
        "business_id": (
            business_id if business_id is not None else raw_row.get("business_id")
        ),
        "ad_account_id": (
            ad_account_id
            if ad_account_id is not None
            else raw_row.get("ad_account_id", raw_row.get("account_id"))
        ),
        "date_start": raw_row.get("date_start"),
        "date_stop": raw_row.get("date_stop"),
        "currency": raw_row.get("currency", raw_row.get("account_currency")),
        "spend": raw_row.get("spend"),
        "impressions": raw_row.get("impressions"),
        "reach": raw_row.get("reach"),
        "clicks": raw_row.get("clicks"),
        "ctr": raw_row.get("ctr"),
        "cpc": raw_row.get("cpc"),
        "cpm": raw_row.get("cpm"),
        "actions_json": raw_row.get("actions"),
        "action_values_json": raw_row.get("action_values"),
        "cost_per_action_json": raw_row.get("cost_per_action_type"),
        "attribution_setting": raw_row.get("attribution_setting"),
        "raw_json": dict(raw_row),
    }


def list_businesses(
    environment: str,
    owner_user_id: int | None = None,
) -> list[dict[str, Any]]:
    if owner_user_id is None:
        return meta_hierarchy_repo.list_businesses(environment)
    return meta_hierarchy_repo.list_businesses(environment, owner_user_id)


def list_ad_accounts(
    environment: str,
    business_id: str | None = None,
    owner_user_id: int | None = None,
) -> list[dict[str, Any]]:
    if owner_user_id is None:
        return meta_hierarchy_repo.list_ad_accounts(environment, business_id)
    return meta_hierarchy_repo.list_ad_accounts(
        environment,
        business_id,
        owner_user_id,
    )


def list_pages(
    environment: str,
    business_id: str | None = None,
    owner_user_id: int | None = None,
) -> list[dict[str, Any]]:
    if owner_user_id is None:
        return meta_hierarchy_repo.list_pages(environment, business_id)
    return meta_hierarchy_repo.list_pages(environment, business_id, owner_user_id)


def list_campaigns(
    environment: str,
    business_id: str | None = None,
    ad_account_id: str | None = None,
    owner_user_id: int | None = None,
) -> list[dict[str, Any]]:
    if owner_user_id is None:
        return meta_hierarchy_repo.list_campaigns(
            environment,
            business_id,
            ad_account_id,
        )
    return meta_hierarchy_repo.list_campaigns(
        environment,
        business_id,
        ad_account_id,
        owner_user_id,
    )


def list_adsets(
    environment: str,
    campaign_id: str | None = None,
    ad_account_id: str | None = None,
    business_id: str | None = None,
    owner_user_id: int | None = None,
) -> list[dict[str, Any]]:
    if owner_user_id is None:
        return meta_hierarchy_repo.list_adsets(
            environment,
            campaign_id,
            ad_account_id,
            business_id,
        )
    return meta_hierarchy_repo.list_adsets(
        environment,
        campaign_id,
        ad_account_id,
        business_id,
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
    if owner_user_id is None:
        return meta_hierarchy_repo.list_ads(
            environment,
            adset_id,
            campaign_id,
            ad_account_id,
            business_id,
        )
    return meta_hierarchy_repo.list_ads(
        environment,
        adset_id,
        campaign_id,
        ad_account_id,
        business_id,
        owner_user_id,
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
    if owner_user_id is None:
        return meta_hierarchy_repo.list_insights(
            environment,
            entity_level,
            entity_id,
            business_id,
            ad_account_id,
            date_start,
            date_stop,
        )
    return meta_hierarchy_repo.list_insights(
        environment,
        entity_level,
        entity_id,
        business_id,
        ad_account_id,
        date_start,
        date_stop,
        owner_user_id,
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
    return meta_hierarchy_repo.list_insight_breakdowns(
        environment,
        breakdown_group=breakdown_group,
        entity_level=entity_level,
        entity_id=entity_id,
        business_id=business_id,
        ad_account_id=ad_account_id,
        date_start=date_start,
        date_stop=date_stop,
        limit=limit,
        owner_user_id=owner_user_id,
    )


def get_hierarchy_summary(
    environment: str,
    business_id: str | None = None,
    entity_level: str = "campaign",
    owner_user_id: int | None = None,
) -> list[dict[str, Any]]:
    if owner_user_id is None:
        return meta_hierarchy_repo.get_hierarchy_summary(
            environment,
            business_id,
            entity_level,
        )
    return meta_hierarchy_repo.get_hierarchy_summary(
        environment,
        business_id,
        entity_level,
        owner_user_id,
    )


def create_local_node(
    node_type: str,
    environment: str,
    owner_user_id: int,
    current_user: dict[str, Any],
    parent_id: str | None,
    fields: dict[str, Any],
) -> dict[str, Any]:
    assert_workspace_write_access(current_user, owner_user_id)
    normalized_fields = dict(fields)
    for field in ("daily_budget", "lifetime_budget"):
        if field in normalized_fields:
            normalized_fields[field] = _decimal_metric(
                normalized_fields[field],
                field,
            )
    return meta_hierarchy_repo.create_local_node(
        node_type,
        environment,
        owner_user_id,
        parent_id,
        normalized_fields,
    )


def _assert_local_node_write_access(
    node_type: str,
    node_id: str,
    environment: str,
    owner_user_id: int,
    current_user: dict[str, Any],
) -> None:
    record = meta_hierarchy_repo.get_local_node(
        node_type,
        node_id,
        environment,
        owner_user_id,
    )
    if record is None:
        raise meta_hierarchy_repo.MetaHierarchyNodeNotFoundError(
            "The node was not found in this workspace."
        )
    assert_workspace_write_access(
        current_user,
        record.get("owner_user_id"),
    )


def update_local_node(
    node_type: str,
    node_id: str,
    environment: str,
    owner_user_id: int,
    current_user: dict[str, Any],
    fields: dict[str, Any],
) -> dict[str, Any]:
    _assert_local_node_write_access(
        node_type,
        node_id,
        environment,
        owner_user_id,
        current_user,
    )
    normalized_fields = dict(fields)
    for field in ("daily_budget", "lifetime_budget"):
        if field in normalized_fields:
            normalized_fields[field] = _decimal_metric(
                normalized_fields[field],
                field,
            )
    updated = meta_hierarchy_repo.update_local_node(
        node_type,
        node_id,
        environment,
        owner_user_id,
        normalized_fields,
    )
    if updated is None:
        raise meta_hierarchy_repo.MetaHierarchyNodeNotFoundError(
            "The node was not found in this workspace."
        )
    return updated


def duplicate_local_node(
    node_type: str,
    node_id: str,
    environment: str,
    owner_user_id: int,
    current_user: dict[str, Any],
    include_children: bool = True,
) -> tuple[dict[str, Any], dict[str, int]]:
    _assert_local_node_write_access(
        node_type,
        node_id,
        environment,
        owner_user_id,
        current_user,
    )
    duplicated, counts = meta_hierarchy_repo.duplicate_local_node(
        node_type,
        node_id,
        environment,
        owner_user_id,
        include_children,
    )
    if duplicated is None:
        raise meta_hierarchy_repo.MetaHierarchyNodeNotFoundError(
            "The node was not found in this workspace."
        )
    return duplicated, counts


def delete_local_node(
    node_type: str,
    node_id: str,
    environment: str,
    owner_user_id: int,
    current_user: dict[str, Any],
) -> dict[str, int]:
    _assert_local_node_write_access(
        node_type,
        node_id,
        environment,
        owner_user_id,
        current_user,
    )
    deleted = meta_hierarchy_repo.delete_local_node(
        node_type,
        node_id,
        environment,
        owner_user_id,
    )
    if deleted is None:
        raise meta_hierarchy_repo.MetaHierarchyNodeNotFoundError(
            "The node was not found in this workspace."
        )
    return deleted
