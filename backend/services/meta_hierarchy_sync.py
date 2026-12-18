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
        "api_version": str(variables.get("META_API_VERSION") or "v26.0"),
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
        "api_version": str(variables.get("META_API_VERSION") or "v26.0"),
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
        "amount_spent": meta_hierarchy_repo.minor_to_major(
            raw.get("amount_spent"),
            raw.get("currency"),
        ),
        "balance": meta_hierarchy_repo.minor_to_major(
            raw.get("balance"),
            raw.get("currency"),
        ),
        "raw_json": raw,
    })
    return {**raw, "ad_account_id": account_id}


def _store_campaign(
    environment: str,
    business_id: str,
    account_id: str,
    raw: dict[str, Any],
    currency: str | None,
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
        "daily_budget": meta_hierarchy_repo.minor_to_major(
            raw.get("daily_budget"),
            currency,
        ),
        "lifetime_budget": meta_hierarchy_repo.minor_to_major(
            raw.get("lifetime_budget"),
            currency,
        ),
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
    currency: str | None,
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
        "daily_budget": meta_hierarchy_repo.minor_to_major(
            raw.get("daily_budget"),
            currency,
        ),
        "lifetime_budget": meta_hierarchy_repo.minor_to_major(
            raw.get("lifetime_budget"),
            currency,
        ),
        "targeting_json": raw.get("targeting"),
        "raw_json": raw,
    })
    return {**raw, "adset_id": adset_id}


def _store_ad(
    environment: str,
    business_id: str,
    account_id: str,
    campaign_id: str | None,
    adset_id: str | None,
    raw: dict[str, Any],
) -> None:
    campaign_id = str(raw.get("campaign_id") or campaign_id or "")
    adset_id = str(raw.get("adset_id") or adset_id or "")
    if not campaign_id or not adset_id:
        raise ValueError("Meta ad row is missing its campaign or ad set ID.")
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
) -> tuple[dict[str, int], list[str]]:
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
    failures: list[str] = []

    def record_failure(operation: str, error: Exception) -> None:
        message = sanitize_error_message(error)
        record_service_error(
            "meta_hierarchy",
            f"{operation}:{business_id}",
            error,
        )
        failures.append(f"{operation}: {message}")

    def attempt(operation: str, action: Any) -> Any:
        try:
            return action()
        except Exception as error:
            record_failure(operation, error)
            return None

    pages = attempt("fetch_pages", lambda: client.fetch_pages(business_id))
    if pages is not None:
        page_rows = []
        for page in pages:
            try:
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
            except Exception as error:
                record_failure("parse_page", error)
        if page_rows:
            stored_pages = attempt(
                "store_pages",
                lambda: meta_hierarchy_repo.upsert_pages(page_rows),
            )
            if stored_pages is not None:
                counts["pages"] += stored_pages

    raw_accounts = attempt(
        "fetch_ad_accounts",
        lambda: client.fetch_ad_accounts(business_id),
    )
    for raw_account in raw_accounts or []:
        try:
            account = _store_account(environment, business_id, raw_account)
        except Exception as error:
            record_failure("store_ad_account", error)
            continue
        account_id = account["ad_account_id"]
        counts["ad_accounts"] += 1

        campaign_records = attempt(
            f"fetch_campaigns:{account_id}",
            lambda: client.fetch_campaigns(account_id),
        )
        campaigns: dict[str, dict[str, Any]] = {}
        for raw_campaign in campaign_records or []:
            try:
                campaign = _store_campaign(
                    environment,
                    business_id,
                    account_id,
                    raw_campaign,
                    account.get("currency"),
                )
                campaigns[campaign["campaign_id"]] = campaign
                counts["campaigns"] += 1
            except Exception as error:
                record_failure(f"store_campaign:{account_id}", error)

        adset_records = attempt(
            f"fetch_adsets:{account_id}",
            lambda: client.fetch_adsets(account_id),
        )
        adsets: dict[str, dict[str, Any]] = {}
        for raw_adset in adset_records or []:
            try:
                campaign_id = str(raw_adset.get("campaign_id") or "")
                if not campaign_id and len(campaigns) == 1:
                    campaign_id = next(iter(campaigns))
                adset = _store_adset(
                    environment,
                    business_id,
                    account_id,
                    campaign_id,
                    raw_adset,
                    account.get("currency"),
                )
                adsets[adset["adset_id"]] = adset
                counts["adsets"] += 1
            except Exception as error:
                record_failure(f"store_adset:{account_id}", error)

        ad_records = attempt(
            f"fetch_ads:{account_id}",
            lambda: client.fetch_ads(account_id),
        )
        known_ads: set[str] = set()
        for raw_ad in ad_records or []:
            try:
                ad_id = _entity_id(raw_ad, "ad_id")
                adset_id = str(raw_ad.get("adset_id") or "")
                campaign_id = str(raw_ad.get("campaign_id") or "")
                if not adset_id and len(adsets) == 1:
                    adset_id = next(iter(adsets))
                if not campaign_id and adset_id in adsets:
                    campaign_id = str(adsets[adset_id].get("campaign_id") or "")
                _store_ad(
                    environment,
                    business_id,
                    account_id,
                    campaign_id,
                    adset_id,
                    raw_ad,
                )
                known_ads.add(ad_id)
                counts["ads"] += 1
            except Exception as error:
                record_failure(f"store_ad:{account_id}", error)

        for level in insight_levels:
            insight_rows = attempt(
                f"fetch_insights_{level}:{account_id}",
                lambda level=level: client.fetch_insights(
                    account_id,
                    level,
                    date_preset,
                ),
            )
            if insight_rows is None:
                continue
            stored: list[dict[str, Any]] = []
            attempted_unknown_ads: set[str] = set()
            for raw in insight_rows:
                if level == "ad":
                    ad_id = str(raw.get("ad_id") or "")
                    if (
                        ad_id
                        and ad_id not in known_ads
                        and ad_id not in attempted_unknown_ads
                    ):
                        attempted_unknown_ads.add(ad_id)
                        ad = attempt(
                            f"fetch_unknown_ad:{account_id}:{ad_id}",
                            lambda ad_id=ad_id: client.fetch_ad(ad_id, account_id),
                        )
                        if ad is not None:
                            try:
                                adset_id = str(ad.get("adset_id") or "")
                                campaign_id = str(ad.get("campaign_id") or "")
                                _store_ad(
                                    environment,
                                    business_id,
                                    account_id,
                                    campaign_id,
                                    adset_id,
                                    ad,
                                )
                                known_ads.add(ad_id)
                                counts["ads"] += 1
                            except Exception as error:
                                record_failure(
                                    f"store_unknown_ad:{account_id}:{ad_id}",
                                    error,
                                )
                try:
                    stored.append(meta_hierarchy.parse_meta_insight_row(
                        raw,
                        environment,
                        level,
                        business_id=business_id,
                        ad_account_id=account_id,
                    ))
                except Exception as error:
                    record_failure(f"parse_insight_{level}:{account_id}", error)
            if stored:
                upserted = attempt(
                    f"store_insights_{level}:{account_id}",
                    lambda: meta_hierarchy_repo.upsert_insights(stored),
                )
                if upserted is not None:
                    counts["insights"] += upserted
    return counts, failures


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
            counts, failures = _sync_business(
                environment,
                business_id,
                existing,
                credentials,
                date_preset,
                insight_levels,
            )
            summaries.append({
                "business_id": business_id,
                "status": "partial" if failures else "synced",
                "message": "; ".join(failures) if failures else None,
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

    synced = sum(item["status"] == "synced" for item in summaries)
    partial = sum(item["status"] == "partial" for item in summaries)
    failed = sum(item["status"] == "failed" for item in summaries)
    skipped = sum(item["status"] == "skipped" for item in summaries)
    overall_status = (
        "partial" if partial or (failed and synced)
        else "failed" if failed
        else "skipped" if skipped
        else "synced"
    )
    return {
        "environment": environment,
        "businesses": summaries,
        "status": overall_status,
        "synced": synced,
        "partial": partial,
        "failed": failed,
        "skipped": skipped,
    }
