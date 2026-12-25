"""Read-only Meta Graph API client for business hierarchy ingestion."""

import json
from collections.abc import Callable
from typing import Any
from urllib.parse import parse_qs, urlsplit

import requests


_BUSINESS_FIELDS = "id,name,verification_status"
_ACCOUNT_FIELDS = (
    "id,account_id,name,currency,timezone_name,account_status,amount_spent,balance,"
    "business{id,name}"
)
_DISCOVERY_ACCOUNT_FIELDS = (
    "id,account_id,name,currency,account_status,business{id,name}"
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
    "account_currency,spend,impressions,reach,clicks,ctr,cpc,cpm,frequency,actions,"
    "action_values,cost_per_action_type,attribution_setting"
)
_BREAKDOWN_DIMENSIONS = {
    "demographics": ("age", "gender"),
    "geo": ("region",),
    "placement": ("publisher_platform", "platform_position"),
    "device": ("device_platform",),
    "hourly": ("hourly_stats_aggregated_by_advertiser_time_zone",),
}
_NODE_FIELDS = {
    "profile": "id,name,email",
    "business": _BUSINESS_FIELDS,
    "ad_account": _ACCOUNT_FIELDS,
    "page": _PAGE_FIELDS,
    "campaign": _CAMPAIGN_FIELDS,
    "adset": _ADSET_FIELDS,
    "ad": _AD_FIELDS,
    "creative": (
        "id,name,title,body,call_to_action_type,thumbnail_url,image_url,"
        "object_story_spec"
    ),
}
_EFFECTIVE_STATUS_FILTER = json.dumps([{
    "field": "effective_status",
    "operator": "IN",
    "value": [
        "ACTIVE",
        "PAUSED",
        "DELETED",
        "ARCHIVED",
        "PENDING_REVIEW",
        "DISAPPROVED",
        "PREAPPROVED",
        "PENDING_BILLING_INFO",
        "CAMPAIGN_PAUSED",
        "ADSET_PAUSED",
        "IN_PROCESS",
        "WITH_ISSUES",
    ],
}])


class MetaHierarchyAPIError(RuntimeError):
    """Sanitized Meta API error with an HTTP-like status for gateway logging."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        error_code: str | None = None,
        meta_code: str | None = None,
        meta_subcode: str | None = None,
        meta_type: str | None = None,
        meta_message: str | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.error_code = error_code or "META_API_ERR"
        self.meta_code = meta_code
        self.meta_subcode = meta_subcode
        self.meta_type = meta_type
        self.meta_message = meta_message


class MetaHierarchyGraphClient:
    """Graph reader that requires callers to wrap each request in the gateway."""

    def __init__(
        self,
        access_token: str,
        gateway_caller: Callable[..., Any],
        *,
        api_version: str = "v26.0",
        app_id: str = "",
        base_url: str = "https://graph.facebook.com",
        max_pages: int = 100,
        timeout: int = 45,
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
        self._throttle_usage: dict[str, Any] = {
            "X-Business-Use-Case-Usage": None,
            "X-FB-Ads-Insights-Throttle": None,
        }

    @property
    def throttle_usage(self) -> dict[str, Any]:
        return dict(self._throttle_usage)

    @staticmethod
    def _parse_usage_header(value: Any) -> Any:
        if value is None:
            return None
        if not isinstance(value, str):
            return value
        try:
            return json.loads(value)
        except (json.JSONDecodeError, TypeError):
            return value

    def _http_get(self, endpoint: str, params: dict[str, Any]) -> dict[str, Any]:
        headers = {
            "Authorization": f"Bearer {self._access_token}",
            "Content-Type": "application/json",
        }
        if self._app_id:
            headers["User-Agent"] = f"MetaLab/{self._app_id}"
        try:
            response = requests.get(
                f"{self._base_url}/{self._api_version}/{endpoint.lstrip('/')}",
                headers=headers,
                params=params,
                timeout=self._timeout,
            )
        except requests.exceptions.Timeout:
            raise MetaHierarchyAPIError(
                "Meta took too long to respond (timeout). Retry or select a "
                "shorter Date Preset (e.g., Last 7 days).",
                status_code=504,
            ) from None
        response_headers = getattr(response, "headers", {})
        if response_headers:
            normalized_headers = {
                str(key).lower(): value
                for key, value in response_headers.items()
            }
            for name in self._throttle_usage:
                value = normalized_headers.get(name.lower())
                if value is not None:
                    self._throttle_usage[name] = self._parse_usage_header(value)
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
            message, error_code = self._translated_error(code)
            raise MetaHierarchyAPIError(
                message,
                status_code=status,
                error_code=error_code,
                meta_code=code or None,
                meta_subcode=(
                    str(graph_error.get("error_subcode"))
                    if graph_error.get("error_subcode") is not None
                    else None
                ),
                meta_type=(
                    str(graph_error.get("type"))
                    if graph_error.get("type") is not None
                    else None
                ),
                meta_message=(
                    str(graph_error.get("message"))
                    if graph_error.get("message") is not None
                    else None
                ),
            )
        return payload

    @staticmethod
    def _translated_error(code: str) -> tuple[str, str]:
        if code == "190":
            return (
                "The Meta token is expired, invalid, or revoked. Generate or update "
                "the token in Noyau Connections.",
                "META_API_ERR",
            )
        if code in {"10", "200", "294"}:
            return (
                "Meta permission is missing or this asset is not assigned. Check "
                "System User > Assign Assets and the required read scope.",
                "META_AUTH_200" if code == "200" else "META_API_ERR",
            )
        if code in {"4", "17", "32", "613", "80004"}:
            return (
                "Meta is temporarily rate-limiting this request. Wait and retry.",
                "META_API_ERR",
            )
        if code == "100":
            return (
                "Meta rejected this request because an ID format, parameter, or "
                "supported edge is invalid.",
                "META_API_ERR",
            )
        return (
            "Meta could not complete this hierarchy request. Review the asset, "
            "permissions, and provider connection, then retry.",
            "META_API_ERR",
        )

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
            data = payload.get("data")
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
            fields="id,name",
            operation="meta_hierarchy_businesses",
        )

    def fetch_my_ad_accounts(self) -> list[dict[str, Any]]:
        return self._get_all(
            "me/adaccounts",
            fields=_DISCOVERY_ACCOUNT_FIELDS,
            operation="meta_hierarchy_my_ad_accounts",
        )

    def fetch_my_pages(self) -> list[dict[str, Any]]:
        return self._get_all(
            "me/accounts",
            fields="id,name,category,access_token",
            operation="meta_hierarchy_my_pages",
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
            params={"filtering": _EFFECTIVE_STATUS_FILTER},
            operation="meta_hierarchy_campaigns",
        )

    def fetch_adsets(self, account_id: str) -> list[dict[str, Any]]:
        return self._get_all(
            f"{account_id}/adsets",
            fields=_ADSET_FIELDS,
            account_or_session=account_id,
            params={"filtering": _EFFECTIVE_STATUS_FILTER},
            operation="meta_hierarchy_adsets",
        )

    def fetch_ads(self, account_id: str) -> list[dict[str, Any]]:
        return self._get_all(
            f"{account_id}/ads",
            fields=_AD_FIELDS,
            account_or_session=account_id,
            params={"filtering": _EFFECTIVE_STATUS_FILTER},
            operation="meta_hierarchy_ads",
        )

    def fetch_ad(self, ad_id: str, account_id: str) -> dict[str, Any]:
        return self._request(
            ad_id,
            {"fields": _AD_FIELDS},
            operation="meta_hierarchy_ad",
            account_or_session=account_id,
        )

    def fetch_node(self, node_type: str, target_id: str | None = None) -> dict[str, Any]:
        """Fetch one exact Graph node, with `/me` reserved for profile."""
        if node_type not in _NODE_FIELDS:
            raise ValueError(f"Unsupported Meta node_type: {node_type}")
        if node_type != "profile" and (
            target_id is None or str(target_id).strip() == ""
        ):
            raise ValueError(f"{node_type} target ID is required.")
        node_id = "me" if node_type == "profile" else str(target_id).strip()
        if node_type == "ad_account" and not node_id.startswith("act_"):
            node_id = f"act_{node_id}"
        return self._request(
            node_id,
            {"fields": _NODE_FIELDS[node_type]},
            operation=f"meta_hierarchy_node_{node_type}",
            account_or_session=None if node_type == "profile" else node_id,
        )

    def fetch_node_children(
        self,
        node_type: str,
        target_id: str,
        edge: str,
        parent: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        """Fetch one supported child edge using the same gateway wrapper."""
        node_id = str(target_id)
        if node_type == "ad_account" and not node_id.startswith("act_"):
            node_id = f"act_{node_id}"
        if node_type == "profile" and edge == "businesses":
            return self.fetch_businesses()
        if node_type == "profile" and edge == "pages":
            return self.fetch_my_pages()
        if node_type == "business" and edge == "ad_accounts":
            return self.fetch_ad_accounts(node_id)
        if node_type == "business" and edge == "pages":
            return self.fetch_pages(node_id)
        if node_type == "ad_account":
            if edge == "campaigns":
                return self.fetch_campaigns(node_id)
            if edge == "adsets":
                return self.fetch_adsets(node_id)
            if edge == "ads":
                return self.fetch_ads(node_id)
        child_field = {
            ("campaign", "adsets"): ("adset", _ADSET_FIELDS),
            ("campaign", "ads"): ("ad", _AD_FIELDS),
            ("adset", "ads"): ("ad", _AD_FIELDS),
        }.get((node_type, edge))
        if child_field:
            child_type, fields = child_field
            return self._get_all(
                f"{node_id}/{edge}",
                fields=fields,
                account_or_session=node_id,
                params={"filtering": _EFFECTIVE_STATUS_FILTER},
                operation=f"meta_hierarchy_{child_type}s",
            )
        if node_type == "ad" and edge == "creative":
            creative = parent.get("creative") if isinstance(parent, dict) else None
            creative_id = creative.get("id") if isinstance(creative, dict) else None
            if not creative_id:
                raise ValueError("Meta ad response did not include a creative ID.")
            return [self.fetch_node("creative", str(creative_id))]
        raise ValueError(f"Unsupported Meta child edge: {node_type}.{edge}")

    def fetch_node_insights(
        self,
        node_type: str,
        target_id: str,
        date_preset: str,
    ) -> list[dict[str, Any]]:
        """Fetch daily insights from the exact selected node."""
        entity_level = {
            "ad_account": "account",
            "campaign": "campaign",
            "adset": "adset",
            "ad": "ad",
        }.get(node_type)
        if entity_level is None:
            raise ValueError(f"Insights are not supported for {node_type}.")
        node_id = str(target_id)
        if node_type == "ad_account" and not node_id.startswith("act_"):
            node_id = f"act_{node_id}"
        return self._get_all(
            f"{node_id}/insights",
            fields=_INSIGHT_FIELDS,
            account_or_session=node_id,
            params={
                "level": entity_level,
                "date_preset": date_preset,
                "time_increment": 1,
            },
            operation=f"meta_hierarchy_insights_{entity_level}",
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

    def fetch_insights_breakdown(
        self,
        target_id: str,
        breakdown_group: str,
        date_preset: str = "last_30d",
        level: str | None = None,
        *,
        time_range: dict[str, str] | None = None,
        time_increment: int = 1,
    ) -> list[dict[str, Any]]:
        """Fetch all pages of one isolated Insights breakdown group."""
        try:
            dimensions = _BREAKDOWN_DIMENSIONS[breakdown_group]
        except KeyError as error:
            raise ValueError(f"Unsupported Meta breakdown group: {breakdown_group}") from error
        node_id = str(target_id).strip()
        if not node_id:
            raise ValueError("Meta breakdown target ID is required.")
        if node_id.isdigit() and level in (None, "account"):
            node_id = f"act_{node_id}"
        params: dict[str, Any] = {
            "breakdowns": ",".join(dimensions),
            "time_increment": time_increment,
        }
        if time_range is not None:
            params["time_range"] = json.dumps(time_range, separators=(",", ":"))
        else:
            params["date_preset"] = date_preset
        if level is not None:
            params["level"] = level
        return self._get_all(
            f"{node_id}/insights",
            fields=_INSIGHT_FIELDS,
            account_or_session=node_id,
            params=params,
            operation=f"meta_hierarchy_insights_breakdown_{breakdown_group}",
        )
