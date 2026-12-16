"""Service wrappers and Meta Insights parsing for the hierarchy data layer."""

from typing import Any

from database import meta_hierarchy_repo


_ENTITY_ID_FIELDS = {
    "account": "account_id",
    "campaign": "campaign_id",
    "adset": "adset_id",
    "ad": "ad_id",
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
        "cost_per_action_json": raw_row.get("cost_per_action_type"),
        "raw_json": dict(raw_row),
    }


def list_businesses(environment: str) -> list[dict[str, Any]]:
    return meta_hierarchy_repo.list_businesses(environment)


def list_ad_accounts(
    environment: str,
    business_id: str | None = None,
) -> list[dict[str, Any]]:
    return meta_hierarchy_repo.list_ad_accounts(environment, business_id)


def list_pages(
    environment: str,
    business_id: str | None = None,
) -> list[dict[str, Any]]:
    return meta_hierarchy_repo.list_pages(environment, business_id)


def list_campaigns(
    environment: str,
    business_id: str | None = None,
    ad_account_id: str | None = None,
) -> list[dict[str, Any]]:
    return meta_hierarchy_repo.list_campaigns(
        environment,
        business_id,
        ad_account_id,
    )


def list_adsets(
    environment: str,
    campaign_id: str | None = None,
    ad_account_id: str | None = None,
    business_id: str | None = None,
) -> list[dict[str, Any]]:
    return meta_hierarchy_repo.list_adsets(
        environment,
        campaign_id,
        ad_account_id,
        business_id,
    )


def list_ads(
    environment: str,
    adset_id: str | None = None,
    campaign_id: str | None = None,
    ad_account_id: str | None = None,
    business_id: str | None = None,
) -> list[dict[str, Any]]:
    return meta_hierarchy_repo.list_ads(
        environment,
        adset_id,
        campaign_id,
        ad_account_id,
        business_id,
    )


def list_insights(
    environment: str,
    entity_level: str | None = None,
    entity_id: str | None = None,
    business_id: str | None = None,
    ad_account_id: str | None = None,
    date_start: str | None = None,
    date_stop: str | None = None,
) -> list[dict[str, Any]]:
    return meta_hierarchy_repo.list_insights(
        environment,
        entity_level,
        entity_id,
        business_id,
        ad_account_id,
        date_start,
        date_stop,
    )


def get_hierarchy_summary(
    environment: str,
    business_id: str | None = None,
    entity_level: str = "campaign",
) -> list[dict[str, Any]]:
    return meta_hierarchy_repo.get_hierarchy_summary(
        environment,
        business_id,
        entity_level,
    )
