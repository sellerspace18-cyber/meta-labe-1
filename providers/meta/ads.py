"""
Read-only Meta Marketing API synchronization through meta/client.py.
"""

import json
from functools import partial
from datetime import datetime, timezone
from typing import Any, Callable
from urllib.parse import urlsplit, urlunsplit

import config
from providers.meta.client import MetaAPIError, meta_get, meta_get_all
from providers.meta.limits import check_and_record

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
    "creative{id,name,object_type,title,body,image_url,thumbnail_url,video_id,"
    "call_to_action_type,object_story_spec}"
)
CAMPAIGN_INSIGHT_FIELDS = f"campaign_id,{INSIGHT_FIELDS}"
AD_SET_INSIGHT_FIELDS = f"campaign_id,adset_id,{INSIGHT_FIELDS}"
AD_INSIGHT_FIELDS = (
    f"campaign_id,adset_id,ad_id,{INSIGHT_FIELDS},"
    "video_p25_watched_actions,video_p50_watched_actions,video_p75_watched_actions"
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
    "account_id,campaign_id,spend,impressions,clicks,reach,cpc,cpm,ctr,actions,"
    "purchase_roas,cost_per_action_type"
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


def _purchase_roas(purchase_roas: Any) -> float:
    by_type = _action_map(purchase_roas)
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


def _action_total(actions: Any) -> int:
    if not isinstance(actions, list):
        return 0
    return int(sum(
        _number(action.get("value"))
        for action in actions
        if isinstance(action, dict)
    ))


def _creative_type(creative: dict[str, Any]) -> str:
    story = creative.get("object_story_spec")
    if not isinstance(story, dict):
        story = {}
    link_data = story.get("link_data")
    if not isinstance(link_data, dict):
        link_data = {}
    video_data = story.get("video_data")
    photo_data = story.get("photo_data")
    children = link_data.get("child_attachments")
    object_type = str(creative.get("object_type") or "").upper()
    if object_type == "CAROUSEL" or (isinstance(children, list) and len(children) > 1):
        return "CAROUSEL"
    child_video = isinstance(children, list) and any(
        isinstance(child, dict) and child.get("video_id")
        for child in children
    )
    if (
        creative.get("video_id")
        or isinstance(video_data, dict)
        or child_video
        or object_type == "VIDEO"
    ):
        return "VIDEO"
    if (
        isinstance(photo_data, dict)
        or object_type in {"PHOTO", "IMAGE"}
    ):
        return "IMAGE"
    if object_type == "LINK" or link_data.get("link"):
        return "LINK"
    if creative.get("image_url") or link_data.get("picture"):
        return "IMAGE"
    if link_data or object_type == "SHARE":
        return "LINK"
    return "OTHER"


def _embedded_insight(entity: dict[str, Any]) -> dict[str, Any]:
    container = entity.get("insights")
    if not isinstance(container, dict):
        return {}
    rows = container.get("data")
    return rows[0] if isinstance(rows, list) and rows else {}


def fetch_ad_account(
    account: dict[str, Any],
    date_preset: str = "last_30d",
    *,
    access_token: str | None = None,
    api_version: str | None = None,
    app_id: str | None = None,
    before_request: Callable[[], None] | None = None,
    on_breakdowns_started: Callable[[], None] | None = None,
) -> dict[str, Any]:
    """Fetch and normalize an account's Meta data without writing application storage."""
    config.reload_config()
    if date_preset not in DATE_PRESETS:
        raise MetaAPIError("Unsupported date preset.")

    token = access_token or config.META_ADS_TOKEN
    if not token:
        raise MetaAPIError("Meta ads access is not configured.")

    raw_id = str(account.get("id", ""))
    if not raw_id or "REPLACE_WITH" in raw_id:
        raise MetaAPIError("A valid ad account ID is required.")

    account_id = _normalize_account_id(raw_id)
    account_name = str(account.get("name", account_id))
    limit = int(account.get("rate_limit_per_hour", 30))

    def record_request() -> None:
        if before_request is not None:
            before_request()
        check_and_record(account_id, limit)

    get_meta = partial(meta_get, api_version=api_version, app_id=app_id)
    get_meta_all = partial(meta_get_all, api_version=api_version, app_id=app_id)

    record_request()
    account_data = get_meta(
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
    campaigns = get_meta_all(
        f"{account_id}/campaigns",
        token,
        params={"fields": CAMPAIGN_FIELDS, "limit": 100},
        before_request=record_request,
    )
    campaign_insights = get_meta_all(
        f"{account_id}/insights",
        token,
        params={
            "level": "campaign",
            "date_preset": date_preset,
            "fields": CAMPAIGN_INSIGHT_FIELDS,
            "limit": 500,
        },
        before_request=record_request,
    )
    campaign_insights_by_id = {
        str(row.get("campaign_id", "")): row
        for row in campaign_insights
        if row.get("campaign_id")
    }
    objective_by_campaign = {
        str(campaign.get("id", "")): str(campaign.get("objective", ""))
        for campaign in campaigns
    }

    rows_to_save: list[dict[str, Any]] = []
    classified_campaigns: list[dict[str, Any]] = []
    for campaign in campaigns:
        campaign_id = str(campaign["id"])
        insight = campaign_insights_by_id.get(campaign_id) or _embedded_insight(campaign)
        actions = insight.get("actions", []) if isinstance(insight.get("actions", []), list) else []
        action_values = insight.get("action_values", []) if isinstance(insight.get("action_values", []), list) else []
        objective = str(campaign.get("objective", ""))
        results, _ = _primary_result(objective, actions)
        spend = _number(insight.get("spend"))
        cost_per_result = spend / results if results else 0.0
        roas = _purchase_roas(insight.get("purchase_roas"))
        campaign_row = {
            "campaign_id": campaign_id,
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
            "conversions": results,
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
        rows_to_save.append(campaign_row)
        classified_campaigns.append({
            key: campaign_row[key]
            for key in (
                "campaign_id", "name", "status", "objective", "daily_budget",
                "lifetime_budget", "spend", "impressions", "clicks", "reach",
                "frequency", "cpc", "cpm", "ctr", "conversions", "roas",
            )
        })

    ad_sets = get_meta_all(
        f"{account_id}/adsets",
        token,
        params={"fields": AD_SET_FIELDS, "limit": 100},
        before_request=record_request,
    )
    ad_set_insights = get_meta_all(
        f"{account_id}/insights",
        token,
        params={
            "level": "adset",
            "date_preset": date_preset,
            "fields": AD_SET_INSIGHT_FIELDS,
            "limit": 500,
        },
        before_request=record_request,
    )
    ad_set_insights_by_id = {
        str(row.get("adset_id", "")): row
        for row in ad_set_insights
        if row.get("adset_id")
    }
    ad_set_rows: list[dict[str, Any]] = []
    classified_adsets: list[dict[str, Any]] = []
    for ad_set in ad_sets:
        adset_id = str(ad_set["id"])
        insight = ad_set_insights_by_id.get(adset_id) or _embedded_insight(ad_set)
        actions = insight.get("actions", []) if isinstance(insight.get("actions", []), list) else []
        action_values = insight.get("action_values", []) if isinstance(insight.get("action_values", []), list) else []
        spend = _number(insight.get("spend"))
        roas = _purchase_roas(insight.get("purchase_roas"))
        targeting = ad_set.get("targeting") if isinstance(ad_set.get("targeting"), dict) else {}
        geo_locations = targeting.get("geo_locations")
        if not isinstance(geo_locations, dict):
            geo_locations = {}
        adset_row = {
            "ad_set_id": adset_id,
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
        }
        ad_set_rows.append(adset_row)
        classified_adsets.append({
            "adset_id": adset_id,
            "campaign_id": adset_row["campaign_id"],
            "name": adset_row["name"],
            "status": adset_row["status"],
            "optimization_goal": adset_row["optimization_goal"],
            "daily_budget": adset_row["daily_budget"],
            "age_min": targeting.get("age_min"),
            "age_max": targeting.get("age_max"),
            "genders": targeting.get("genders", []),
            "countries": geo_locations.get("countries", []),
            "platforms": targeting.get("publisher_platforms", []),
            "targeting_summary": adset_row["targeting_summary"],
            "spend": adset_row["spend"],
            "impressions": adset_row["impressions"],
            "clicks": adset_row["clicks"],
            "reach": adset_row["reach"],
            "frequency": adset_row["frequency"],
            "cpc": adset_row["cpc"],
            "cpm": adset_row["cpm"],
            "ctr": adset_row["ctr"],
            "conversions": _primary_result(
                objective_by_campaign.get(adset_row["campaign_id"], ""),
                actions,
            )[0],
            "roas": adset_row["roas"],
        })

    ads = get_meta_all(
        f"{account_id}/ads",
        token,
        params={"fields": AD_FIELDS, "limit": 100},
        before_request=record_request,
    )
    ad_insights = get_meta_all(
        f"{account_id}/insights",
        token,
        params={
            "level": "ad",
            "date_preset": date_preset,
            "fields": AD_INSIGHT_FIELDS,
            "limit": 500,
        },
        before_request=record_request,
    )
    ad_insights_by_id = {
        str(row.get("ad_id", "")): row
        for row in ad_insights
        if row.get("ad_id")
    }
    ad_rows: list[dict[str, Any]] = []
    classified_ads: list[dict[str, Any]] = []
    for ad in ads:
        ad_id = str(ad["id"])
        insight = ad_insights_by_id.get(ad_id) or _embedded_insight(ad)
        actions = insight.get("actions", []) if isinstance(insight.get("actions", []), list) else []
        action_values = insight.get("action_values", []) if isinstance(insight.get("action_values", []), list) else []
        spend = _number(insight.get("spend"))
        roas = _purchase_roas(insight.get("purchase_roas"))
        creative = ad.get("creative") if isinstance(ad.get("creative"), dict) else {}
        story = creative.get("object_story_spec")
        story = story if isinstance(story, dict) else {}
        link_data = story.get("link_data")
        link_data = link_data if isinstance(link_data, dict) else {}
        call_to_action = creative.get("call_to_action_type")
        if not call_to_action:
            action_data = link_data.get("call_to_action")
            call_to_action = (
                action_data.get("type", "")
                if isinstance(action_data, dict)
                else ""
            )
        image_url = _safe_thumbnail_url(
            creative.get("image_url") or link_data.get("picture")
        )
        ad_row = {
            "ad_id": ad_id,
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
            "image_url": image_url,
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
        }
        ad_rows.append(ad_row)
        classified_ads.append({
            "ad_id": ad_id,
            "adset_id": ad_row["ad_set_id"],
            "campaign_id": ad_row["campaign_id"],
            "name": ad_row["name"],
            "status": ad_row["status"],
            "creative_id": ad_row["creative_id"],
            "creative_type": _creative_type(creative),
            "creative_title": ad_row["creative_title"],
            "creative_body": ad_row["creative_body"],
            "call_to_action": _safe_content(call_to_action),
            "image_url": image_url,
            "thumbnail_url": ad_row["thumbnail_url"],
            "video_id": ad_row["creative_video_id"],
            "spend": ad_row["spend"],
            "impressions": ad_row["impressions"],
            "clicks": ad_row["clicks"],
            "reach": ad_row["reach"],
            "frequency": ad_row["frequency"],
            "cpc": ad_row["cpc"],
            "cpm": ad_row["cpm"],
            "ctr": ad_row["ctr"],
            "conversions": _primary_result(
                objective_by_campaign.get(ad_row["campaign_id"], ""),
                actions,
            )[0],
            "roas": ad_row["roas"],
            "video_p25": _action_total(insight.get("video_p25_watched_actions")),
            "video_p50": _action_total(insight.get("video_p50_watched_actions")),
            "video_p75": _action_total(insight.get("video_p75_watched_actions")),
        })
    daily_insights = get_meta_all(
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
        results, _ = _primary_result(objective, actions if isinstance(actions, list) else [])
        spend = _number(insight.get("spend"))
        roas = _purchase_roas(insight.get("purchase_roas"))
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
            "roas": round(roas, 4),
            "video_3s_views": _action_value(insight.get("video_play_actions")),
            "video_p50": _action_value(insight.get("video_p50_watched_actions")),
            "video_p100": _action_value(insight.get("video_p100_watched_actions")),
            "updated_at": updated_at,
        })

    if on_breakdowns_started is not None:
        on_breakdowns_started()
    platform_data = get_meta_all(
        f"{account_id}/insights",
        token,
        params={
            "level": "campaign",
            "breakdowns": "publisher_platform,device_platform",
            "date_preset": date_preset,
            "fields": BREAKDOWN_INSIGHT_FIELDS,
            "limit": 500,
        },
        before_request=record_request,
    )
    platform_rows = []
    classified_breakdowns = []
    for insight in platform_data:
        campaign_id = str(insight.get("campaign_id") or "")
        objective = objective_by_campaign.get(campaign_id, "")
        actions = insight.get("actions", [])
        results, _ = _primary_result(objective, actions if isinstance(actions, list) else [])
        spend = _number(insight.get("spend"))
        publisher_platform = str(insight.get("publisher_platform", ""))
        device_platform = str(insight.get("device_platform", ""))
        impressions = int(_number(insight.get("impressions")))
        clicks = int(_number(insight.get("clicks")))
        reach = int(_number(insight.get("reach")))
        cpc = _number(insight.get("cpc"))
        cpm = _number(insight.get("cpm"))
        ctr = _number(insight.get("ctr"))
        roas = _purchase_roas(insight.get("purchase_roas"))
        platform_rows.append({
            "account_id": account_id,
            "campaign_id": campaign_id,
            "date_preset": date_preset,
            "publisher_platform": publisher_platform,
            "platform_position": device_platform,
            "spend": round(spend, 2),
            "impressions": impressions,
            "clicks": clicks,
            "ctr": ctr,
            "results": results,
            "cost_per_result": round(spend / results, 4) if results else 0,
            "updated_at": updated_at,
        })
        classified_breakdowns.append({
            "campaign_id": campaign_id,
            "breakdown_type": "platform_device",
            "dimension_1": publisher_platform,
            "dimension_2": device_platform,
            "spend": round(spend, 2),
            "impressions": impressions,
            "clicks": clicks,
            "reach": reach,
            "cpc": cpc,
            "cpm": cpm,
            "ctr": ctr,
            "conversions": results,
            "roas": round(roas, 4),
        })

    audience_data = get_meta_all(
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
        impressions = int(_number(insight.get("impressions")))
        clicks = int(_number(insight.get("clicks")))
        reach = int(_number(insight.get("reach")))
        cpc = _number(insight.get("cpc"))
        cpm = _number(insight.get("cpm"))
        ctr = _number(insight.get("ctr"))
        roas = _purchase_roas(insight.get("purchase_roas"))
        age = str(insight.get("age", ""))
        gender = str(insight.get("gender", ""))
        audience_rows.append({
            "account_id": account_id,
            "campaign_id": campaign_id,
            "date_preset": date_preset,
            "age": age,
            "gender": gender,
            "spend": round(spend, 2),
            "impressions": impressions,
            "clicks": clicks,
            "results": results,
            "cost_per_result": round(spend / results, 4) if results else 0,
            "updated_at": updated_at,
        })
        classified_breakdowns.append({
            "campaign_id": campaign_id,
            "breakdown_type": "age_gender",
            "dimension_1": age,
            "dimension_2": gender,
            "spend": round(spend, 2),
            "impressions": impressions,
            "clicks": clicks,
            "reach": reach,
            "cpc": cpc,
            "cpm": cpm,
            "ctr": ctr,
            "conversions": results,
            "roas": round(roas, 4),
        })
    return {
        "account": normalized_account,
        "campaigns": rows_to_save,
        "ad_sets": ad_set_rows,
        "ads": ad_rows,
        "classified": {
            "campaigns": classified_campaigns,
            "adsets": classified_adsets,
            "ads": classified_ads,
            "breakdowns": classified_breakdowns,
        },
        "daily_insights": daily_rows,
        "platform_insights": platform_rows,
        "audience_insights": audience_rows,
        "account_name": account_name,
        "date_preset": date_preset,
    }
