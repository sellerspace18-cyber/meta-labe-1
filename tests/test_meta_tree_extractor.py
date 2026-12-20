"""Focused tests for targeted Meta extraction and Noyau guidance."""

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


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        ({"error": {"code": 190}}, "expired_token"),
        ({"error": {"code": 200}}, "missing_permission"),
        ({"error": {"code": 10}}, "missing_permission"),
        ({"error": {"code": 17}}, "rate_limited"),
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
