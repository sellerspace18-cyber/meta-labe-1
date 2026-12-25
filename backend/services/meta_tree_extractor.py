"""Explicit targeted Meta extraction and read-only stored-tree assembly."""

from typing import Any

from backend.services import meta_hierarchy
from backend.services.error_tracker import record_service_error
from backend.services.gateway import execute_external_call
from backend.services.meta_requirements import (
    check_extraction_readiness,
    classify_meta_error,
    get_meta_requirements_catalog,
)
from backend.services.meta_hierarchy_common import (
    graph_client,
    normalize_account_id,
    normalize_entity_id,
    persist_account,
    persist_ad,
    persist_adset,
    persist_business,
    persist_campaign,
    resolve_meta_credentials,
    variables_map,
)
from database import meta_hierarchy_repo
from providers.meta.hierarchy_client import MetaHierarchyGraphClient


_TOKEN_KEYS = {
    "page": (
        "META_ACCESS_TOKEN",
        "META_ADS_TOKEN",
        "META_SANDBOX_ADS_TOKEN",
        "META_PAGE_TOKEN",
    ),
    "user_or_system_user": (
        "META_ADS_TOKEN",
        "META_ACCESS_TOKEN",
        "META_SANDBOX_ADS_TOKEN",
    ),
}
_COUNT_KEYS = (
    "profiles", "businesses", "ad_accounts", "pages", "campaigns",
    "adsets", "ads", "creatives", "insights",
    "insights_meta_returned", "insights_saved",
)


def _variables_map(registry: dict[str, Any]) -> dict[str, Any]:
    return variables_map(registry)


def _provider_slug(node_type: str, environment: str) -> str:
    spec = get_meta_requirements_catalog()[node_type]
    if environment == "sandbox" and spec["required_token_type"] != "page":
        return "meta-sandbox"
    return str(spec["noyau_provider_key"])


def _resolve_credentials(
    node_type: str,
    provider_id: int | None,
    environment: str,
    owner_user_id: int | None = None,
) -> dict[str, Any]:
    spec = get_meta_requirements_catalog()[node_type]
    provider_slug = _provider_slug(node_type, environment)
    return resolve_meta_credentials(
        provider_id,
        environment,
        provider_slug,
        _TOKEN_KEYS[spec["required_token_type"]],
        unavailable_message="Meta provider is not available.",
        missing_token_message="Meta access token is not configured.",
        include_context=True,
        owner_user_id=owner_user_id,
    )


def _graph_client(credentials: dict[str, Any]):
    return MetaHierarchyGraphClient(
        credentials["access_token"],
        execute_external_call,
        api_version=credentials["api_version"],
        app_id=credentials["app_id"],
    )


def _id(raw: dict[str, Any], field: str, fallback: Any = None) -> str:
    return normalize_entity_id(
        raw,
        field,
        missing_message=f"required id {field} is missing",
    )


def _account_id(value: Any) -> str | None:
    return normalize_account_id(value)


def _resolve_account_id(
    item: dict[str, Any],
    parent_ad_account_id: Any = None,
) -> str | None:
    return _account_id(
        item.get("account_id")
        or item.get("ad_account_id")
        or parent_ad_account_id
    )


def _safe_node_data(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: _safe_node_data(item)
            for key, item in value.items()
            if str(key).lower() != "access_token"
        }
    if isinstance(value, list):
        return [_safe_node_data(item) for item in value]
    return value


def _stored_node_rows(
    node_type: str,
    environment: str,
    owner_user_id: int | None,
) -> list[dict[str, Any]]:
    owner = {"owner_user_id": owner_user_id} if owner_user_id is not None else {}
    if node_type == "ad_account":
        return meta_hierarchy_repo.list_ad_accounts(environment, **owner)
    if node_type == "page":
        return meta_hierarchy_repo.list_pages(environment, **owner)
    if node_type == "campaign":
        return meta_hierarchy_repo.list_campaigns(environment, **owner)
    if node_type == "adset":
        return meta_hierarchy_repo.list_adsets(environment, **owner)
    if node_type == "ad":
        return meta_hierarchy_repo.list_ads(environment, **owner)
    return []


def _aggregate_discoveries(
    result: dict[str, Any],
    discoveries: list[dict[str, Any]],
) -> None:
    for discovered in discoveries:
        for key in result["counts"]:
            result["counts"][key] += discovered["counts"][key]
        result["errors"].extend(discovered["errors"])
    nodes = [
        discovered["extracted_node"]
        for discovered in discoveries
        if discovered["extracted_node"] is not None
    ]
    result["extracted_node"] = nodes[0] if len(nodes) == 1 else nodes or None
    result["status"] = (
        "partial"
        if any(issue.get("severity") != "INFO" for issue in result["errors"])
        or any(discovered["status"] != "ok" for discovered in discoveries)
        else "ok"
    )


def _account_context(
    environment: str,
    account_id: str | None,
    credentials: dict[str, Any],
) -> dict[str, Any]:
    owner_user_id = credentials.get("owner_user_id")
    accounts = (
        meta_hierarchy_repo.list_ad_accounts(environment)
        if owner_user_id is None
        else meta_hierarchy_repo.list_ad_accounts(
            environment,
            owner_user_id=owner_user_id,
        )
    )
    account = next(
        (
            row for row in accounts
            if _account_id(row.get("ad_account_id")) == account_id
        ),
        {},
    )
    return {
        "account_id": account_id,
        "business_id": account.get("business_id") or credentials.get("business_id"),
        "currency": account.get("currency"),
    }


def _store_raw_node(
    node_type: str,
    raw: dict[str, Any],
    environment: str,
    provider_id: int | None,
    owner_user_id: int | None = None,
) -> str:
    id_field = {
        "profile": "profile_id",
        "business": "business_id",
        "ad_account": "ad_account_id",
        "page": "page_id",
        "campaign": "campaign_id",
        "adset": "adset_id",
        "ad": "ad_id",
        "creative": "creative_id",
    }[node_type]
    node_id = _id(raw, id_field)
    meta_hierarchy_repo.upsert_extracted_node({
        "environment": environment,
        **(
            {"owner_user_id": owner_user_id}
            if owner_user_id is not None else {}
        ),
        "node_type": node_type,
        "node_id": node_id,
        "provider_id": provider_id,
        "raw_json": raw,
    })
    return node_id


def _unlinked_parent_issue(
    node_type: str,
    missing_item: str,
    provider_id: int | None,
) -> dict[str, Any]:
    issue = classify_meta_error(
        ValueError("required id is missing"),
        node_type,
        provider_id,
    )
    issue["step"] = f"persist_{node_type}"
    issue["missing_item"] = missing_item
    issue["message"] = (
        "The Meta node was saved, but its parent relationship is not known."
    )
    issue["how_to_fix"] = [
        f"Add or extract the required {missing_item} in Noyau Connections.",
        "Retry extraction after confirming the node's hierarchy parent.",
    ]
    return issue


def _record_step_error(
    errors: list[dict[str, Any]],
    error: BaseException | str,
    step: str,
    node_type: str,
    provider_id: int | None,
) -> dict[str, Any]:
    issue = classify_meta_error(error, node_type, provider_id, step=step)
    issue["step"] = step
    errors.append(issue)
    record_service_error("meta_tree_extractor", step, error)
    return issue


def _record_reported_issue(
    errors: list[dict[str, Any]],
    issue: dict[str, Any],
    step: str,
) -> None:
    issue["step"] = step
    errors.append(issue)
    record_service_error("meta_tree_extractor", step, issue["message"])


def _record_note(
    issues: list[dict[str, Any]],
    code: str,
    message: str,
    step: str,
    how_to_fix: list[str] | None = None,
) -> None:
    issues.append({
        "code": code,
        "severity": "INFO",
        "message": message,
        "step": step,
        "how_to_fix": how_to_fix or [],
    })


def _store_hierarchy_node(
    node_type: str,
    raw: dict[str, Any],
    environment: str,
    provider_id: int | None,
    context: dict[str, Any],
    owner_user_id: int | None = None,
) -> dict[str, Any]:
    source = dict(context)
    if not raw.get("name") and source.get("name"):
        raw["name"] = source["name"]
    if node_type in {"ad_account", "page"}:
        business = raw.get("business")
        source_business = source.get("business")
        if isinstance(source_business, dict):
            if not isinstance(business, dict):
                business = source_business
            elif not business.get("name") and source_business.get("name"):
                business = {**business, "name": source_business["name"]}
        if isinstance(business, dict):
            business = _safe_node_data(business)
        if isinstance(business, dict) and business.get("id"):
            persist_business(
                environment,
                business,
                provider_id,
                owner_user_id,
            )
            raw["business"] = business
    raw = _safe_node_data(raw)
    if node_type == "profile":
        node_id = _store_raw_node(
            node_type, raw, environment, provider_id, owner_user_id,
        )
        return {"id": node_id}
    if node_type == "creative":
        node_id = _store_raw_node(
            node_type, raw, environment, provider_id, owner_user_id,
        )
        return {"id": node_id}
    if node_type == "business":
        node_id = _id(raw, "business_id")
        persist_business(environment, raw, provider_id, owner_user_id)
        return {"id": node_id, "business_id": node_id}
    if node_type == "ad_account":
        node_id = _account_id(_id(raw, "ad_account_id"))
        business = raw.get("business")
        business_id = None
        if isinstance(business, dict):
            business_id = str(business["id"]) if business.get("id") else None
        business_id = (
            business_id
            or source.get("business_id")
            or raw.get("business_id")
        )
        if not business_id:
            businesses = (
                meta_hierarchy_repo.list_businesses(environment)
                if owner_user_id is None
                else meta_hierarchy_repo.list_businesses(
                    environment,
                    owner_user_id=owner_user_id,
                )
            )
            if len(businesses) == 1:
                business_id = str(businesses[0]["business_id"])
            else:
                business_id = (
                    f"unassigned:{owner_user_id or 'shared'}:"
                    f"{environment}:{node_id}"
                )
        persist_account(environment, str(business_id), raw, owner_user_id)
        return {
            "id": node_id,
            "account_id": node_id,
            "ad_account_id": node_id,
            "business_id": str(business_id),
        }
    if node_type == "page":
        node_id = _id(raw, "page_id")
        business = raw.get("business")
        business_id = (
            business.get("id")
            if isinstance(business, dict)
            else None
        ) or source.get("business_id") or raw.get("business_id")
        if not business_id:
            return {
                "id": _store_raw_node(
                    node_type, raw, environment, provider_id, owner_user_id,
                ),
                "_missing_parent": "META_BUSINESS_ID",
            }
        meta_hierarchy_repo.upsert_pages({
            "environment": environment,
            **(
                {"owner_user_id": owner_user_id}
                if owner_user_id is not None else {}
            ),
            "page_id": node_id,
            "business_id": str(business_id),
            "name": raw.get("name"),
            "category": raw.get("category"),
            "fan_count": raw.get("fan_count"),
            "followers_count": raw.get("followers_count"),
            "raw_json": raw,
        })
        return {"id": node_id, "page_id": node_id, "business_id": str(business_id)}
    if node_type == "campaign":
        node_id = _id(raw, "campaign_id")
        account_id = _resolve_account_id(raw, source.get("account_id"))
        account = _account_context(environment, account_id, source)
        business_id = raw.get("business_id") or source.get("business_id") or account.get("business_id")
        if not account_id or not business_id:
            missing = "META_AD_ACCOUNT_ID" if not account_id else "META_BUSINESS_ID"
            return {
                "id": _store_raw_node(
                    node_type, raw, environment, provider_id, owner_user_id,
                ),
                "_missing_parent": missing,
            }
        persist_campaign(
            environment,
            str(business_id),
            account_id,
            raw,
            account.get("currency"),
            owner_user_id,
        )
        return {
            "id": node_id,
            "campaign_id": node_id,
            "account_id": account_id,
            "business_id": str(business_id),
        }
    if node_type == "adset":
        node_id = _id(raw, "adset_id")
        campaign_id = str(raw.get("campaign_id") or source.get("campaign_id") or "")
        account_id = _resolve_account_id(raw, source.get("account_id"))
        account = _account_context(environment, account_id, source)
        business_id = raw.get("business_id") or source.get("business_id") or account.get("business_id")
        if not campaign_id or not account_id or not business_id:
            missing = (
                "campaign_id" if not campaign_id
                else "META_AD_ACCOUNT_ID" if not account_id
                else "META_BUSINESS_ID"
            )
            return {
                "id": _store_raw_node(
                    node_type, raw, environment, provider_id, owner_user_id,
                ),
                "_missing_parent": missing,
            }
        persist_adset(
            environment,
            str(business_id),
            account_id,
            campaign_id,
            raw,
            account.get("currency"),
            owner_user_id,
        )
        return {
            "id": node_id,
            "adset_id": node_id,
            "campaign_id": campaign_id,
            "account_id": account_id,
            "business_id": str(business_id),
        }
    if node_type == "ad":
        node_id = _id(raw, "ad_id")
        adset_id = str(raw.get("adset_id") or source.get("adset_id") or "")
        campaign_id = str(raw.get("campaign_id") or source.get("campaign_id") or "")
        account_id = _resolve_account_id(raw, source.get("account_id"))
        account = _account_context(environment, account_id, source)
        business_id = raw.get("business_id") or source.get("business_id") or account.get("business_id")
        if not adset_id or not campaign_id or not account_id or not business_id:
            missing = (
                "adset_id" if not adset_id
                else "campaign_id" if not campaign_id
                else "META_AD_ACCOUNT_ID" if not account_id
                else "META_BUSINESS_ID"
            )
            return {
                "id": _store_raw_node(
                    node_type, raw, environment, provider_id, owner_user_id,
                ),
                "_missing_parent": missing,
            }
        creative = raw.get("creative")
        if not isinstance(creative, dict):
            creative = {}
        persist_ad(
            environment,
            str(business_id),
            account_id,
            campaign_id,
            adset_id,
            raw,
            owner_user_id,
        )
        return {
            "id": node_id,
            "ad_id": node_id,
            "adset_id": adset_id,
            "campaign_id": campaign_id,
            "account_id": account_id,
            "business_id": str(business_id),
            "creative_id": creative.get("id"),
        }
    raise ValueError(f"Unsupported Meta node_type: {node_type}")


def _count_key(node_type: str) -> str:
    return {
        "profile": "profiles",
        "business": "businesses",
        "ad_account": "ad_accounts",
        "page": "pages",
        "campaign": "campaigns",
        "adset": "adsets",
        "ad": "ads",
        "creative": "creatives",
    }[node_type]


def _context_for(
    node_type: str,
    extracted: dict[str, Any],
    raw: dict[str, Any],
    credentials: dict[str, Any],
    environment: str,
) -> dict[str, Any]:
    context = {
        "business_id": extracted.get("business_id") or raw.get("business_id")
        or credentials.get("business_id"),
        "account_id": _resolve_account_id(
            extracted,
            _resolve_account_id(raw, credentials.get("ad_account_id")),
        ),
        "campaign_id": extracted.get("campaign_id") or raw.get("campaign_id"),
        "adset_id": extracted.get("adset_id") or raw.get("adset_id"),
    }
    account_context = _account_context(
        environment,
        context["account_id"],
        credentials,
    )
    if not context["business_id"]:
        context["business_id"] = account_context.get("business_id")
    context["currency"] = account_context.get("currency")
    owner_user_id = credentials.get("owner_user_id")
    if node_type == "adset":
        stored = next(
            (
                row for row in meta_hierarchy_repo.list_adsets(
                    environment,
                    **(
                        {"owner_user_id": owner_user_id}
                        if owner_user_id is not None else {}
                    ),
                )
                if str(row.get("adset_id")) == str(extracted.get("adset_id"))
            ),
            {},
        )
        context["campaign_id"] = context["campaign_id"] or stored.get("campaign_id")
    if node_type == "page":
        stored = next(
            (
                row for row in meta_hierarchy_repo.list_pages(
                    environment,
                    **(
                        {"owner_user_id": owner_user_id}
                        if owner_user_id is not None else {}
                    ),
                )
                if str(row.get("page_id")) == str(
                    raw.get("page_id", raw.get("id"))
                )
            ),
            {},
        )
        context["business_id"] = context["business_id"] or stored.get("business_id")
    if node_type == "ad":
        stored = next(
            (
                row for row in meta_hierarchy_repo.list_ads(
                    environment,
                    **(
                        {"owner_user_id": owner_user_id}
                        if owner_user_id is not None else {}
                    ),
                )
                if str(row.get("ad_id")) == str(extracted.get("ad_id"))
            ),
            {},
        )
        context["adset_id"] = context["adset_id"] or stored.get("adset_id")
        context["campaign_id"] = context["campaign_id"] or stored.get("campaign_id")
    return context


def extract_meta_node(
    node_type: str,
    target_id: Any = None,
    provider_id: int | None = None,
    environment: str = "production",
    include_children: bool = False,
    include_insights: bool = False,
    date_preset: str = "last_7d",
    owner_user_id: int | None = None,
    _parent_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Fetch and persist one explicitly selected Meta node and optional edges."""
    readiness = check_extraction_readiness(
        node_type,
        target_id,
        provider_id,
        environment=environment,
        owner_user_id=owner_user_id,
    )
    counts = {key: 0 for key in _COUNT_KEYS}
    result: dict[str, Any] = {
        "status": "blocked",
        "counts": counts,
        "extracted_node": None,
        "errors": [],
    }
    for issue in readiness["issues"]:
        _record_reported_issue(result["errors"], dict(issue), "check_readiness")
    if not readiness["ready"]:
        return result
    if environment == "demo":
        _record_step_error(
            result["errors"],
            RuntimeError("Meta extraction is not available in demo"),
            "check_environment",
            node_type,
            provider_id,
        )
        result["status"] = "blocked"
        return result
    try:
        credentials = _resolve_credentials(
            node_type,
            provider_id,
            environment,
            owner_user_id,
        )
    except Exception as error:
        _record_step_error(
            result["errors"], error, "resolve_credentials", node_type, provider_id,
        )
        return result

    try:
        client = _graph_client(credentials)
    except Exception as error:
        _record_step_error(
            result["errors"],
            error,
            "create_client",
            node_type,
            credentials["provider_id"],
        )
        return result
    target_missing = target_id is None or str(target_id).strip() == ""
    target_id = None if target_missing else str(target_id).strip()
    if target_missing and node_type == "business":
        try:
            businesses = client.fetch_businesses()
        except Exception as error:
            _record_step_error(
                result["errors"],
                error,
                "fetch_businesses",
                node_type,
                credentials["provider_id"],
            )
            result["status"] = "failed"
            return result
        if not businesses:
            try:
                discovered_accounts = client.fetch_my_ad_accounts()
            except Exception as error:
                _record_step_error(
                    result["errors"],
                    error,
                    "fallback_businesses_from_ad_accounts",
                    node_type,
                    credentials["provider_id"],
                )
                result["status"] = "failed"
                return result
            by_business_id: dict[str, dict[str, Any]] = {}
            for account in discovered_accounts:
                business = account.get("business")
                if not isinstance(business, dict):
                    continue
                business_id = business.get("id")
                if business_id is not None and str(business_id).strip():
                    by_business_id.setdefault(str(business_id), business)
            businesses = list(by_business_id.values())
        if not businesses:
            if result["errors"]:
                result["status"] = "partial"
                return result
            else:
                _record_note(
                    result["errors"],
                    "empty_businesses",
                    "Meta returned no businesses and no business-linked ad accounts "
                    "for this access token.",
                    "fetch_businesses",
                    [
                        "Check that this token can access a Meta Business Portfolio.",
                        "Confirm the token has business_management and ads_read access.",
                    ],
                )
                result["status"] = "ok"
                return result
        discovered_results = []
        for business in businesses:
            business_id = business.get("id") or business.get("business_id")
            if not business_id:
                _record_step_error(
                    result["errors"],
                    ValueError("discovered business is missing its id"),
                    "parse_businesses",
                    node_type,
                    credentials["provider_id"],
                )
                continue
            try:
                persist_business(
                    environment,
                    business,
                    credentials["provider_id"],
                    owner_user_id,
                )
            except Exception as error:
                _record_step_error(
                    result["errors"],
                    error,
                    "persist_discovered_business",
                    node_type,
                    credentials["provider_id"],
                )
            discovered_results.append(
                extract_meta_node(
                    node_type,
                    str(business_id),
                    provider_id,
                    environment,
                    include_children,
                    include_insights,
                    date_preset,
                    owner_user_id,
                    {"name": business.get("name")},
                )
            )
        _aggregate_discoveries(result, discovered_results)
        if any(issue.get("severity") != "INFO" for issue in result["errors"]):
            result["status"] = "partial"
        return result

    if target_missing and node_type == "ad_account":
        try:
            accounts = client.fetch_my_ad_accounts()
        except Exception as error:
            _record_step_error(
                result["errors"],
                error,
                "discover_ad_accounts",
                node_type,
                credentials["provider_id"],
            )
            result["status"] = "failed"
            return result
        discoveries = []
        known_businesses = _stored_node_rows("business", environment, owner_user_id)
        for account in accounts:
            account_id = account.get("id") or account.get("account_id")
            if not account_id:
                _record_step_error(
                    result["errors"],
                    ValueError("discovered ad account is missing its id"),
                    "parse_ad_accounts",
                    node_type,
                    credentials["provider_id"],
                )
                continue
            business = account.get("business")
            business_id = (
                business.get("id")
                if isinstance(business, dict)
                else credentials.get("business_id")
            )
            if not business_id and len(known_businesses) == 1:
                business_id = known_businesses[0].get("business_id")
            if isinstance(business, dict) and business.get("id"):
                try:
                    persist_business(
                        environment,
                        business,
                        credentials["provider_id"],
                        owner_user_id,
                    )
                except Exception as error:
                    _record_step_error(
                        result["errors"],
                        error,
                        "persist_account_business",
                        node_type,
                        credentials["provider_id"],
                    )
            discoveries.append(
                extract_meta_node(
                    node_type,
                    str(account_id),
                    provider_id,
                    environment,
                    include_children,
                    include_insights,
                    date_preset,
                    owner_user_id,
                    {
                        "name": account.get("name"),
                        "business": business,
                        **({"business_id": str(business_id)} if business_id else {}),
                    },
                )
            )
        if not accounts:
            _record_note(
                result["errors"],
                "empty_ad_accounts",
                "Meta returned no ad accounts for this access token.",
                "discover_ad_accounts",
                ["Assign an ad account to the System User and retry."],
            )
        _aggregate_discoveries(result, discoveries)
        if any(issue.get("severity") != "INFO" for issue in result["errors"]):
            result["status"] = "partial"
        return result

    if target_missing and node_type == "page":
        try:
            pages = client.fetch_my_pages()
        except Exception as error:
            _record_step_error(
                result["errors"],
                error,
                "discover_pages",
                node_type,
                credentials["provider_id"],
            )
            result["status"] = "failed"
            return result
        businesses = (
            meta_hierarchy_repo.list_businesses(environment)
            if owner_user_id is None
            else meta_hierarchy_repo.list_businesses(environment, owner_user_id)
        )
        discoveries = []
        for page in pages:
            page_id = page.get("id") or page.get("page_id")
            if not page_id:
                _record_step_error(
                    result["errors"],
                    ValueError("discovered page is missing its id"),
                    "parse_pages",
                    node_type,
                    credentials["provider_id"],
                )
                continue
            business = page.get("business")
            business_id = (
                business.get("id")
                if isinstance(business, dict)
                else credentials.get("business_id")
            )
            if not business_id and len(businesses) == 1:
                business_id = businesses[0].get("business_id")
            if isinstance(business, dict) and business.get("id"):
                try:
                    persist_business(
                        environment,
                        business,
                        credentials["provider_id"],
                        owner_user_id,
                    )
                except Exception as error:
                    _record_step_error(
                        result["errors"],
                        error,
                        "persist_page_business",
                        node_type,
                        credentials["provider_id"],
                    )
            discoveries.append(
                extract_meta_node(
                    node_type,
                    str(page_id),
                    provider_id,
                    environment,
                    include_children,
                    include_insights,
                    date_preset,
                    owner_user_id,
                    {
                        "name": page.get("name"),
                        "business": business,
                        **({"business_id": str(business_id)} if business_id else {}),
                    },
                )
            )
        if not pages:
            _record_note(
                result["errors"],
                "empty_pages",
                "Meta returned no Pages for this access token.",
                "discover_pages",
                ["Check pages_show_list and Page access for this token."],
            )
        _aggregate_discoveries(result, discoveries)
        if any(issue.get("severity") != "INFO" for issue in result["errors"]):
            result["status"] = "partial"
        return result

    if target_missing and node_type in {"campaign", "adset", "ad"}:
        rows = _stored_node_rows(node_type, environment, owner_user_id)
        discoveries: list[dict[str, Any]] = []
        if not rows:
            account_discovery = extract_meta_node(
                "ad_account",
                provider_id=provider_id,
                environment=environment,
                include_children=True,
                owner_user_id=owner_user_id,
            )
            discoveries.append(account_discovery)
            rows = _stored_node_rows(node_type, environment, owner_user_id)
        id_field = {
            "campaign": "campaign_id",
            "adset": "adset_id",
            "ad": "ad_id",
        }[node_type]
        for row in rows:
            row_id = row.get(id_field)
            if row_id is None or not str(row_id).strip():
                continue
            discoveries.append(
                extract_meta_node(
                    node_type,
                    str(row_id),
                    provider_id,
                    environment,
                    include_children,
                    include_insights,
                    date_preset,
                    owner_user_id,
                )
            )
        if not rows:
            _record_note(
                result["errors"],
                f"empty_{node_type}s",
                f"No stored {node_type} nodes were found after ad account discovery.",
                f"discover_{node_type}s",
                ["Confirm that the assigned ad accounts contain this node type."],
            )
        _aggregate_discoveries(result, discoveries)
        if any(issue.get("severity") != "INFO" for issue in result["errors"]):
            result["status"] = "partial"
        return result
    try:
        raw = client.fetch_node(node_type, str(target_id) if target_id is not None else None)
    except Exception as error:
        _record_step_error(
            result["errors"],
            error,
            f"fetch_{node_type}",
            node_type,
            credentials["provider_id"],
        )
        result["status"] = "failed"
        return result
    if _parent_context:
        if not raw.get("name") and _parent_context.get("name"):
            raw["name"] = _parent_context["name"]
        if (
            node_type in {"ad_account", "page"}
            and isinstance(_parent_context.get("business"), dict)
        ):
            discovered_business = _parent_context["business"]
            current_business = raw.get("business")
            if not isinstance(current_business, dict):
                raw["business"] = discovered_business
            elif not current_business.get("name") and discovered_business.get("name"):
                raw["business"] = {
                    **current_business,
                    "name": discovered_business["name"],
                }
    raw = _safe_node_data(raw)

    try:
        context = _context_for(node_type, {}, raw, credentials, environment)
        if _parent_context:
            context.update(_parent_context)
    except Exception as error:
        result["extracted_node"] = raw
        _record_step_error(
            result["errors"],
            error,
            "resolve_context",
            node_type,
            credentials["provider_id"],
        )
        result["status"] = "failed"
        return result
    try:
        extracted = _store_hierarchy_node(
            node_type,
            raw,
            environment,
            credentials["provider_id"],
            context,
            owner_user_id,
        )
        result["extracted_node"] = raw
        counts[_count_key(node_type)] += 1
        if extracted.get("_missing_parent"):
            _record_reported_issue(
                result["errors"],
                _unlinked_parent_issue(
                    node_type,
                    str(extracted["_missing_parent"]),
                    credentials["provider_id"],
                ),
                f"persist_{node_type}",
            )
    except Exception as error:
        result["extracted_node"] = raw
        _record_step_error(
            result["errors"],
            error,
            f"persist_{node_type}",
            node_type,
            credentials["provider_id"],
        )
        result["status"] = "failed"
        return result

    try:
        context = _context_for(node_type, extracted, raw, credentials, environment)
        if _parent_context:
            context.update(_parent_context)
    except Exception as error:
        _record_step_error(
            result["errors"],
            error,
            "resolve_context",
            node_type,
            credentials["provider_id"],
        )
        result["status"] = "partial"
        return result
    spec = get_meta_requirements_catalog()[node_type]
    if include_children:
        for edge in spec["supported_children"]:
            child_type = {
                "businesses": "business",
                "ad_accounts": "ad_account",
                "pages": "page",
                "campaigns": "campaign",
                "adsets": "adset",
                "ads": "ad",
                "creative": "creative",
            }[edge]
            try:
                children = client.fetch_node_children(
                    node_type,
                    str(target_id) if target_id is not None else str(raw.get("id")),
                    edge,
                    raw,
                )
            except Exception as error:
                _record_step_error(
                    result["errors"],
                    error,
                    f"fetch_{edge}",
                    child_type,
                    credentials["provider_id"],
                )
                continue
            if node_type == "profile" and not children:
                _record_note(
                    result["errors"],
                    "empty_profile_businesses",
                    "Meta returned no businesses for this profile. The profile may have no Business Portfolio, or the token may lack business_management access.",
                    "fetch_businesses",
                    [
                        "Check that the profile has access to a Business Portfolio.",
                        "Confirm the Meta token has the business_management permission.",
                    ],
                )
            for child in children:
                try:
                    child_context = dict(context)
                    if node_type == "business":
                        child_context["business_id"] = extracted["business_id"]
                    if node_type == "campaign":
                        child_context["campaign_id"] = extracted["campaign_id"]
                    if node_type == "adset":
                        child_context["adset_id"] = extracted["adset_id"]
                    if node_type == "ad_account":
                        child_context["account_id"] = extracted.get("account_id")
                    stored_child = _store_hierarchy_node(
                        child_type,
                        child,
                        environment,
                        credentials["provider_id"],
                        child_context,
                        owner_user_id,
                    )
                    counts[_count_key(child_type)] += 1
                    if stored_child.get("_missing_parent"):
                        _record_reported_issue(
                            result["errors"],
                            _unlinked_parent_issue(
                                child_type,
                                str(stored_child["_missing_parent"]),
                                credentials["provider_id"],
                            ),
                            f"persist_{child_type}",
                        )
                except Exception as error:
                    _record_step_error(
                        result["errors"],
                        error,
                        f"persist_{child_type}",
                        child_type,
                        credentials["provider_id"],
                    )
                    continue
                if child_type == "ad" and stored_child.get("creative_id"):
                    creative = child.get("creative")
                    if isinstance(creative, dict) and creative.get("id"):
                        try:
                            creative_account_id = _resolve_account_id(
                                creative,
                                stored_child.get("account_id"),
                            )
                            creative_raw = dict(creative)
                            if creative_account_id:
                                creative_raw["ad_account_id"] = creative_account_id
                            meta_hierarchy_repo.upsert_extracted_node({
                                "environment": environment,
                                **(
                                    {"owner_user_id": owner_user_id}
                                    if owner_user_id is not None
                                    else {}
                                ),
                                "node_type": "creative",
                                "node_id": str(creative["id"]),
                                "provider_id": credentials["provider_id"],
                                "raw_json": creative_raw,
                            })
                            counts["creatives"] += 1
                        except Exception as error:
                            _record_step_error(
                                result["errors"],
                                error,
                                "persist_creative",
                                "creative",
                                credentials["provider_id"],
                            )

    if include_insights and not spec["supports_ads_insights"]:
        _record_note(
            result["errors"],
            f"{node_type}_insights_unsupported",
            f"Meta Ads Insights are not available for {node_type} nodes. "
            "Insights were skipped; select Ad Account, Campaign, Ad Set, or Ad "
            "for Ads Insights.",
            f"skip_{node_type}_insights",
        )
    elif include_insights and spec["supports_ads_insights"]:
        levels = {
            "ad_account": "account",
            "campaign": "campaign",
            "adset": "adset",
            "ad": "ad",
        }
        insight_level = levels[node_type]
        try:
            insight_rows = client.fetch_node_insights(
                node_type,
                str(target_id),
                date_preset,
            )
        except Exception as error:
            _record_step_error(
                result["errors"],
                error,
                f"fetch_insights_{insight_level or node_type}",
                node_type,
                credentials["provider_id"],
            )
        else:
            stored_insights: list[dict[str, Any]] = []
            counts["insights_meta_returned"] += len(insight_rows)
            for insight in insight_rows:
                try:
                    parsed = meta_hierarchy.parse_meta_insight_row(
                        insight,
                        environment,
                        insight_level,
                        business_id=context.get("business_id"),
                        ad_account_id=_resolve_account_id(
                            insight,
                            context.get("account_id"),
                        ),
                    )
                    if owner_user_id is not None:
                        parsed["owner_user_id"] = owner_user_id
                    stored_insights.append(parsed)
                except Exception as error:
                    _record_step_error(
                        result["errors"],
                        error,
                        f"parse_insights_{insight_level}",
                        node_type,
                        credentials["provider_id"],
                    )
            try:
                counts["insights"] = (
                    meta_hierarchy_repo.upsert_insights(stored_insights)
                    if stored_insights else 0
                )
                counts["insights_saved"] += counts["insights"]
            except Exception as error:
                _record_step_error(
                    result["errors"],
                    error,
                    f"persist_insights_{insight_level}",
                    node_type,
                    credentials["provider_id"],
                )

    result["status"] = (
        "partial"
        if any(issue.get("severity") != "INFO" for issue in result["errors"])
        else "ok"
    )
    return result


def get_stored_meta_tree(
    environment: str = "production",
    business_id: str | None = None,
    ad_account_id: str | None = None,
    owner_user_id: int | None = None,
) -> dict[str, Any]:
    """Assemble stored hierarchy rows only; this function never calls Meta."""
    if owner_user_id is None:
        businesses = meta_hierarchy_repo.list_businesses(environment)
        accounts = meta_hierarchy_repo.list_ad_accounts(environment, business_id)
    else:
        businesses = meta_hierarchy_repo.list_businesses(environment, owner_user_id)
        accounts = meta_hierarchy_repo.list_ad_accounts(
            environment,
            business_id,
            owner_user_id,
        )
    if business_id is None and ad_account_id is None:
        selected_business_ids = {
            str(row["business_id"]).strip()
            for row in businesses
            if row.get("business_id") is not None
            and str(row["business_id"]).strip()
        }
    else:
        selected_business_ids = {
            str(row["business_id"]).strip()
            for row in accounts
            if row.get("business_id") is not None
            and str(row["business_id"]).strip()
        }
    if business_id is not None and ad_account_id is None:
        selected_business_ids.add(str(business_id))
    if ad_account_id is not None:
        wanted_account = _account_id(ad_account_id)
        accounts = [
            row for row in accounts
            if _account_id(row.get("ad_account_id")) == wanted_account
        ]
        selected_business_ids = {
            str(row["business_id"]).strip()
            for row in accounts
            if row.get("business_id") is not None
            and str(row["business_id"]).strip()
        }
        if business_id is not None:
            selected_business_ids.intersection_update({str(business_id)})

    businesses = [
        row for row in businesses
        if str(row.get("business_id", "")).strip() in selected_business_ids
    ]
    existing_business_ids = {
        str(row.get("business_id", "")).strip()
        for row in businesses
        if str(row.get("business_id", "")).strip()
    }
    account_ids = {str(row["ad_account_id"]) for row in accounts}
    campaign_rows = (
        meta_hierarchy_repo.list_campaigns(environment, business_id)
        if owner_user_id is None
        else meta_hierarchy_repo.list_campaigns(
            environment,
            business_id,
            owner_user_id=owner_user_id,
        )
    )
    campaigns = [
        row for row in campaign_rows
        if str(row.get("ad_account_id")) in account_ids
    ]
    campaign_ids = {str(row["campaign_id"]) for row in campaigns}
    adsets = [
        row for row in meta_hierarchy_repo.list_adsets(
            environment,
            ad_account_id=_account_id(ad_account_id),
            business_id=business_id,
            **({"owner_user_id": owner_user_id} if owner_user_id is not None else {}),
        )
        if str(row.get("campaign_id")) in campaign_ids
    ]
    adset_ids = {str(row["adset_id"]) for row in adsets}
    ads = meta_hierarchy_repo.list_ads(
        environment,
        ad_account_id=_account_id(ad_account_id),
        business_id=business_id,
        **({"owner_user_id": owner_user_id} if owner_user_id is not None else {}),
    )
    ads = [row for row in ads if str(row.get("adset_id")) in adset_ids]
    pages = (
        meta_hierarchy_repo.list_pages(environment, business_id)
        if owner_user_id is None
        else meta_hierarchy_repo.list_pages(
            environment,
            business_id,
            owner_user_id,
        )
    )
    if selected_business_ids:
        pages = [
            row for row in pages
            if str(row.get("business_id")) in selected_business_ids
        ]
    else:
        pages = []

    adsets_by_campaign: dict[str, list[dict[str, Any]]] = {}
    for row in adsets:
        row["ads"] = []
        adsets_by_campaign.setdefault(str(row["campaign_id"]), []).append(row)
    for row in ads:
        next(
            (
                item for item in adsets
                if str(item["adset_id"]) == str(row.get("adset_id"))
            ),
            {},
        ).setdefault("ads", []).append(row)

    campaigns_by_account: dict[str, list[dict[str, Any]]] = {}
    for row in campaigns:
        row["adsets"] = adsets_by_campaign.get(str(row["campaign_id"]), [])
        campaigns_by_account.setdefault(str(row["ad_account_id"]), []).append(row)
    pages_by_business: dict[str, list[dict[str, Any]]] = {}
    for row in pages:
        pages_by_business.setdefault(str(row["business_id"]), []).append(row)

    for account in accounts:
        account["campaigns"] = campaigns_by_account.get(
            str(account["ad_account_id"]), [],
        )
    for business in businesses:
        business["ad_accounts"] = [
            row for row in accounts
            if str(row.get("business_id", "")).strip()
            == str(business["business_id"]).strip()
        ]
        business["pages"] = pages_by_business.get(str(business["business_id"]), [])
    unassigned_accounts = [
        row for row in accounts
        if not str(row.get("business_id") or "").strip()
        or str(row.get("business_id") or "").strip() not in existing_business_ids
    ]
    if unassigned_accounts:
        businesses.append({
            "id": "unassigned_accounts",
            "name": "Direct / Unassigned Ad Accounts",
            "node_type": "business_group",
            "ad_accounts": unassigned_accounts,
            "pages": [],
        })
    return {
        "environment": environment,
        "businesses": businesses,
        "pages": pages,
    }
