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
from database import meta_hierarchy_repo
from database.providers_repo import (
    get_provider,
    get_provider_runtime_config,
    list_provider_variables,
    reveal_variable,
)
from providers.meta.hierarchy_client import MetaHierarchyGraphClient


_TOKEN_KEYS = {
    "page": ("META_PAGE_TOKEN",),
    "user_or_system_user": (
        "META_ADS_TOKEN",
        "META_ACCESS_TOKEN",
        "META_SANDBOX_ADS_TOKEN",
    ),
}
_COUNT_KEYS = (
    "profiles", "businesses", "ad_accounts", "pages", "campaigns",
    "adsets", "ads", "creatives", "insights",
)


def _variables_map(registry: dict[str, Any]) -> dict[str, Any]:
    raw = registry.get("variables", {})
    if isinstance(raw, dict):
        return {str(key): value for key, value in raw.items()}
    if isinstance(raw, list):
        return {
            str(item["var_key"]): item
            for item in raw
            if isinstance(item, dict) and item.get("var_key")
        }
    return {}


def _provider_slug(node_type: str, environment: str) -> str:
    spec = get_meta_requirements_catalog()[node_type]
    if environment == "sandbox" and spec["required_token_type"] != "page":
        return "meta-sandbox"
    return str(spec["noyau_provider_key"])


def _resolve_credentials(
    node_type: str,
    provider_id: int | None,
    environment: str,
) -> dict[str, Any]:
    spec = get_meta_requirements_catalog()[node_type]
    provider_slug = _provider_slug(node_type, environment)
    if provider_id is None:
        registry = get_provider_runtime_config(provider_slug)
        if not registry:
            raise RuntimeError("Meta provider is not available.")
        provider = registry.get("provider", registry)
        resolved_provider_id = provider.get("id") if isinstance(provider, dict) else None
        variables = _variables_map(registry)
    else:
        provider = get_provider(provider_id)
        if (
            not provider
            or not provider.get("enabled")
            or provider.get("status") == "DISABLED"
        ):
            raise RuntimeError("Meta provider is not available.")
        resolved_provider_id = provider_id
        variables = {}
        for variable in list_provider_variables(provider_id):
            if variable.get("status") != "ACTIVE":
                continue
            revealed = reveal_variable(provider_id, int(variable["id"]))
            if revealed:
                variables[str(revealed["var_key"])] = str(revealed.get("value") or "")

    token = next(
        (
            str(variables[key].get("value") or "")
            if isinstance(variables[key], dict)
            else str(variables[key] or "")
            for key in _TOKEN_KEYS[spec["required_token_type"]]
            if variables.get(key)
        ),
        "",
    ).strip()
    if not token:
        raise RuntimeError("Meta access token is not configured.")
    return {
        "provider_id": int(resolved_provider_id) if resolved_provider_id is not None else None,
        "access_token": token,
        "api_version": str(variables.get("META_API_VERSION") or "v26.0"),
        "app_id": str(variables.get("META_APP_ID") or ""),
        "business_id": variables.get("META_BUSINESS_ID"),
        "ad_account_id": variables.get("META_AD_ACCOUNT_ID"),
    }


def _graph_client(credentials: dict[str, Any]) -> MetaHierarchyGraphClient:
    return MetaHierarchyGraphClient(
        credentials["access_token"],
        execute_external_call,
        api_version=credentials["api_version"],
        app_id=credentials["app_id"],
    )


def _id(raw: dict[str, Any], field: str, fallback: Any = None) -> str:
    value = raw.get(field)
    if value is None:
        value = raw.get("id", fallback)
    if value is None or str(value).strip() == "":
        raise ValueError(f"required id {field} is missing")
    return str(value).strip()


def _account_id(value: Any) -> str | None:
    if value is None or str(value).strip() == "":
        return None
    account_id = str(value).strip()
    return account_id if account_id.startswith("act_") else f"act_{account_id}"


def _account_context(
    environment: str,
    account_id: str | None,
    credentials: dict[str, Any],
) -> dict[str, Any]:
    accounts = meta_hierarchy_repo.list_ad_accounts(environment)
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
    issue = classify_meta_error(error, node_type, provider_id)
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


def _store_hierarchy_node(
    node_type: str,
    raw: dict[str, Any],
    environment: str,
    provider_id: int | None,
    context: dict[str, Any],
) -> dict[str, Any]:
    source = dict(context)
    if node_type == "profile":
        node_id = _store_raw_node(node_type, raw, environment, provider_id)
        return {"id": node_id}
    if node_type == "creative":
        node_id = _store_raw_node(node_type, raw, environment, provider_id)
        return {"id": node_id}
    if node_type == "business":
        node_id = _id(raw, "business_id")
        meta_hierarchy_repo.upsert_businesses({
            "environment": environment,
            "business_id": node_id,
            "name": raw.get("name"),
            "status": raw.get("status", raw.get("verification_status")),
            "provider_id": provider_id,
            "raw_json": raw,
        })
        return {"id": node_id, "business_id": node_id}
    if node_type == "ad_account":
        node_id = _account_id(_id(raw, "ad_account_id"))
        business_id = source.get("business_id") or raw.get("business_id")
        if not business_id and isinstance(raw.get("business"), dict):
            business_id = raw["business"].get("id")
        if not business_id:
            return {
                "id": _store_raw_node(node_type, raw, environment, provider_id),
                "_missing_parent": "META_BUSINESS_ID",
            }
        meta_hierarchy_repo.upsert_ad_accounts({
            "environment": environment,
            "ad_account_id": node_id,
            "business_id": str(business_id),
            "name": raw.get("name"),
            "currency": raw.get("currency"),
            "timezone_name": raw.get("timezone_name"),
            "account_status": (
                str(raw["account_status"])
                if raw.get("account_status") is not None else None
            ),
            "amount_spent": meta_hierarchy_repo.minor_to_major(
                raw.get("amount_spent"), raw.get("currency"),
            ),
            "balance": meta_hierarchy_repo.minor_to_major(
                raw.get("balance"), raw.get("currency"),
            ),
            "raw_json": raw,
        })
        return {
            "id": node_id,
            "account_id": node_id,
            "ad_account_id": node_id,
            "business_id": str(business_id),
        }
    if node_type == "page":
        node_id = _id(raw, "page_id")
        business_id = source.get("business_id") or raw.get("business_id")
        if not business_id:
            return {
                "id": _store_raw_node(node_type, raw, environment, provider_id),
                "_missing_parent": "META_BUSINESS_ID",
            }
        meta_hierarchy_repo.upsert_pages({
            "environment": environment,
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
        account_id = _account_id(raw.get("account_id") or source.get("account_id"))
        account = _account_context(environment, account_id, source)
        business_id = raw.get("business_id") or source.get("business_id") or account.get("business_id")
        if not account_id or not business_id:
            missing = "META_AD_ACCOUNT_ID" if not account_id else "META_BUSINESS_ID"
            return {
                "id": _store_raw_node(node_type, raw, environment, provider_id),
                "_missing_parent": missing,
            }
        meta_hierarchy_repo.upsert_campaigns({
            "environment": environment,
            "campaign_id": node_id,
            "ad_account_id": account_id,
            "business_id": str(business_id),
            "name": raw.get("name"),
            "objective": raw.get("objective"),
            "status": raw.get("status"),
            "effective_status": raw.get("effective_status"),
            "daily_budget": meta_hierarchy_repo.minor_to_major(
                raw.get("daily_budget"), account.get("currency"),
            ),
            "lifetime_budget": meta_hierarchy_repo.minor_to_major(
                raw.get("lifetime_budget"), account.get("currency"),
            ),
            "buying_type": raw.get("buying_type"),
            "raw_json": raw,
        })
        return {
            "id": node_id,
            "campaign_id": node_id,
            "account_id": account_id,
            "business_id": str(business_id),
        }
    if node_type == "adset":
        node_id = _id(raw, "adset_id")
        campaign_id = str(raw.get("campaign_id") or source.get("campaign_id") or "")
        account_id = _account_id(raw.get("account_id") or source.get("account_id"))
        account = _account_context(environment, account_id, source)
        business_id = raw.get("business_id") or source.get("business_id") or account.get("business_id")
        if not campaign_id or not account_id or not business_id:
            missing = (
                "campaign_id" if not campaign_id
                else "META_AD_ACCOUNT_ID" if not account_id
                else "META_BUSINESS_ID"
            )
            return {
                "id": _store_raw_node(node_type, raw, environment, provider_id),
                "_missing_parent": missing,
            }
        meta_hierarchy_repo.upsert_adsets({
            "environment": environment,
            "adset_id": node_id,
            "campaign_id": campaign_id,
            "ad_account_id": account_id,
            "business_id": str(business_id),
            "name": raw.get("name"),
            "status": raw.get("status"),
            "effective_status": raw.get("effective_status"),
            "optimization_goal": raw.get("optimization_goal"),
            "billing_event": raw.get("billing_event"),
            "daily_budget": meta_hierarchy_repo.minor_to_major(
                raw.get("daily_budget"), account.get("currency"),
            ),
            "lifetime_budget": meta_hierarchy_repo.minor_to_major(
                raw.get("lifetime_budget"), account.get("currency"),
            ),
            "targeting_json": raw.get("targeting"),
            "raw_json": raw,
        })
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
        account_id = _account_id(raw.get("account_id") or source.get("account_id"))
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
                "id": _store_raw_node(node_type, raw, environment, provider_id),
                "_missing_parent": missing,
            }
        creative = raw.get("creative")
        if not isinstance(creative, dict):
            creative = {}
        meta_hierarchy_repo.upsert_ads({
            "environment": environment,
            "ad_id": node_id,
            "adset_id": adset_id,
            "campaign_id": campaign_id,
            "ad_account_id": account_id,
            "business_id": str(business_id),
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
        "account_id": _account_id(
            extracted.get("account_id")
            or raw.get("account_id")
            or credentials.get("ad_account_id")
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
    if node_type == "adset":
        stored = next(
            (
                row for row in meta_hierarchy_repo.list_adsets(environment)
                if str(row.get("adset_id")) == str(extracted.get("adset_id"))
            ),
            {},
        )
        context["campaign_id"] = context["campaign_id"] or stored.get("campaign_id")
    if node_type == "page":
        stored = next(
            (
                row for row in meta_hierarchy_repo.list_pages(environment)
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
                row for row in meta_hierarchy_repo.list_ads(environment)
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
) -> dict[str, Any]:
    """Fetch and persist one explicitly selected Meta node and optional edges."""
    readiness = check_extraction_readiness(
        node_type,
        target_id,
        provider_id,
        environment=environment,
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
        credentials = _resolve_credentials(node_type, provider_id, environment)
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

    try:
        context = _context_for(node_type, {}, raw, credentials, environment)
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
                        child_context["account_id"] = extracted["account_id"]
                    stored_child = _store_hierarchy_node(
                        child_type,
                        child,
                        environment,
                        credentials["provider_id"],
                        child_context,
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
                            meta_hierarchy_repo.upsert_extracted_node({
                                "environment": environment,
                                "node_type": "creative",
                                "node_id": str(creative["id"]),
                                "provider_id": credentials["provider_id"],
                                "raw_json": creative,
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

    if include_insights:
        levels = {
            "ad_account": "account",
            "campaign": "campaign",
            "adset": "adset",
            "ad": "ad",
        }
        insight_level = levels.get(node_type)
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
            if insight_level is None:
                _record_step_error(
                    result["errors"],
                    ValueError(f"Insights are not supported for {node_type}."),
                    f"parse_insights_{node_type}",
                    node_type,
                    credentials["provider_id"],
                )
            else:
                for insight in insight_rows:
                    try:
                        stored_insights.append(meta_hierarchy.parse_meta_insight_row(
                            insight,
                            environment,
                            insight_level,
                            business_id=context.get("business_id"),
                            ad_account_id=context.get("account_id"),
                        ))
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
                except Exception as error:
                    _record_step_error(
                        result["errors"],
                        error,
                        f"persist_insights_{insight_level}",
                        node_type,
                        credentials["provider_id"],
                    )

    result["status"] = "partial" if result["errors"] else "ok"
    return result


def get_stored_meta_tree(
    environment: str = "production",
    business_id: str | None = None,
    ad_account_id: str | None = None,
) -> dict[str, Any]:
    """Assemble stored hierarchy rows only; this function never calls Meta."""
    businesses = meta_hierarchy_repo.list_businesses(environment)
    accounts = meta_hierarchy_repo.list_ad_accounts(environment, business_id)
    if business_id is None and ad_account_id is None:
        selected_business_ids = {
            str(row["business_id"]) for row in businesses
        }
    else:
        selected_business_ids = {str(row["business_id"]) for row in accounts}
    if business_id is not None and ad_account_id is None:
        selected_business_ids.add(str(business_id))
    if ad_account_id is not None:
        wanted_account = _account_id(ad_account_id)
        accounts = [
            row for row in accounts
            if _account_id(row.get("ad_account_id")) == wanted_account
        ]
        selected_business_ids = {str(row["business_id"]) for row in accounts}
        if business_id is not None:
            selected_business_ids.intersection_update({str(business_id)})

    businesses = [
        row for row in businesses
        if str(row["business_id"]) in selected_business_ids
    ]
    account_ids = {str(row["ad_account_id"]) for row in accounts}
    campaigns = [
        row for row in meta_hierarchy_repo.list_campaigns(environment, business_id)
        if str(row.get("ad_account_id")) in account_ids
    ]
    campaign_ids = {str(row["campaign_id"]) for row in campaigns}
    adsets = [
        row for row in meta_hierarchy_repo.list_adsets(
            environment,
            ad_account_id=_account_id(ad_account_id),
            business_id=business_id,
        )
        if str(row.get("campaign_id")) in campaign_ids
    ]
    adset_ids = {str(row["adset_id"]) for row in adsets}
    ads = meta_hierarchy_repo.list_ads(
        environment,
        ad_account_id=_account_id(ad_account_id),
        business_id=business_id,
    )
    ads = [row for row in ads if str(row.get("adset_id")) in adset_ids]
    pages = meta_hierarchy_repo.list_pages(environment, business_id)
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
            if str(row["business_id"]) == str(business["business_id"])
        ]
        business["pages"] = pages_by_business.get(str(business["business_id"]), [])
    return {
        "environment": environment,
        "businesses": businesses,
        "pages": pages,
    }
