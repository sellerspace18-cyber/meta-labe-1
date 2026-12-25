"""Focused tests for Meta hierarchy synchronization and analytics."""

import json
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient

from backend.main import app
from backend.routers import meta_hierarchy as meta_hierarchy_router
from backend.services import meta_analytics, meta_demo_seeder, meta_hierarchy_sync
from backend.services.auth import require_auth
from database import meta_hierarchy_repo
from providers.meta import hierarchy_client


_UPSERT_TABLES = {
    "upsert_businesses": "meta_businesses",
    "upsert_ad_accounts": "meta_ad_accounts",
    "upsert_pages": "meta_hierarchy_pages",
    "upsert_campaigns": "meta_campaigns",
    "upsert_adsets": "meta_adsets",
    "upsert_ads": "meta_ads",
    "upsert_insights": "meta_insights_daily",
}


def _capture_upserts(
    monkeypatch: pytest.MonkeyPatch,
    destination: dict[str, list[dict[str, Any]]],
) -> None:
    for function_name, table in _UPSERT_TABLES.items():
        def capture(
            rows: dict[str, Any] | list[dict[str, Any]],
            *,
            _table: str = table,
        ) -> int:
            batch = [rows] if isinstance(rows, dict) else rows
            destination.setdefault(_table, []).extend(dict(row) for row in batch)
            return len(batch)

        monkeypatch.setattr(meta_hierarchy_repo, function_name, capture)


@pytest.fixture
def seeded_demo(monkeypatch: pytest.MonkeyPatch) -> dict[str, list[dict[str, Any]]]:
    tables: dict[str, list[dict[str, Any]]] = {}
    _capture_upserts(monkeypatch, tables)
    meta_demo_seeder.seed_meta_demo_data()

    def list_rows(
        table: str,
        *,
        entity_level: str | None = None,
        entity_id: str | None = None,
        business_id: str | None = None,
        ad_account_id: str | None = None,
        date_start: str | None = None,
        date_stop: str | None = None,
    ) -> list[dict[str, Any]]:
        rows = list(tables.get(table, []))
        filters = {
            "entity_level": entity_level,
            "entity_id": entity_id,
            "business_id": business_id,
            "ad_account_id": ad_account_id,
        }
        rows = [
            row for row in rows
            if all(value is None or row.get(key) == value for key, value in filters.items())
        ]
        if date_start is not None:
            rows = [row for row in rows if row["date_start"] >= date_start]
        if date_stop is not None:
            rows = [row for row in rows if row["date_stop"] <= date_stop]
        return rows

    monkeypatch.setattr(
        meta_hierarchy_repo,
        "list_insights",
        lambda _environment, **filters: list_rows(
            "meta_insights_daily",
            **filters,
        ),
    )
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "list_businesses",
        lambda _environment, **filters: list_rows(
            "meta_businesses",
            **filters,
        ),
    )
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "list_ad_accounts",
        lambda _environment, business_id=None: list_rows(
            "meta_ad_accounts",
            business_id=business_id,
        ),
    )
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "list_campaigns",
        lambda _environment, business_id=None, ad_account_id=None: list_rows(
            "meta_campaigns",
            business_id=business_id,
            ad_account_id=ad_account_id,
        ),
    )
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "list_adsets",
        lambda _environment, campaign_id=None, ad_account_id=None, business_id=None: [
            row for row in tables.get("meta_adsets", [])
            if (campaign_id is None or row.get("campaign_id") == campaign_id)
            and (ad_account_id is None or row.get("ad_account_id") == ad_account_id)
            and (business_id is None or row.get("business_id") == business_id)
        ],
    )
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "list_ads",
        lambda _environment, adset_id=None, campaign_id=None, ad_account_id=None,
        business_id=None: [
            row for row in tables.get("meta_ads", [])
            if (adset_id is None or row.get("adset_id") == adset_id)
            and (campaign_id is None or row.get("campaign_id") == campaign_id)
            and (ad_account_id is None or row.get("ad_account_id") == ad_account_id)
            and (business_id is None or row.get("business_id") == business_id)
        ],
    )
    return tables


def test_action_extraction_prioritizes_canonical_keys_and_preserves_nulls() -> None:
    extracted = meta_analytics.extract_actions(
        [
            {"action_type": "onsite_conversion.messaging_conversation_started_7d", "value": "2"},
            {"action_type": "onsite_conversion.total_messaging_connection", "value": "99"},
            {"action_type": "purchase", "value": "3"},
            {"action_type": "offsite_conversion.fb_pixel_purchase", "value": "8"},
            {"action_type": "omni_purchase", "value": "13"},
            {"action_type": "link_click", "value": "12"},
            {"action_type": "onsite_conversion.lead_grouped", "value": "4"},
        ],
        [
            {"action_type": "purchase", "value": "10.5"},
            {"action_type": "offsite_conversion.fb_pixel_purchase", "value": "8"},
        ],
        42,
    )

    assert extracted == {
        "messaging_conversations_started": 2,
        "purchases": 3,
        "link_clicks": 12,
        "leads": 4,
        "cost_per_message": 21,
        "cost_per_purchase": 14,
        "cost_per_message_meta": 0,
        "cost_per_purchase_meta": 10.5,
    }

    absent = meta_analytics.extract_actions(None, None, 12)
    assert absent["messaging_conversations_started"] is None
    assert absent["purchases"] is None
    assert absent["cost_per_message"] is None
    assert absent["cost_per_purchase"] is None

    present_but_empty = meta_analytics.extract_actions([], [], 0)
    assert present_but_empty["messaging_conversations_started"] == 0
    assert present_but_empty["purchases"] == 0
    assert present_but_empty["cost_per_message"] is None
    assert present_but_empty["cost_per_purchase"] is None


def test_seeded_performance_separates_currency_and_entity_levels(
    seeded_demo: dict[str, list[dict[str, Any]]],
) -> None:
    rows = meta_analytics.get_performance_breakdown(
        "demo",
        entity_level="campaign",
        business_id="demo_business_morocco",
    )
    by_id = {row["entity_id"]: row for row in rows}

    first = by_id["demo_campaign_1"]
    assert first["currency"] == "MAD"
    assert first["messaging_conversations_started"] == 2
    assert first["purchases"] == 1
    assert first["link_clicks"] == 30
    assert first["cost_per_message"] == 21.25
    assert first["cost_per_purchase"] == 42.5
    assert {row["currency"] for row in rows} == {"MAD", "USD"}
    assert all(row["entity_level"] == "campaign" for row in rows)

    account_rows = meta_analytics.get_performance_breakdown(
        "demo",
        entity_level="account",
        business_id="demo_business_morocco",
    )
    assert len(account_rows) == len(rows) == 2
    assert {row["entity_level"] for row in account_rows} == {"account"}
    assert len(seeded_demo["meta_insights_daily"]) == 16


def test_performance_never_sums_reach_and_preserves_computable_values(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows = [
        {
            "business_id": "business-one",
            "ad_account_id": "act_10",
            "entity_level": "campaign",
            "entity_id": "campaign-one",
            "currency": "USD",
            "date_start": "2026-12-01",
            "date_stop": "2026-12-01",
            "reach": 10,
        },
        {
            "business_id": "business-one",
            "ad_account_id": "act_10",
            "entity_level": "campaign",
            "entity_id": "campaign-one",
            "currency": "USD",
            "date_start": "2026-12-01",
            "date_stop": "2026-12-01",
            "reach": 12,
        },
        {
            "business_id": "business-one",
            "ad_account_id": "act_10",
            "entity_level": "campaign",
            "entity_id": "campaign-one",
            "currency": "USD",
            "date_start": "2026-12-02",
            "date_stop": "2026-12-02",
            "reach": 0,
        },
        {
            "business_id": "business-one",
            "ad_account_id": "act_10",
            "entity_level": "campaign",
            "entity_id": "campaign-one",
            "currency": "USD",
            "date_start": "2026-12-03",
            "date_stop": "2026-12-03",
            "reach": None,
        },
    ]
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "list_insights",
        lambda *_args, **_kwargs: rows,
    )

    result = meta_analytics.get_performance_breakdown(
        "demo",
        entity_level="campaign",
    )

    assert [row["reach"] for row in result] == [None, 0, None]


def test_seeded_diagnostics_detect_waste_rollup_and_currency_issues(
    seeded_demo: dict[str, list[dict[str, Any]]],
) -> None:
    report = meta_analytics.diagnose_hierarchy_data("demo")
    alert_types = {alert["type"] for alert in report["alerts"]}

    assert report["environment"] == "demo"
    assert report["alert_count"] == len(report["alerts"])
    assert "zero_conversion_spend" in alert_types
    assert "account_campaign_spend_mismatch" in alert_types
    assert "multi_currency_business" in alert_types
    waste = next(
        alert for alert in report["alerts"]
        if alert["type"] == "zero_conversion_spend"
    )
    assert waste["entity_id"] == "demo_campaign_2"
    assert waste["spend"] == 12


def test_hierarchy_reader_routes_each_paginated_request_through_gateway(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Response:
        status_code = 200
        ok = True

        def __init__(self, payload: dict[str, Any]) -> None:
            self.payload = payload

        def json(self) -> dict[str, Any]:
            return self.payload

    http_calls: list[dict[str, Any]] = []
    gateway_calls: list[dict[str, Any]] = []
    responses = [
        {
            "data": [{"id": "business-one", "name": "Business One"}],
            "paging": {
                "next": "https://graph.facebook.com/v21.0/me/businesses?after=cursor-two",
                "cursors": {"after": "cursor-two"},
            },
        },
        {"data": [{"id": "business-two", "name": "Business Two"}]},
    ]

    def fake_get(url: str, **kwargs: Any) -> Response:
        http_calls.append({"url": url, **kwargs})
        return Response(responses.pop(0))

    def fake_gateway(**kwargs: Any) -> Any:
        gateway_calls.append(kwargs)
        return kwargs["fn"]()

    monkeypatch.setattr(hierarchy_client.requests, "get", fake_get)
    graph = hierarchy_client.MetaHierarchyGraphClient(
        "test-token",
        fake_gateway,
    )
    businesses = graph.fetch_businesses()

    assert [row["id"] for row in businesses] == ["business-one", "business-two"]
    assert len(gateway_calls) == len(http_calls) == 2
    assert http_calls[0]["url"].endswith("/v26.0/me/businesses")
    assert all(call["provider_key"] == "meta_ads" for call in gateway_calls)
    assert http_calls[1]["params"]["after"] == "cursor-two"


def test_v26_defaults_provider_override_and_includes_archived_objects(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    default_credentials = meta_hierarchy_sync._credentials_from_registry({
        "variables": {"META_ADS_TOKEN": "test-token"},
    })
    override_credentials = meta_hierarchy_sync._credentials_from_registry({
        "variables": {
            "META_ADS_TOKEN": "test-token",
            "META_API_VERSION": "v25.0",
        },
    })
    assert default_credentials["api_version"] == "v26.0"
    assert override_credentials["api_version"] == "v25.0"

    requests_seen: list[dict[str, Any]] = []

    class Response:
        status_code = 200
        ok = True

        def json(self) -> dict[str, Any]:
            return {"data": []}

    def fake_get(url: str, **kwargs: Any) -> Response:
        requests_seen.append({"url": url, **kwargs})
        return Response()

    monkeypatch.setattr(hierarchy_client.requests, "get", fake_get)
    graph = hierarchy_client.MetaHierarchyGraphClient("test-token", lambda **kw: kw["fn"]())
    graph.fetch_campaigns("act_10")
    graph.fetch_adsets("act_10")
    graph.fetch_ads("act_10")

    assert all("/v26.0/" in request["url"] for request in requests_seen)
    assert [request["url"].split("/v26.0/")[-1] for request in requests_seen] == [
        "act_10/campaigns",
        "act_10/adsets",
        "act_10/ads",
    ]
    for request in requests_seen:
        filters = json.loads(request["params"]["filtering"])
        statuses = filters[0]["value"]
        assert "ARCHIVED" in statuses
        assert "DELETED" in statuses
        assert "effective_status" in request["params"]["fields"]


def test_sync_routes_graph_calls_through_gateway_and_stores_raw_rows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Response:
        status_code = 200
        ok = True

        def __init__(self, payload: dict[str, Any]) -> None:
            self.payload = payload

        def json(self) -> dict[str, Any]:
            return self.payload

    http_calls: list[str] = []
    gateway_calls: list[str] = []
    stored: dict[str, list[dict[str, Any]]] = {}

    def fake_get(url: str, **_kwargs: Any) -> Response:
        http_calls.append(url)
        if url.endswith("/me/businesses"):
            return Response({"data": [{"id": "business-one", "name": "Business One"}]})
        if url.endswith("/owned_pages"):
            return Response({
                "data": [{"id": "page-one", "name": "Page One", "fan_count": 0}],
            })
        if url.endswith("/owned_ad_accounts"):
            return Response({
                "data": [{
                    "id": "act_10",
                    "name": "Account",
                    "account_status": 1,
                    "amount_spent": 1234,
                    "balance": 500,
                    "currency": "USD",
                }],
            })
        if url.endswith("/campaigns"):
            return Response({
                "data": [{
                    "id": "campaign-one",
                    "name": "Campaign One",
                    "daily_budget": 2500,
                    "status": "ACTIVE",
                }],
            })
        if url.endswith("/adsets"):
            return Response({
                "data": [{
                    "id": "adset-one",
                    "name": "Ad Set One",
                    "daily_budget": 3000,
                    "campaign_id": "campaign-one",
                    "targeting": {},
                }],
            })
        if url.endswith("/ads"):
            return Response({
                "data": [{
                    "id": "ad-one",
                    "name": "Ad One",
                    "creative": {
                        "id": "creative-one",
                        "title": "Creative",
                    },
                }],
            })
        if url.endswith("/insights"):
            level = _kwargs["params"]["level"]
            insight = {
                "account_id": "10",
                "date_start": "2026-12-01",
                "date_stop": "2026-12-01",
                "account_currency": "USD",
                "spend": "12.34",
                "impressions": "0",
                "reach": "0",
                "clicks": "0",
                "actions": [],
                "cost_per_action_type": [],
            }
            if level != "account":
                insight[f"{level}_id"] = {
                    "campaign": "campaign-one",
                    "adset": "adset-one",
                    "ad": "ad-one",
                }[level]
            return Response({"data": [insight]})
        return Response({"data": []})

    def fake_gateway(**kwargs: Any) -> Any:
        gateway_calls.append(kwargs["provider_key"])
        return kwargs["fn"]()

    _capture_upserts(monkeypatch, stored)
    monkeypatch.setattr(meta_hierarchy_repo, "list_businesses", lambda _env: [])
    monkeypatch.setattr(
        meta_hierarchy_sync,
        "_resolve_credentials",
        lambda _provider_id, _environment: {
            "provider_id": 7,
            "access_token": "not-a-real-token",
            "api_version": "v21.0",
            "app_id": "",
        },
    )
    monkeypatch.setattr(meta_hierarchy_sync, "execute_external_call", fake_gateway)
    monkeypatch.setattr(hierarchy_client.requests, "get", fake_get)

    result = meta_hierarchy_sync.sync_meta_hierarchy()

    assert result["synced"] == 1
    assert result["failed"] == 0
    assert all(key == "meta_ads" for key in gateway_calls)
    assert len(gateway_calls) == len(http_calls)
    assert result["businesses"][0]["counts"] == {
        "businesses": 1,
        "ad_accounts": 1,
        "pages": 1,
        "campaigns": 1,
        "adsets": 1,
        "ads": 1,
        "insights": 4,
        "insights_meta_returned": 4,
        "insights_saved": 4,
    }
    account = stored["meta_ad_accounts"][0]
    assert account["amount_spent"] == 12.34
    assert account["balance"] == 5
    assert account["raw_json"]["id"] == "act_10"
    assert account["raw_json"]["amount_spent"] == 1234
    assert stored["meta_campaigns"][0]["daily_budget"] == 25
    assert stored["meta_campaigns"][0]["raw_json"]["daily_budget"] == 2500
    assert stored["meta_adsets"][0]["daily_budget"] == 30
    assert stored["meta_ads"][0]["raw_json"]["creative"]["id"] == "creative-one"
    insight = stored["meta_insights_daily"][0]
    assert insight["spend"] == "12.34"
    assert insight["actions_json"] == []
    assert insight["raw_json"]["cost_per_action_type"] == []


def test_sync_fetches_each_account_edge_once_and_keeps_insights_on_lookup_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stored: dict[str, list[dict[str, Any]]] = {}
    _capture_upserts(monkeypatch, stored)
    calls: dict[str, dict[str, int]] = {}
    errors: list[str] = []

    class FakeClient:
        def _called(self, method: str, account_id: str) -> None:
            per_account = calls.setdefault(account_id, {})
            per_account[method] = per_account.get(method, 0) + 1

        def fetch_business(self, business_id: str) -> dict[str, Any]:
            return {"id": business_id, "name": business_id}

        def fetch_pages(self, _business_id: str) -> list[dict[str, Any]]:
            return []

        def fetch_ad_accounts(self, _business_id: str) -> list[dict[str, Any]]:
            return [
                {"id": "act_10", "currency": "USD"},
                {"id": "act_20", "currency": "USD"},
            ]

        def fetch_campaigns(self, account_id: str) -> list[dict[str, Any]]:
            self._called("campaigns", account_id)
            if account_id == "act_10":
                raise RuntimeError("campaign edge unavailable")
            return [{"id": "campaign-20", "account_id": "act_20"}]

        def fetch_adsets(self, account_id: str) -> list[dict[str, Any]]:
            self._called("adsets", account_id)
            return [{
                "id": f"adset-{account_id}",
                "campaign_id": "campaign-20" if account_id == "act_20" else "campaign-10",
                "account_id": account_id,
            }]

        def fetch_ads(self, account_id: str) -> list[dict[str, Any]]:
            self._called("ads", account_id)
            return []

        def fetch_insights(
            self,
            account_id: str,
            _level: str,
            _date_preset: str,
        ) -> list[dict[str, Any]]:
            return [{
                "ad_id": f"missing-{account_id}",
                "account_id": account_id.removeprefix("act_"),
                "account_currency": "USD",
                "date_start": "2026-12-01",
                "date_stop": "2026-12-01",
                "spend": "0",
                "reach": "0",
            }]

        def fetch_ad(self, ad_id: str, _account_id: str) -> dict[str, Any]:
            raise RuntimeError(f"unknown ad {ad_id}")

    fake_client = FakeClient()
    monkeypatch.setattr(meta_hierarchy_repo, "list_businesses", lambda _env: [])
    monkeypatch.setattr(
        meta_hierarchy_sync,
        "_resolve_credentials",
        lambda *_args: {
            "provider_id": 8,
            "access_token": "placeholder",
            "api_version": "v26.0",
            "app_id": "",
        },
    )
    monkeypatch.setattr(meta_hierarchy_sync, "_graph_client", lambda _credentials: fake_client)
    monkeypatch.setattr(
        meta_hierarchy_sync,
        "record_service_error",
        lambda _service, operation, error: errors.append(f"{operation}: {error}"),
    )

    result = meta_hierarchy_sync.sync_meta_hierarchy(
        business_ids=["business-one"],
        levels=["ad"],
    )

    assert result["status"] == "partial"
    assert result["partial"] == 1
    assert calls == {
        "act_10": {"campaigns": 1, "adsets": 1, "ads": 1},
        "act_20": {"campaigns": 1, "adsets": 1, "ads": 1},
    }
    assert len(stored["meta_insights_daily"]) == 2
    assert {row["reach"] for row in stored["meta_insights_daily"]} == {"0"}
    assert any("fetch_unknown_ad" in error for error in errors)
    assert any("fetch_campaigns" in error for error in errors)


def test_sync_isolates_business_failures_and_records_them(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeClient:
        def fetch_business(self, business_id: str) -> dict[str, Any]:
            return {"id": business_id, "name": business_id}

        def fetch_pages(self, business_id: str) -> list[dict[str, Any]]:
            if business_id == "business-bad":
                raise RuntimeError("simulated 429 rate limit")
            return []

        def fetch_ad_accounts(self, _business_id: str) -> list[dict[str, Any]]:
            return []

    errors: list[tuple[str, str, str]] = []
    monkeypatch.setattr(meta_hierarchy_repo, "list_businesses", lambda _env: [])
    monkeypatch.setattr(meta_hierarchy_repo, "upsert_businesses", lambda _rows: 1)
    monkeypatch.setattr(
        meta_hierarchy_sync,
        "_resolve_credentials",
        lambda _provider_id, _environment: {
            "provider_id": 8,
            "access_token": "masked",
            "api_version": "v21.0",
            "app_id": "",
        },
    )
    monkeypatch.setattr(meta_hierarchy_sync, "_graph_client", lambda _credentials: FakeClient())
    monkeypatch.setattr(
        meta_hierarchy_sync,
        "record_service_error",
        lambda service, operation, error: errors.append(
            (service, operation, str(error))
        ),
    )

    result = meta_hierarchy_sync.sync_meta_hierarchy(
        business_ids=["business-bad", "business-good"],
    )

    assert [row["status"] for row in result["businesses"]] == ["partial", "synced"]
    assert result["partial"] == result["synced"] == 1
    assert errors == [
        ("meta_hierarchy", "fetch_pages:business-bad", "simulated 429 rate limit")
    ]


def test_analytics_and_sync_routes_are_authenticated(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app.dependency_overrides.pop(require_auth, None)
    client = TestClient(app)
    assert client.get(
        "/api/meta-hierarchy/analytics/diagnostics"
    ).status_code == 401
    monkeypatch.setitem(
        app.dependency_overrides,
        require_auth,
        lambda: {"id": 1, "role": "ADMIN"},
    )
    monkeypatch.setattr(
        meta_hierarchy_sync,
        "sync_meta_hierarchy",
        lambda **_kwargs: {
            "environment": "production",
            "businesses": [{
                "business_id": "business-one",
                "status": "synced",
                "counts": {},
            }],
            "synced": 1,
            "failed": 0,
            "skipped": 0,
        },
    )
    monkeypatch.setattr(
        meta_analytics,
        "get_performance_breakdown",
        lambda *_args, **_kwargs: [{
            "business_id": "business-one",
            "ad_account_id": "act_10",
            "entity_level": "campaign",
            "entity_id": "campaign-one",
            "currency": "MAD",
            "date_start": "2026-12-01",
            "date_stop": "2026-12-01",
            "spend": 0,
            "impressions": 0,
            "reach": 0,
            "clicks": 0,
            "messaging_conversations_started": 0,
            "purchases": 0,
            "link_clicks": 0,
            "leads": 0,
            "cost_per_message": None,
            "cost_per_purchase": None,
        }],
    )
    monkeypatch.setattr(
        meta_analytics,
        "diagnose_hierarchy_data",
        lambda _environment, *_args, **_kwargs: {
            "environment": "demo",
            "alerts": [],
            "alert_count": 0,
        },
    )

    sync_response = client.post(
        "/api/meta-hierarchy/sync",
        json={"business_ids": ["business-one"]},
    )
    performance_response = client.get(
        "/api/meta-hierarchy/analytics/performance?environment=demo"
    )
    diagnostics_response = client.get(
        "/api/meta-hierarchy/analytics/diagnostics?environment=demo"
    )

    assert sync_response.status_code == 200
    assert sync_response.json()["businesses"][0]["status"] == "synced"
    assert performance_response.status_code == 200
    assert performance_response.json()[0]["currency"] == "MAD"
    assert performance_response.json()[0]["spend"] == 0
    assert diagnostics_response.status_code == 200
    assert diagnostics_response.json()["alert_count"] == 0


def test_time_window_filters_and_breakdown_summary_use_snapshot_dates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    start = date(2026, 12, 1)
    rows = [
        {
            "environment": "production",
            "breakdown_group": "demographics",
            "entity_level": "campaign",
            "entity_id": "campaign-window",
            "business_id": "business-window",
            "ad_account_id": "act_window",
            "date_start": (start + timedelta(days=offset)).isoformat(),
            "date_stop": (start + timedelta(days=offset)).isoformat(),
            "dimension_key": "25-34|female",
            "currency": "USD",
            "spend": Decimal("1.00000000"),
            "impressions": 10,
            "reach": 10,
            "clicks": 1,
            "ctr": Decimal("10"),
            "cpc": Decimal("1"),
            "cpm": Decimal("100"),
        }
        for offset in range(30)
    ]
    rows.append({
        **rows[-1],
        "breakdown_group": "hourly",
        "date_start": "2026-12-24",
        "date_stop": "2026-12-30",
        "dimension_key": "2026-12-30 10:00:00 - 10:59:59",
        "spend": Decimal("0.00008000"),
    })
    monkeypatch.setitem(
        app.dependency_overrides,
        require_auth,
        lambda: {"id": 7, "role": "USER"},
    )
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "get_extract_run",
        lambda run_id, owner: (
            {"id": run_id, "owner_user_id": owner, "environment": "production"}
            if owner == 7 else None
        ),
    )
    monkeypatch.setattr(
        meta_hierarchy_router,
        "_view_snapshot",
        lambda _run_id, _owner, _environment: {"breakdowns": rows},
    )
    client = TestClient(app)
    expected_counts = {
        "1D": 1,
        "7D": 7,
        "15D": 15,
        "20D": 20,
        "25D": 25,
        "30D": 30,
    }
    for window, expected in expected_counts.items():
        response = client.get(
            "/api/meta-hierarchy/analytics/breakdowns"
            "?breakdown_group=demographics&entity_level=campaign"
            f"&extract_run_id=window-run&time_window={window}"
        )
        assert response.status_code == 200
        assert response.json()[0]["spend"] == str(expected)
    hourly_summary = client.get(
        "/api/meta-hierarchy/analytics/breakdowns"
        "?breakdown_group=demographics&entity_level=campaign"
        "&extract_run_id=window-run&time_window=1H"
    )
    assert hourly_summary.status_code == 200
    assert hourly_summary.json()[0]["breakdown_group"] == "hourly"
    assert hourly_summary.json()[0]["spend"] == "0.00008"

    daily = [
        {"date_start": row["date_start"], "date_stop": row["date_stop"]}
        for row in rows
        if row["breakdown_group"] == "demographics"
    ]
    assert {
        window: len(meta_hierarchy_router._time_window_rows(daily, window))
        for window in expected_counts
    } == expected_counts
    assert len(meta_hierarchy_router._time_window_rows(rows, "1H")) == 1
