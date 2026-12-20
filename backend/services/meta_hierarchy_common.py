"""Shared credential, client, and normalized persistence helpers for Meta hierarchy workflows."""

from typing import Any

from backend.services.gateway import execute_external_call
from backend.services.capability_hub import (
    CapabilityHubError,
    list_active_for_capability,
    resolve_provider_runtime,
)
from database import meta_hierarchy_repo
from database.providers_repo import (
    get_provider,
    get_provider_runtime_config,
    list_provider_variables,
    reveal_variable,
)
from providers.meta.hierarchy_client import MetaHierarchyGraphClient


def environment_provider_slug(environment: str) -> str:
    return "meta-sandbox" if environment == "sandbox" else "meta-production"


def variables_map(registry: dict[str, Any]) -> dict[str, Any]:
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


def credentials_from_registry(
    registry: dict[str, Any],
    token_keys: tuple[str, ...],
    *,
    missing_token_message: str,
    include_context: bool = False,
) -> dict[str, Any]:
    variables = variables_map(registry)
    token = ""
    for key in token_keys:
        if not variables.get(key):
            continue
        value = variables[key]
        token = (
            str(value.get("value") or "").strip()
            if isinstance(value, dict)
            else str(value).strip()
        )
        if token:
            break
    if not token:
        raise RuntimeError(missing_token_message)
    provider = registry.get("provider", registry)
    provider_id = provider.get("id") if isinstance(provider, dict) else None
    credentials: dict[str, Any] = {
        "provider_id": int(provider_id) if provider_id is not None else None,
        "access_token": token,
        "api_version": str(variables.get("META_API_VERSION") or "v26.0"),
        "app_id": str(variables.get("META_APP_ID") or ""),
    }
    if include_context:
        credentials["business_id"] = variables.get("META_BUSINESS_ID")
        credentials["ad_account_id"] = variables.get("META_AD_ACCOUNT_ID")
    return credentials


def resolve_meta_credentials(
    provider_id: int | None,
    environment: str,
    provider_slug: str,
    token_keys: tuple[str, ...],
    *,
    unavailable_message: str,
    missing_token_message: str,
    registry_missing_token_message: str | None = None,
    include_context: bool = False,
    owner_user_id: int | None = None,
) -> dict[str, Any]:
    if owner_user_id is not None:
        capability = "meta_pages" if "META_PAGE_TOKEN" in token_keys else "meta_ads_read"
        selected_id = provider_id
        if selected_id is None:
            candidates = list_active_for_capability(owner_user_id, capability)
            sandbox = environment == "sandbox"
            candidates = [
                candidate
                for candidate in candidates
                if (
                    str(candidate["slug"]) == "meta-sandbox"
                    or str(candidate["slug"]).startswith("meta-sandbox-")
                ) == sandbox
                and candidate["ready"]
            ]
            if not candidates:
                raise RuntimeError(
                    "No enabled Meta provider is available for this environment. "
                    "Configure it in Noyau Connections."
                )
            selected_id = int(candidates[0]["provider_id"])
        try:
            runtime = resolve_provider_runtime(
                owner_user_id,
                capability,
                selected_id,
            )
        except CapabilityHubError as error:
            raise RuntimeError(str(error)) from error
        resolved_variables = runtime["decrypted_vars"]
        registry = {
            "provider": {"id": runtime["provider_id"]},
            "variables": resolved_variables,
            **resolved_variables,
        }
        credentials = credentials_from_registry(
            registry,
            token_keys,
            missing_token_message=missing_token_message,
            include_context=include_context,
        )
        credentials["owner_user_id"] = owner_user_id
        return credentials

    if provider_id is None:
        registry = (
            get_provider_runtime_config(provider_slug)
            if owner_user_id is None
            else get_provider_runtime_config(provider_slug, owner_user_id)
        )
        if not registry:
            raise RuntimeError(unavailable_message)
        provider = registry.get("provider", registry)
        resolved_provider_id = provider.get("id") if isinstance(provider, dict) else None
        variables = variables_map(registry)
    else:
        provider = (
            get_provider(provider_id)
            if owner_user_id is None
            else get_provider(provider_id, owner_user_id)
        )
        if not provider or not provider.get("enabled") or provider.get("status") == "DISABLED":
            raise RuntimeError(
                f"Meta provider {provider_id} is unavailable."
                if unavailable_message == "explicit"
                else unavailable_message
            )
        resolved_provider_id = provider_id
        variables = {}
        variables_list = (
            list_provider_variables(provider_id)
            if owner_user_id is None
            else list_provider_variables(provider_id, owner_user_id)
        )
        for variable in variables_list:
            if variable.get("status") != "ACTIVE":
                continue
            revealed = (
                reveal_variable(provider_id, int(variable["id"]))
                if owner_user_id is None
                else reveal_variable(
                    provider_id,
                    int(variable["id"]),
                    owner_user_id,
                )
            )
            if revealed:
                variables[str(revealed["var_key"])] = str(revealed.get("value") or "")

    token = ""
    for key in token_keys:
        if not variables.get(key):
            continue
        value = variables[key]
        token = (
            str(value.get("value") or "").strip()
            if isinstance(value, dict)
            else str(value).strip()
        )
        if token:
            break
    if not token:
        raise RuntimeError(
            registry_missing_token_message
            if provider_id is None and registry_missing_token_message
            else missing_token_message
        )

    credentials: dict[str, Any] = {
        "provider_id": int(resolved_provider_id) if resolved_provider_id is not None else None,
        "access_token": token,
        "api_version": str(variables.get("META_API_VERSION") or "v26.0"),
        "app_id": str(variables.get("META_APP_ID") or ""),
        "owner_user_id": owner_user_id,
    }
    if include_context:
        credentials["business_id"] = variables.get("META_BUSINESS_ID")
        credentials["ad_account_id"] = variables.get("META_AD_ACCOUNT_ID")
    return credentials


def graph_client(
    credentials: dict[str, Any],
    execute_external_call: Any = execute_external_call,
) -> MetaHierarchyGraphClient:
    return MetaHierarchyGraphClient(
        credentials["access_token"],
        execute_external_call,
        api_version=credentials["api_version"],
        app_id=credentials["app_id"],
    )


def normalize_entity_id(
    raw: dict[str, Any],
    key: str,
    *,
    missing_message: str | None = None,
) -> str:
    value = raw.get(key)
    if value is None:
        value = raw.get("id")
    if value is None or str(value).strip() == "":
        raise ValueError(missing_message or f"Meta hierarchy row is missing its {key}.")
    return str(value).strip()


def normalize_account_id(value: Any) -> str | None:
    if value is None or str(value).strip() == "":
        return None
    account_id = str(value).strip()
    return account_id if account_id.startswith("act_") else f"act_{account_id}"


def minor_to_major(value: Any, currency: Any) -> Any:
    return meta_hierarchy_repo.minor_to_major(value, currency)


def persist_business(
    environment: str,
    business: dict[str, Any],
    provider_id: int | None,
    owner_user_id: int | None = None,
) -> dict[str, Any]:
    business_id = normalize_entity_id(business, "business_id")
    meta_hierarchy_repo.upsert_businesses({
        "environment": environment,
        **({"owner_user_id": owner_user_id} if owner_user_id is not None else {}),
        "business_id": business_id,
        "name": business.get("name"),
        "status": business.get("status", business.get("verification_status")),
        "provider_id": provider_id,
        "raw_json": business,
    })
    return {**business, "business_id": business_id}


def persist_account(
    environment: str,
    business_id: str,
    raw: dict[str, Any],
    owner_user_id: int | None = None,
) -> dict[str, Any]:
    account_id = normalize_account_id(normalize_entity_id(raw, "ad_account_id"))
    meta_hierarchy_repo.upsert_ad_accounts({
        "environment": environment,
        **({"owner_user_id": owner_user_id} if owner_user_id is not None else {}),
        "ad_account_id": account_id,
        "business_id": business_id,
        "name": raw.get("name"),
        "currency": raw.get("currency"),
        "timezone_name": raw.get("timezone_name"),
        "account_status": (
            str(raw["account_status"]) if raw.get("account_status") is not None else None
        ),
        "amount_spent": minor_to_major(raw.get("amount_spent"), raw.get("currency")),
        "balance": minor_to_major(raw.get("balance"), raw.get("currency")),
        "raw_json": raw,
    })
    return {**raw, "ad_account_id": account_id}


def persist_campaign(
    environment: str,
    business_id: str,
    account_id: str,
    raw: dict[str, Any],
    currency: str | None,
    owner_user_id: int | None = None,
) -> dict[str, Any]:
    campaign_id = normalize_entity_id(raw, "campaign_id")
    meta_hierarchy_repo.upsert_campaigns({
        "environment": environment,
        **({"owner_user_id": owner_user_id} if owner_user_id is not None else {}),
        "campaign_id": campaign_id,
        "ad_account_id": account_id,
        "business_id": business_id,
        "name": raw.get("name"),
        "objective": raw.get("objective"),
        "status": raw.get("status"),
        "effective_status": raw.get("effective_status"),
        "daily_budget": minor_to_major(raw.get("daily_budget"), currency),
        "lifetime_budget": minor_to_major(raw.get("lifetime_budget"), currency),
        "buying_type": raw.get("buying_type"),
        "raw_json": raw,
    })
    return {**raw, "campaign_id": campaign_id}


def persist_adset(
    environment: str,
    business_id: str,
    account_id: str,
    campaign_id: str,
    raw: dict[str, Any],
    currency: str | None,
    owner_user_id: int | None = None,
) -> dict[str, Any]:
    adset_id = normalize_entity_id(raw, "adset_id")
    meta_hierarchy_repo.upsert_adsets({
        "environment": environment,
        **({"owner_user_id": owner_user_id} if owner_user_id is not None else {}),
        "adset_id": adset_id,
        "campaign_id": campaign_id,
        "ad_account_id": account_id,
        "business_id": business_id,
        "name": raw.get("name"),
        "status": raw.get("status"),
        "effective_status": raw.get("effective_status"),
        "optimization_goal": raw.get("optimization_goal"),
        "billing_event": raw.get("billing_event"),
        "daily_budget": minor_to_major(raw.get("daily_budget"), currency),
        "lifetime_budget": minor_to_major(raw.get("lifetime_budget"), currency),
        "targeting_json": raw.get("targeting"),
        "raw_json": raw,
    })
    return {**raw, "adset_id": adset_id}


def persist_ad(
    environment: str,
    business_id: str,
    account_id: str,
    campaign_id: str | None,
    adset_id: str | None,
    raw: dict[str, Any],
    owner_user_id: int | None = None,
) -> None:
    campaign_id = str(raw.get("campaign_id") or campaign_id or "")
    adset_id = str(raw.get("adset_id") or adset_id or "")
    if not campaign_id or not adset_id:
        raise ValueError("Meta ad row is missing its campaign or ad set ID.")
    ad_id = normalize_entity_id(raw, "ad_id")
    creative = raw.get("creative")
    if not isinstance(creative, dict):
        creative = {}
    meta_hierarchy_repo.upsert_ads({
        "environment": environment,
        **({"owner_user_id": owner_user_id} if owner_user_id is not None else {}),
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
