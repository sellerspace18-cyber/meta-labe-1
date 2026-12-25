"""Precision and isolation tests for Meta Insights breakdowns."""

from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient

from backend.main import app
from backend.routers import meta_hierarchy as meta_hierarchy_router
from backend.services import meta_analytics, meta_hierarchy, meta_hierarchy_sync
from backend.services.auth import require_auth
from database import meta_hierarchy_repo
from database.schema import TABLES
from providers.meta import hierarchy_client


def _raw_demographic_row(**overrides: Any) -> dict[str, Any]:
    return {
        "account_id": "act_10",
        "campaign_id": "campaign-1",
        "date_start": "2026-12-01",
        "date_stop": "2026-12-01",
        "account_currency": "USD",
        "age": "25-34",
        "gender": "female",
        "spend": "0.00008",
        "impressions": "0",
        "reach": None,
        "clicks": "0",
        "ctr": None,
        "cpc": "0",
        "cpm": None,
        "actions": [],
        "action_values": [{"action_type": "purchase", "value": "0.00008"}],
        "cost_per_action_type": None,
        "attribution_setting": "7d_click",
        **overrides,
    }


def _parsed_breakdown() -> dict[str, Any]:
    return meta_hierarchy.parse_meta_breakdown_row(
        _raw_demographic_row(),
        "production",
        "demographics",
        "campaign",
        "business-1",
        "act_10",
        "USD",
    )


def test_breakdown_precision_survives_parser_repository_and_analytics(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    daily = meta_hierarchy.parse_meta_insight_row(
        {
            "campaign_id": "campaign-1",
            "date_start": "2026-12-01",
            "date_stop": "2026-12-01",
            "action_values": [{"action_type": "purchase", "value": "0.00008"}],
            "attribution_setting": "7d_click",
        },
        "production",
        "campaign",
        business_id="business-1",
        ad_account_id="act_10",
    )
    assert daily["action_values_json"] == [
        {"action_type": "purchase", "value": "0.00008"}
    ]
    assert daily["attribution_setting"] == "7d_click"

    parsed = _parsed_breakdown()
    assert parsed["spend"] == Decimal("0.00008")
    assert parsed["impressions"] == 0
    assert parsed["reach"] is None
    assert parsed["clicks"] == 0
    assert parsed["cpc"] == Decimal("0")
    assert parsed["messages"] == Decimal("0")
    assert parsed["purchases"] == Decimal("0")
    assert parsed["cost_per_result"] is None
    assert parsed["frequency"] is None
    assert parsed["dimensions_json"] == {"age": "25-34", "gender": "female"}
    assert parsed["dimension_key"] == "25-34|female"
    assert parsed["raw_json"] == _raw_demographic_row()
    assert parsed["action_values_json"] == _raw_demographic_row()["action_values"]
    assert parsed["attribution_setting"] == "7d_click"

    persisted: list[dict[str, Any]] = []
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "upsert_rows",
        lambda table, rows: persisted.extend(
            {"table": table, **row} for row in rows
        ) or len(rows),
    )
    assert meta_hierarchy_repo.upsert_insight_breakdown(parsed) == 1
    assert persisted[0]["table"] == "meta_insights_breakdowns"
    assert persisted[0]["spend"] == Decimal("0.00008")
    assert persisted[0]["impressions"] == 0
    assert persisted[0]["reach"] is None
    assert persisted[0]["clicks"] == 0
    assert persisted[0]["messages"] == Decimal("0")
    assert persisted[0]["purchases"] == Decimal("0")

    zero = {**parsed, "spend": Decimal("0E-8"), "cpc": Decimal("0E-8")}
    assert meta_hierarchy_repo.upsert_insight_breakdown(zero) == 1
    assert persisted[1]["spend"] == Decimal("0E-8")
    assert persisted[1]["cpc"] == Decimal("0E-8")

    other = {
        **parsed,
        "date_start": "2026-12-02",
        "date_stop": "2026-12-02",
        "spend": Decimal("0"),
        "reach": 4,
    }
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "list_insight_breakdowns",
        lambda *_args, **_kwargs: [parsed, other],
    )
    summary = meta_analytics.get_breakdown_summary(
        "production",
        "demographics",
        entity_level="campaign",
    )
    assert summary[0]["spend"] == Decimal("0.00008")
    assert summary[0]["impressions"] == 0
    assert summary[0]["clicks"] == 0
    assert summary[0]["reach"] is None
    assert summary[0]["cpc"] is None


def test_breakdown_upsert_is_idempotent_and_never_touches_daily_insights(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    identity = TABLES["meta_insights_breakdowns"]["primary_key"]
    stored: dict[tuple[Any, ...], dict[str, Any]] = {}
    touched_tables: list[str] = []

    def fake_upsert_rows(table: str, rows: list[dict[str, Any]]) -> int:
        touched_tables.append(table)
        assert table == "meta_insights_breakdowns"
        for row in rows:
            stored[tuple(row[field] for field in identity)] = dict(row)
        return len(rows)

    monkeypatch.setattr(meta_hierarchy_repo, "upsert_rows", fake_upsert_rows)
    row = _parsed_breakdown()
    assert meta_hierarchy_repo.upsert_insight_breakdown(row) == 1
    assert meta_hierarchy_repo.upsert_insight_breakdown(row) == 1

    assert len(stored) == 1
    assert touched_tables == ["meta_insights_breakdowns"] * 2
    assert "action_values_json" in TABLES["meta_insights_daily"]["columns"]
    assert "attribution_setting" in TABLES["meta_insights_daily"]["columns"]


def test_positive_spend_diagnostic_keeps_tiny_real_values(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    insight = {
        "business_id": "business-1",
        "ad_account_id": "act_10",
        "entity_level": "campaign",
        "entity_id": "campaign-1",
        "date_start": "2026-12-01",
        "date_stop": "2026-12-01",
        "currency": "USD",
        "spend": Decimal("0.00008"),
        "actions_json": [],
    }
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "list_insights",
        lambda *_args, **_kwargs: [insight, dict(insight)],
    )
    monkeypatch.setattr(meta_hierarchy_repo, "list_businesses", lambda *_args: [])
    monkeypatch.setattr(meta_hierarchy_repo, "list_ad_accounts", lambda *_args: [])
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "list_campaigns",
        lambda *_args: [{"campaign_id": "campaign-1", "name": "Campaign one"}],
    )
    monkeypatch.setattr(meta_hierarchy_repo, "list_adsets", lambda *_args: [])
    monkeypatch.setattr(meta_hierarchy_repo, "list_ads", lambda *_args: [])

    report = meta_analytics.diagnose_hierarchy_data("production")
    alert = next(
        item for item in report["alerts"]
        if item["type"] == "zero_conversion_spend"
    )
    assert alert["spend"] == Decimal("0.00008")
    assert alert["name"] == "Campaign one"
    assert alert["id"] == "campaign-1"
    assert alert["level"] == "campaign"
    assert sum(
        item["type"] == "zero_conversion_spend"
        for item in report["alerts"]
    ) == 1


def test_positive_spend_with_messages_does_not_warn(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "list_insights",
        lambda *_args, **_kwargs: [{
            "business_id": "business-1",
            "ad_account_id": "act_10",
            "entity_level": "campaign",
            "entity_id": "campaign-1",
            "date_start": "2026-12-01",
            "date_stop": "2026-12-01",
            "spend": Decimal("2.86"),
            "actions_json": [
                {
                    "action_type": (
                        "onsite_conversion.messaging_conversation_started_7d"
                    ),
                    "value": "18",
                },
                {"action_type": "purchase", "value": "0"},
            ],
        }],
    )
    monkeypatch.setattr(meta_hierarchy_repo, "list_businesses", lambda *_args: [])
    monkeypatch.setattr(meta_hierarchy_repo, "list_ad_accounts", lambda *_args: [])
    monkeypatch.setattr(meta_hierarchy_repo, "list_campaigns", lambda *_args: [])
    monkeypatch.setattr(meta_hierarchy_repo, "list_adsets", lambda *_args: [])
    monkeypatch.setattr(meta_hierarchy_repo, "list_ads", lambda *_args: [])

    report = meta_analytics.diagnose_hierarchy_data("production")

    assert not any(
        alert["type"] == "zero_conversion_spend"
        for alert in report["alerts"]
    )


def test_throttle_headers_are_json_parsed_and_missing_headers_are_safe(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    params_seen: list[dict[str, Any]] = []

    class Response:
        ok = True
        status_code = 200
        headers = {
            "X-Business-Use-Case-Usage": '{"123":{"call_count":4}}',
            "X-FB-Ads-Insights-Throttle": '{"acc_id_util_pct":12}',
        }

        def json(self) -> dict[str, Any]:
            return {"data": []}

    def fake_get(_url: str, **kwargs: Any) -> Response:
        params_seen.append(kwargs["params"])
        return Response()

    monkeypatch.setattr(hierarchy_client.requests, "get", fake_get)

    def gateway(**kwargs: Any) -> Any:
        assert kwargs["provider_key"] == "meta_ads"
        return kwargs["fn"]()

    client = hierarchy_client.MetaHierarchyGraphClient("token", gateway)
    assert client.fetch_insights_breakdown(
        "act_10",
        "placement",
        level="campaign",
    ) == []
    assert params_seen[0]["breakdowns"] == "publisher_platform,platform_position"
    assert params_seen[0]["level"] == "campaign"
    assert client.fetch_insights_breakdown(
        "act_10",
        "placement",
        level="campaign",
        time_range={"since": "2026-12-01", "until": "2026-12-10"},
    ) == []
    assert params_seen[1]["time_range"] == '{"since":"2026-12-01","until":"2026-12-10"}'
    assert "date_preset" not in params_seen[1]
    assert client.throttle_usage == {
        "X-Business-Use-Case-Usage": {"123": {"call_count": 4}},
        "X-FB-Ads-Insights-Throttle": {"acc_id_util_pct": 12},
    }

    class HeaderlessResponse:
        ok = True
        status_code = 200

        def json(self) -> dict[str, Any]:
            return {"data": []}

    monkeypatch.setattr(
        hierarchy_client.requests,
        "get",
        lambda *_args, **_kwargs: HeaderlessResponse(),
    )
    headerless = hierarchy_client.MetaHierarchyGraphClient("token", gateway)
    assert headerless.fetch_insights_breakdown(
        "act_10", "geo", level="account"
    ) == []
    assert headerless.throttle_usage == {
        "X-Business-Use-Case-Usage": None,
        "X-FB-Ads-Insights-Throttle": None,
    }


def test_extract_breakdowns_resolves_active_meta_ads_read_provider_when_omitted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    credential_calls: list[tuple[int | None, str, int | None]] = []

    monkeypatch.setattr(
        meta_hierarchy_repo,
        "list_ad_accounts",
        lambda *_args, **_kwargs: [{
            "ad_account_id": "act_10",
            "business_id": "business-1",
            "currency": "USD",
        }],
    )
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "list_campaigns",
        lambda *_args, **_kwargs: [{
            "campaign_id": "campaign-1",
            "ad_account_id": "act_10",
            "business_id": "business-1",
        }],
    )
    monkeypatch.setattr(meta_hierarchy_repo, "list_adsets", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(meta_hierarchy_repo, "list_ads", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(
        meta_hierarchy_sync,
        "check_extraction_readiness",
        lambda *_args, **_kwargs: {"ready": True, "issues": []},
    )

    def resolve_credentials(
        provider_id: int | None,
        environment: str,
        owner_user_id: int | None = None,
    ) -> dict[str, Any]:
        credential_calls.append((provider_id, environment, owner_user_id))
        return {
            "provider_id": 22,
            "access_token": "active-token",
            "api_version": "v26.0",
            "app_id": "",
            "owner_user_id": owner_user_id,
        }

    class FakeClient:
        throttle_usage: dict[str, Any] = {}

        def fetch_insights_breakdown(
            self,
            _entity_id: str,
            _group: str,
            _date_preset: str,
            *,
            level: str,
        ) -> list[dict[str, Any]]:
            assert level == "campaign"
            return []

    monkeypatch.setattr(meta_hierarchy_sync, "_resolve_credentials", resolve_credentials)
    monkeypatch.setattr(meta_hierarchy_sync, "_graph_client", lambda _credentials: FakeClient())
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "upsert_insight_breakdown",
        lambda _rows: 0,
    )

    result = meta_hierarchy_sync.extract_meta_breakdowns(
        ad_account_id="act_10",
        entity_id="campaign-1",
        entity_level="campaign",
        breakdown_groups=["demographics"],
        provider_id=None,
        owner_user_id=1,
    )

    assert credential_calls == [
        (None, "production", 1),
        (22, "production", 1),
    ]
    assert result["status"] == "ok"


def test_sync_isolates_breakdown_group_failures_and_records_them(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    errors: list[tuple[str, str, BaseException | str]] = []

    class FakeClient:
        throttle_usage = {"X-Business-Use-Case-Usage": {"calls": 1}}

        def fetch_business(self, business_id: str) -> dict[str, Any]:
            return {"id": business_id, "name": business_id}

        def fetch_pages(self, _business_id: str) -> list[dict[str, Any]]:
            return []

        def fetch_ad_accounts(self, _business_id: str) -> list[dict[str, Any]]:
            return [{"id": "act_10", "currency": "USD"}]

        def fetch_campaigns(self, _account_id: str) -> list[dict[str, Any]]:
            return []

        def fetch_adsets(self, _account_id: str) -> list[dict[str, Any]]:
            return []

        def fetch_ads(self, _account_id: str) -> list[dict[str, Any]]:
            return []

        def fetch_insights(
            self,
            _account_id: str,
            _level: str,
            _date_preset: str,
        ) -> list[dict[str, Any]]:
            return []

        def fetch_insights_breakdown(
            self,
            _account_id: str,
            group: str,
            _date_preset: str,
            *,
            level: str,
        ) -> list[dict[str, Any]]:
            if group == "geo":
                raise RuntimeError("geo throttle")
            return [{
                "account_id": "act_10",
                "campaign_id": "campaign-1",
                "date_start": "2026-12-01",
                "date_stop": "2026-12-01",
                "account_currency": "USD",
                "device_platform": "mobile_app",
                "spend": "0.00008",
            }] if level == "campaign" else []

    monkeypatch.setattr(meta_hierarchy_repo, "list_businesses", lambda _env: [])
    monkeypatch.setattr(
        meta_hierarchy_sync,
        "_resolve_credentials",
        lambda *_args: {
            "provider_id": 1,
            "access_token": "fixture",
            "api_version": "v26.0",
            "app_id": "",
        },
    )
    monkeypatch.setattr(meta_hierarchy_sync, "_graph_client", lambda _credentials: FakeClient())
    monkeypatch.setattr(
        meta_hierarchy_sync,
        "record_service_error",
        lambda service, operation, error: errors.append(
            (service, operation, error)
        ),
    )
    monkeypatch.setattr(meta_hierarchy_repo, "upsert_businesses", lambda _rows: 1)
    monkeypatch.setattr(meta_hierarchy_repo, "upsert_ad_accounts", lambda _rows: 1)
    monkeypatch.setattr(meta_hierarchy_repo, "upsert_pages", lambda _rows: 0)
    monkeypatch.setattr(meta_hierarchy_repo, "upsert_campaigns", lambda _rows: 0)
    monkeypatch.setattr(meta_hierarchy_repo, "upsert_adsets", lambda _rows: 0)
    monkeypatch.setattr(meta_hierarchy_repo, "upsert_ads", lambda _rows: 0)
    monkeypatch.setattr(meta_hierarchy_repo, "upsert_insights", lambda _rows: 0)
    stored_breakdowns: list[dict[str, Any]] = []
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "upsert_insight_breakdown",
        lambda rows: stored_breakdowns.extend(rows) or len(rows),
    )

    result = meta_hierarchy_sync.sync_meta_hierarchy(
        business_ids=["business-1"],
        levels=[],
        breakdown_groups=["geo", "device"],
    )

    assert result["status"] == "partial"
    assert result["partial"] == 1
    assert result["breakdowns"] == 1
    assert result["businesses"][0]["throttle_usage"] == {
        "X-Business-Use-Case-Usage": {"calls": 1}
    }
    assert stored_breakdowns[0]["spend"] == Decimal("0.00008")
    assert errors[0][0:2] == (
        "meta_hierarchy",
        "breakdown_geo:act_10:business-1",
    )


def test_breakdown_routes_are_authenticated_and_return_exact_decimal_strings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app.dependency_overrides.pop(require_auth, None)
    client = TestClient(app)
    assert client.get("/api/meta-hierarchy/breakdowns").status_code == 401
    assert client.get(
        "/api/meta-hierarchy/analytics/breakdowns?breakdown_group=device"
    ).status_code == 401
    assert client.post(
        "/api/meta-hierarchy/extract-breakdowns",
        json={"ad_account_id": "act_10"},
    ).status_code == 401

    monkeypatch.setitem(
        app.dependency_overrides,
        require_auth,
        lambda: {"id": 1, "role": "ADMIN"},
    )
    monkeypatch.setattr(meta_hierarchy_router, "_view_snapshot", lambda *_args: None)
    monkeypatch.setattr(
        meta_hierarchy,
        "list_insight_breakdowns",
        lambda *_args, **_kwargs: [{
            **_parsed_breakdown(),
            "spend": Decimal("0.00008"),
        }],
    )
    monkeypatch.setattr(
        meta_analytics,
        "get_breakdown_summary",
        lambda *_args, **_kwargs: [{
            "breakdown_group": "demographics",
            "dimension_key": "25-34|female",
            "currency": "USD",
            "spend": Decimal("0.00008"),
            "impressions": 0,
            "reach": None,
            "clicks": 0,
            "ctr": None,
            "cpc": None,
            "cpm": None,
        }],
    )
    monkeypatch.setattr(
        meta_hierarchy_sync,
        "extract_meta_breakdowns",
        lambda **_kwargs: {
            "status": "ok",
            "counts": {"breakdowns": 1},
            "throttle_usage": {},
            "errors": [],
        },
    )
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "create_extract_run",
        lambda *_args, **_kwargs: "run-breakdown-1",
    )
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "begin_extract_run_context",
        lambda *_args: None,
    )
    monkeypatch.setattr(meta_hierarchy_repo, "end_extract_run_context", lambda *_args: None)
    monkeypatch.setattr(meta_hierarchy_repo, "finish_extract_run", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(
        meta_hierarchy_router,
        "_capture_extract_snapshot",
        lambda *_args: {"tree": {}, "insights": [], "breakdowns": []},
    )

    rows = client.get(
        "/api/meta-hierarchy/breakdowns?breakdown_group=demographics"
    )
    analytics = client.get(
        "/api/meta-hierarchy/analytics/breakdowns?breakdown_group=demographics"
    )
    extracted = client.post(
        "/api/meta-hierarchy/extract-breakdowns",
        json={"ad_account_id": "act_10", "breakdown_groups": ["demographics"]},
    )
    assert rows.status_code == analytics.status_code == extracted.status_code == 200
    assert rows.json()["rows"][0]["spend"] == "0.00008"
    assert rows.json()["stored_total_for_owner"] >= 0
    assert rows.json()["stored_for_group"] >= 0
    assert rows.json()["filtered_count"] >= 0
    assert analytics.json()[0]["spend"] == "0.00008"
    assert extracted.json()["status"] == "ok"
    assert extracted.json()["extract_run_id"] == "run-breakdown-1"


def test_entity_breakdown_metrics_preserve_precision_and_store_frequency() -> None:
    parsed = meta_hierarchy.parse_meta_breakdown_row(
        _raw_demographic_row(
            spend="2.86",
            impressions="100",
            clicks="4",
            ctr="4",
            cpc="0.715",
            cpm="28.6",
            frequency="3.25",
            actions=[
                {
                    "action_type": (
                        "onsite_conversion.messaging_conversation_started_7d"
                    ),
                    "value": "18",
                },
                {"action_type": "purchase", "value": "0"},
            ],
        ),
        "production",
        "demographics",
        "campaign",
        "business-1",
        "act_10",
        "USD",
    )
    assert parsed["entity_level"] == "campaign"
    assert parsed["entity_id"] == "campaign-1"
    assert parsed["messages"] == Decimal("18")
    assert parsed["purchases"] == Decimal("0")
    assert parsed["cost_per_result"] == Decimal("0.15888889")
    assert parsed["frequency"] == Decimal("3.25")
    assert {
        "messages", "purchases", "cost_per_result", "frequency",
    }.issubset(TABLES["meta_insights_breakdowns"]["columns"])
