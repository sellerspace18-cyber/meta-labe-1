"""Read-only Meta Graph API client for business hierarchy ingestion."""

from collections.abc import Callable
from typing import Any
from urllib.parse import parse_qs, urlsplit

import requests


_BUSINESS_FIELDS = "id,name,verification_status"
_ACCOUNT_FIELDS = (
    "id,account_id,name,currency,timezone_name,account_status,amount_spent,balance"
)
_PAGE_FIELDS = "id,name,category,fan_count,followers_count"
_CAMPAIGN_FIELDS = (
    "id,account_id,name,objective,status,effective_status,daily_budget,"
    "lifetime_budget,buying_type"
)
_ADSET_FIELDS = (
    "id,campaign_id,account_id,name,status,effective_status,optimization_goal,"
    "billing_event,daily_budget,lifetime_budget,targeting"
)
_AD_FIELDS = (
    "id,adset_id,campaign_id,account_id,name,status,effective_status,"
    "creative{id,title,body,call_to_action_type,thumbnail_url,image_url,"
    "object_story_spec}"
)
_INSIGHT_FIELDS = (
    "account_id,campaign_id,adset_id,ad_id,date_start,date_stop,"
    "account_currency,spend,impressions,reach,clicks,ctr,cpc,cpm,actions,"
    "cost_per_action_type"
)


class MetaHierarchyAPIError(RuntimeError):
    """Sanitized Meta API error with an HTTP-like status for gateway logging."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        error_code: str | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.error_code = error_code or "META_API_ERR"


class MetaHierarchyGraphClient:
    """Graph reader that requires callers to wrap each request in the gateway."""

    def __init__(
        self,
        access_token: str,
        gateway_caller: Callable[..., Any],
        *,
        api_version: str = "v21.0",
        app_id: str = "",
        base_url: str = "https://graph.facebook.com",
        max_pages: int = 100,
        timeout: int = 15,
    ) -> None:
        if not access_token:
            raise ValueError("Meta access token is required.")
        if not api_version.startswith("v"):
            raise ValueError("Meta API version must start with 'v'.")
        if max_pages < 1:
            raise ValueError("max_pages must be at least one.")
        self._access_token = access_token
        self._gateway_caller = gateway_caller
        self._api_version = api_version
        self._app_id = app_id
        self._base_url = base_url.rstrip("/")
        self._max_pages = min(max_pages, 100)
        self._timeout = timeout

    def _http_get(self, endpoint: str, params: dict[str, Any]) -> dict[str, Any]:
        headers = {
            "Authorization": f"Bearer {self._access_token}",
            "Content-Type": "application/json",
        }
        if self._app_id:
            headers["User-Agent"] = f"MetaLab/{self._app_id}"
        response = requests.get(
            f"{self._base_url}/{self._api_version}/{endpoint.lstrip('/')}",
            headers=headers,
            params=params,
            timeout=self._timeout,
        )
        try:
            payload = response.json()
        except ValueError:
            raise MetaHierarchyAPIError(
                f"Meta returned an invalid response (HTTP {response.status_code}).",
                status_code=response.status_code,
            ) from None
        if not isinstance(payload, dict):
            raise MetaHierarchyAPIError("Meta returned an invalid response.")
        error = payload.get("error")
        if not response.ok or error:
            graph_error = error if isinstance(error, dict) else {}
            code = str(graph_error.get("code", ""))
            status = response.status_code
            message = (
                "Meta rejected the hierarchy request because a permission is missing."
                if code == "200"
                else f"Meta hierarchy request failed (HTTP {status}, code {code or 'unknown'})."
            )
            error_code = "META_AUTH_200" if code == "200" else "META_API_ERR"
            raise MetaHierarchyAPIError(
                message,
                status_code=status,
                error_code=error_code,
            )
        return payload

    def _request(
        self,
        endpoint: str,
        params: dict[str, Any],
        *,
        operation: str,
        account_or_session: str | None = None,
    ) -> dict[str, Any]:
        return self._gateway_caller(
            provider_key="meta_ads",
            operation=operation,
            fn=lambda: self._http_get(endpoint, params),
            account_or_session=account_or_session,
        )

    def _get_all(
        self,
        endpoint: str,
        *,
        fields: str,
        account_or_session: str | None = None,
        params: dict[str, Any] | None = None,
        operation: str,
    ) -> list[dict[str, Any]]:
        page_params = dict(params or {})
        page_params["fields"] = fields
        rows: list[dict[str, Any]] = []
        seen_cursors: set[tuple[tuple[str, str], ...]] = set()
        has_next_page = False
        for _ in range(self._max_pages):
            payload = self._request(
                endpoint,
                page_params,
                operation=operation,
                account_or_session=account_or_session,
            )
            data = payload.get("data", [])
            if not isinstance(data, list):
                raise MetaHierarchyAPIError("Meta returned an invalid data page.")
            if any(not isinstance(row, dict) for row in data):
                raise MetaHierarchyAPIError("Meta returned an invalid hierarchy row.")
            rows.extend(data)

            paging = payload.get("paging")
            next_url = paging.get("next") if isinstance(paging, dict) else None
            if not next_url:
                has_next_page = False
                break
            has_next_page = True
            next_params = parse_qs(urlsplit(str(next_url)).query)
            cursors = paging.get("cursors", {}) if isinstance(paging, dict) else {}
            after = cursors.get("after") if isinstance(cursors, dict) else None
            cursor_params: dict[str, str] = {}
            if after:
                cursor_params["after"] = str(after)
            else:
                cursor_params = {
                    key: values[-1]
                    for key, values in next_params.items()
                    if values
                    and key.lower() not in {"access_token", "appsecret_proof"}
                }
            if not cursor_params:
                raise MetaHierarchyAPIError(
                    "Meta provided a next page without a usable cursor."
                )
            cursor_key = tuple(sorted(cursor_params.items()))
            if cursor_key in seen_cursors:
                raise MetaHierarchyAPIError("Meta repeated a hierarchy page cursor.")
            seen_cursors.add(cursor_key)
            page_params.update(cursor_params)
        else:
            if has_next_page:
                raise MetaHierarchyAPIError(
                    f"Meta hierarchy pagination exceeded the {self._max_pages}-page safety cap."
                )
        return rows

    def fetch_businesses(self) -> list[dict[str, Any]]:
        return self._get_all(
            "me/businesses",
            fields=_BUSINESS_FIELDS,
            operation="meta_hierarchy_businesses",
        )

    def fetch_business(self, business_id: str) -> dict[str, Any]:
        return self._request(
            business_id,
            {"fields": _BUSINESS_FIELDS},
            operation="meta_hierarchy_business",
            account_or_session=business_id,
        )

    def fetch_ad_accounts(self, business_id: str) -> list[dict[str, Any]]:
        return self._get_all(
            f"{business_id}/owned_ad_accounts",
            fields=_ACCOUNT_FIELDS,
            account_or_session=business_id,
            operation="meta_hierarchy_ad_accounts",
        )

    def fetch_pages(self, business_id: str) -> list[dict[str, Any]]:
        return self._get_all(
            f"{business_id}/owned_pages",
            fields=_PAGE_FIELDS,
            account_or_session=business_id,
            operation="meta_hierarchy_pages",
        )

    def fetch_campaigns(self, account_id: str) -> list[dict[str, Any]]:
        return self._get_all(
            f"{account_id}/campaigns",
            fields=_CAMPAIGN_FIELDS,
            account_or_session=account_id,
            operation="meta_hierarchy_campaigns",
        )

    def fetch_adsets(self, campaign_id: str, account_id: str) -> list[dict[str, Any]]:
        return self._get_all(
            f"{campaign_id}/adsets",
            fields=_ADSET_FIELDS,
            account_or_session=account_id,
            operation="meta_hierarchy_adsets",
        )

    def fetch_ads(self, adset_id: str, account_id: str) -> list[dict[str, Any]]:
        return self._get_all(
            f"{adset_id}/ads",
            fields=_AD_FIELDS,
            account_or_session=account_id,
            operation="meta_hierarchy_ads",
        )

    def fetch_insights(
        self,
        account_id: str,
        entity_level: str,
        date_preset: str,
    ) -> list[dict[str, Any]]:
        return self._get_all(
            f"{account_id}/insights",
            fields=_INSIGHT_FIELDS,
            account_or_session=account_id,
            params={
                "level": entity_level,
                "date_preset": date_preset,
                "time_increment": 1,
            },
            operation=f"meta_hierarchy_insights_{entity_level}",
        )
