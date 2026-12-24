"""Focused tests for targeted Meta extraction and Noyau guidance."""

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from backend.main import app
from backend.routers import meta_hierarchy as hierarchy_router
from backend.services import meta_requirements, meta_tree_extractor
from backend.services.auth import require_auth
from database import DatabaseError
from database import meta_hierarchy_repo
from database.schema import TABLES
from logger import ErrorCode
from providers.meta import hierarchy_client


_NODE_TYPES = {
    "profile", "business", "ad_account", "page",
    "campaign", "adset", "ad", "creative",
}
_EXPECTED_CAPABILITIES = {
    "profile": (True, False),
    "business": (True, False),
    "ad_account": (True, True),
    "page": (True, False),
    "campaign": (True, True),
    "adset": (True, True),
    "ad": (True, True),
}


def test_requirements_catalog_covers_every_supported_node_type() -> None:
    catalog = meta_requirements.get_meta_requirements_catalog()

    assert set(catalog) == _NODE_TYPES
    expected_id_fields = {
        "profile": None,
        "business": "business_id",
        "ad_account": "ad_account_id",
        "page": "page_id",
        "campaign": "campaign_id",
        "adset": "adset_id",
        "ad": "ad_id",
        "creative": "creative_id",
    }
    for node_type, spec in catalog.items():
        assert spec["required_id_field"] == expected_id_fields[node_type]
        assert "required_id_field" in spec
        assert spec["required_token_type"] in {"user_or_system_user", "page"}
        assert isinstance(spec["required_permissions"], list)
        assert isinstance(spec["supported_children"], list)
        assert spec["noyau_provider_key"]
        assert spec["noyau_variable_keys"]
    for node_type, (discovery, insights) in _EXPECTED_CAPABILITIES.items():
        assert catalog[node_type]["supports_discovery"] is discovery
        assert catalog[node_type]["supports_ads_insights"] is insights


def test_readiness_blocks_missing_id_and_token_with_noyau_guidance(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        meta_requirements,
        "get_provider_runtime_config",
        lambda _key: None,
    )
    monkeypatch.setattr(
        meta_requirements,
        "get_provider",
        lambda _provider_id: {"id": 23, "enabled": True, "status": "ACTIVE"},
    )
    monkeypatch.setattr(
        meta_requirements,
        "list_provider_variables",
        lambda _provider_id: [],
    )
    readiness = meta_requirements.check_extraction_readiness(
        "campaign",
        target_id=None,
        provider_id=23,
    )

    assert readiness["ready"] is False
    assert {issue["code"] for issue in readiness["issues"]} == {
        "missing_id", "missing_token",
    }
    for issue in readiness["issues"]:
        assert issue["fix_location"] == {
            "section": "Noyau Connections",
            "route": "/ads-configuration",
            "provider_id": 23,
            "variable_keys": readiness["requirements"]["noyau_variable_keys"],
        }
        assert issue["how_to_fix"]


def test_business_readiness_and_extraction_discover_with_blank_target(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider_variables = [{
        "id": 1,
        "var_key": "META_ACCESS_TOKEN",
        "status": "ACTIVE",
    }]
    monkeypatch.setattr(
        meta_requirements,
        "get_provider",
        lambda _provider_id: {"id": 9, "enabled": True, "status": "ACTIVE"},
    )
    monkeypatch.setattr(
        meta_requirements,
        "list_provider_variables",
        lambda *_args: provider_variables,
    )
    monkeypatch.setattr(
        meta_requirements,
        "reveal_variable",
        lambda *_args: {"value": "fixture-token"},
    )

    readiness = meta_requirements.check_extraction_readiness(
        "business",
        provider_id=9,
    )

    assert readiness["ready"] is True
    assert readiness["issues"] == []
    assert readiness["notes"] == [
        "Target discovery will run via /me/businesses.",
    ]

    calls: list[tuple[str, str, str]] = []
    raw_business = {"id": "business-1", "name": "Example Business"}

    class BusinessDiscoveryClient:
        def fetch_businesses(self) -> list[dict[str, Any]]:
            return [raw_business]

        def fetch_node(
            self,
            node_type: str,
            target_id: str | None,
        ) -> dict[str, Any]:
            assert node_type == "business"
            assert target_id == "business-1"
            return raw_business

        def fetch_node_children(
            self,
            node_type: str,
            target_id: str,
            edge: str,
            _parent: dict[str, Any] | None = None,
        ) -> list[dict[str, Any]]:
            calls.append((node_type, target_id, edge))
            if edge == "ad_accounts":
                return [{"id": "act_1", "name": "Account"}]
            if edge == "pages":
                return [{"id": "page-1", "name": "Page"}]
            raise AssertionError(f"Unexpected child request: {node_type}.{edge}")

    monkeypatch.setattr(
        meta_tree_extractor,
        "_resolve_credentials",
        lambda *_args: {
            "provider_id": 9,
            "access_token": "fixture-token",
            "api_version": "v26.0",
            "app_id": "",
            "business_id": None,
            "ad_account_id": None,
        },
    )
    monkeypatch.setattr(
        meta_tree_extractor,
        "_graph_client",
        lambda _credentials: BusinessDiscoveryClient(),
    )
    monkeypatch.setattr(meta_tree_extractor, "_context_for", lambda *_args: {})
    monkeypatch.setattr(
        meta_tree_extractor,
        "_store_hierarchy_node",
        lambda node_type, raw, *_args: {
            "id": raw["id"],
            **({"business_id": raw["id"]} if node_type == "business" else {}),
        },
    )
    monkeypatch.setattr(
        meta_tree_extractor,
        "record_service_error",
        lambda *_args: None,
    )

    result = meta_tree_extractor.extract_meta_node(
        "business",
        provider_id=9,
        include_children=True,
    )

    assert result["status"] == "ok"
    assert result["counts"]["businesses"] == 1
    assert result["counts"]["ad_accounts"] == 1
    assert result["counts"]["pages"] == 1
    assert result["extracted_node"] == raw_business
    assert calls == [
        ("business", "business-1", "ad_accounts"),
        ("business", "business-1", "pages"),
    ]


@pytest.mark.parametrize("node_type", sorted(_EXPECTED_CAPABILITIES))
def test_blank_target_auto_discovery_covers_every_supported_node(
    node_type: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    node_ids = {
        "profile": "profile-1",
        "business": "business-1",
        "ad_account": "act_100",
        "page": "page-1",
        "campaign": "campaign-1",
        "adset": "adset-1",
        "ad": "ad-1",
    }
    calls: list[tuple[str, str | None]] = []
    insight_calls: list[str] = []
    stored_raw: list[dict[str, Any]] = []
    page_token = "never-return-this-page-token"

    class DiscoveryClient:
        def fetch_businesses(self) -> list[dict[str, Any]]:
            return [{"id": node_ids["business"], "name": "Business"}]

        def fetch_my_ad_accounts(self) -> list[dict[str, Any]]:
            return [{
                "id": node_ids["ad_account"],
                "account_id": "100",
                "business": {"id": node_ids["business"], "name": "Business"},
            }]

        def fetch_my_pages(self) -> list[dict[str, Any]]:
            return [{
                "id": node_ids["page"],
                "name": "Page",
                "access_token": page_token,
            }]

        def fetch_node(
            self,
            requested_type: str,
            target_id: str | None,
        ) -> dict[str, Any]:
            calls.append((requested_type, target_id))
            return {
                "id": target_id or node_ids[requested_type],
                "name": requested_type,
                **(
                    {"access_token": page_token}
                    if requested_type == "page"
                    else {}
                ),
            }

        def fetch_node_children(self, *_args: Any) -> list[dict[str, Any]]:
            return []

        def fetch_node_insights(
            self,
            requested_type: str,
            _target_id: str,
            _date_preset: str,
        ) -> list[dict[str, Any]]:
            insight_calls.append(requested_type)
            return []

    monkeypatch.setattr(
        meta_requirements,
        "get_provider",
        lambda _provider_id: {"id": 9, "enabled": True, "status": "ACTIVE"},
    )
    monkeypatch.setattr(
        meta_requirements,
        "list_provider_variables",
        lambda *_args: [{
            "id": 1,
            "var_key": "META_ACCESS_TOKEN",
            "status": "ACTIVE",
        }],
    )
    monkeypatch.setattr(
        meta_requirements,
        "reveal_variable",
        lambda *_args: {"value": "fixture-token"},
    )
    monkeypatch.setattr(
        meta_tree_extractor,
        "_resolve_credentials",
        lambda *_args: {
            "provider_id": 9,
            "access_token": "fixture-token",
            "api_version": "v26.0",
            "app_id": "",
        },
    )
    monkeypatch.setattr(
        meta_tree_extractor,
        "_graph_client",
        lambda _credentials: DiscoveryClient(),
    )
    monkeypatch.setattr(meta_tree_extractor, "_context_for", lambda *_args: {})
    monkeypatch.setattr(
        meta_tree_extractor,
        "_store_hierarchy_node",
        lambda requested_type, raw, *_args: (
            stored_raw.append(dict(raw))
            or {
                "id": raw["id"],
                "business_id": node_ids["business"],
                "account_id": node_ids["ad_account"],
                "campaign_id": node_ids["campaign"],
                "adset_id": node_ids["adset"],
            }
        ),
    )
    monkeypatch.setattr(
        meta_tree_extractor,
        "_stored_node_rows",
        lambda requested_type, *_args: [{
            {
                "campaign": "campaign_id",
                "adset": "adset_id",
                "ad": "ad_id",
            }.get(requested_type, "id"): node_ids[requested_type],
        }] if requested_type in {"campaign", "adset", "ad"} else [],
    )
    monkeypatch.setattr(meta_hierarchy_repo, "list_businesses", lambda *_args: [])
    monkeypatch.setattr(meta_tree_extractor, "record_service_error", lambda *_args: None)

    result = meta_tree_extractor.extract_meta_node(
        node_type,
        provider_id=9,
        include_insights=True,
    )

    assert result["status"] == "ok"
    assert result["counts"][{
        "profile": "profiles",
        "business": "businesses",
        "ad_account": "ad_accounts",
        "page": "pages",
        "campaign": "campaigns",
        "adset": "adsets",
        "ad": "ads",
    }[node_type]] == 1
    supports_insights = _EXPECTED_CAPABILITIES[node_type][1]
    assert (node_type in insight_calls) is supports_insights
    if not supports_insights:
        assert any(issue["severity"] == "INFO" for issue in result["errors"])
        assert all(issue["code"] != "internal_error" for issue in result["errors"])
    if node_type == "page":
        assert page_token not in json.dumps(result)
        assert page_token not in json.dumps(stored_raw)


def test_business_discovery_falls_back_to_account_businesses(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fallback_business = {"id": "business-fallback", "name": "Fallback business"}
    persisted: list[dict[str, Any]] = []

    class BusinessFallbackClient:
        def fetch_businesses(self) -> list[dict[str, Any]]:
            return []

        def fetch_my_ad_accounts(self) -> list[dict[str, Any]]:
            return [
                {"id": "act_1", "business": fallback_business},
                {"id": "act_2", "business": fallback_business},
            ]

        def fetch_node(
            self,
            node_type: str,
            target_id: str | None,
        ) -> dict[str, Any]:
            assert (node_type, target_id) == ("business", "business-fallback")
            return fallback_business

    monkeypatch.setattr(
        meta_tree_extractor,
        "check_extraction_readiness",
        lambda *_args, **_kwargs: {"ready": True, "issues": []},
    )
    monkeypatch.setattr(
        meta_tree_extractor,
        "_resolve_credentials",
        lambda *_args: {
            "provider_id": 9,
            "access_token": "fixture-token",
            "api_version": "v26.0",
            "app_id": "",
        },
    )
    monkeypatch.setattr(
        meta_tree_extractor,
        "_graph_client",
        lambda _credentials: BusinessFallbackClient(),
    )
    monkeypatch.setattr(meta_tree_extractor, "_context_for", lambda *_args: {})
    monkeypatch.setattr(
        meta_tree_extractor,
        "_store_hierarchy_node",
        lambda _node_type, raw, *_args: {"id": raw["id"], "business_id": raw["id"]},
    )
    monkeypatch.setattr(
        meta_tree_extractor,
        "persist_business",
        lambda _environment, business, *_args: persisted.append(dict(business)),
    )
    monkeypatch.setattr(meta_tree_extractor, "record_service_error", lambda *_args: None)

    result = meta_tree_extractor.extract_meta_node("business", provider_id=9)

    assert result["status"] == "ok"
    assert result["counts"]["businesses"] == 1
    assert result["extracted_node"] == fallback_business
    assert persisted == [fallback_business]


def test_page_extraction_persists_nested_business_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    persisted_businesses: list[dict[str, Any]] = []
    persisted_pages: list[dict[str, Any]] = []
    monkeypatch.setattr(
        meta_tree_extractor,
        "persist_business",
        lambda _environment, business, *_args: persisted_businesses.append(dict(business)),
    )
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "upsert_pages",
        lambda page: persisted_pages.append(dict(page)),
    )
    raw_page = {
        "id": "page-1",
        "name": "Example Page",
        "business": {"id": "business-1", "name": "Example Business"},
    }

    extracted = meta_tree_extractor._store_hierarchy_node(
        "page",
        raw_page,
        "production",
        9,
        {},
        12,
    )

    assert extracted["business_id"] == "business-1"
    assert persisted_businesses[0]["name"] == "Example Business"
    assert persisted_pages[0]["business_id"] == "business-1"
    assert persisted_pages[0]["name"] == "Example Page"


def test_ad_account_numeric_id_is_normalized_before_graph_fetch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    requested_urls: list[str] = []

    class Response:
        ok = True
        status_code = 200
        headers: dict[str, str] = {}

        def json(self) -> dict[str, Any]:
            return {"id": "act_123456"}

    def fake_get(url: str, **_kwargs: Any) -> Response:
        requested_urls.append(url)
        return Response()

    monkeypatch.setattr(hierarchy_client.requests, "get", fake_get)
    graph = hierarchy_client.MetaHierarchyGraphClient(
        "fixture-token",
        lambda **kwargs: kwargs["fn"](),
    )

    node = graph.fetch_node("ad_account", "123456")

    assert node["id"] == "act_123456"
    assert requested_urls[0].endswith("/act_123456")


def test_graph_client_translates_meta_error_and_distinguishes_empty_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Response:
        headers: dict[str, str] = {}
        status_code = 400
        ok = False

        def json(self) -> dict[str, Any]:
            return {
                "error": {
                    "code": 100,
                    "error_subcode": 33,
                    "type": "GraphMethodException",
                    "message": "Unsupported edge.",
                },
            }

    monkeypatch.setattr(hierarchy_client.requests, "get", lambda *_args, **_kwargs: Response())
    graph = hierarchy_client.MetaHierarchyGraphClient(
        "fixture-token",
        lambda **kwargs: kwargs["fn"](),
    )

    with pytest.raises(hierarchy_client.MetaHierarchyAPIError) as raised:
        graph.fetch_node("business", "business-1")

    assert raised.value.meta_code == "100"
    assert raised.value.meta_subcode == "33"
    assert raised.value.meta_type == "GraphMethodException"
    assert "HTTP 400" not in str(raised.value)
    assert "invalid" in str(raised.value)

    class EmptyResponse(Response):
        status_code = 200
        ok = True

        def json(self) -> dict[str, Any]:
            return {"data": []}

    monkeypatch.setattr(
        hierarchy_client.requests,
        "get",
        lambda *_args, **_kwargs: EmptyResponse(),
    )
    assert graph.fetch_businesses() == []


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        ({"error": {"code": 190}}, "expired_token"),
        ({"error": {"code": 200}}, "missing_permission"),
        ({"error": {"code": 10}}, "missing_permission"),
        ({"error": {"code": 17}}, "rate_limited"),
        ({"error": {"code": 100}}, "invalid_parameter"),
        (RuntimeError("circuit open"), "circuit_open"),
    ],
)
def test_meta_error_classification_is_actionable_and_secret_safe(
    payload: Any,
    expected: str,
) -> None:
    secret = "never-return-this-token-value"
    if isinstance(payload, dict):
        payload["error"]["message"] = f"Authorization token {secret} rejected"
    classified = meta_requirements.classify_meta_error(payload, "page", 9)

    assert classified["code"] == expected
    assert classified["fix_location"]["section"] == "Noyau Connections"
    assert classified["fix_location"]["route"] == "/ads-configuration"
    assert classified["fix_location"]["provider_id"] == 9
    assert secret not in repr(classified)
    if expected == "missing_permission":
        assert classified["missing_item"] in {
            "pages_read_engagement", "pages_show_list",
        }
    if expected == "expired_token":
        assert "Noyau Connections" in " ".join(classified["how_to_fix"])
    if expected == "invalid_parameter":
        assert "page" in classified["message"]
        assert "page" in " ".join(classified["how_to_fix"])


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (TypeError("access_token=local-secret"), "internal_error"),
        (KeyError("missing field"), "internal_error"),
        (ValueError("invalid row"), "internal_error"),
        (
            DatabaseError(ErrorCode.DB_QUERY_ERR, "database write failed"),
            "persistence_error",
        ),
    ],
)
def test_local_and_database_errors_are_not_classified_as_meta_errors(
    error: Exception,
    expected: str,
) -> None:
    classified = meta_requirements.classify_meta_error(error, "ad_account", 9)

    assert classified["code"] == expected
    assert type(error).__name__ in classified["message"]
    assert "local-secret" not in classified["message"]


def test_extraction_uses_gateway_stores_raw_node_and_reports_partial_child_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    raw_node = {"id": "business-1", "name": "Business One", "status": "VERIFIED"}
    captured: list[dict[str, Any]] = []
    gateway_calls: list[str] = []
    service_errors: list[tuple[str, str, BaseException | str]] = []

    class Response:
        ok = True
        status_code = 200

        def __init__(self, payload: dict[str, Any]) -> None:
            self.payload = payload

        def json(self) -> dict[str, Any]:
            return self.payload

    def fake_get(url: str, **_kwargs: Any) -> Response:
        if "owned_pages" in url:
            raise RuntimeError("simulated child failure")
        if "owned_ad_accounts" in url:
            return Response({"data": []})
        return Response(raw_node)

    def gateway(
        provider_key: str,
        operation: str,
        fn: Any,
        account_or_session: str | None = None,
    ) -> Any:
        gateway_calls.append(operation)
        assert provider_key == "meta_ads"
        return fn()

    monkeypatch.setattr(
        meta_tree_extractor,
        "check_extraction_readiness",
        lambda *_args, **_kwargs: {"ready": True, "issues": []},
    )
    monkeypatch.setattr(
        meta_tree_extractor,
        "_resolve_credentials",
        lambda *_args: {
            "provider_id": 9,
            "access_token": "fixture-token",
            "api_version": "v26.0",
            "app_id": "",
            "business_id": None,
            "ad_account_id": None,
        },
    )
    monkeypatch.setattr(
        meta_tree_extractor,
        "record_service_error",
        lambda service, operation, error: service_errors.append(
            (service, operation, error)
        ),
    )
    monkeypatch.setattr(meta_hierarchy_repo, "list_ad_accounts", lambda *_args: [])
    monkeypatch.setattr(meta_tree_extractor, "execute_external_call", gateway)
    monkeypatch.setattr(hierarchy_client.requests, "get", fake_get)
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "upsert_businesses",
        lambda row: captured.append(dict(row)) or 1,
    )

    result = meta_tree_extractor.extract_meta_node(
        "business",
        target_id="business-1",
        provider_id=9,
        include_children=True,
    )

    assert result["status"] == "partial"
    assert result["counts"]["businesses"] == 1
    assert result["extracted_node"] == raw_node
    assert captured[0]["raw_json"] == raw_node
    assert "meta_hierarchy_node_business" in gateway_calls
    assert "meta_hierarchy_ad_accounts" in gateway_calls
    assert "meta_hierarchy_pages" in gateway_calls
    assert result["errors"][0]["fix_location"]["section"] == "Noyau Connections"
    assert result["errors"][0]["step"] == "fetch_pages"
    assert service_errors[0][0:2] == ("meta_tree_extractor", "fetch_pages")


def test_account_extraction_persists_children_and_insights_with_real_signatures(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    account_id = "act_1759779951760290"
    campaign = {
        "id": "campaign-1",
        "account_id": account_id,
        "name": "Campaign",
        "objective": "OUTCOME_SALES",
        "status": "ACTIVE",
    }
    adset = {
        "id": "adset-1",
        "campaign_id": "campaign-1",
        "account_id": account_id,
        "name": "Ad set",
        "status": "ACTIVE",
    }
    ad = {
        "id": "ad-1",
        "adset_id": "adset-1",
        "campaign_id": "campaign-1",
        "account_id": account_id,
        "name": "Ad",
        "status": "ACTIVE",
        "creative": {"id": "creative-1", "title": "Creative"},
    }
    insights = [
        {
            "account_id": account_id,
            "date_start": f"2026-01-{day:02d}",
            "date_stop": f"2026-01-{day:02d}",
            "account_currency": "USD",
            "spend": "1.25",
            "impressions": "100",
        }
        for day in range(1, 6)
    ]
    account = {
        "id": account_id,
        "account_id": "1759779951760290",
        "name": "Test account",
        "currency": "USD",
        "timezone_name": "UTC",
        "account_status": 1,
    }
    payloads = {
        account_id: account,
        f"{account_id}/campaigns": {"data": [campaign]},
        f"{account_id}/adsets": {"data": [adset]},
        f"{account_id}/ads": {"data": [ad]},
        f"{account_id}/insights": {"data": insights},
    }
    stored: dict[str, list[dict[str, Any]]] = {}
    gateway_operations: list[str] = []

    def upsert_rows(table: str, rows: list[dict[str, Any]]) -> int:
        allowed_columns = set(TABLES[table]["columns"])
        for row in rows:
            assert row.keys() <= allowed_columns
        stored.setdefault(table, []).extend(dict(row) for row in rows)
        return len(rows)

    def fetch_all(
        table: str,
        filters: dict[str, Any] | None = None,
        order_by: str | None = None,
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        rows = list(stored.get(table, []))
        for key, value in (filters or {}).items():
            rows = [row for row in rows if row.get(key) == value]
        return rows[:limit] if limit is not None else rows

    class Response:
        ok = True
        status_code = 200

        def __init__(self, payload: dict[str, Any]) -> None:
            self.payload = payload

        def json(self) -> dict[str, Any]:
            return self.payload

    def fake_get(url: str, **_kwargs: Any) -> Response:
        endpoint = url.partition("/v26.0/")[2]
        assert endpoint in payloads
        return Response(payloads[endpoint])

    def gateway(
        provider_key: str,
        operation: str,
        fn: Any,
        account_or_session: str | None = None,
    ) -> Any:
        assert provider_key == "meta_ads"
        gateway_operations.append(operation)
        return fn()

    monkeypatch.setattr(meta_hierarchy_repo, "upsert_rows", upsert_rows)
    monkeypatch.setattr(meta_hierarchy_repo, "fetch_all", fetch_all)
    monkeypatch.setattr(
        meta_tree_extractor,
        "check_extraction_readiness",
        lambda *_args, **_kwargs: {"ready": True, "issues": []},
    )
    monkeypatch.setattr(
        meta_tree_extractor,
        "_resolve_credentials",
        lambda *_args: {
            "provider_id": 9,
            "access_token": "fixture-token",
            "api_version": "v26.0",
            "app_id": "",
            "business_id": "business-1",
            "ad_account_id": account_id,
        },
    )
    monkeypatch.setattr(meta_tree_extractor, "execute_external_call", gateway)
    monkeypatch.setattr(hierarchy_client.requests, "get", fake_get)

    result = meta_tree_extractor.extract_meta_node(
        "ad_account",
        target_id=account_id,
        provider_id=9,
        environment="production",
        include_children=True,
        include_insights=True,
        date_preset="last_30d",
    )

    assert result["status"] == "ok", [
        (error["step"], error["message"]) for error in result["errors"]
    ]
    assert result["errors"] == []
    assert result["counts"]["campaigns"] == 1
    assert result["counts"]["adsets"] == 1
    assert result["counts"]["ads"] == 1
    assert result["counts"]["creatives"] == 1
    assert result["counts"]["insights"] == 5
    assert len(stored["meta_campaigns"]) == 1
    assert len(stored["meta_adsets"]) == 1
    assert len(stored["meta_ads"]) == 1
    assert len(stored["meta_insights_daily"]) == 5
    assert stored["meta_campaigns"][0]["business_id"] == "business-1"
    assert stored["meta_adsets"][0]["campaign_id"] == "campaign-1"
    assert stored["meta_ads"][0]["adset_id"] == "adset-1"
    assert {operation for operation in gateway_operations} == {
        "meta_hierarchy_node_ad_account",
        "meta_hierarchy_campaigns",
        "meta_hierarchy_adsets",
        "meta_hierarchy_ads",
        "meta_hierarchy_insights_account",
    }


def test_ad_account_children_persist_with_ad_account_id_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    account_id = "act_123456"
    business = {"id": "business-1", "name": "Business"}
    account = {
        "id": account_id,
        "name": "Test account",
        "currency": "USD",
        "business": business,
    }
    children = {
        "campaigns": [{
            "id": "campaign-1",
            "ad_account_id": "123456",
            "name": "Campaign",
        }],
        "adsets": [{
            "id": "adset-1",
            "campaign_id": "campaign-1",
            "ad_account_id": account_id,
            "name": "Ad set",
        }],
    }
    stored: dict[str, list[dict[str, Any]]] = {}
    persistence_order: list[str] = []

    def capture_upsert(table: str):
        def upsert(rows: dict[str, Any] | list[dict[str, Any]]) -> int:
            batch = rows if isinstance(rows, list) else [rows]
            persistence_order.append(table)
            stored.setdefault(table, []).extend(dict(row) for row in batch)
            return len(batch)

        return upsert

    class Client:
        def fetch_node(
            self,
            node_type: str,
            target_id: str | None,
        ) -> dict[str, Any]:
            assert (node_type, target_id) == ("ad_account", account_id)
            return account

        def fetch_node_children(
            self,
            node_type: str,
            target_id: str,
            edge: str,
            _raw: dict[str, Any],
        ) -> list[dict[str, Any]]:
            assert node_type == "ad_account"
            assert target_id == account_id
            return children.get(edge, [])

    monkeypatch.setattr(
        meta_tree_extractor,
        "check_extraction_readiness",
        lambda *_args, **_kwargs: {"ready": True, "issues": []},
    )
    monkeypatch.setattr(
        meta_tree_extractor,
        "_resolve_credentials",
        lambda *_args, **_kwargs: {
            "provider_id": 9,
            "access_token": "fixture-token",
            "api_version": "v26.0",
            "app_id": "",
        },
    )
    monkeypatch.setattr(meta_tree_extractor, "_graph_client", lambda _credentials: Client())
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "upsert_businesses",
        capture_upsert("meta_businesses"),
    )
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "upsert_ad_accounts",
        capture_upsert("meta_ad_accounts"),
    )
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "upsert_campaigns",
        capture_upsert("meta_campaigns"),
    )
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "upsert_adsets",
        capture_upsert("meta_adsets"),
    )
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "list_ad_accounts",
        lambda *_args, **_kwargs: stored.get("meta_ad_accounts", []),
    )

    result = meta_tree_extractor.extract_meta_node(
        "ad_account",
        target_id=account_id,
        provider_id=9,
        environment="production",
        include_children=True,
    )

    assert result["status"] == "ok", result["errors"]
    assert result["errors"] == []
    assert result["counts"]["ad_accounts"] == 1
    assert result["counts"]["campaigns"] == len(children["campaigns"])
    assert result["counts"]["adsets"] == len(children["adsets"])
    assert len(stored["meta_ad_accounts"]) == 1
    assert len(stored["meta_campaigns"]) == len(children["campaigns"])
    assert len(stored["meta_adsets"]) == len(children["adsets"])
    assert stored["meta_campaigns"][0]["ad_account_id"] == account_id
    assert stored["meta_adsets"][0]["ad_account_id"] == account_id
    assert persistence_order.index("meta_businesses") < persistence_order.index(
        "meta_ad_accounts"
    )


def test_profile_extraction_skips_insights_and_explains_empty_businesses(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stored: list[dict[str, Any]] = []
    service_errors: list[tuple[str, str, BaseException | str]] = []

    class ProfileClient:
        def fetch_node(self, node_type: str, target_id: str | None) -> dict[str, Any]:
            assert node_type == "profile"
            assert target_id is None
            return {"id": "profile-1", "name": "Example profile"}

        def fetch_node_children(
            self,
            node_type: str,
            target_id: str,
            edge: str,
            parent: dict[str, Any],
        ) -> list[dict[str, Any]]:
            assert (node_type, target_id, edge) == ("profile", "profile-1", "businesses")
            return []

        def fetch_node_insights(self, *_args: Any) -> list[dict[str, Any]]:
            raise AssertionError("Profile Insights must not be requested.")

    monkeypatch.setattr(
        meta_tree_extractor,
        "check_extraction_readiness",
        lambda *_args, **_kwargs: {"ready": True, "issues": []},
    )
    monkeypatch.setattr(
        meta_tree_extractor,
        "_resolve_credentials",
        lambda *_args: {
            "provider_id": 9,
            "access_token": "fixture-token",
            "api_version": "v26.0",
            "app_id": "",
            "owner_user_id": 5,
        },
    )
    monkeypatch.setattr(
        meta_tree_extractor,
        "_graph_client",
        lambda _credentials: ProfileClient(),
    )
    monkeypatch.setattr(
        meta_tree_extractor,
        "_context_for",
        lambda *_args: {},
    )
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "upsert_extracted_node",
        lambda node: stored.append(node),
    )
    monkeypatch.setattr(
        meta_tree_extractor,
        "record_service_error",
        lambda *args: service_errors.append(args),
    )

    result = meta_tree_extractor.extract_meta_node(
        "profile",
        provider_id=9,
        include_children=True,
        include_insights=True,
        owner_user_id=5,
    )

    assert result["status"] == "ok"
    assert result["counts"]["profiles"] == 1
    assert result["counts"]["businesses"] == 0
    assert {issue["code"] for issue in result["errors"]} == {
        "empty_profile_businesses",
        "profile_insights_unsupported",
    }
    assert all(issue["severity"] == "INFO" for issue in result["errors"])
    assert stored[0]["owner_user_id"] == 5
    assert service_errors == []


def test_business_extraction_skips_insights_without_partial_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service_errors: list[tuple[str, str, BaseException | str]] = []

    class BusinessClient:
        def fetch_node(self, node_type: str, target_id: str | None) -> dict[str, Any]:
            assert node_type == "business"
            assert target_id == "business-1"
            return {"id": target_id, "name": "Example Business"}

        def fetch_node_insights(self, *_args: Any) -> list[dict[str, Any]]:
            raise AssertionError("Business Insights must not be requested.")

    monkeypatch.setattr(
        meta_tree_extractor,
        "check_extraction_readiness",
        lambda *_args, **_kwargs: {"ready": True, "issues": []},
    )
    monkeypatch.setattr(
        meta_tree_extractor,
        "_resolve_credentials",
        lambda *_args: {
            "provider_id": 9,
            "access_token": "fixture-token",
            "api_version": "v26.0",
            "app_id": "",
        },
    )
    monkeypatch.setattr(meta_tree_extractor, "_graph_client", lambda _credentials: BusinessClient())
    monkeypatch.setattr(meta_tree_extractor, "_context_for", lambda *_args: {})
    monkeypatch.setattr(
        meta_tree_extractor,
        "_store_hierarchy_node",
        lambda *_args: {"business_id": "business-1"},
    )
    monkeypatch.setattr(
        meta_tree_extractor,
        "record_service_error",
        lambda *args: service_errors.append(args),
    )

    result = meta_tree_extractor.extract_meta_node(
        "business",
        target_id="business-1",
        provider_id=9,
        include_insights=True,
    )

    assert result["status"] == "ok"
    assert result["counts"]["businesses"] == 1
    assert result["counts"]["insights"] == 0
    assert len(result["errors"]) == 1
    assert result["errors"][0]["code"] == "business_insights_unsupported"
    assert result["errors"][0]["severity"] == "INFO"
    assert service_errors == []


def test_stored_tree_is_nested_and_keeps_zero_and_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "list_businesses",
        lambda _environment: [{"business_id": "b1", "name": "Business"}],
    )
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "list_ad_accounts",
        lambda _environment, _business_id=None: [{
            "business_id": "b1",
            "ad_account_id": "act_1",
            "balance": 0,
            "amount_spent": None,
        }],
    )
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "list_campaigns",
        lambda _environment, _business_id=None: [{
            "campaign_id": "c1",
            "ad_account_id": "act_1",
            "daily_budget": 0,
        }],
    )
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "list_adsets",
        lambda _environment, **_filters: [{
            "adset_id": "s1",
            "campaign_id": "c1",
            "targeting_json": None,
        }],
    )
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "list_ads",
        lambda _environment, **_filters: [{
            "ad_id": "a1",
            "adset_id": "s1",
            "effective_status": None,
        }],
    )
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "list_pages",
        lambda _environment, _business_id=None: [],
    )
    monkeypatch.setattr(
        meta_tree_extractor,
        "execute_external_call",
        lambda **_kwargs: pytest.fail("tree read must not call Meta"),
    )

    tree = meta_tree_extractor.get_stored_meta_tree()
    account = tree["businesses"][0]["ad_accounts"][0]
    campaign = account["campaigns"][0]
    adset = campaign["adsets"][0]
    ad = adset["ads"][0]

    assert account["balance"] == 0
    assert account["amount_spent"] is None
    assert campaign["daily_budget"] == 0
    assert adset["targeting_json"] is None
    assert ad["effective_status"] is None


def test_new_endpoints_require_authentication() -> None:
    app.dependency_overrides.pop(require_auth, None)
    client = TestClient(app)

    assert client.get("/api/meta-hierarchy/requirements").status_code == 401
    assert client.post(
        "/api/meta-hierarchy/extract",
        json={"node_type": "profile"},
    ).status_code == 401
    assert client.get("/api/meta-hierarchy/tree").status_code == 401


def test_extract_endpoint_accepts_discovered_node_lists(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    discovered_campaigns = [
        {"campaign_id": f"campaign-{index}", "name": f"Campaign {index}"}
        for index in range(1, 4)
    ]
    monkeypatch.setitem(
        app.dependency_overrides,
        require_auth,
        lambda: {"id": 1},
    )
    monkeypatch.setattr(
        hierarchy_router,
        "extract_meta_node",
        lambda **_kwargs: {
            "status": "ok",
            "counts": {"campaigns": len(discovered_campaigns)},
            "extracted_node": discovered_campaigns,
            "errors": [],
        },
    )
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "create_extract_run",
        lambda *_args, **_kwargs: "run-tree-1",
    )
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "begin_extract_run_context",
        lambda *_args: None,
    )
    monkeypatch.setattr(meta_hierarchy_repo, "end_extract_run_context", lambda *_args: None)
    monkeypatch.setattr(meta_hierarchy_repo, "finish_extract_run", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(
        hierarchy_router,
        "_capture_extract_snapshot",
        lambda *_args: {"tree": {}, "insights": [], "breakdowns": []},
    )
    client = TestClient(app)

    response = client.post(
        "/api/meta-hierarchy/extract",
        json={"node_type": "campaign"},
    )

    assert response.status_code == 200
    assert response.json()["data"] == discovered_campaigns
    assert response.json()["extracted_node"] == discovered_campaigns
    assert response.json()["extract_run_id"] == "run-tree-1"
