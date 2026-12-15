"""Guarded Meta ad creation using only the dedicated sandbox credential."""

import json
import re
from typing import Any, Callable

import config
import requests
from providers.meta.client import MetaAPIError, MetaAuthError
from providers.meta.limits import check_and_record

_REQUEST_TIMEOUT_SEC = 15
_TEST_BUDGET_MINOR_UNITS = "100"


def _sandbox_configuration(
    token_override: str | None = None,
    account_id_override: str | None = None,
    page_id_override: str | None = None,
    rate_limit_override: int | None = None,
    api_version_override: str | None = None,
    app_id_override: str | None = None,
) -> tuple[str, str, str, int, str, str]:
    token = (token_override or "").strip()
    account_id = (account_id_override or "").strip()
    page_id = (page_id_override or "").strip()
    api_version = (api_version_override or "v21.0").strip()
    app_id = (app_id_override or "").strip()
    if not token:
        raise MetaAPIError("The dedicated Meta sandbox ads token is not configured.")
    if account_id.startswith("act_"):
        account_id = account_id[4:]
    if not account_id.isdigit() or not page_id.isdigit():
        raise MetaAPIError("Valid Meta sandbox account and page IDs are required.")
    if not re.fullmatch(r"v\d+(?:\.\d+)?", api_version):
        raise MetaAPIError("Meta API version is invalid.")
    rate_limit = rate_limit_override or 30
    return token, f"act_{account_id}", page_id, rate_limit, api_version, app_id


def _post(
    endpoint: str,
    token: str,
    payload: dict[str, Any],
    before_request: Callable[[], None] | None = None,
    account_id: str = "",
    rate_limit_per_hour: int = 30,
    api_version: str = "v21.0",
    app_id: str = "",
) -> str:
    url = (
        f"{config.META_GRAPH_BASE_URL.rstrip('/')}/"
        f"{api_version}/{endpoint.lstrip('/')}"
    )
    if before_request is not None:
        before_request()
    check_and_record(account_id, rate_limit_per_hour)
    try:
        response = requests.post(
            url,
            headers={
                "Authorization": f"Bearer {token}",
                **({"User-Agent": f"MetaLab/{app_id}"} if app_id else {}),
            },
            data=payload,
            timeout=_REQUEST_TIMEOUT_SEC,
        )
    except requests.RequestException:
        raise MetaAPIError("Meta sandbox request failed.") from None
    try:
        result = response.json()
    except ValueError:
        raise MetaAPIError("Meta sandbox returned an invalid response.") from None
    if not isinstance(result, dict):
        raise MetaAPIError("Meta sandbox returned an invalid response.")
    if not response.ok or "error" in result:
        api_error = result.get("error")
        code = api_error.get("code") if isinstance(api_error, dict) else None
        error_subcode = (
            api_error.get("error_subcode")
            if isinstance(api_error, dict)
            else None
        )
        safe_message = (
            api_error.get("error_user_msg") or api_error.get("message")
            if isinstance(api_error, dict)
            else None
        )
        safe_message = str(safe_message or "Meta sandbox API request failed").replace(
            token,
            "[REDACTED]",
        )
        diagnostic = (
            f"Meta sandbox API error for {endpoint} "
            f"(HTTP {response.status_code}): {safe_message}"
            f" [code={code if code is not None else 'unknown'}"
            f", error_subcode={error_subcode if error_subcode is not None else 'unknown'}]"
        )
        if str(code) == "200":
            raise MetaAuthError(diagnostic, code=code)
        raise MetaAPIError(
            diagnostic,
            code=code,
        )
    object_id = result.get("id")
    if not object_id:
        raise MetaAPIError("Meta sandbox did not return a created object ID.")
    return str(object_id)


def create_test_ad(
    *,
    token: str | None = None,
    account_id: str | None = None,
    page_id: str | None = None,
    rate_limit_per_hour: int | None = None,
    api_version: str | None = None,
    app_id: str | None = None,
    before_request: Callable[[], None] | None = None,
) -> dict[str, str]:
    token, account_id, page_id, limit, api_version, app_id = _sandbox_configuration(
        token,
        account_id,
        page_id,
        rate_limit_per_hour,
        api_version,
        app_id,
    )
    campaign_id = _post(
        f"{account_id}/campaigns",
        token,
        {
            "name": "Meta Lab Sandbox Test Campaign",
            "objective": "OUTCOME_TRAFFIC",
            "status": "PAUSED",
            "special_ad_categories": "[]",
            "is_adset_budget_sharing_enabled": "false",
        },
        before_request,
        account_id,
        limit,
        api_version,
        app_id,
    )
    ad_set_id = _post(
        f"{account_id}/adsets",
        token,
        {
            "name": "Meta Lab Sandbox Test Ad Set",
            "campaign_id": campaign_id,
            "daily_budget": _TEST_BUDGET_MINOR_UNITS,
            "billing_event": "IMPRESSIONS",
            "optimization_goal": "LINK_CLICKS",
            "bid_strategy": "LOWEST_COST_WITHOUT_CAP",
            "targeting": json.dumps({
                "geo_locations": {"countries": ["US"]},
                "age_min": 18,
                "age_max": 65,
                "publisher_platforms": ["facebook"],
                "facebook_positions": ["feed"],
            }),
            "status": "PAUSED",
        },
        before_request,
        account_id,
        limit,
        api_version,
        app_id,
    )
    creative_id = _post(
        f"{account_id}/adcreatives",
        token,
        {
            "name": "Meta Lab Sandbox Test Creative",
            "object_story_spec": json.dumps({
                "page_id": page_id,
                "link_data": {
                    "link": "https://example.com",
                    "message": "Meta Lab sandbox test ad.",
                    "call_to_action": {
                        "type": "LEARN_MORE",
                        "value": {"link": "https://example.com"},
                    },
                },
            }),
        },
        before_request,
        account_id,
        limit,
        api_version,
        app_id,
    )
    ad_id = _post(
        f"{account_id}/ads",
        token,
        {
            "name": "Meta Lab Sandbox Test Ad",
            "adset_id": ad_set_id,
            "creative": json.dumps({"creative_id": creative_id}),
            "status": "PAUSED",
        },
        before_request,
        account_id,
        limit,
        api_version,
        app_id,
    )
    return {
        "campaign_id": campaign_id,
        "ad_set_id": ad_set_id,
        "creative_id": creative_id,
        "ad_id": ad_id,
    }
