"""Tests for Meta hierarchy parsing, persistence, summaries, and API routes."""

import json
from datetime import datetime
from decimal import Decimal
from typing import Any
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from backend.main import app
from backend.routers import meta_hierarchy as hierarchy_router
from backend.services import (
    meta_analytics,
    meta_demo_seeder,
    meta_hierarchy,
    meta_requirements,
    meta_tree_extractor,
)
from backend.services.auth import require_auth
from database import meta_hierarchy_repo
from database.schema import TABLES


def test_profile_and_business_insights_are_supported_as_graceful_skips() -> None:
    catalog = meta_requirements.get_meta_requirements_catalog()
    assert catalog["profile"]["supports_ads_insights"] is False
    assert catalog["business"]["supports_ads_insights"] is False


def test_extracted_only_node_edit_duplicate_and_delete_owner_scoped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cursor = Mock()
    cursor.fetchone.return_value = None
    cursor.fetchall.return_value = []
    cursor.rowcount = 1
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "run_transaction",
        lambda operation: operation(cursor),
    )
    extracted = {
        "owner_user_id": 42,
        "environment": "production",
        "node_type": "business",
        "node_id": "1487309543288744",
        "raw_json": {"id": "1487309543288744", "name": "Original"},
    }
    normalized = {
        "owner_user_id": 42,
        "environment": "production",
        "business_id": "1487309543288744",
        "name": "Original",
        "raw_json": {"id": "1487309543288744"},
    }

    monkeypatch.setattr(
        meta_hierarchy_repo,
        "_select_extracted_node",
        lambda _cursor, _type, _id, _env, _owner, **_kwargs: dict(extracted),
    )
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "_materialize_extracted_subtree",
        lambda _cursor, _type, _extracted, _env, _owner: dict(normalized),
    )
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "_select_local_node",
        lambda _cursor, _type, _id, _env, _owner, **_kwargs: dict(normalized),
    )
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "_mirror_normalized_node_to_extracted",
        lambda *_args, **_kwargs: None,
    )

    updated = meta_hierarchy_repo.update_local_node(
        "business",
        "1487309543288744",
        "production",
        42,
        {"name": "Updated"},
    )
    assert updated["name"] == "Original"  # cursor mock does not reload SQL

    monkeypatch.setattr(
        meta_hierarchy_repo,
        "_clone_subtree",
        lambda _cursor, _type, _source, _parent, _env, _owner, counts: (
            counts.__setitem__("business", 1),
            {
                **dict(normalized),
                "business_id": "local_business_copy",
            },
        )[1],
    )
    monkeypatch.setattr(meta_hierarchy_repo, "fetch_all", lambda *_args, **_kwargs: [dict(extracted)])
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "_mirror_normalized_subtree_to_extracted",
        lambda *_args, **_kwargs: None,
    )
    cloned, counts = meta_hierarchy_repo.duplicate_local_node(
        "business",
        "1487309543288744",
        "production",
        42,
        True,
    )
    assert cloned["business_id"] == "local_business_copy"
    assert counts["business"] == 1

    deleted = meta_hierarchy_repo.delete_local_node(
        "business",
        "1487309543288744",
        "production",
        42,
    )
    assert deleted["business"] == 1


def test_delete_snapshot_only_adset_removes_children_and_returns_counts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cursor = Mock()
    cursor.rowcount = 1
    snapshot = {
        "tree": {
            "businesses": [{
                "business_id": "100",
                "ad_accounts": [{
                    "ad_account_id": "200",
                    "campaigns": [{
                        "campaign_id": "300",
                        "adsets": [{
                            "adset_id": "52674264905277",
                            "name": "Snapshot Adset",
                            "ads": [{"ad_id": "400", "name": "Snapshot Ad"}],
                        }],
                    }],
                }],
            }],
        },
    }
    snapshot_match = {
        "snapshot": snapshot,
        "run_id": "run-snapshot",
        "node": snapshot["tree"]["businesses"][0]["ad_accounts"][0]["campaigns"][0]["adsets"][0],
        "parent_list": snapshot["tree"]["businesses"][0]["ad_accounts"][0]["campaigns"][0]["adsets"],
    }
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "run_transaction",
        lambda operation: operation(cursor),
    )
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "_get_snapshot_node",
        lambda *_args, **_kwargs: dict(snapshot_match),
    )
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "_select_extracted_node",
        lambda *_args, **_kwargs: None,
    )
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "_select_local_node",
        lambda *_args, **_kwargs: None,
    )

    deleted = meta_hierarchy_repo.delete_local_node(
        "adset",
        "52674264905277",
        "production",
        42,
    )

    assert deleted == {
        "business": 0,
        "ad_account": 0,
        "campaign": 0,
        "adset": 1,
        "ad": 1,
    }
    assert snapshot_match["parent_list"] == []


def test_insight_parser_and_repository_keep_zero_distinct_from_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    parsed = meta_hierarchy.parse_meta_insight_row(
        {
            "campaign_id": "campaign-zero",
            "account_id": "account-zero",
            "date_start": "2026-12-15",
            "date_stop": "2026-12-15",
            "spend": 0,
            "impressions": 0,
            "actions": [{"action_type": "purchase", "value": "0"}],
        },
        "demo",
        "campaign",
        "business-zero",
    )
    assert parsed["spend"] == 0
    assert parsed["impressions"] == 0
    assert parsed["clicks"] is None
    assert parsed["ctr"] is None
    assert parsed["actions_json"] == [{"action_type": "purchase", "value": "0"}]
    assert parsed["raw_json"]["spend"] == 0

    captured: list[tuple[str, list[dict[str, Any]]]] = []
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "upsert_rows",
        lambda table, rows: captured.append(
            (table, [dict(row) for row in rows])
        ) or len(rows),
    )
    saved = meta_hierarchy_repo.upsert_ad_accounts({
        "environment": "demo",
        "ad_account_id": "account-zero",
        "business_id": "business-zero",
        "amount_spent": 0,
        "balance": None,
    })
    assert saved == 1
    account = captured[0][1][0]
    assert account["amount_spent"] == 0
    assert account["balance"] is None


def test_minor_unit_conversion_uses_currency_exponents_and_preserves_nulls() -> None:
    assert meta_hierarchy_repo.minor_to_major("1234", "USD") == 12.34
    assert meta_hierarchy_repo.minor_to_major("1234", "MAD") == 12.34
    assert meta_hierarchy_repo.minor_to_major("1234", "JPY") == 1234
    assert meta_hierarchy_repo.minor_to_major("1234", "KWD") == 1.234
    assert meta_hierarchy_repo.minor_to_major(0, "USD") == 0
    assert meta_hierarchy_repo.minor_to_major(None, "USD") is None
    assert meta_hierarchy_repo.minor_to_major("1234", None) is None


def test_money_rebuild_is_dry_run_first_idempotent_and_preserves_raw_json(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows = {
        "meta_ad_accounts": [{
            "environment": "production",
            "ad_account_id": "act_10",
            "business_id": "business-one",
            "currency": "KWD",
            "amount_spent": 99,
            "balance": None,
            "raw_json": {
                "id": "act_10",
                "currency": "KWD",
                "amount_spent": "12345",
                "balance": "0",
            },
        }],
        "meta_campaigns": [{
            "environment": "production",
            "campaign_id": "campaign-one",
            "ad_account_id": "act_10",
            "business_id": "business-one",
            "daily_budget": 99,
            "lifetime_budget": None,
            "raw_json": {
                "id": "campaign-one",
                "daily_budget": "1234",
                "lifetime_budget": None,
            },
        }],
        "meta_adsets": [{
            "environment": "production",
            "adset_id": "adset-one",
            "campaign_id": "campaign-one",
            "ad_account_id": "act_10",
            "business_id": "business-one",
            "daily_budget": None,
            "lifetime_budget": 99,
            "raw_json": {
                "id": "adset-one",
                "daily_budget": None,
                "lifetime_budget": "1000",
            },
        }],
    }
    original_raw = {
        table: [dict(row["raw_json"]) for row in table_rows]
        for table, table_rows in rows.items()
    }
    writes: list[tuple[str, list[dict[str, Any]]]] = []

    monkeypatch.setattr(
        meta_hierarchy_repo,
        "list_ad_accounts",
        lambda environment: [
            dict(row) for row in rows["meta_ad_accounts"]
            if row["environment"] == environment
        ],
    )
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "list_campaigns",
        lambda environment: [
            dict(row) for row in rows["meta_campaigns"]
            if row["environment"] == environment
        ],
    )
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "list_adsets",
        lambda environment: [
            dict(row) for row in rows["meta_adsets"]
            if row["environment"] == environment
        ],
    )

    def save(table: str, values: list[dict[str, Any]]) -> int:
        writes.append((table, values))
        rows[table] = [dict(value) for value in values]
        return len(values)

    monkeypatch.setattr(
        meta_hierarchy_repo,
        "upsert_ad_accounts",
        lambda values: save("meta_ad_accounts", values),
    )
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "upsert_campaigns",
        lambda values: save("meta_campaigns", values),
    )
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "upsert_adsets",
        lambda values: save("meta_adsets", values),
    )

    preview = meta_hierarchy_repo.rebuild_money_fields(dry_run=True)
    assert preview["dry_run"] is True
    assert preview["updated"] == 3
    assert writes == []

    rebuilt = meta_hierarchy_repo.rebuild_money_fields(dry_run=False)
    assert rebuilt["updated"] == 3
    assert writes
    assert rows["meta_ad_accounts"][0]["amount_spent"] == 12.345
    assert rows["meta_ad_accounts"][0]["balance"] == 0
    assert rows["meta_campaigns"][0]["daily_budget"] == 1.234
    assert rows["meta_campaigns"][0]["lifetime_budget"] is None
    assert rows["meta_adsets"][0]["daily_budget"] is None
    assert rows["meta_adsets"][0]["lifetime_budget"] == 1
    assert {
        table: [row["raw_json"] for row in table_rows]
        for table, table_rows in rows.items()
    } == original_raw

    repeated = meta_hierarchy_repo.rebuild_money_fields(dry_run=False)
    assert repeated["updated"] == 0


def test_natural_key_upserts_are_idempotent(monkeypatch: pytest.MonkeyPatch) -> None:
    table_rows: dict[str, dict[tuple[Any, ...], dict[str, Any]]] = {}

    def fake_upsert_rows(table: str, rows: list[dict[str, Any]]) -> int:
        identity = TABLES[table]["primary_key"]
        stored = table_rows.setdefault(table, {})
        for row in rows:
            stored[tuple(row[field] for field in identity)] = dict(row)
        return len(rows)

    monkeypatch.setattr(meta_hierarchy_repo, "upsert_rows", fake_upsert_rows)
    business = {
        "environment": "demo",
        "business_id": "demo-business",
        "name": "First name",
        "raw_json": {"id": "demo-business"},
    }
    meta_hierarchy_repo.upsert_businesses(business)
    meta_hierarchy_repo.upsert_businesses({**business, "name": "Updated name"})

    assert len(table_rows["meta_businesses"]) == 1
    assert next(iter(table_rows["meta_businesses"].values()))["name"] == "Updated name"
    assert TABLES["meta_businesses"]["primary_key"] == ("environment", "business_id")


def test_demo_seed_is_repeatable_and_contains_graph_shaped_hierarchy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    table_rows: dict[str, dict[tuple[Any, ...], dict[str, Any]]] = {}
    upsert_names = {
        "upsert_businesses": "meta_businesses",
        "upsert_ad_accounts": "meta_ad_accounts",
        "upsert_pages": "meta_hierarchy_pages",
        "upsert_campaigns": "meta_campaigns",
        "upsert_adsets": "meta_adsets",
        "upsert_ads": "meta_ads",
        "upsert_insights": "meta_insights_daily",
    }

    for function_name, table in upsert_names.items():
        key_columns = TABLES[table]["primary_key"]

        def fake_upsert(
            rows: list[dict[str, Any]],
            *,
            _table: str = table,
            _keys: tuple[str, ...] = key_columns,
        ) -> int:
            stored = table_rows.setdefault(_table, {})
            for row in rows:
                stored[tuple(row[key] for key in _keys)] = dict(row)
            return len(rows)

        monkeypatch.setattr(meta_hierarchy_repo, function_name, fake_upsert)

    result = meta_demo_seeder.seed_meta_demo_data()
    sizes_after_first_seed = {
        table: len(rows) for table, rows in table_rows.items()
    }
    repeated = meta_demo_seeder.seed_meta_demo_data()

    assert result["environment"] == "demo"
    assert result["counts"]["businesses"] == 2
    assert result["counts"]["ad_accounts"] == 4
    assert sizes_after_first_seed == {
        table: len(rows) for table, rows in table_rows.items()
    }
    accounts = list(table_rows["meta_ad_accounts"].values())
    assert {row["currency"] for row in accounts} == {"MAD", "USD"}
    campaigns = list(table_rows["meta_campaigns"].values())
    assert {row["objective"] for row in campaigns} == {
        "OUTCOME_SALES",
        "OUTCOME_ENGAGEMENT",
    }
    insights = list(table_rows["meta_insights_daily"].values())
    assert any(row["spend"] == 0 for row in insights)
    assert any(row["cpc"] is None for row in insights)
    assert any(
        action["action_type"] == "onsite_conversion.messaging_conversation_started_7d"
        for row in insights
        for action in row["actions_json"]
    )
    assert repeated["counts"] == result["counts"]


def test_summary_groups_currency_and_filters_one_entity_level(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}
    expected = [
        {
            "business_id": "business-one",
            "currency": "MAD",
            "spend": 12,
            "impressions": 200,
            "clicks": 10,
        },
        {
            "business_id": "business-one",
            "currency": "USD",
            "spend": 3,
            "impressions": 40,
            "clicks": 2,
        },
    ]

    def fake_query(query: str, parameters: list[Any]) -> list[dict[str, Any]]:
        captured["query"] = query
        captured["parameters"] = parameters
        return expected

    monkeypatch.setattr(meta_hierarchy_repo, "run_query", fake_query)
    result = meta_hierarchy_repo.get_hierarchy_summary(
        "demo",
        "business-one",
        "campaign",
    )

    normalized_query = " ".join(captured["query"].split())
    assert result == expected
    assert "entity_level = %s" in normalized_query
    assert "GROUP BY business_id, currency" in normalized_query
    assert "SUM(spend)" in normalized_query
    assert captured["parameters"] == ["demo", "campaign", "business-one"]


def test_meta_hierarchy_endpoints_require_auth_and_cover_demo_actions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app.dependency_overrides.pop(require_auth, None)
    client = TestClient(app)
    assert client.get("/api/meta-hierarchy/businesses").status_code == 401
    monkeypatch.setitem(
        app.dependency_overrides,
        require_auth,
        lambda: {"id": 1, "role": "ADMIN"},
    )

    for name in (
        "list_businesses",
        "list_ad_accounts",
        "list_pages",
        "list_campaigns",
        "list_adsets",
        "list_ads",
        "list_insights",
        "get_hierarchy_summary",
    ):
        monkeypatch.setattr(
            hierarchy_router.meta_hierarchy,
            name,
            lambda *_args, **_kwargs: [],
        )
    monkeypatch.setattr(
        hierarchy_router.meta_demo_seeder,
        "seed_meta_demo_data",
        lambda *_args: {"environment": "demo", "counts": {"businesses": 2}},
    )
    monkeypatch.setattr(
        hierarchy_router.meta_demo_seeder,
        "reset_meta_demo_data",
        lambda *_args: {"environment": "demo", "deleted_rows": 7},
    )

    endpoints = (
        "/businesses",
        "/ad-accounts",
        "/pages",
        "/campaigns",
        "/adsets",
        "/ads",
        "/insights",
        "/summary",
    )
    for endpoint in endpoints:
        response = client.get(
            f"/api/meta-hierarchy{endpoint}?environment=demo"
        )
        assert response.status_code == 200
        assert response.json() == []

    seeded = client.post("/api/meta-hierarchy/demo/seed")
    reset = client.delete("/api/meta-hierarchy/demo/reset")
    assert seeded.status_code == 200
    assert seeded.json() == {"environment": "demo", "counts": {"businesses": 2}}
    assert reset.status_code == 200
    assert reset.json() == {"environment": "demo", "deleted_rows": 7}


def test_demo_reset_deletes_only_demo_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    statements: list[tuple[str, tuple[Any, ...]]] = []

    class Cursor:
        rowcount = 1

        def execute(self, query: str, parameters: tuple[Any, ...]) -> None:
            statements.append((" ".join(query.split()), parameters))

    monkeypatch.setattr(
        meta_hierarchy_repo,
        "run_transaction",
        lambda operation: operation(Cursor()),
    )
    deleted = meta_hierarchy_repo.delete_demo_rows()

    assert deleted == 7
    assert len(statements) == 7
    assert all("WHERE `environment` = %s" in query for query, _ in statements)
    assert all(parameters == ("demo",) for _, parameters in statements)


def test_stored_tree_includes_accounts_without_matching_business(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(meta_hierarchy_repo, "list_businesses", lambda *_args: [])
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "list_ad_accounts",
        lambda *_args: [{
            "ad_account_id": "act_direct",
            "business_id": "missing-business",
            "name": "Direct Account",
        }],
    )
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "list_campaigns",
        lambda *_args, **_kwargs: [{
            "campaign_id": "campaign-direct",
            "ad_account_id": "act_direct",
            "name": "Direct Campaign",
        }],
    )
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "list_adsets",
        lambda *_args, **_kwargs: [{
            "adset_id": "adset-direct",
            "campaign_id": "campaign-direct",
        }],
    )
    monkeypatch.setattr(meta_hierarchy_repo, "list_ads", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(meta_hierarchy_repo, "list_pages", lambda *_args: [])

    tree = meta_tree_extractor.get_stored_meta_tree(owner_user_id=7)

    group = next(
        business for business in tree["businesses"]
        if business.get("id") == "unassigned_accounts"
    )
    account = group["ad_accounts"][0]
    campaign = account["campaigns"][0]
    assert group["name"] == "Direct / Unassigned Ad Accounts"
    assert account["ad_account_id"] == "act_direct"
    assert campaign["campaign_id"] == "campaign-direct"
    assert campaign["adsets"][0]["adset_id"] == "adset-direct"


def test_extract_run_snapshots_filter_all_views_by_owner_and_keep_entity_ids(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    snapshot = {
        "tree": {
            "environment": "production",
            "businesses": [{
                "business_id": "business-1",
                "ad_accounts": [{
                    "ad_account_id": "act_10",
                    "business_id": "business-1",
                    "campaigns": [{
                        "campaign_id": "campaign-1",
                        "ad_account_id": "act_10",
                        "business_id": "business-1",
                        "adsets": [{
                            "adset_id": "adset-1",
                            "campaign_id": "campaign-1",
                            "ad_account_id": "act_10",
                            "business_id": "business-1",
                            "ads": [{
                                "ad_id": "ad-1",
                                "adset_id": "adset-1",
                                "campaign_id": "campaign-1",
                                "ad_account_id": "act_10",
                                "business_id": "business-1",
                            }],
                        }],
                    }],
                }],
            }],
            "pages": [],
        },
        "insights": [{
            "environment": "production",
            "business_id": "business-1",
            "ad_account_id": "act_10",
            "entity_level": "campaign",
            "entity_id": "campaign-1",
            "date_start": "2026-12-23",
            "date_stop": "2026-12-23",
            "currency": "USD",
            "spend": Decimal("2.86"),
            "impressions": 147,
            "reach": 147,
            "clicks": 18,
            "actions_json": [{
                "action_type": (
                    "onsite_conversion.messaging_conversation_started_7d"
                ),
                "value": "18",
            }],
        }],
        "breakdowns": [{
            "environment": "production",
            "breakdown_group": "demographics",
            "entity_level": "campaign",
            "entity_id": "campaign-1",
            "business_id": "business-1",
            "ad_account_id": "act_10",
            "dimension_key": "25-34|female",
            "currency": "USD",
            "spend": Decimal("0E-8"),
            "impressions": 0,
            "reach": None,
            "clicks": 1,
            "ctr": None,
            "cpc": Decimal("0E-8"),
            "cpm": None,
        }],
    }

    def get_run(run_id: str, owner_user_id: int) -> dict[str, Any] | None:
        assert run_id == "run-owner-7"
        return {
            "id": run_id,
            "owner_user_id": owner_user_id,
            "environment": "production",
            "snapshot_json": snapshot,
        } if owner_user_id == 7 else None

    monkeypatch.setitem(
        app.dependency_overrides,
        require_auth,
        lambda: {"id": 7, "role": "USER"},
    )
    monkeypatch.setattr(meta_hierarchy_repo, "get_extract_run", get_run)
    client = TestClient(app)

    tree = client.get(
        "/api/meta-hierarchy/tree?extract_run_id=run-owner-7"
    ).json()
    business = tree["businesses"][0]
    account = business["ad_accounts"][0]
    campaign = account["campaigns"][0]
    adset = campaign["adsets"][0]
    ad = adset["ads"][0]
    assert [
        business["business_id"],
        account["ad_account_id"],
        campaign["campaign_id"],
        adset["adset_id"],
        ad["ad_id"],
    ] == ["business-1", "act_10", "campaign-1", "adset-1", "ad-1"]

    overview = client.get(
        "/api/meta-hierarchy/analytics/performance"
        "?entity_level=campaign&extract_run_id=run-owner-7"
    )
    assert overview.status_code == 200
    assert overview.json()[0]["entity_id"] == "campaign-1"
    assert overview.json()[0]["spend"] == 2.86
    assert overview.json()[0]["messaging_conversations_started"] == 18

    breakdowns = client.get(
        "/api/meta-hierarchy/breakdowns"
        "?breakdown_group=demographics&extract_run_id=run-owner-7"
    )
    assert breakdowns.status_code == 200
    assert breakdowns.json()["rows"][0]["spend"] == "0"
    assert breakdowns.json()["rows"][0]["cpc"] == "0"
    breakdown_summary = client.get(
        "/api/meta-hierarchy/analytics/breakdowns"
        "?breakdown_group=demographics&extract_run_id=run-owner-7"
    )
    assert breakdown_summary.status_code == 200
    assert breakdown_summary.json()[0]["spend"] == "0"
    assert breakdown_summary.json()[0]["cpc"] == "0"

    app.dependency_overrides[require_auth] = lambda: {"id": 8, "role": "USER"}
    denied = client.get(
        "/api/meta-hierarchy/tree?extract_run_id=run-owner-7"
    )
    assert denied.status_code == 404


def test_extract_run_records_are_separate_and_labels_include_minute(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    inserts: list[tuple[str, dict[str, Any]]] = []
    updates: list[tuple[str, tuple[Any, ...]]] = []
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "insert_row",
        lambda table, row: inserts.append((table, dict(row))) or 1,
    )

    def query(sql: str, params: Any = None, *, fetch: bool = True) -> Any:
        if sql.lstrip().startswith("UPDATE"):
            updates.append((sql, tuple(params or ())))
            return 1
        return [{
            "id": inserts[0][1]["id"],
            "owner_user_id": 7,
            "environment": "production",
            "provider_id": None,
            "node_type": "ad_account",
            "target_id": "act_10",
            "status": "ok",
            "summary_counts_json": '{"ads":2}',
            "started_at": datetime(2026, 12, 23, 19, 43),
            "finished_at": datetime(2026, 12, 23, 19, 44),
        }]

    monkeypatch.setattr(meta_hierarchy_repo, "run_query", query)
    run_one = meta_hierarchy_repo.create_extract_run(
        7, "production", None, "ad_account", "act_10",
    )
    run_two = meta_hierarchy_repo.create_extract_run(
        7, "production", None, "ad_account", "act_10",
    )
    named_run = meta_hierarchy_repo.create_extract_run(
        7, "production", None, "campaign", "campaign-1", "Named Snapshot",
    )
    assert run_one != run_two
    assert named_run not in {run_one, run_two}
    assert len(inserts) == 3
    assert all(table == "meta_extract_runs" for table, _ in inserts)
    assert all(
        isinstance(row["started_at"], datetime)
        for _, row in inserts
    )
    assert inserts[-1][1]["label"] == "Named Snapshot"

    meta_hierarchy_repo.finish_extract_run(
        run_one, 7, "ok", {"ads": 2}, {"tree": {}},
    )
    assert updates[0][1][-2:] == (run_one, 7)
    labels = meta_hierarchy_repo.list_extract_runs(7)
    assert labels[0]["label"] == "2026-12-23 · 19:43 — Ad Account (ok)"


def test_decimal_zero_text_and_null_remain_distinct() -> None:
    assert hierarchy_router._decimal_text(Decimal("0E-8")) == "0"
    assert hierarchy_router._decimal_text("0E-8") == "0"
    assert hierarchy_router._decimal_text(Decimal(0)) == "0"
    assert hierarchy_router._decimal_text(None) is None


def test_snapshot_default_label_uses_entity_window_and_local_timestamp(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "list_campaigns",
        lambda environment, *, owner_user_id: [{
            "campaign_id": "campaign-1",
            "name": "produit-1",
        }] if environment == "production" and owner_user_id == 7 else [],
    )
    label = hierarchy_router._snapshot_label(
        "campaign", "campaign-1", "last_7d", "production", 7,
    )
    assert label.startswith("produit-1 · 7D · ")


def test_snapshot_comparison_keeps_exact_deltas_and_never_sums_reach() -> None:
    def insight(day: str, spend: str, reach: int, messages: str) -> dict[str, Any]:
        return {
            "entity_level": "campaign",
            "entity_id": "campaign-1",
            "ad_account_id": "act_10",
            "currency": "USD",
            "date_start": day,
            "date_stop": day,
            "spend": Decimal(spend),
            "impressions": 100,
            "clicks": 0,
            "reach": reach,
            "actions_json": [
                {
                    "action_type": (
                        "onsite_conversion.messaging_conversation_started_7d"
                    ),
                    "value": messages,
                },
                {"action_type": "purchase", "value": "0"},
            ],
        }

    compared = hierarchy_router._compare_snapshots(
        {
            "id": "base",
            "node_type": "campaign",
            "snapshot_json": {"insights": [
                insight("2026-12-01", "0.00008000", 5, "1"),
                insight("2026-12-02", "0.00008000", 6, "1"),
            ]},
        },
        {
            "id": "target",
            "node_type": "campaign",
            "snapshot_json": {"insights": [
                insight("2026-12-02", "0.00016000", 7, "2"),
            ]},
        },
    )
    assert compared["summary"]["base"]["spend"] == "0.00016"
    assert compared["summary"]["delta"]["spend"] == "0"
    assert compared["summary"]["delta"]["reach"] is None
    assert compared["summary"]["delta"]["messages"] == "0"
    assert compared["entities"][0]["base"]["reach"] is None
    assert compared["entities"][0]["target"]["cost_per_result"] == "0.00008"


def test_snapshot_rename_and_compare_routes_enforce_workspace_and_real_guards(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    renamed: list[tuple[str, int, str]] = []
    runs = {
        "copy-7": {
            "id": "copy-7",
            "owner_user_id": 7,
            "environment": "production",
            "is_local_copy": 1,
            "snapshot_json": {"insights": []},
        },
        "real-7": {
            "id": "real-7",
            "owner_user_id": 7,
            "environment": "production",
            "is_local_copy": 0,
            "snapshot_json": {"insights": []},
        },
    }

    def get_run(run_id: str, owner: int) -> dict[str, Any] | None:
        run = runs.get(run_id)
        return run if run and owner == 7 else None

    monkeypatch.setattr(meta_hierarchy_repo, "get_extract_run", get_run)
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "rename_extract_run",
        lambda run_id, owner, label: (
            renamed.append((run_id, owner, label))
            or {**runs[run_id], "label": label}
        ),
    )
    monkeypatch.setitem(
        app.dependency_overrides,
        require_auth,
        lambda: {"id": 7, "username": "buyer", "role": "USER"},
    )
    client = TestClient(app)
    response = client.patch(
        "/api/meta-hierarchy/extract-runs/copy-7",
        json={"label": "New local name"},
    )
    assert response.status_code == 200
    assert renamed == [("copy-7", 7, "New local name")]
    assert client.patch(
        "/api/meta-hierarchy/extract-runs/real-7",
        json={"label": "Protected real snapshot"},
    ).status_code == 403
    assert client.get(
        "/api/meta-hierarchy/extract-runs/compare"
        "?base_run_id=copy-7&target_run_id=real-7"
    ).status_code == 200

    app.dependency_overrides[require_auth] = lambda: {
        "id": 8, "username": "other", "role": "USER",
    }
    assert client.patch(
        "/api/meta-hierarchy/extract-runs/copy-7",
        json={"label": "Cross-workspace"},
    ).status_code == 404
    assert client.get(
        "/api/meta-hierarchy/extract-runs/compare"
        "?base_run_id=copy-7&target_run_id=real-7"
    ).status_code == 404


def test_snapshot_duplicate_copies_snapshot_json_without_mutating_source(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    original = {
        "tree": {"businesses": [{"business_id": "biz", "ad_accounts": []}]},
        "insights": [{"entity_level": "campaign", "spend": "0.00008000"}],
        "breakdowns": [{"breakdown_group": "hourly", "spend": "0"}],
    }

    class Cursor:
        def __init__(self) -> None:
            self.insert: tuple[Any, ...] | None = None

        def execute(self, sql: str, params: tuple[Any, ...]) -> None:
            if sql.lstrip().startswith("INSERT"):
                self.insert = params

        def fetchone(self) -> dict[str, Any]:
            return {
                "id": "run-real",
                "owner_user_id": 7,
                "environment": "production",
                "provider_id": None,
                "node_type": "business",
                "target_id": "biz",
                "status": "ok",
                "summary_counts_json": {},
                "snapshot_json": original,
                "started_at": datetime(2026, 12, 23, 12, 0),
                "finished_at": datetime(2026, 12, 23, 12, 1),
            }

    cursor = Cursor()
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "run_transaction",
        lambda operation: operation(cursor),
    )
    duplicate = meta_hierarchy_repo.duplicate_extract_run("run-real", 7)
    assert duplicate is not None
    assert duplicate["is_local_copy"] == 1
    assert duplicate["source_run_id"] == "run-real"
    assert cursor.insert is not None
    saved_snapshot = json.loads(cursor.insert[8])
    assert saved_snapshot == original
    assert original["insights"][0]["spend"] == "0.00008000"


def test_metrics_edit_keeps_decimal_precision_and_explicit_rate_override(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    snapshot = {
        "tree": {"businesses": [{
            "business_id": "biz",
            "ad_accounts": [{
                "ad_account_id": "act_1",
                "campaigns": [{
                    "campaign_id": "camp_1",
                    "raw_json": {"local_crud": True},
                    "adsets": [],
                }],
            }],
        }]},
        "insights": [{
            "entity_level": "campaign",
            "entity_id": "camp_1",
            "business_id": "biz",
            "ad_account_id": "act_1",
            "date_start": "2026-12-23",
            "date_stop": "2026-12-23",
            "currency": "USD",
            "spend": "4.00000000",
            "impressions": 100,
            "reach": 90,
            "clicks": 2,
            "ctr": "2",
            "cpc": "2",
            "cpm": "40",
            "actions_json": [],
        }],
        "breakdowns": [],
    }

    class Cursor:
        def __init__(self) -> None:
            self.updated_json = ""
            self.current_snapshot = snapshot

        def execute(self, sql: str, params: tuple[Any, ...]) -> None:
            if sql.lstrip().startswith("UPDATE"):
                self.updated_json = params[0]
                self.current_snapshot = json.loads(self.updated_json)

        def fetchone(self) -> dict[str, Any]:
            return {
                "environment": "production",
                "snapshot_json": self.current_snapshot,
                "is_local_copy": 1,
            }

    cursor = Cursor()
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "get_extract_run",
        lambda run_id, owner: {
            "id": run_id,
            "owner_user_id": owner,
            "is_local_copy": 1,
        } if owner == 7 else None,
    )
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "run_transaction",
        lambda operation: operation(cursor),
    )
    result = meta_hierarchy.update_snapshot_metrics(
        "campaign",
        "camp_1",
        7,
        {"id": 7, "role": "USER"},
        "run-copy",
        {
            "spend": Decimal("0"),
            "impressions": Decimal("0"),
            "reach": None,
            "clicks": Decimal("0"),
            "cpc": Decimal("0.00008"),
            "messaging_conversations": 0,
            "purchases": 0,
        },
    )
    saved = json.loads(cursor.updated_json)
    edited = saved["insights"][0]
    assert edited["spend"] == "0"
    assert edited["impressions"] == 0
    assert edited["reach"] is None
    assert edited["cpc"] == "0.00008"
    assert edited["actions_json"] == [
        {"action_type": "onsite_conversion.messaging_conversation_started_7d", "value": "0"},
        {"action_type": "purchase", "value": "0"},
    ]
    assert result["metrics"]["cpc"] == Decimal("0.00008")
    computed = meta_analytics.get_performance_breakdown(
        "production",
        "campaign",
        source_rows=saved["insights"],
    )
    assert computed[0]["spend"] == 0
    assert computed[0]["cpc"] == 0.00008

    for list_name in (
        "list_businesses", "list_ad_accounts", "list_campaigns",
        "list_adsets", "list_ads",
    ):
        monkeypatch.setattr(meta_hierarchy_repo, list_name, lambda *_args, **_kwargs: [])
    monkeypatch.setattr(
        meta_analytics,
        "_active_entity_keys",
        lambda *_args, **_kwargs: {("campaign", "camp_1")},
    )
    meta_hierarchy.update_snapshot_metrics(
        "campaign",
        "camp_1",
        7,
        {"id": 7, "role": "USER"},
        "run-copy",
        {
            "spend": Decimal("8"),
            "impressions": Decimal("0"),
            "clicks": Decimal("0"),
            "messaging_conversations": 0,
            "purchases": 0,
        },
    )
    diagnostics = meta_analytics.diagnose_hierarchy_data(
        "production",
        7,
        source_rows=cursor.current_snapshot["insights"],
    )
    assert diagnostics["alert_count"] == 1
    assert diagnostics["alerts"][0]["type"] == "zero_conversion_spend"


def test_snapshot_writes_are_owner_scoped_for_duplicate_and_metrics(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    run = {
        "id": "run-owner-7",
        "owner_user_id": 7,
        "environment": "production",
        "is_local_copy": 1,
        "source_run_id": "run-real",
    }
    duplicated: list[int] = []
    patched: list[int] = []
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "get_extract_run",
        lambda run_id, owner: {**run, "id": run_id} if owner == 7 else None,
    )
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "list_extract_runs",
        lambda _owner: [{"id": run["id"], "label": "Snapshot"}],
    )
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "duplicate_extract_run",
        lambda run_id, owner: (
            duplicated.append(owner)
            or {**run, "id": "run-copy", "source_run_id": run_id}
        ),
    )
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "update_extract_run_metrics",
        lambda _run_id, owner, level, entity_id, metrics: (
            patched.append(owner)
            or {"entity_level": level, "entity_id": entity_id, "metrics": metrics}
        ),
    )
    monkeypatch.setitem(
        app.dependency_overrides,
        require_auth,
        lambda: {"id": 7, "username": "buyer", "role": "USER"},
    )
    client = TestClient(app)
    assert client.post(
        "/api/meta-hierarchy/extract-runs/run-owner-7/duplicate"
    ).status_code == 201
    assert client.patch(
        "/api/meta-hierarchy/metrics/campaign/camp_1",
        json={"extract_run_id": "run-owner-7", "spend": "0.00008"},
    ).status_code == 200
    assert duplicated == [7]
    assert patched == [7]

    app.dependency_overrides[require_auth] = lambda: {
        "id": 8, "username": "other", "role": "USER",
    }
    assert client.post(
        "/api/meta-hierarchy/extract-runs/run-owner-7/duplicate"
    ).status_code == 404
    assert client.patch(
        "/api/meta-hierarchy/metrics/campaign/camp_1",
        json={"extract_run_id": "run-owner-7", "spend": "1"},
    ).status_code == 404


def test_real_snapshot_delete_requires_bibich_admin_guard(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    deleted: list[tuple[int, bool]] = []
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "get_extract_run",
        lambda run_id, owner: {
            "id": run_id,
            "owner_user_id": owner,
            "is_local_copy": 0,
        } if owner == 7 else None,
    )
    monkeypatch.setattr(
        meta_hierarchy_repo,
        "delete_extract_run",
        lambda run_id, owner, *, allow_real_snapshot=False: (
            deleted.append((owner, allow_real_snapshot)) or True
        ),
    )
    monkeypatch.setitem(
        app.dependency_overrides,
        require_auth,
        lambda: {"id": 7, "username": "buyer", "role": "USER"},
    )
    client = TestClient(app)
    denied = client.delete("/api/meta-hierarchy/extract-runs/real-run")
    assert denied.status_code == 403
    assert deleted == []

    app.dependency_overrides[require_auth] = lambda: {
        "id": 99, "username": "bibich", "role": "ADMIN",
    }
    allowed = client.delete(
        "/api/meta-hierarchy/extract-runs/real-run"
        "?owner_user_id=7&allow_real_snapshot=true"
    )
    assert allowed.status_code == 200
    assert deleted == [(7, True)]
