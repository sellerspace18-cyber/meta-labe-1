"""
Read-only Meta Marketing API synchronization through meta/client.py.
"""

import json
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import config
from meta.client import MetaClientError, meta_get, meta_get_all
from meta.limits import RateLimitError, check_and_record

DATE_PRESETS = {"today", "yesterday", "last_7d", "last_30d"}
CAMPAIGN_FIELDS = (
    "id,name,status,effective_status,objective,buying_type,daily_budget,"
    "lifetime_budget,budget_remaining,start_time,stop_time"
)
INSIGHT_FIELDS = (
    "spend,impressions,reach,clicks,inline_link_clicks,ctr,cpc,cpm,"
    "frequency,actions,action_values,cost_per_action_type,purchase_roas"
)
AD_SET_FIELDS = (
    "id,name,status,effective_status,optimization_goal,billing_event,"
    "daily_budget,lifetime_budget,budget_remaining,targeting"
)
AD_FIELDS = (
    "id,name,status,effective_status,adset_id,campaign_id,"
    "creative{id,title,body,thumbnail_url,video_id}"
)
ACCOUNT_FIELDS = (
    "id,name,account_status,currency,amount_spent,balance,spend_cap,"
    "timezone_name,business_name"
)
DAILY_INSIGHT_FIELDS = (
    "account_id,campaign_id,ad_id,ad_name,date_start,spend,impressions,reach,"
    "clicks,ctr,cpc,cpm,frequency,actions,action_values,cost_per_action_type,"
    "purchase_roas,video_play_actions,video_p50_watched_actions,"
    "video_p100_watched_actions"
)
BREAKDOWN_INSIGHT_FIELDS = (
    "account_id,campaign_id,spend,impressions,clicks,ctr,actions,"
    "cost_per_action_type"
)


def _normalize_account_id(account_id: str) -> str:
    clean = account_id.strip()
    if not clean.startswith("act_"):
        clean = f"act_{clean}"
    return clean


def _number(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def _action_map(actions: Any) -> dict[str, float]:
    result: dict[str, float] = {}
    if not isinstance(actions, list):
        return result
    for action in actions:
        if not isinstance(action, dict):
            continue
        action_type = action.get("action_type")
        if action_type and action_type not in result:
            result[str(action_type)] = _number(action.get("value"))
    return result


def _result_priority(objective: str) -> tuple[str, ...]:
    goal = objective.upper()
    if any(word in goal for word in ("SALES", "CONVERSION", "CATALOG", "PURCHASE")):
        return (
            "offsite_conversion.fb_pixel_purchase", "purchase", "omni_purchase",
            "onsite_conversion.purchase",
        )
    if "LEAD" in goal:
        return ("lead", "offsite_conversion.fb_pixel_lead", "onsite_conversion.lead_grouped")
    if any(word in goal for word in ("MESSAG", "ENGAGEMENT")):
        return (
            "onsite_conversion.messaging_conversation_started_7d",
            "onsite_conversion.messaging_first_reply", "post_engagement",
        )
    if any(word in goal for word in ("TRAFFIC", "AWARENESS", "REACH")):
        return ("link_click", "landing_page_view")
    if "ENGAGEMENT" in goal:
        return ("post_engagement",)
    return (
        "offsite_conversion.fb_pixel_purchase", "purchase", "omni_purchase",
        "lead", "onsite_conversion.messaging_conversation_started_7d",
        "link_click", "post_engagement",
    )


def _primary_result(
    objective: str,
    actions: list[dict[str, Any]],
) -> tuple[int, str]:
    by_type = _action_map(actions)
    for action_type in _result_priority(objective):
        if action_type in by_type:
            return int(by_type[action_type]), action_type
    for action_type in _result_priority(""):
        if action_type in by_type:
            return int(by_type[action_type]), action_type
    return 0, ""


def _purchase_value(action_values: list[dict[str, Any]]) -> float:
    by_type = _action_map(action_values)
    for action_type in (
        "offsite_conversion.fb_pixel_purchase", "purchase",
        "omni_purchase", "onsite_conversion.purchase",
    ):
        if action_type in by_type:
            return by_type[action_type]
    return 0.0


def _minor_units(value: Any) -> float:
    return round(_number(value) / 100.0, 2)


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def _safe_content(value: Any) -> str:
    content = str(value or "")
    secrets = (
        config.META_ADS_TOKEN, config.META_APP_SECRET, config.META_PAGE_TOKEN,
        config.META_WHATSAPP_TOKEN, config.META_WHATSAPP_VERIFY_TOKEN,
        config.MYSQL_PASSWORD, *config.AI_API_KEYS.values(),
    )
    for secret in secrets:
        if secret:
            content = content.replace(secret, "[REDACTED]")
    return content


def _safe_thumbnail_url(value: Any) -> str:
    raw_url = _safe_content(value)
    if not raw_url:
        return ""
    parsed = urlsplit(raw_url)
    if (
        parsed.scheme != "https" or not parsed.netloc
        or parsed.username is not None or parsed.password is not None
    ):
        return ""
    return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, "", ""))


def _targeting_summary(targeting: Any) -> str:
    if not isinstance(targeting, dict):
        return ""
    summary: dict[str, Any] = {}
    for key in ("age_min", "age_max", "genders", "publisher_platforms",
                "facebook_positions", "instagram_positions", "messenger_positions",
                "audience_network_positions"):
        if targeting.get(key) not in (None, [], ""):
            summary[key] = targeting[key]
    geo = targeting.get("geo_locations")
    if isinstance(geo, dict):
        locations = {
            key: geo[key] for key in ("countries", "country_groups", "location_types")
            if geo.get(key)
        }
        if locations:
            summary["geo_locations"] = locations
    return json.dumps(summary, separators=(",", ":"), sort_keys=True) if summary else ""


def _action_value(actions: Any, action_type: str = "video_view") -> int:
    if not isinstance(actions, list):
        return 0
    return int(sum(
        _number(action.get("value"))
        for action in actions
        if isinstance(action, dict) and action.get("action_type") == action_type
    ))


def discover_ad_accounts() -> list[dict[str, Any]]:
    """Read and sanitize accessible ad account metadata from Meta."""
    config.reload_config()
    if not config.META_ADS_TOKEN:
        raise MetaClientError("ERROR [meta/ads.py]: META_ADS_TOKEN is empty in .env.")
    before_request = lambda: check_and_record("meta_account_discovery")
    discovered = meta_get_all(
        "me/adaccounts",
        config.META_ADS_TOKEN,
        params={"fields": ACCOUNT_FIELDS, "limit": 100},
        before_request=before_request,
    )
    return [
        {
            **account,
            "name": _safe_content(account.get("name") or ""),
            "business_name": _safe_content(account.get("business_name") or ""),
        }
        for account in discovered
    ]


def discover_pages() -> list[dict[str, Any]]:
    """Read accessible pages; missing page permissions are an expected empty result."""
    config.reload_config()
    if not config.META_PAGE_TOKEN and not config.META_ADS_TOKEN:
        return []
    token = config.META_ADS_TOKEN or config.META_PAGE_TOKEN
    try:
        return meta_get_all(
            "me/accounts",
            token,
            params={"fields": "id,name,category,fan_count", "limit": 100},
            before_request=lambda: check_and_record("meta_account_discovery"),
        )
    except MetaClientError as exc:
        if str(exc.code) in {"10", "200"}:
            return []
        raise


def fetch_ad_account(account: dict[str, Any], date_preset: str = "last_7d") -> dict[str, Any]:
    """Fetch and normalize an account's Meta data without writing application storage."""
    config.reload_config()
    if date_preset not in DATE_PRESETS:
        raise MetaClientError(f"ERROR [meta/ads.py]: Unsupported date preset: {date_preset}.")

    token = config.META_ADS_TOKEN
    if not token:
        raise MetaClientError("ERROR [meta/ads.py]: META_ADS_TOKEN is empty in .env.")

    raw_id = str(account.get("id", ""))
    if not raw_id or "REPLACE_WITH" in raw_id:
        raise MetaClientError(
            "ERROR [meta/ads.py]: Set a real Ad Account ID in accounts.json first."
        )

    account_id = _normalize_account_id(raw_id)
    account_name = str(account.get("name", account_id))
    limit = int(account.get("rate_limit_per_hour", 30))

    def record_request() -> None:
        check_and_record(account_id, limit)

    record_request()
    account_data = meta_get(
        account_id,
        token,
        params={"fields": ACCOUNT_FIELDS},
    )
    account_name = _safe_content(account_data.get("name") or account_name)
    currency = str(account_data.get("currency") or "")
    normalized_account = {
        "account_id": account_id,
        "name": account_name,
        "account_status": account_data.get("account_status", ""),
        "currency": currency,
        "amount_spent": _minor_units(account_data.get("amount_spent")),
        "balance": _minor_units(account_data.get("balance")),
        "spend_cap": _minor_units(account_data.get("spend_cap")),
        "timezone_name": account_data.get("timezone_name", ""),
        "business_name": _safe_content(account_data.get("business_name", "")),
    }
    fields = (
        f"{CAMPAIGN_FIELDS},insights.date_preset({date_preset})"
        f"{{{INSIGHT_FIELDS}}}"
    )
    campaigns = meta_get_all(
        f"{account_id}/campaigns",
        token,
        params={"fields": fields, "limit": 100},
        before_request=record_request,
    )
    objective_by_campaign = {
        str(campaign.get("id", "")): str(campaign.get("objective", ""))
        for campaign in campaigns
    }

    rows_to_save: list[dict[str, Any]] = []
    for campaign in campaigns:
        insight_rows = campaign.get("insights", {}).get("data", [])
        insight = insight_rows[0] if insight_rows else {}
        actions = insight.get("actions", [])
        action_values = insight.get("action_values", [])
        objective = str(campaign.get("objective", ""))
        results, _ = _primary_result(objective, actions)
        spend = _number(insight.get("spend"))
        cost_per_result = spend / results if results else 0.0
        purchase_value = _purchase_value(action_values)
        roas = purchase_value / spend if purchase_value and spend else 0.0

        rows_to_save.append(
            {
                "campaign_id": str(campaign["id"]),
                "account_id": account_id,
                "account_name": account_name,
                "name": _safe_content(campaign.get("name", "Unnamed")),
                "status": campaign.get("status", "UNKNOWN"),
                "effective_status": campaign.get("effective_status", campaign.get("status", "UNKNOWN")),
                "objective": objective,
                "buying_type": campaign.get("buying_type", ""),
                "daily_budget": _minor_units(campaign.get("daily_budget")),
                "lifetime_budget": _minor_units(campaign.get("lifetime_budget")),
                "budget_remaining": _minor_units(campaign.get("budget_remaining")),
                "start_time": campaign.get("start_time", ""),
                "stop_time": campaign.get("stop_time", ""),
                "spend": round(spend, 2),
                "results": results,
                "cost_per_result": round(cost_per_result, 2),
                "reach": int(_number(insight.get("reach"))),
                "impressions": int(_number(insight.get("impressions"))),
                "clicks": int(_number(insight.get("clicks"))),
                "inline_link_clicks": int(_number(insight.get("inline_link_clicks"))),
                "ctr": _number(insight.get("ctr")),
                "cpc": _number(insight.get("cpc")),
                "cpm": _number(insight.get("cpm")),
                "frequency": _number(insight.get("frequency")),
                "actions": actions,
                "action_values": action_values,
                "cost_per_action_type": insight.get("cost_per_action_type", []),
                "roas": round(roas, 4),
                "currency": currency,
                "date_preset": date_preset,
            }
        )

    ad_set_fields = (
        f"{AD_SET_FIELDS},insights.date_preset({date_preset})"
        f"{{{INSIGHT_FIELDS}}}"
    )
    ad_sets = meta_get_all(
        f"{account_id}/adsets",
        token,
        params={"fields": ad_set_fields, "limit": 100},
        before_request=record_request,
    )
    ad_set_rows: list[dict[str, Any]] = []
    for ad_set in ad_sets:
        insight_rows = ad_set.get("insights", {}).get("data", [])
        insight = insight_rows[0] if insight_rows else {}
        actions = insight.get("actions", []) if isinstance(insight.get("actions", []), list) else []
        action_values = insight.get("action_values", []) if isinstance(insight.get("action_values", []), list) else []
        spend = _number(insight.get("spend"))
        purchase_value = _purchase_value(action_values)
        roas = purchase_value / spend if purchase_value and spend else 0.0
        ad_set_rows.append({
            "ad_set_id": str(ad_set["id"]),
            "campaign_id": str(ad_set.get("campaign_id", "")),
            "account_id": account_id,
            "date_preset": date_preset,
            "name": _safe_content(ad_set.get("name", "Unnamed")),
            "status": ad_set.get("status", "UNKNOWN"),
            "effective_status": ad_set.get("effective_status", ad_set.get("status", "UNKNOWN")),
            "optimization_goal": ad_set.get("optimization_goal", ""),
            "billing_event": ad_set.get("billing_event", ""),
            "daily_budget": _minor_units(ad_set.get("daily_budget")),
            "lifetime_budget": _minor_units(ad_set.get("lifetime_budget")),
            "budget_remaining": _minor_units(ad_set.get("budget_remaining")),
            "currency": currency,
            "spend": round(spend, 2),
            "impressions": int(_number(insight.get("impressions"))),
            "reach": int(_number(insight.get("reach"))),
            "clicks": int(_number(insight.get("clicks"))),
            "ctr": _number(insight.get("ctr")),
            "cpc": _number(insight.get("cpc")),
            "cpm": _number(insight.get("cpm")),
            "frequency": _number(insight.get("frequency")),
            "actions": actions,
            "action_values": action_values,
            "roas": round(roas, 4),
            "targeting_summary": _targeting_summary(ad_set.get("targeting")),
        })

    ad_fields = (
        f"{AD_FIELDS},insights.date_preset({date_preset})"
        f"{{{INSIGHT_FIELDS}}}"
    )
    ads = meta_get_all(
        f"{account_id}/ads",
        token,
        params={"fields": ad_fields, "limit": 100},
        before_request=record_request,
    )
    ad_rows: list[dict[str, Any]] = []
    for ad in ads:
        insight_rows = ad.get("insights", {}).get("data", [])
        insight = insight_rows[0] if insight_rows else {}
        actions = insight.get("actions", []) if isinstance(insight.get("actions", []), list) else []
        action_values = insight.get("action_values", []) if isinstance(insight.get("action_values", []), list) else []
        spend = _number(insight.get("spend"))
        purchase_value = _purchase_value(action_values)
        roas = purchase_value / spend if purchase_value and spend else 0.0
        creative = ad.get("creative") if isinstance(ad.get("creative"), dict) else {}
        ad_rows.append({
            "ad_id": str(ad["id"]),
            "ad_set_id": str(ad.get("adset_id", "")),
            "campaign_id": str(ad.get("campaign_id", "")),
            "account_id": account_id,
            "date_preset": date_preset,
            "name": _safe_content(ad.get("name", "Unnamed")),
            "status": ad.get("status", "UNKNOWN"),
            "effective_status": ad.get("effective_status", ad.get("status", "UNKNOWN")),
            "creative_id": str(creative.get("id", "")),
            "creative_title": _safe_content(creative.get("title")),
            "creative_body": _safe_content(creative.get("body")),
            "creative_video_id": _safe_content(creative.get("video_id", "")),
            "thumbnail_url": _safe_thumbnail_url(creative.get("thumbnail_url")),
            "currency": currency,
            "spend": round(spend, 2),
            "impressions": int(_number(insight.get("impressions"))),
            "reach": int(_number(insight.get("reach"))),
            "clicks": int(_number(insight.get("clicks"))),
            "ctr": _number(insight.get("ctr")),
            "cpc": _number(insight.get("cpc")),
            "cpm": _number(insight.get("cpm")),
            "frequency": _number(insight.get("frequency")),
            "actions": actions,
            "action_values": action_values,
            "roas": round(roas, 4),
        })
    daily_insights = meta_get_all(
        f"{account_id}/insights",
        token,
        params={
            "level": "ad",
            "time_increment": 1,
            "date_preset": date_preset,
            "fields": DAILY_INSIGHT_FIELDS,
            "limit": 500,
        },
        before_request=record_request,
    )
    updated_at = _now_iso()
    daily_rows = []
    for insight in daily_insights:
        ad_id = str(insight.get("ad_id", ""))
        date_start = str(insight.get("date_start", ""))
        if not ad_id or not date_start:
            continue
        campaign_id = str(insight.get("campaign_id") or "")
        objective = objective_by_campaign.get(campaign_id, "")
        actions = insight.get("actions", [])
        action_values = insight.get("action_values", [])
        results, _ = _primary_result(objective, actions if isinstance(actions, list) else [])
        spend = _number(insight.get("spend"))
        purchase_value = _purchase_value(action_values if isinstance(action_values, list) else [])
        daily_rows.append({
            "ad_id": ad_id,
            "date_start": date_start,
            "campaign_id": campaign_id,
            "account_id": account_id,
            "ad_name": _safe_content(insight.get("ad_name")),
            "spend": round(spend, 2),
            "impressions": int(_number(insight.get("impressions"))),
            "reach": int(_number(insight.get("reach"))),
            "clicks": int(_number(insight.get("clicks"))),
            "ctr": _number(insight.get("ctr")),
            "cpc": _number(insight.get("cpc")),
            "cpm": _number(insight.get("cpm")),
            "frequency": _number(insight.get("frequency")),
            "results": results,
            "cost_per_result": round(spend / results, 4) if results else 0,
            "roas": round(purchase_value / spend, 4) if purchase_value and spend else 0,
            "video_3s_views": _action_value(insight.get("video_play_actions")),
            "video_p50": _action_value(insight.get("video_p50_watched_actions")),
            "video_p100": _action_value(insight.get("video_p100_watched_actions")),
            "updated_at": updated_at,
        })

    platform_data = meta_get_all(
        f"{account_id}/insights",
        token,
        params={
            "level": "campaign",
            "breakdowns": "publisher_platform,platform_position",
            "date_preset": date_preset,
            "fields": BREAKDOWN_INSIGHT_FIELDS,
            "limit": 500,
        },
        before_request=record_request,
    )
    platform_rows = []
    for insight in platform_data:
        campaign_id = str(insight.get("campaign_id") or "")
        objective = objective_by_campaign.get(campaign_id, "")
        actions = insight.get("actions", [])
        results, _ = _primary_result(objective, actions if isinstance(actions, list) else [])
        spend = _number(insight.get("spend"))
        platform_rows.append({
            "account_id": account_id,
            "campaign_id": campaign_id,
            "date_preset": date_preset,
            "publisher_platform": str(insight.get("publisher_platform", "")),
            "platform_position": str(insight.get("platform_position", "")),
            "spend": round(spend, 2),
            "impressions": int(_number(insight.get("impressions"))),
            "clicks": int(_number(insight.get("clicks"))),
            "ctr": _number(insight.get("ctr")),
            "results": results,
            "cost_per_result": round(spend / results, 4) if results else 0,
            "updated_at": updated_at,
        })

    audience_data = meta_get_all(
        f"{account_id}/insights",
        token,
        params={
            "level": "campaign",
            "breakdowns": "age,gender",
            "date_preset": date_preset,
            "fields": BREAKDOWN_INSIGHT_FIELDS,
            "limit": 500,
        },
        before_request=record_request,
    )
    audience_rows = []
    for insight in audience_data:
        campaign_id = str(insight.get("campaign_id") or "")
        objective = objective_by_campaign.get(campaign_id, "")
        actions = insight.get("actions", [])
        results, _ = _primary_result(objective, actions if isinstance(actions, list) else [])
        spend = _number(insight.get("spend"))
        audience_rows.append({
            "account_id": account_id,
            "campaign_id": campaign_id,
            "date_preset": date_preset,
            "age": str(insight.get("age", "")),
            "gender": str(insight.get("gender", "")),
            "spend": round(spend, 2),
            "impressions": int(_number(insight.get("impressions"))),
            "clicks": int(_number(insight.get("clicks"))),
            "results": results,
            "cost_per_result": round(spend / results, 4) if results else 0,
            "updated_at": updated_at,
        })
    return {
        "account": normalized_account,
        "campaigns": rows_to_save,
        "ad_sets": ad_set_rows,
        "ads": ad_rows,
        "daily_insights": daily_rows,
        "platform_insights": platform_rows,
        "audience_insights": audience_rows,
        "account_name": account_name,
        "date_preset": date_preset,
    }
