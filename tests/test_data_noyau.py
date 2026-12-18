"""Focused tests for Data Noyau persistence, analysis, and authenticated routes."""

from datetime import datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from backend.main import app
from backend.routers import data_noyau as data_noyau_router
from backend.services import data_noyau
from backend.services.auth import require_auth
from database import data_noyau_repo, meta_hierarchy_repo


def _snapshot(**updates: Any) -> dict[str, Any]:
    return {
        "environment": "demo",
        "entity_level": "campaign",
        "entity_id": "campaign-one",
        "business_id": "business-one",
        "ad_account_id": "account-one",
        "currency": "USD",
        "bucket_label": "manual",
        "captured_at": datetime(2026, 12, 17, 10),
        "window_start": "2026-12-17",
        "window_stop": "2026-12-17",
        "spend": 10,
        "impressions": 100,
        "reach": 80,
        "clicks": 20,
        "link_clicks": 15,
        "ctr": 2,
        "cpc": 0.5,
        "cpm": 100,
        "frequency": 1,
        "messaging_conversations": 2,
        "purchases": 1,
        "leads": 0,
        "cost_per_result": 5,
        "actions_json": [],
        "raw_json": {},
        "source": "manual",
        **updates,
    }


def test_snapshot_repository_and_delta_keep_zero_distinct_from_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: list[tuple[Any, ...]] = []

    class Cursor:
        def execute(self, _query: str, values: tuple[Any, ...]) -> None:
            captured.append(values)

    monkeypatch.setattr(
        data_noyau_repo,
        "run_transaction",
        lambda operation: operation(Cursor()),
    )
    saved = data_noyau_repo.insert_metric_snapshot(_snapshot(
        spend=0,
        impressions=0,
        reach=None,
        clicks=None,
    ))

    assert saved == 1
    fields = data_noyau_repo._SNAPSHOT_FIELDS
    inserted = dict(zip(fields, captured[0]))
    assert inserted["spend"] == 0
    assert inserted["impressions"] == 0
    assert inserted["reach"] is None
    assert inserted["clicks"] is None

    delta = data_noyau.compute_snapshot_delta(
        _snapshot(spend=0, impressions=None, clicks=0),
        _snapshot(spend=0, impressions=5, clicks=None),
    )
    assert delta is not None
    assert delta["spend_delta"] == 0
    assert delta["impressions_delta"] is None
    assert delta["clicks_delta"] is None
    assert delta["pct_change"]["spend"] is None


def test_snapshot_listing_filters_and_latest_pair_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[str, Any]] = []
    previous = _snapshot(id=1, actions_json='[{"action_type":"purchase","value":"1"}]')
    latest = _snapshot(id=2, actions_json='[{"action_type":"purchase","value":"2"}]')

    def fake_run_query(query: str, parameters: Any) -> list[dict[str, Any]]:
        calls.append((" ".join(query.split()), parameters))
        if "LIMIT 2" in query:
            return [latest, previous]
        return [latest]

    monkeypatch.setattr(data_noyau_repo, "run_query", fake_run_query)
    listed = data_noyau_repo.list_snapshots(
        "demo",
        entity_level="campaign",
        entity_id="campaign-one",
        since="2026-12-17 09:00:00",
        until="2026-12-17 11:00:00",
        limit=10,
    )
    earlier, most_recent = data_noyau_repo.get_latest_snapshot_pair(
        "demo",
        "campaign",
        "campaign-one",
    )

    assert listed[0]["actions_json"][0]["value"] == "2"
    assert earlier["id"] == 1
    assert most_recent["id"] == 2
    assert calls[0][1] == [
        "demo",
        "campaign",
        "campaign-one",
        "2026-12-17 09:00:00",
        "2026-12-17 11:00:00",
        10,
    ]


def test_delta_math_zero_guard_and_deterministic_signals() -> None:
    before = _snapshot(
        spend=10,
        impressions=0,
        reach=80,
        clicks=20,
        ctr=2,
        frequency=1,
        messaging_conversations=1,
        purchases=1,
        cost_per_result=10,
    )
    after = _snapshot(
        spend=15,
        impressions=10,
        reach=90,
        clicks=14,
        ctr=1,
        frequency=2,
        messaging_conversations=0,
        purchases=0,
        cost_per_result=12,
    )
    delta = data_noyau.compute_snapshot_delta(before, after)

    assert delta is not None
    assert delta["spend_delta"] == 5
    assert delta["impressions_delta"] == 10
    assert delta["reach_delta"] == 10
    assert delta["clicks_delta"] == -6
    assert delta["messages_delta"] == -1
    assert delta["purchases_delta"] == -1
    assert delta["ctr_delta"] == -1
    assert delta["frequency_delta"] == 1
    assert delta["pct_change"]["spend"] == 50
    assert delta["pct_change"]["impressions"] is None
    assert set(delta["signals"]) == {
        "spend_with_zero_new_results",
        "frequency_spike",
        "ctr_drop",
    }
    assert data_noyau.compute_snapshot_delta(None, after) is None


def test_capture_uses_stored_insights_and_preserves_metric_nulls(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        data_noyau.meta_analytics,
        "get_performance_breakdown",
        lambda *_args, **_kwargs: [{
            "business_id": "business-one",
            "ad_account_id": "account-one",
            "entity_level": "campaign",
            "entity_id": "campaign-one",
            "currency": "USD",
            "date_start": "2026-12-17",
            "date_stop": "2026-12-17",
            "spend": 0,
            "impressions": 0,
            "reach": None,
            "clicks": 0,
            "link_clicks": 0,
            "messaging_conversations_started": 0,
            "purchases": 0,
            "leads": None,
        }],
    )
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "list_insights",
        lambda *_args, **_kwargs: [{
            "date_start": "2026-12-17",
            "date_stop": "2026-12-17",
            "raw_json": {"ctr": 0, "cpc": None, "frequency": 0},
            "actions_json": [],
        }],
    )
    inserted: list[dict[str, Any]] = []
    monkeypatch.setattr(
        data_noyau_repo,
        "insert_metric_snapshots_bulk",
        lambda rows: inserted.extend(rows) or len(rows),
    )

    result = data_noyau.capture_snapshot_from_hierarchy(
        "demo",
        "campaign",
        "30m",
    )

    assert result["captured"] == 1
    snapshot = inserted[0]
    assert snapshot["environment"] == "demo"
    assert snapshot["spend"] == 0
    assert snapshot["impressions"] == 0
    assert snapshot["reach"] is None
    assert snapshot["clicks"] == 0
    assert snapshot["ctr"] == 0
    assert snapshot["cpc"] is None
    assert snapshot["frequency"] == 0
    assert snapshot["messaging_conversations"] == 0
    assert snapshot["leads"] is None


def test_business_rollup_does_not_sum_reach_across_accounts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows = [
        {
            "business_id": "business-one",
            "ad_account_id": "act_10",
            "currency": "USD",
            "date_start": "2026-12-17",
            "date_stop": "2026-12-17",
            "reach": 80,
            "spend": 10,
            "impressions": 100,
            "clicks": 5,
            "link_clicks": 4,
            "messaging_conversations_started": 1,
            "purchases": 0,
            "leads": 0,
        },
        {
            "business_id": "business-one",
            "ad_account_id": "act_20",
            "currency": "USD",
            "date_start": "2026-12-17",
            "date_stop": "2026-12-17",
            "reach": 60,
            "spend": 0,
            "impressions": 0,
            "clicks": 0,
            "link_clicks": 0,
            "messaging_conversations_started": 0,
            "purchases": 0,
            "leads": 0,
        },
    ]
    monkeypatch.setattr(
        data_noyau.meta_analytics,
        "get_performance_breakdown",
        lambda *_args, **_kwargs: rows,
    )

    result = data_noyau._get_performance_rows("demo", "business", None, None)

    assert len(result) == 1
    assert result[0]["reach"] is None
    assert result[0]["spend"] == 10
    assert result[0]["impressions"] == 100


def test_entity_and_window_comparison_keep_currency_groups_separate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows = {
        "campaign-mad": (
            _snapshot(
                entity_id="campaign-mad",
                currency="MAD",
                cost_per_result=4,
                ctr=1,
                messaging_conversations=0,
                purchases=0,
            ),
            _snapshot(
                entity_id="campaign-mad",
                currency="MAD",
                cost_per_result=3,
                ctr=1,
                messaging_conversations=0,
                purchases=0,
            ),
        ),
        "campaign-usd": (
            _snapshot(entity_id="campaign-usd", currency="USD", cost_per_result=2, ctr=2),
            _snapshot(entity_id="campaign-usd", currency="USD", cost_per_result=1, ctr=3),
        ),
    }
    monkeypatch.setattr(
        data_noyau_repo,
        "get_latest_snapshot_pair",
        lambda _env, _level, entity_id: rows[entity_id],
    )
    comparison = data_noyau.compare_entities(
        "demo",
        "campaign",
        ["campaign-mad", "campaign-usd"],
    )
    assert comparison["currency_mismatch"] is True
    assert comparison["currency_rankings"]["MAD"]["best_cost_per_result"] == "campaign-mad"
    assert comparison["currency_rankings"]["USD"]["best_cost_per_result"] == "campaign-usd"
    assert comparison["currency_rankings"]["USD"]["highest_ctr"] == "campaign-usd"
    assert comparison["currency_rankings"]["MAD"]["waste_warning"] == ["campaign-mad"]
    assert "combined_spend" not in comparison

    windows = {
        "morning": [_snapshot(bucket_label="morning", spend=5)],
        "night": [_snapshot(bucket_label="night", spend=8)],
    }
    monkeypatch.setattr(
        data_noyau_repo,
        "list_snapshots",
        lambda _env, bucket_label=None, **_kwargs: windows[bucket_label],
    )
    window_comparison = data_noyau.compare_windows(
        "demo",
        "campaign",
        "campaign-one",
        "morning",
        "night",
    )
    assert window_comparison["snapshot_a"]["bucket_label"] == "morning"
    assert window_comparison["snapshot_b"]["bucket_label"] == "night"
    assert window_comparison["delta"]["spend_delta"] == 3


def test_analysis_pack_includes_compact_identity_metrics_actions_and_delta(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    previous = _snapshot(spend=8, captured_at=datetime(2026, 12, 17, 9))
    latest = _snapshot(
        captured_at=datetime(2026, 12, 17, 10),
        actions_json=[
            {
                "action_type": "onsite_conversion.messaging_conversation_started_7d",
                "value": "2",
            },
            {"action_type": "purchase", "value": "1"},
        ],
        raw_json={
            "objective": "OUTCOME_SALES",
            "campaign_id": "campaign-one",
            "large_unused_field": "omitted",
        },
    )
    monkeypatch.setattr(
        data_noyau,
        "_latest_pair_for_entity",
        lambda *_args: (previous, latest),
    )
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "list_campaigns",
        lambda _environment: [{
            "campaign_id": "campaign-one",
            "name": "Campaign One",
        }],
    )

    pack = data_noyau.build_analysis_pack("demo", "campaign", "campaign-one")

    assert pack is not None
    assert pack["identity"]["name"] == "Campaign One"
    assert pack["identity"]["parent_mapping"]["business_id"] == "business-one"
    assert pack["latest_metrics"]["spend"] == 10
    assert pack["actions"]["messaging_conversations_started"] == 2
    assert pack["actions"]["purchases"] == 1
    assert pack["last_delta"]["metrics"]["spend_delta"] == 2
    assert pack["raw_fields"] == {
        "campaign_id": "campaign-one",
        "objective": "OUTCOME_SALES",
    }


def test_demo_timeline_seed_and_reset_are_demo_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    campaigns = [
        {"campaign_id": "campaign-good", "business_id": "business-demo"},
        {"campaign_id": "campaign-waste", "business_id": "business-demo"},
    ]
    adsets = [
        {"adset_id": "adset-good", "business_id": "business-demo"},
        {"adset_id": "adset-waste", "business_id": "business-demo"},
    ]
    ads = [
        {"ad_id": "ad-good", "business_id": "business-demo"},
        {"ad_id": "ad-waste", "business_id": "business-demo"},
    ]
    monkeypatch.setattr(meta_hierarchy_repo, "list_campaigns", lambda _env: campaigns)
    monkeypatch.setattr(meta_hierarchy_repo, "list_adsets", lambda _env: adsets)
    monkeypatch.setattr(meta_hierarchy_repo, "list_ads", lambda _env: ads)
    monkeypatch.setattr(
        data_noyau,
        "_get_performance_rows",
        lambda _env, level, _business, _account: [{
            "entity_id": entity_id,
            "business_id": "business-demo",
            "ad_account_id": "account-demo",
            "currency": "USD",
            "date_start": "2026-12-17",
            "date_stop": "2026-12-17",
            "spend": 10,
            "impressions": 100,
            "reach": 80,
            "clicks": 20,
            "link_clicks": 15,
            "ctr": 2,
            "cpc": 0.5,
            "cpm": 100,
            "messaging_conversations_started": 2,
            "purchases": 1,
            "leads": 0,
        } for entity_id in (
            ["campaign-good", "campaign-waste"] if level == "campaign"
            else ["adset-good", "adset-waste"] if level == "adset"
            else ["ad-good", "ad-waste"]
        )],
    )
    monkeypatch.setattr(data_noyau, "_matching_raw", lambda *_args: {"frequency": 1})
    deleted: list[str] = []
    monkeypatch.setattr(
        data_noyau_repo,
        "delete_demo_snapshots",
        lambda: deleted.append("demo") or 0,
    )
    inserted: list[dict[str, Any]] = []
    monkeypatch.setattr(
        data_noyau_repo,
        "insert_metric_snapshots_bulk",
        lambda rows: inserted.extend(rows) or len(rows),
    )

    result = data_noyau.seed_demo_timeline()

    assert result["environment"] == "demo"
    assert result["entities"] == 6
    assert result["snapshots"] == 36
    assert len(inserted) == 36
    assert {row["source"] for row in inserted} == {"demo"}
    assert {row["environment"] for row in inserted} == {"demo"}
    assert {row["bucket_label"] for row in inserted} == {
        "30m", "2h", "5h", "morning", "night", "24h",
    }
    good = [row for row in inserted if row["entity_id"] == "campaign-good"]
    waste = [row for row in inserted if row["entity_id"] == "campaign-waste"]
    assert good[-1]["frequency"] < good[0]["frequency"]
    assert waste[-1]["frequency"] > waste[0]["frequency"]
    assert waste[-1]["spend"] > waste[0]["spend"]
    assert waste[-1]["actions_json"]["leads"] == 0
    unknown_actions = next(
        row for row in inserted
        if row["entity_id"] == "campaign-good"
    )
    assert unknown_actions["actions_json"]["leads"] == 0
    assert inserted[0]["spend"] is not None
    assert inserted[0]["messaging_conversations"] == 2
    assert data_noyau.reset_demo_timeline() == {
        "environment": "demo",
        "deleted_snapshots": 0,
    }
    assert deleted == ["demo", "demo"]


def test_delete_demo_snapshots_uses_strict_environment_filter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[str, tuple[Any, ...], bool]] = []

    def fake_run_query(
        query: str,
        parameters: tuple[Any, ...],
        *,
        fetch: bool,
    ) -> int:
        calls.append((" ".join(query.split()), parameters, fetch))
        return 3

    monkeypatch.setattr(data_noyau_repo, "run_query", fake_run_query)
    assert data_noyau_repo.delete_demo_snapshots() == 3
    assert calls == [(
        "DELETE FROM `meta_metric_snapshots` WHERE `environment` = %s",
        ("demo",),
        False,
    )]


def test_data_noyau_api_requires_auth_and_exposes_all_operations(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app.dependency_overrides.pop(require_auth, None)
    client = TestClient(app)
    assert client.get("/api/data-noyau/snapshots").status_code == 401
    monkeypatch.setitem(
        app.dependency_overrides,
        require_auth,
        lambda: {"id": 1, "role": "ADMIN"},
    )
    monkeypatch.setattr(
        data_noyau_router.data_noyau,
        "capture_snapshot_from_hierarchy",
        lambda **_kwargs: {"environment": "demo", "captured": 1},
    )
    monkeypatch.setattr(data_noyau_repo, "list_snapshots", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(
        data_noyau_repo,
        "get_latest_snapshot_pair",
        lambda *_args: (None, _snapshot()),
    )
    monkeypatch.setattr(
        data_noyau_router.data_noyau,
        "compare_entities",
        lambda *_args: {"entities": []},
    )
    monkeypatch.setattr(
        data_noyau_router.data_noyau,
        "compare_windows",
        lambda *_args: {"delta": None},
    )
    monkeypatch.setattr(
        data_noyau_router.data_noyau,
        "build_analysis_pack",
        lambda *_args: {"identity": {"entity_id": "campaign-one"}},
    )
    monkeypatch.setattr(
        data_noyau_router.data_noyau,
        "seed_demo_timeline",
        lambda: {"environment": "demo", "entities": 1, "snapshots": 6},
    )
    monkeypatch.setattr(
        data_noyau_router.data_noyau,
        "reset_demo_timeline",
        lambda: {"environment": "demo", "deleted_snapshots": 6},
    )

    responses = (
        client.post(
            "/api/data-noyau/snapshots/capture",
            json={"environment": "demo", "entity_level": "campaign"},
        ),
        client.get("/api/data-noyau/snapshots?environment=demo"),
        client.get(
            "/api/data-noyau/delta?environment=demo&entity_level=campaign"
            "&entity_id=campaign-one"
        ),
        client.get(
            "/api/data-noyau/compare/entities?environment=demo"
            "&entity_ids=campaign-one&entity_ids=campaign-two"
        ),
        client.get(
            "/api/data-noyau/compare/windows?environment=demo"
            "&entity_id=campaign-one&bucket_a=morning&bucket_b=night"
        ),
        client.get(
            "/api/data-noyau/analysis-pack?environment=demo"
            "&entity_id=campaign-one"
        ),
        client.post("/api/data-noyau/demo/timeline/seed"),
        client.delete("/api/data-noyau/demo/timeline/reset"),
    )
    assert [response.status_code for response in responses] == [200] * 8
    assert responses[0].json()["captured"] == 1
    assert responses[-2].json()["snapshots"] == 6
    assert responses[-1].json()["deleted_snapshots"] == 6
