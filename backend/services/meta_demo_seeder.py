"""Deterministic, demo-only Meta Graph-shaped hierarchy fixtures."""

from datetime import datetime, timezone
from typing import Any

from backend.services.meta_hierarchy import parse_meta_insight_row
from database import meta_hierarchy_repo


_BUSINESSES = (
    {
        "business_id": "demo_business_morocco",
        "name": "Demo Morocco Portfolio",
        "status": "ACTIVE",
    },
    {
        "business_id": "demo_business_global",
        "name": "Demo Global Portfolio",
        "status": "ACTIVE",
    },
)
_ACCOUNTS = (
    {
        "ad_account_id": "act_demo_morocco_mad",
        "business_id": "demo_business_morocco",
        "name": "Demo Morocco MAD Account",
        "currency": "MAD",
        "timezone_name": "Africa/Casablanca",
    },
    {
        "ad_account_id": "act_demo_morocco_usd",
        "business_id": "demo_business_morocco",
        "name": "Demo Morocco USD Account",
        "currency": "USD",
        "timezone_name": "Africa/Casablanca",
    },
    {
        "ad_account_id": "act_demo_global_mad",
        "business_id": "demo_business_global",
        "name": "Demo Global MAD Account",
        "currency": "MAD",
        "timezone_name": "America/New_York",
    },
    {
        "ad_account_id": "act_demo_global_usd",
        "business_id": "demo_business_global",
        "name": "Demo Global USD Account",
        "currency": "USD",
        "timezone_name": "America/New_York",
    },
)
_PAGES = (
    {
        "page_id": "demo_page_morocco",
        "business_id": "demo_business_morocco",
        "name": "Demo Morocco Page",
        "category": "Product/service",
        "fan_count": 1200,
        "followers_count": 1350,
    },
    {
        "page_id": "demo_page_global",
        "business_id": "demo_business_global",
        "name": "Demo Global Page",
        "category": "Retail company",
        "fan_count": 0,
        "followers_count": None,
    },
)


def _account_rows() -> list[dict[str, Any]]:
    rows = []
    for account in _ACCOUNTS:
        rows.append({
            "environment": "demo",
            **account,
            "account_status": "ACTIVE",
            "amount_spent": 0,
            "balance": None,
            "raw_json": {
                "id": account["ad_account_id"],
                "account_id": account["ad_account_id"].removeprefix("act_"),
                "name": account["name"],
                "currency": account["currency"],
                "timezone_name": account["timezone_name"],
                "account_status": 1,
                "business": {
                    "id": account["business_id"],
                    "name": next(
                        business["name"]
                        for business in _BUSINESSES
                        if business["business_id"] == account["business_id"]
                    ),
                },
            },
        })
    return rows


def _campaign_hierarchy() -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    campaigns = []
    adsets = []
    ads = []
    for index, account in enumerate(_ACCOUNTS):
        campaign_id = f"demo_campaign_{index + 1}"
        adset_id = f"demo_adset_{index + 1}"
        ad_id = f"demo_ad_{index + 1}"
        objective = "OUTCOME_SALES" if index % 2 == 0 else "OUTCOME_ENGAGEMENT"
        campaign_raw = {
            "id": campaign_id,
            "account_id": account["ad_account_id"].removeprefix("act_"),
            "name": f"{account['name']} {objective} Campaign",
            "objective": objective,
            "status": "PAUSED",
            "effective_status": "PAUSED",
            "buying_type": "AUCTION",
            "daily_budget": "2500" if account["currency"] == "MAD" else "2500",
        }
        campaigns.append({
            "environment": "demo",
            "campaign_id": campaign_id,
            "ad_account_id": account["ad_account_id"],
            "business_id": account["business_id"],
            "name": campaign_raw["name"],
            "objective": objective,
            "status": campaign_raw["status"],
            "effective_status": campaign_raw["effective_status"],
            "daily_budget": campaign_raw["daily_budget"],
            "lifetime_budget": None,
            "buying_type": campaign_raw["buying_type"],
            "raw_json": campaign_raw,
        })
        targeting = {
            "geo_locations": {
                "countries": ["MA"] if account["currency"] == "MAD" else ["US"],
            },
            "age_min": 18,
            "age_max": 65,
        }
        adset_raw = {
            "id": adset_id,
            "campaign_id": campaign_id,
            "name": f"{account['name']} Prospecting Ad Set",
            "optimization_goal": (
                "OFFSITE_CONVERSIONS" if objective == "OUTCOME_SALES" else "POST_ENGAGEMENT"
            ),
            "billing_event": "IMPRESSIONS",
            "daily_budget": campaign_raw["daily_budget"],
            "targeting": targeting,
            "status": "PAUSED",
            "effective_status": "PAUSED",
        }
        adsets.append({
            "environment": "demo",
            "adset_id": adset_id,
            "campaign_id": campaign_id,
            "ad_account_id": account["ad_account_id"],
            "business_id": account["business_id"],
            "name": adset_raw["name"],
            "status": adset_raw["status"],
            "effective_status": adset_raw["effective_status"],
            "optimization_goal": adset_raw["optimization_goal"],
            "billing_event": adset_raw["billing_event"],
            "daily_budget": campaign_raw["daily_budget"],
            "lifetime_budget": None,
            "targeting_json": targeting,
            "raw_json": adset_raw,
        })
        creative = {
            "id": f"demo_creative_{index + 1}",
            "title": f"Discover {account['currency']} Demo",
            "body": "A safe, illustrative Meta hierarchy example.",
            "call_to_action_type": "LEARN_MORE",
            "thumbnail_url": "https://example.com/demo-thumbnail.jpg",
        }
        ad_raw = {
            "id": ad_id,
            "adset_id": adset_id,
            "campaign_id": campaign_id,
            "name": f"{account['name']} Demo Ad",
            "status": "PAUSED",
            "effective_status": "PAUSED",
            "creative": creative,
        }
        ads.append({
            "environment": "demo",
            "ad_id": ad_id,
            "adset_id": adset_id,
            "campaign_id": campaign_id,
            "ad_account_id": account["ad_account_id"],
            "business_id": account["business_id"],
            "creative_id": creative["id"],
            "name": ad_raw["name"],
            "status": ad_raw["status"],
            "effective_status": ad_raw["effective_status"],
            "creative_title": creative["title"],
            "creative_body": creative["body"],
            "call_to_action_type": creative["call_to_action_type"],
            "thumbnail_url": creative["thumbnail_url"],
            "raw_json": ad_raw,
        })
    return campaigns, adsets, ads


def _insight_rows(
    campaigns: list[dict[str, Any]],
    adsets: list[dict[str, Any]],
    ads: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    today = datetime.now(timezone.utc).date().isoformat()
    rows = []
    for index, account in enumerate(_ACCOUNTS):
        for level, entity in (
            ("account", account),
            ("campaign", campaigns[index]),
            ("adset", adsets[index]),
            ("ad", ads[index]),
        ):
            is_zero_case = index == 1
            is_waste_case = index == 1 and level == "campaign"
            raw = {
                "account_id": account["ad_account_id"].removeprefix("act_"),
                "date_start": today,
                "date_stop": today,
                "account_currency": account["currency"],
                "spend": 12 if is_waste_case else 0 if is_zero_case else 42.5,
                "impressions": 0 if is_zero_case else 1500,
                "reach": 0 if is_zero_case else 1100,
                "clicks": 0 if is_zero_case else 30,
                "ctr": 0 if is_zero_case else 2.0,
                "cpc": None if is_zero_case else 1.4167,
                "cpm": None if is_zero_case else 28.3333,
                "actions": [
                    {
                        "action_type": "onsite_conversion.messaging_conversation_started_7d",
                        "value": "0" if is_zero_case else "2",
                    },
                    {
                        "action_type": "purchase",
                        "value": "0" if is_zero_case else "1",
                    },
                    {
                        "action_type": "link_click",
                        "value": "0" if is_zero_case else "30",
                    },
                ],
                "cost_per_action_type": (
                    None
                    if is_zero_case
                    else [
                        {"action_type": "purchase", "value": "42.5000"},
                    ]
                ),
            }
            if level == "account":
                raw["account_id"] = account["ad_account_id"].removeprefix("act_")
            else:
                raw[f"{level}_id"] = entity[
                    {"campaign": "campaign_id", "adset": "adset_id", "ad": "ad_id"}[level]
                ]
            rows.append(parse_meta_insight_row(
                raw,
                environment="demo",
                entity_level=level,
                business_id=account["business_id"],
                ad_account_id=account["ad_account_id"],
            ))
    return rows


def seed_meta_demo_data(owner_user_id: int | None = None) -> dict[str, Any]:
    businesses = [
        {
            "environment": "demo",
            **business,
            "provider_id": None,
            "raw_json": {
                "id": business["business_id"],
                "name": business["name"],
                "verification_status": "verified",
            },
        }
        for business in _BUSINESSES
    ]
    pages = [
        {
            "environment": "demo",
            **page,
            "raw_json": {
                "id": page["page_id"],
                "name": page["name"],
                "category": page["category"],
                "fan_count": page["fan_count"],
                "followers_count": page["followers_count"],
            },
        }
        for page in _PAGES
    ]
    campaigns, adsets, ads = _campaign_hierarchy()
    insights = _insight_rows(campaigns, adsets, ads)
    accounts = _account_rows()
    if owner_user_id is not None:
        for rows in (businesses, accounts, pages, campaigns, adsets, ads, insights):
            for row in rows:
                row["owner_user_id"] = owner_user_id
    counts = {
        "businesses": meta_hierarchy_repo.upsert_businesses(businesses),
        "ad_accounts": meta_hierarchy_repo.upsert_ad_accounts(accounts),
        "pages": meta_hierarchy_repo.upsert_pages(pages),
        "campaigns": meta_hierarchy_repo.upsert_campaigns(campaigns),
        "adsets": meta_hierarchy_repo.upsert_adsets(adsets),
        "ads": meta_hierarchy_repo.upsert_ads(ads),
        "insights": meta_hierarchy_repo.upsert_insights(insights),
    }
    return {"environment": "demo", "counts": counts}


def reset_meta_demo_data(owner_user_id: int | None = None) -> dict[str, Any]:
    return {
        "environment": "demo",
        "deleted_rows": (
            meta_hierarchy_repo.delete_demo_rows()
            if owner_user_id is None
            else meta_hierarchy_repo.delete_demo_rows(owner_user_id)
        ),
    }
