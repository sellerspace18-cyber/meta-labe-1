"""Backend orchestration for Meta Pages, posts, comments, and insights."""

from typing import Any

import config
from backend.services.sync_service import EmergencyStopError
from backend.services.providers_registry import record_provider_api_error
from backend.services.capability_hub import (
    CapabilityHubError,
    resolve_provider_runtime,
)
from database.pages_repo import (
    get_comment as get_comment_row,
    get_page as get_page_row,
    get_page_token,
    list_comments as list_comment_rows,
    list_insights as list_insight_rows,
    list_pages as list_page_rows,
    list_posts as list_post_rows,
    mark_comment_replied,
    upsert_comments,
    upsert_insights,
    upsert_pages,
    upsert_posts,
)
from database.providers_repo import get_provider_runtime_config
from database.repo import get_system_state
from database import meta_hierarchy_repo
from providers.meta.client import MetaAPIError, MetaProviderError
from providers.meta.pages import (
    fetch_pages,
    publish_page_post as publish_meta_page_post,
    reply_to_comment as reply_meta_to_comment,
)
from backend.services.gateway import execute_external_call


class PageWriteDisabledError(RuntimeError):
    error_code = "CONFIG_ERR"

    def __init__(self) -> None:
        super().__init__("Page publishing and replies require LIVE safety mode.")


class PageNotFoundError(RuntimeError):
    pass


def _variables_map(registry: dict[str, Any]) -> dict[str, Any]:
    raw = registry.get("variables", {})
    if isinstance(raw, dict):
        items = {
            str(var_key): {"value": value}
            for var_key, value in raw.items()
        }
    elif isinstance(raw, list):
        items = {
            str(item["var_key"]): item
            for item in raw
            if isinstance(item, dict) and item.get("var_key")
        }
    else:
        items = {}

    variable_keys = set(items)
    variable_keys.update(
        key for key in registry if isinstance(key, str) and key.startswith("META_")
    )
    variables: dict[str, Any] = {}
    for var_key in variable_keys:
        value = registry.get(var_key)
        if value is None:
            value = items.get(var_key, {}).get("value")
        variables[var_key] = value
    return variables


def _credential_id_values(*values: Any) -> list[str]:
    result: list[str] = []
    for value in values:
        if isinstance(value, (list, tuple, set)):
            candidates = value
        else:
            candidates = str(value or "").replace(",", " ").split()
        for candidate in candidates:
            text = str(candidate).strip()
            if text:
                result.append(text)
    return list(dict.fromkeys(result))


def _ensure_pages_allowed(*, write: bool = False) -> None:
    config.reload_config()
    if (
        config.is_emergency_stopped()
        or get_system_state("emergency_stop", "false") == "true"
    ):
        raise EmergencyStopError("Meta Pages requests are blocked while emergency stop is active.")
    if write and config.SAFETY_MODE != "LIVE":
        raise PageWriteDisabledError()


def _resolve_pages_credentials(
    owner_user_id: int | None = None,
) -> dict[str, Any]:
    if owner_user_id is not None:
        try:
            runtime = resolve_provider_runtime(owner_user_id, "meta_pages")
        except CapabilityHubError as error:
            raise MetaAPIError(str(error)) from error
        variables = runtime["decrypted_vars"]
        token = next(
            (
                str(variables[key]).strip()
                for key in ("META_PAGE_TOKEN", "META_ACCESS_TOKEN", "META_ADS_TOKEN")
                if variables.get(key)
            ),
            "",
        )
        if not token:
            raise MetaAPIError(
                "The enabled Meta Pages provider has no active access token. "
                "Configure it in Noyau Connections."
            )
        return {
            "provider_id": int(runtime["provider_id"]),
            "access_token": token,
            "api_version": str(variables.get("META_API_VERSION") or "v26.0"),
            "app_id": str(variables.get("META_APP_ID") or ""),
            "owner_user_id": owner_user_id,
            "business_ids": _credential_id_values(
                variables.get("META_BUSINESS_IDS"),
                variables.get("META_BUSINESS_ID"),
            ),
        }

    for provider_key in ("meta-pages", "META"):
        registry = (
            get_provider_runtime_config(provider_key)
            if owner_user_id is None
            else get_provider_runtime_config(provider_key, owner_user_id)
        )
        if not registry:
            continue
        variables = _variables_map(registry)
        token = next(
            (
                str(variables[key]).strip()
                for key in ("META_PAGE_TOKEN", "META_ACCESS_TOKEN", "META_ADS_TOKEN")
                if variables.get(key)
            ),
            "",
        )
        provider = registry.get("provider", registry)
        if token and provider.get("id") is not None:
            return {
                "provider_id": int(provider["id"]),
                "access_token": token,
                "api_version": str(variables.get("META_API_VERSION") or "v21.0"),
                "app_id": str(variables.get("META_APP_ID") or ""),
                "owner_user_id": owner_user_id,
                "business_ids": _credential_id_values(
                    variables.get("META_BUSINESS_IDS"),
                    variables.get("META_BUSINESS_ID"),
                ),
            }
    raise MetaAPIError(
        "An enabled Meta provider in MySQL must contain an active Pages access token."
    )


def sync_pages(owner_user_id: int | None = None) -> dict[str, Any]:
    _ensure_pages_allowed()
    try:
        credentials = _resolve_pages_credentials(owner_user_id)
        fallback_page_ids = [
            str(row.get("page_id") or "").strip()
            for row in meta_hierarchy_repo.list_pages(
                "production",
                owner_user_id=owner_user_id,
            )
            if str(row.get("page_id") or "").strip()
        ]
        fallback_page_ids.extend(
            str(row.get("page_id") or "").strip()
            for row in list_page_rows(owner_user_id)
            if str(row.get("page_id") or "").strip()
        )
        business_ids = [
            str(value).strip()
            for value in (
                credentials.get("business_ids")
                or credentials.get("META_BUSINESS_IDS")
                or []
            )
            if str(value).strip()
        ]
        fetched = execute_external_call(
            "meta_pages",
            "fetch_pages",
            lambda: fetch_pages(
                credentials["access_token"],
                api_version=credentials["api_version"],
                app_id=credentials["app_id"],
                before_request=_ensure_pages_allowed,
                business_ids=business_ids,
                fallback_page_ids=list(dict.fromkeys(fallback_page_ids)),
            ),
        )
    except MetaProviderError as error:
        record_provider_api_error(
            "meta-pages",
            error,
            source_layer="backend.services.pages",
        )
        raise
    pages_saved = upsert_pages(
        credentials["provider_id"],
        fetched["pages"],
        owner_user_id,
    )
    posts_saved = upsert_posts(fetched["posts"], owner_user_id)
    comments_saved = upsert_comments(fetched["comments"], owner_user_id)
    insights_saved = upsert_insights(fetched["insights"], owner_user_id)
    return {
        "pages_synced": pages_saved,
        "posts_synced": posts_saved,
        "comments_synced": comments_saved,
        "insights_synced": insights_saved,
        "meta_insights_returned": len(fetched.get("insights", [])),
        "meta_insights_saved": insights_saved,
        "message": "Meta Pages, posts, comments, and insights synchronized.",
        "errors": fetched.get("errors", []),
    }


def list_pages(owner_user_id: int | None = None) -> list[dict[str, Any]]:
    return list_page_rows(owner_user_id)


def list_posts(page_id: str, owner_user_id: int | None = None) -> list[dict[str, Any]]:
    return list_post_rows(page_id, owner_user_id)


def list_comments(page_id: str, owner_user_id: int | None = None) -> list[dict[str, Any]]:
    return list_comment_rows(page_id, owner_user_id)


def list_insights(page_id: str, owner_user_id: int | None = None) -> list[dict[str, Any]]:
    return list_insight_rows(page_id, owner_user_id)


def publish_page_post(
    page_id: str,
    message: str,
    owner_user_id: int | None = None,
) -> dict[str, str]:
    _ensure_pages_allowed(write=True)
    try:
        if get_page_row(page_id, owner_user_id) is None:
            raise PageNotFoundError("The requested Meta Page was not found.")
        page_token = get_page_token(page_id, owner_user_id)
        if not page_token:
            raise MetaAPIError("The Meta Page has no stored access token.")
        credentials = _resolve_pages_credentials(owner_user_id)
        result = execute_external_call(
            "meta_pages",
            "publish_page_post",
            lambda: publish_meta_page_post(
                page_id,
                message,
                page_token,
                api_version=credentials["api_version"],
                app_id=credentials["app_id"],
                before_request=lambda: _ensure_pages_allowed(write=True),
            ),
            account_or_session=page_id,
        )
        post_id = result.get("id")
        if not post_id:
            raise MetaAPIError("Meta did not return the published post ID.")
        return {
            "page_id": page_id,
            "post_id": str(post_id),
            "platform": "FACEBOOK",
        }
    except MetaProviderError as error:
        record_provider_api_error(
            "meta-pages",
            error,
            source_layer="backend.services.pages",
        )
        raise


def reply_to_page_comment(
    comment_id: str,
    message: str,
    owner_user_id: int | None = None,
) -> dict[str, Any]:
    _ensure_pages_allowed(write=True)
    try:
        comment = get_comment_row(comment_id, owner_user_id)
        if comment is None:
            raise PageNotFoundError("The requested Meta comment was not found.")
        page_token = get_page_token(str(comment["page_id"]), owner_user_id)
        if not page_token:
            raise MetaAPIError("The Meta Page has no stored access token.")
        credentials = _resolve_pages_credentials(owner_user_id)
        execute_external_call(
            "meta_pages",
            "reply_to_comment",
            lambda: reply_meta_to_comment(
                comment_id,
                message,
                str(comment["platform"]),
                page_token,
                api_version=credentials["api_version"],
                app_id=credentials["app_id"],
                before_request=lambda: _ensure_pages_allowed(write=True),
            ),
            account_or_session=comment_id,
        )
        mark_comment_replied(comment_id, owner_user_id)
        return {"comment_id": comment_id, "replied": True}
    except MetaProviderError as error:
        record_provider_api_error(
            "meta-pages",
            error,
            source_layer="backend.services.pages",
        )
        raise
