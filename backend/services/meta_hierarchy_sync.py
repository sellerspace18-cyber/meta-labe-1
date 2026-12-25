"""Explicit, isolated synchronization of Meta business hierarchy data."""

from typing import Any

from backend.services.error_tracker import record_service_error, sanitize_error_message
from backend.services import meta_hierarchy
from backend.services.gateway import execute_external_call
from backend.services.meta_hierarchy_common import (
    credentials_from_registry,
    environment_provider_slug,
    graph_client,
    normalize_account_id,
    normalize_entity_id,
    persist_account,
    persist_ad,
    persist_adset,
    persist_business,
    persist_campaign,
    resolve_meta_credentials,
)
from backend.services.meta_requirements import (
    check_extraction_readiness,
    classify_meta_error,
)
from database import meta_hierarchy_repo


_INSIGHT_LEVELS = ("account", "campaign", "adset", "ad")
_BREAKDOWN_GROUPS = ("demographics", "geo", "placement", "device", "hourly")
_TOKEN_KEYS = ("META_ADS_TOKEN", "META_ACCESS_TOKEN", "META_SANDBOX_ADS_TOKEN")


def _environment_provider_slug(environment: str) -> str:
    return environment_provider_slug(environment)


def _credentials_from_registry(registry: dict[str, Any]) -> dict[str, Any]:
    return credentials_from_registry(
        registry,
        _TOKEN_KEYS,
        missing_token_message="The configured Meta provider has no active access token.",
    )


def _resolve_credentials(
    provider_id: int | None,
    environment: str,
    owner_user_id: int | None = None,
) -> dict[str, Any]:
    unavailable = "An enabled Meta provider is not configured." if provider_id is None else "explicit"
    return resolve_meta_credentials(
        provider_id,
        environment,
        _environment_provider_slug(environment),
        _TOKEN_KEYS,
        unavailable_message=unavailable,
        missing_token_message=f"Meta provider {provider_id} has no active access token.",
        registry_missing_token_message="The configured Meta provider has no active access token.",
        include_context=True,
        owner_user_id=owner_user_id,
    )


def _graph_client(credentials: dict[str, Any]):
    return graph_client(credentials, execute_external_call)


def _entity_id(row: dict[str, Any], key: str) -> str:
    return normalize_entity_id(row, key)


def _account_id(value: Any) -> str:
    account_id = str(value)
    return account_id if account_id.startswith("act_") else f"act_{account_id}"


def _store_business(
    environment: str,
    business: dict[str, Any],
    provider_id: int | None,
    owner_user_id: int | None = None,
) -> dict[str, Any]:
    return persist_business(environment, business, provider_id, owner_user_id)


def _store_account(
    environment: str,
    business_id: str,
    raw: dict[str, Any],
    owner_user_id: int | None = None,
) -> dict[str, Any]:
    return persist_account(environment, business_id, raw, owner_user_id)


def _store_campaign(
    environment: str,
    business_id: str,
    account_id: str,
    raw: dict[str, Any],
    currency: str | None,
    owner_user_id: int | None = None,
) -> dict[str, Any]:
    return persist_campaign(
        environment, business_id, account_id, raw, currency, owner_user_id,
    )


def _store_adset(
    environment: str,
    business_id: str,
    account_id: str,
    campaign_id: str,
    raw: dict[str, Any],
    currency: str | None,
    owner_user_id: int | None = None,
) -> dict[str, Any]:
    return persist_adset(
        environment, business_id, account_id, campaign_id, raw, currency,
        owner_user_id,
    )


def _store_ad(
    environment: str,
    business_id: str,
    account_id: str,
    campaign_id: str | None,
    adset_id: str | None,
    raw: dict[str, Any],
    owner_user_id: int | None = None,
) -> None:
    persist_ad(
        environment, business_id, account_id, campaign_id, adset_id, raw,
        owner_user_id,
    )


def _sync_business(
    environment: str,
    business_id: str,
    known_business: dict[str, Any] | None,
    credentials: dict[str, Any],
    date_preset: str,
    insight_levels: tuple[str, ...],
    breakdown_groups: tuple[str, ...],
) -> tuple[dict[str, int], list[str], dict[str, Any]]:
    client = _graph_client(credentials)
    known = dict(known_business or {})
    business = known.get("raw_json")
    if not isinstance(business, dict) or not business.get("id"):
        business = known
    if known.get("raw_json") is not None or not business.get("name"):
        business = client.fetch_business(business_id)
    business["business_id"] = business_id
    owner_user_id = credentials.get("owner_user_id")
    _store_business(environment, business, credentials["provider_id"], owner_user_id)

    counts = {
        "businesses": 1,
        "ad_accounts": 0,
        "pages": 0,
        "campaigns": 0,
        "adsets": 0,
        "ads": 0,
        "insights": 0,
        "insights_meta_returned": 0,
        "insights_saved": 0,
    }
    if breakdown_groups:
        counts["breakdowns"] = 0
        counts["breakdowns_meta_returned"] = 0
        counts["breakdowns_saved"] = 0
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
                    **(
                        {"owner_user_id": owner_user_id}
                        if owner_user_id is not None else {}
                    ),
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
            account = _store_account(
                environment, business_id, raw_account, owner_user_id,
            )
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
                    owner_user_id,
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
                    owner_user_id,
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
                    owner_user_id,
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
            counts["insights_meta_returned"] += len(insight_rows)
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
                                    owner_user_id,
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
            if owner_user_id is not None:
                for item in stored:
                    item["owner_user_id"] = owner_user_id
            if stored:
                upserted = attempt(
                    f"store_insights_{level}:{account_id}",
                    lambda: meta_hierarchy_repo.upsert_insights(stored),
                )
                if upserted is not None:
                    counts["insights"] += upserted
                    counts["insights_saved"] += upserted

        for breakdown_group in breakdown_groups:
            try:
                for level in _INSIGHT_LEVELS:
                    raw_rows = client.fetch_insights_breakdown(
                        account_id,
                        breakdown_group,
                        date_preset,
                        level=level,
                    )
                    counts["breakdowns_meta_returned"] += len(raw_rows)
                    parsed_rows = [
                        meta_hierarchy.parse_meta_breakdown_row(
                            raw,
                            environment,
                            breakdown_group,
                            level,
                            business_id,
                            account_id,
                            currency=account.get("currency"),
                        )
                        for raw in raw_rows
                    ]
                    if owner_user_id is not None:
                        for item in parsed_rows:
                            item["owner_user_id"] = owner_user_id
                    if parsed_rows:
                        saved = meta_hierarchy_repo.upsert_insight_breakdown(parsed_rows)
                        counts["breakdowns"] += saved
                        counts["breakdowns_saved"] += saved
            except Exception as error:
                record_failure(
                    f"breakdown_{breakdown_group}:{account_id}",
                    error,
                )
    return counts, failures, getattr(client, "throttle_usage", {})


def sync_meta_hierarchy(
    environment: str = "production",
    business_ids: list[str] | None = None,
    provider_id: int | None = None,
    date_preset: str = "last_7d",
    levels: list[str] | None = None,
    breakdown_groups: list[str] | None = None,
    owner_user_id: int | None = None,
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
    selected_breakdown_groups = tuple(dict.fromkeys(breakdown_groups or ()))
    invalid_breakdowns = set(selected_breakdown_groups) - set(_BREAKDOWN_GROUPS)
    if invalid_breakdowns:
        raise ValueError(
            "Unsupported breakdown groups: "
            f"{', '.join(sorted(invalid_breakdowns))}"
        )

    stored = (
        meta_hierarchy_repo.list_businesses(environment)
        if owner_user_id is None
        else meta_hierarchy_repo.list_businesses(environment, owner_user_id)
    )
    known = {str(row["business_id"]): row for row in stored}
    targets = list(dict.fromkeys(str(value).strip() for value in (business_ids or []) if str(value).strip()))
    discovery_failure: str | None = None

    if not targets and known:
        targets = list(known)
    if not targets and not known:
        try:
            credentials = (
                _resolve_credentials(provider_id, environment)
                if owner_user_id is None
                else _resolve_credentials(provider_id, environment, owner_user_id)
            )
            client = _graph_client(credentials)
            discovered = client.fetch_businesses()
            if not discovered:
                business_by_id: dict[str, dict[str, Any]] = {}
                for account in client.fetch_my_ad_accounts():
                    business = account.get("business")
                    if not isinstance(business, dict) or not business.get("id"):
                        continue
                    business_by_id.setdefault(str(business["id"]), business)
                discovered = list(business_by_id.values())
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
            credentials = (
                _resolve_credentials(selected_provider_id, environment)
                if owner_user_id is None
                else _resolve_credentials(
                    selected_provider_id,
                    environment,
                    owner_user_id,
                )
            )
            counts, failures, throttle_usage = _sync_business(
                environment,
                business_id,
                existing,
                credentials,
                date_preset,
                insight_levels,
                selected_breakdown_groups,
            )
            summaries.append({
                "business_id": business_id,
                "status": "partial" if failures else "synced",
                "message": "; ".join(failures) if failures else None,
                "counts": counts,
                "throttle_usage": throttle_usage,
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
        "breakdowns": sum(
            item.get("counts", {}).get("breakdowns", 0) for item in summaries
        ),
        "throttle_usage": {
            item["business_id"]: item["throttle_usage"]
            for item in summaries
            if item.get("business_id") is not None
            and "throttle_usage" in item
        },
    }


def extract_meta_breakdowns(
    environment: str = "production",
    *,
    ad_account_id: str | None = None,
    entity_id: str | None = None,
    entity_level: str | None = None,
    breakdown_groups: list[str] | None = None,
    provider_id: int | None = None,
    date_preset: str = "last_30d",
    since: str | None = None,
    until: str | None = None,
    owner_user_id: int | None = None,
) -> dict[str, Any]:
    groups = tuple(dict.fromkeys(breakdown_groups or _BREAKDOWN_GROUPS))
    invalid_groups = set(groups) - set(_BREAKDOWN_GROUPS)
    if invalid_groups:
        raise ValueError(
            "Unsupported breakdown groups: "
            f"{', '.join(sorted(invalid_groups))}"
        )
    if environment == "demo":
        raise ValueError("Meta Graph extraction is available only in production or sandbox.")
    if environment not in meta_hierarchy_repo.ENVIRONMENTS:
        raise ValueError("Unsupported Meta environment.")
    if not date_preset.strip():
        raise ValueError("date_preset must not be empty")
    if provider_id is None and owner_user_id is not None:
        try:
            resolved_credentials = _resolve_credentials(
                None,
                environment,
                owner_user_id,
            )
            provider_id = resolved_credentials["provider_id"]
        except Exception:
            provider_id = None

    account_rows = (
        meta_hierarchy_repo.list_ad_accounts(environment)
        if owner_user_id is None
        else meta_hierarchy_repo.list_ad_accounts(
            environment,
            owner_user_id=owner_user_id,
        )
    )
    selected_account_id = normalize_account_id(ad_account_id)
    selected_level = entity_level
    selected_entity_id = str(entity_id).strip() if entity_id is not None else None
    entity_record: dict[str, Any] = {}

    if selected_entity_id and selected_level is None:
        for level, rows, key in (
            ("account", account_rows, "ad_account_id"),
            (
                "campaign",
                meta_hierarchy_repo.list_campaigns(
                    environment,
                    **({"owner_user_id": owner_user_id} if owner_user_id is not None else {}),
                ),
                "campaign_id",
            ),
            (
                "adset",
                meta_hierarchy_repo.list_adsets(
                    environment,
                    **({"owner_user_id": owner_user_id} if owner_user_id is not None else {}),
                ),
                "adset_id",
            ),
            (
                "ad",
                meta_hierarchy_repo.list_ads(
                    environment,
                    **({"owner_user_id": owner_user_id} if owner_user_id is not None else {}),
                ),
                "ad_id",
            ),
        ):
            entity_record = next(
                (row for row in rows if str(row.get(key)) == selected_entity_id),
                {},
            )
            if entity_record:
                selected_level = level
                break
    if selected_entity_id and selected_level is not None:
        level_sources = {
            "campaign": (
                meta_hierarchy_repo.list_campaigns(
                    environment,
                    **({"owner_user_id": owner_user_id} if owner_user_id is not None else {}),
                ),
                "campaign_id",
            ),
            "adset": (
                meta_hierarchy_repo.list_adsets(
                    environment,
                    **({"owner_user_id": owner_user_id} if owner_user_id is not None else {}),
                ),
                "adset_id",
            ),
            "ad": (
                meta_hierarchy_repo.list_ads(
                    environment,
                    **({"owner_user_id": owner_user_id} if owner_user_id is not None else {}),
                ),
                "ad_id",
            ),
            "account": (account_rows, "ad_account_id"),
        }
        source = level_sources.get(selected_level)
        if source:
            entity_record = entity_record or next(
                (
                    row for row in source[0]
                    if str(row.get(source[1])) == selected_entity_id
                ),
                {},
            )
    if selected_level is None and selected_account_id:
        selected_level = "account"
    if selected_entity_id is None and selected_account_id:
        selected_entity_id = selected_account_id
    if selected_level not in {"account", "campaign", "adset", "ad"}:
        issue = classify_meta_error(
            ValueError("required target ID is missing or not present in the stored hierarchy"),
            "ad_account",
            provider_id,
        )
        issue["step"] = "resolve_target"
        return {
            "status": "blocked",
            "counts": {"breakdowns": 0, "meta_returned": 0, "breakdowns_saved": 0},
            "throttle_usage": {},
            "errors": [issue],
        }

    selected_account_id = selected_account_id or normalize_account_id(
        entity_record.get("ad_account_id")
    )
    readiness_node = {
        "account": "ad_account",
        "campaign": "campaign",
        "adset": "adset",
        "ad": "ad",
    }[selected_level]
    readiness = check_extraction_readiness(
        readiness_node,
        selected_entity_id,
        provider_id,
        environment,
        owner_user_id=owner_user_id,
    )
    if not readiness["ready"]:
        return {
            "status": "blocked",
            "counts": {"breakdowns": 0, "meta_returned": 0, "breakdowns_saved": 0},
            "throttle_usage": {},
            "errors": [
                {**issue, "step": "readiness"}
                for issue in readiness["issues"]
            ],
        }

    try:
        credentials = (
            _resolve_credentials(provider_id, environment)
            if owner_user_id is None
            else _resolve_credentials(provider_id, environment, owner_user_id)
        )
        client = _graph_client(credentials)
    except Exception as error:
        issue = classify_meta_error(error, readiness_node, provider_id)
        issue["step"] = "resolve_credentials"
        record_service_error("meta_hierarchy", "extract_breakdowns_credentials", error)
        blocked = issue["code"] in {"missing_token", "expired_token", "missing_permission"}
        return {
            "status": "blocked" if blocked else "failed",
            "counts": {"breakdowns": 0, "meta_returned": 0, "breakdowns_saved": 0},
            "throttle_usage": {},
            "errors": [issue],
        }

    selected_account_id = selected_account_id or normalize_account_id(
        credentials.get("ad_account_id")
    )
    account = next(
        (
            row for row in account_rows
            if _account_id(row.get("ad_account_id")) == selected_account_id
        ),
        {},
    )
    business_id = (
        entity_record.get("business_id")
        or account.get("business_id")
        or credentials.get("business_id")
    )
    if not selected_account_id:
        issue = classify_meta_error(
            ValueError("required ad_account_id is missing from the stored hierarchy"),
            "ad_account",
            provider_id,
        )
        issue["step"] = "resolve_account"
        return {
            "status": "blocked",
            "counts": {"breakdowns": 0, "meta_returned": 0, "breakdowns_saved": 0},
            "throttle_usage": {},
            "errors": [issue],
        }
    if not business_id:
        issue = classify_meta_error(
            ValueError("required business_id is missing from the stored hierarchy"),
            "ad_account",
            provider_id,
        )
        issue["step"] = "resolve_business"
        return {
            "status": "blocked",
            "counts": {"breakdowns": 0, "meta_returned": 0, "breakdowns_saved": 0},
            "throttle_usage": {},
            "errors": [issue],
        }

    count = 0
    meta_returned = 0
    successful_groups = 0
    errors: list[dict[str, Any]] = []
    for group in groups:
        try:
            if since and until:
                rows = client.fetch_insights_breakdown(
                    selected_entity_id,
                    group,
                    date_preset,
                    level=selected_level,
                    time_range={"since": since, "until": until},
                )
            else:
                rows = client.fetch_insights_breakdown(
                    selected_entity_id,
                    group,
                    date_preset,
                    level=selected_level,
                )
            meta_returned += len(rows)
            parsed = [
                meta_hierarchy.parse_meta_breakdown_row(
                    row,
                    environment,
                    group,
                    selected_level,
                    str(business_id),
                    str(selected_account_id),
                    currency=account.get("currency"),
                )
                for row in rows
            ]
            if owner_user_id is not None:
                for item in parsed:
                    item["owner_user_id"] = owner_user_id
            if parsed:
                count += meta_hierarchy_repo.upsert_insight_breakdown(parsed)
            successful_groups += 1
        except Exception as error:
            issue = classify_meta_error(error, readiness_node, provider_id)
            issue["step"] = f"breakdown_{group}"
            errors.append(issue)
            record_service_error("meta_hierarchy", f"extract_breakdown_{group}", error)
    status = (
        "partial" if errors and successful_groups
        else "failed" if errors
        else "ok"
    )
    return {
        "status": status,
        "counts": {
            "breakdowns": count,
            "meta_returned": meta_returned,
            "breakdowns_saved": count,
        },
        "throttle_usage": client.throttle_usage,
        "errors": errors,
    }
