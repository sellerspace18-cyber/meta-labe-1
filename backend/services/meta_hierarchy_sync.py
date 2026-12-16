"""Explicit, isolated synchronization of Meta business hierarchy data."""

from typing import Any

from backend.services.error_tracker import record_service_error, sanitize_error_message
from backend.services.gateway import execute_external_call
from backend.services import meta_hierarchy
from database import meta_hierarchy_repo
from database.providers_repo import (
    get_provider,
    get_provider_runtime_config,
    list_provider_variables,
    reveal_variable,
)
from providers.meta.hierarchy_client import MetaHierarchyGraphClient


_INSIGHT_LEVELS = ("account", "campaign", "adset", "ad")
_TOKEN_KEYS = ("META_ADS_TOKEN", "META_ACCESS_TOKEN", "META_SANDBOX_ADS_TOKEN")


def _environment_provider_slug(environment: str) -> str:
    return "meta-sandbox" if environment == "sandbox" else "meta-production"


def _credentials_from_registry(registry: dict[str, Any]) -> dict[str, Any]:
    variables = registry.get("variables", {})
    if not isinstance(variables, dict):
        variables = {}
    token = next(
        (str(variables[key]).strip() for key in _TOKEN_KEYS if variables.get(key)),
        "",
    )
    if not token:
        raise RuntimeError("The configured Meta provider has no active access token.")
    provider = registry.get("provider", registry)
    provider_value = provider.get("id") if isinstance(provider, dict) else None
    return {
        "provider_id": int(provider_value) if provider_value is not None else None,
        "access_token": token,
        "api_version": str(variables.get("META_API_VERSION") or "v21.0"),
        "app_id": str(variables.get("META_APP_ID") or ""),
    }


def _resolve_credentials(provider_id: int | None, environment: str) -> dict[str, Any]:
    if provider_id is None:
        registry = get_provider_runtime_config(_environment_provider_slug(environment))
        if not registry:
            raise RuntimeError("An enabled Meta provider is not configured.")
        return _credentials_from_registry(registry)

    provider = get_provider(provider_id)
    if not provider or not provider.get("enabled") or provider.get("status") == "DISABLED":
        raise RuntimeError(f"Meta provider {provider_id} is unavailable.")
    variables: dict[str, str] = {}
    for variable in list_provider_variables(provider_id):
        if variable.get("status") != "ACTIVE":
            continue
        revealed = reveal_variable(provider_id, int(variable["id"]))
        if revealed:
            variables[str(revealed["var_key"])] = str(revealed["value"])
    token = next(
        (variables[key].strip() for key in _TOKEN_KEYS if variables.get(key)),
        "",
    )
    if not token:
        raise RuntimeError(f"Meta provider {provider_id} has no active access token.")
    return {
        "provider_id": provider_id,
        "access_token": token,
        "api_version": str(variables.get("META_API_VERSION") or "v21.0"),
        "app_id": str(variables.get("META_APP_ID") or ""),
    }


def _graph_client(credentials: dict[str, Any]) -> MetaHierarchyGraphClient:
    return MetaHierarchyGraphClient(
        credentials["access_token"],
        execute_external_call,
        api_version=credentials["api_version"],
        app_id=credentials["app_id"],
    )


def _entity_id(row: dict[str, Any], key: str) -> str:
    value = row.get(key)
    if value is None:
        value = row.get("id")
    if value is None or str(value).strip() == "":
        raise ValueError(f"Meta hierarchy row is missing its {key}.")
    return str(value)


def _account_id(value: Any) -> str:
    account_id = str(value)
    return account_id if account_id.startswith("act_") else f"act_{account_id}"


def _store_business(
    environment: str,
    business: dict[str, Any],
    provider_id: int | None,
) -> dict[str, Any]:
    business_id = _entity_id(business, "business_id")
    meta_hierarchy_repo.upsert_businesses({
        "environment": environment,
        "business_id": business_id,
        "name": business.get("name"),
        "status": business.get("status", business.get("verification_status")),
        "provider_id": provider_id,
        "raw_json": business,
    })
    return {**business, "business_id": business_id}


def _store_account(
    environment: str,
    business_id: str,
    raw: dict[str, Any],
) -> dict[str, Any]:
    account_id = _account_id(_entity_id(raw, "ad_account_id"))
    meta_hierarchy_repo.upsert_ad_accounts({
        "environment": environment,
        "ad_account_id": account_id,
        "business_id": business_id,
        "name": raw.get("name"),
        "currency": raw.get("currency"),
        "timezone_name": raw.get("timezone_name"),
        "account_status": (
            str(raw["account_status"]) if raw.get("account_status") is not None else None
        ),
        "amount_spent": raw.get("amount_spent"),
        "balance": raw.get("balance"),
        "raw_json": raw,
    })
    return {**raw, "ad_account_id": account_id}


def _store_campaign(
    environment: str,
    business_id: str,
    account_id: str,
    raw: dict[str, Any],
) -> dict[str, Any]:
    campaign_id = _entity_id(raw, "campaign_id")
    meta_hierarchy_repo.upsert_campaigns({
        "environment": environment,
        "campaign_id": campaign_id,
        "ad_account_id": account_id,
        "business_id": business_id,
        "name": raw.get("name"),
        "objective": raw.get("objective"),
        "status": raw.get("status"),
        "effective_status": raw.get("effective_status"),
        "daily_budget": raw.get("daily_budget"),
        "lifetime_budget": raw.get("lifetime_budget"),
        "buying_type": raw.get("buying_type"),
        "raw_json": raw,
    })
    return {**raw, "campaign_id": campaign_id}


def _store_adset(
    environment: str,
    business_id: str,
    account_id: str,
    campaign_id: str,
    raw: dict[str, Any],
) -> dict[str, Any]:
    adset_id = _entity_id(raw, "adset_id")
    meta_hierarchy_repo.upsert_adsets({
        "environment": environment,
        "adset_id": adset_id,
        "campaign_id": campaign_id,
        "ad_account_id": account_id,
        "business_id": business_id,
        "name": raw.get("name"),
        "status": raw.get("status"),
        "effective_status": raw.get("effective_status"),
        "optimization_goal": raw.get("optimization_goal"),
        "billing_event": raw.get("billing_event"),
        "daily_budget": raw.get("daily_budget"),
        "lifetime_budget": raw.get("lifetime_budget"),
        "targeting_json": raw.get("targeting"),
        "raw_json": raw,
    })
    return {**raw, "adset_id": adset_id}


def _store_ad(
    environment: str,
    business_id: str,
    account_id: str,
    campaign_id: str,
    adset_id: str,
    raw: dict[str, Any],
) -> None:
    ad_id = _entity_id(raw, "ad_id")
    creative = raw.get("creative")
    if not isinstance(creative, dict):
        creative = {}
    meta_hierarchy_repo.upsert_ads({
        "environment": environment,
        "ad_id": ad_id,
        "adset_id": adset_id,
        "campaign_id": campaign_id,
        "ad_account_id": account_id,
        "business_id": business_id,
        "creative_id": creative.get("id"),
        "name": raw.get("name"),
        "status": raw.get("status"),
        "effective_status": raw.get("effective_status"),
        "creative_title": creative.get("title"),
        "creative_body": creative.get("body"),
        "call_to_action_type": creative.get("call_to_action_type"),
        "thumbnail_url": creative.get("thumbnail_url"),
        "raw_json": raw,
    })


def _sync_business(
    environment: str,
    business_id: str,
    known_business: dict[str, Any] | None,
    credentials: dict[str, Any],
    date_preset: str,
    insight_levels: tuple[str, ...],
) -> dict[str, int]:
    client = _graph_client(credentials)
    known = dict(known_business or {})
    business = known.get("raw_json")
    if not isinstance(business, dict) or not business.get("id"):
        business = known
    if known.get("raw_json") is not None or not business.get("name"):
        business = client.fetch_business(business_id)
    business["business_id"] = business_id
    _store_business(environment, business, credentials["provider_id"])

    counts = {
        "businesses": 1,
        "ad_accounts": 0,
        "pages": 0,
        "campaigns": 0,
        "adsets": 0,
        "ads": 0,
        "insights": 0,
    }
    pages = client.fetch_pages(business_id)
    page_rows = []
    for page in pages:
        page_id = _entity_id(page, "page_id")
        page_rows.append({
            "environment": environment,
            "page_id": page_id,
            "business_id": business_id,
            "name": page.get("name"),
            "category": page.get("category"),
            "fan_count": page.get("fan_count"),
            "followers_count": page.get("followers_count"),
            "raw_json": page,
        })
    if page_rows:
        counts["pages"] = meta_hierarchy_repo.upsert_pages(page_rows)

    for raw_account in client.fetch_ad_accounts(business_id):
        account = _store_account(environment, business_id, raw_account)
        account_id = account["ad_account_id"]
        counts["ad_accounts"] += 1
        campaign_records = client.fetch_campaigns(account_id)
        for raw_campaign in campaign_records:
            campaign = _store_campaign(
                environment,
                business_id,
                account_id,
                raw_campaign,
            )
            campaign_id = campaign["campaign_id"]
            counts["campaigns"] += 1
            for raw_adset in client.fetch_adsets(campaign_id, account_id):
                adset = _store_adset(
                    environment,
                    business_id,
                    account_id,
                    campaign_id,
                    raw_adset,
                )
                adset_id = adset["adset_id"]
                counts["adsets"] += 1
                for raw_ad in client.fetch_ads(adset_id, account_id):
                    _store_ad(
                        environment,
                        business_id,
                        account_id,
                        campaign_id,
                        adset_id,
                        raw_ad,
                    )
                    counts["ads"] += 1

        for level in insight_levels:
            insight_rows = client.fetch_insights(account_id, level, date_preset)
            stored = [
                meta_hierarchy.parse_meta_insight_row(
                    raw,
                    environment,
                    level,
                    business_id=business_id,
                    ad_account_id=account_id,
                )
                for raw in insight_rows
            ]
            if stored:
                counts["insights"] += meta_hierarchy_repo.upsert_insights(stored)
    return counts


def sync_meta_hierarchy(
    environment: str = "production",
    business_ids: list[str] | None = None,
    provider_id: int | None = None,
    date_preset: str = "last_7d",
    levels: list[str] | None = None,
) -> dict[str, Any]:
    if environment not in meta_hierarchy_repo.ENVIRONMENTS:
        raise ValueError("environment must be production, sandbox, or demo")
    if environment == "demo":
        raise ValueError("Meta Graph sync is available only in production or sandbox.")
    if not date_preset.strip():
        raise ValueError("date_preset must not be empty")
    insight_levels = tuple(levels or _INSIGHT_LEVELS)
    invalid_levels = set(insight_levels) - set(_INSIGHT_LEVELS)
    if invalid_levels:
        raise ValueError(f"Unsupported insight levels: {', '.join(sorted(invalid_levels))}")

    stored = meta_hierarchy_repo.list_businesses(environment)
    known = {str(row["business_id"]): row for row in stored}
    targets = list(dict.fromkeys(str(value).strip() for value in (business_ids or []) if str(value).strip()))
    discovery_failure: str | None = None

    if not targets and known:
        targets = list(known)
    if not targets and not known:
        try:
            credentials = _resolve_credentials(provider_id, environment)
            discovered = _graph_client(credentials).fetch_businesses()
            for business in discovered:
                business_id = _entity_id(business, "business_id")
                known[business_id] = business
                targets.append(business_id)
        except Exception as error:
            discovery_failure = sanitize_error_message(error)
            record_service_error(
                "meta_hierarchy",
                "discover_businesses",
                error,
            )

    summaries: list[dict[str, Any]] = []
    if discovery_failure:
        summaries.append({
            "business_id": None,
            "status": "failed",
            "message": discovery_failure,
            "counts": {},
        })
    elif not targets:
        summaries.append({
            "business_id": None,
            "status": "skipped",
            "message": "No Meta Business Portfolios were discovered or selected.",
            "counts": {},
        })

    for business_id in targets:
        existing = known.get(business_id)
        selected_provider_id = (
            provider_id
            if provider_id is not None
            else existing.get("provider_id") if existing else None
        )
        try:
            credentials = _resolve_credentials(selected_provider_id, environment)
            counts = _sync_business(
                environment,
                business_id,
                existing,
                credentials,
                date_preset,
                insight_levels,
            )
            summaries.append({
                "business_id": business_id,
                "status": "synced",
                "message": None,
                "counts": counts,
            })
        except Exception as error:
            message = sanitize_error_message(error)
            record_service_error(
                "meta_hierarchy",
                f"sync_business:{business_id}",
                error,
            )
            summaries.append({
                "business_id": business_id,
                "status": "failed",
                "message": message,
                "counts": {},
            })

    return {
        "environment": environment,
        "businesses": summaries,
        "synced": sum(item["status"] == "synced" for item in summaries),
        "failed": sum(item["status"] == "failed" for item in summaries),
        "skipped": sum(item["status"] == "skipped" for item in summaries),
    }
