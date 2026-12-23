"""Tests for Meta hierarchy parsing, persistence, summaries, and API routes."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from backend.main import app
from backend.routers import meta_hierarchy as hierarchy_router
from backend.services import meta_demo_seeder, meta_hierarchy, meta_tree_extractor
from backend.services.auth import require_auth
from database import meta_hierarchy_repo
from database.schema import TABLES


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
