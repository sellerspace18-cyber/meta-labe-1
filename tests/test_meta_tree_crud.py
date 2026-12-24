import json
import re
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient

from backend.main import app
from backend.routers import meta_hierarchy as hierarchy_router
from backend.services.auth import require_auth
from backend.services import meta_hierarchy_sync, meta_tree_extractor
from database import meta_hierarchy_repo


class MemoryCursor:
    def __init__(self, tables: dict[str, list[dict[str, Any]]]) -> None:
        self.tables = tables
        self.rows: list[dict[str, Any]] = []
        self.rowcount = 0

    def execute(self, query: str, parameters: tuple[Any, ...]) -> None:
        normalized = " ".join(query.split())
        if normalized.startswith("SELECT * FROM"):
            table = re.search(r"FROM `([a-z_]+)`", normalized).group(1)
            conditions = re.findall(r"`([a-z_]+)` = %s", normalized)
            matches = [
                row for row in self.tables.setdefault(table, [])
                if all(
                    str(row.get(column)) == str(value)
                    if column == "id"
                    else row.get(column) == value
                    for column, value in zip(conditions, parameters)
                )
            ]
            self.rows = [dict(row) for row in matches]
            self.rowcount = len(self.rows)
            return
        if normalized.startswith("INSERT INTO"):
            match = re.search(
                r"INSERT INTO `([a-z_]+)` \((.*?)\) VALUES",
                normalized,
            )
            table = match.group(1)
            columns = re.findall(r"`([a-z_]+)`", match.group(2))
            row = dict(zip(columns, parameters))
            if isinstance(row.get("raw_json"), str):
                row["raw_json"] = json.loads(row["raw_json"])
            self.tables.setdefault(table, []).append(row)
            self.rowcount = 1
            return
        if normalized.startswith("UPDATE"):
            match = re.search(r"UPDATE `([a-z_]+)` SET (.*?) WHERE", normalized)
            table = match.group(1)
            changed_columns = re.findall(r"`([a-z_]+)` = %s", match.group(2))
            where_columns = re.findall(r"`([a-z_]+)` = %s", normalized.split(" WHERE ", 1)[1])
            changed_values = parameters[:len(changed_columns)]
            where_values = parameters[len(changed_columns):]
            matches = [
                row for row in self.tables.setdefault(table, [])
                if all(row.get(column) == value for column, value in zip(where_columns, where_values))
            ]
            for row in matches:
                row.update(zip(changed_columns, changed_values))
            self.rows = [dict(row) for row in matches]
            self.rowcount = len(matches)
            return
        if normalized.startswith("DELETE FROM"):
            if normalized.startswith(
                "DELETE FROM `meta_extracted_nodes`"
            ):
                match = re.search(
                    r"DELETE FROM `meta_extracted_nodes` "
                    r"WHERE `owner_user_id` = %s AND `environment` = %s "
                    r"AND `node_type` = %s AND `node_id` IN",
                    normalized,
                )
                if match:
                    owner_id, environment, node_type, *ids = parameters
                    before = self.tables.setdefault("meta_extracted_nodes", [])
                    remaining = [
                        row for row in before
                        if not (
                            row.get("owner_user_id") == owner_id
                            and row.get("environment") == environment
                            and row.get("node_type") == node_type
                            and str(row.get("node_id")) in {str(item) for item in ids}
                        )
                    ]
                    self.rowcount = len(before) - len(remaining)
                    self.tables["meta_extracted_nodes"] = remaining
                    return
            match = re.search(
                r"DELETE FROM `([a-z_]+)` WHERE `owner_user_id` = %s "
                r"AND `environment` = %s AND `([a-z_]+)` IN",
                normalized,
            )
            table, id_field = match.groups()
            owner_id, environment, *ids = parameters
            before = self.tables.setdefault(table, [])
            remaining = [
                row for row in before
                if not (
                    row.get("owner_user_id") == owner_id
                    and row.get("environment") == environment
                    and row.get(id_field) in ids
                )
            ]
            self.rowcount = len(before) - len(remaining)
            self.tables[table] = remaining
            return
        raise AssertionError(f"Unexpected test SQL: {normalized}")

    def fetchone(self) -> dict[str, Any] | None:
        return dict(self.rows[0]) if self.rows else None

    def fetchall(self) -> list[dict[str, Any]]:
        return [dict(row) for row in self.rows]


class MemoryMetaHierarchy:
    def __init__(self) -> None:
        self.tables: dict[str, list[dict[str, Any]]] = {}

    def transaction(self, operation):
        return operation(MemoryCursor(self.tables))

    def fetch_all(
        self,
        table: str,
        filters: dict[str, Any],
        order_by: str | None = None,
    ) -> list[dict[str, Any]]:
        return [
            dict(row) for row in self.tables.setdefault(table, [])
            if all(row.get(column) == value for column, value in filters.items())
        ]


@pytest.fixture
def memory_hierarchy(monkeypatch: pytest.MonkeyPatch) -> MemoryMetaHierarchy:
    memory = MemoryMetaHierarchy()
    monkeypatch.setattr(meta_hierarchy_repo, "run_transaction", memory.transaction)
    monkeypatch.setattr(meta_hierarchy_repo, "fetch_all", memory.fetch_all)
    return memory


def _client_as(monkeypatch: pytest.MonkeyPatch, user: dict[str, Any]) -> TestClient:
    monkeypatch.setitem(app.dependency_overrides, require_auth, lambda: user)
    return TestClient(app)


def test_local_campaign_crud_clone_cascade_and_exact_decimal_values(
    monkeypatch: pytest.MonkeyPatch,
    memory_hierarchy: MemoryMetaHierarchy,
) -> None:
    calls: list[str] = []
    monkeypatch.setattr(
        meta_tree_extractor,
        "extract_meta_node",
        lambda *args, **kwargs: calls.append("extract"),
    )
    monkeypatch.setattr(
        meta_hierarchy_sync,
        "sync_meta_hierarchy",
        lambda *args, **kwargs: calls.append("sync"),
    )
    client = _client_as(
        monkeypatch,
        {"id": 31, "username": "workspace-owner", "role": "USER", "is_active": True},
    )

    business_response = client.post(
        "/api/meta-hierarchy/nodes/business",
        json={"environment": "demo", "name": "Local business"},
    )
    assert business_response.status_code == 201
    business = business_response.json()["node"]
    assert business["business_id"].startswith("local_business_")

    account_response = client.post(
        "/api/meta-hierarchy/nodes/ad_account",
        json={
            "environment": "demo",
            "name": "Local account",
            "parent_id": business["business_id"],
            "currency": "usd",
        },
    )
    assert account_response.status_code == 201
    account = account_response.json()["node"]
    assert account["currency"] == "USD"

    campaign_response = client.post(
        "/api/meta-hierarchy/nodes/campaign",
        json={
            "environment": "demo",
            "name": "Local campaign",
            "parent_id": account["ad_account_id"],
            "status": "ACTIVE",
            "daily_budget": "0.00000001",
            "lifetime_budget": "0",
        },
    )
    assert campaign_response.status_code == 201
    campaign = campaign_response.json()["node"]
    campaign_id = campaign["campaign_id"]
    assert campaign["daily_budget"] == "0.00000001"
    assert campaign["lifetime_budget"] == "0"

    adset_response = client.post(
        "/api/meta-hierarchy/nodes/adset",
        json={
            "environment": "demo",
            "name": "Local ad set",
            "parent_id": campaign_id,
            "daily_budget": None,
        },
    )
    assert adset_response.status_code == 201
    adset = adset_response.json()["node"]
    ad_response = client.post(
        "/api/meta-hierarchy/nodes/ad",
        json={
            "environment": "demo",
            "name": "Local ad",
            "parent_id": adset["adset_id"],
        },
    )
    assert ad_response.status_code == 201

    edited = client.patch(
        f"/api/meta-hierarchy/nodes/campaign/{campaign_id}?environment=demo",
        json={
            "name": "Edited campaign",
            "daily_budget": "12.12345678",
            "lifetime_budget": None,
        },
    )
    assert edited.status_code == 200
    assert edited.json()["node"]["name"] == "Edited campaign"
    assert edited.json()["node"]["daily_budget"] == "12.12345678"
    assert edited.json()["node"]["lifetime_budget"] is None

    no_children = client.post(
        f"/api/meta-hierarchy/nodes/campaign/{campaign_id}/duplicate?environment=demo",
        json={"include_children": False},
    )
    assert no_children.status_code == 200
    assert no_children.json()["node"]["name"] == "Edited campaign (Copy)"
    assert no_children.json()["node"]["status"] == "PAUSED"
    assert no_children.json()["created_counts"] == {
        "business": 0,
        "ad_account": 0,
        "campaign": 1,
        "adset": 0,
        "ad": 0,
    }

    with_children = client.post(
        f"/api/meta-hierarchy/nodes/campaign/{campaign_id}/duplicate?environment=demo",
        json={},
    )
    assert with_children.status_code == 200
    assert with_children.json()["created_counts"] == {
        "business": 0,
        "ad_account": 0,
        "campaign": 1,
        "adset": 1,
        "ad": 1,
    }
    cloned_campaign_id = with_children.json()["node"]["campaign_id"]
    cloned_campaign_rows = memory_hierarchy.tables["meta_campaigns"]
    cloned_campaign = next(
        row for row in cloned_campaign_rows
        if row["campaign_id"] == cloned_campaign_id
    )
    assert cloned_campaign["daily_budget"] == Decimal("12.12345678")
    assert cloned_campaign["lifetime_budget"] is None

    deleted = client.delete(
        f"/api/meta-hierarchy/nodes/campaign/{campaign_id}?environment=demo",
    )
    assert deleted.status_code == 200
    assert deleted.json()["deleted_counts"] == {
        "business": 0,
        "ad_account": 0,
        "campaign": 1,
        "adset": 1,
        "ad": 1,
    }
    assert calls == []


@pytest.mark.parametrize(
    ("node_type", "external_id_field"),
    [
        ("business", "business_id"),
        ("ad_account", "ad_account_id"),
        ("campaign", "campaign_id"),
        ("adset", "adset_id"),
        ("ad", "ad_id"),
    ],
)
def test_local_delete_accepts_external_id_for_each_node_type(
    monkeypatch: pytest.MonkeyPatch,
    memory_hierarchy: MemoryMetaHierarchy,
    node_type: str,
    external_id_field: str,
) -> None:
    monkeypatch.setattr(
        meta_tree_extractor,
        "extract_meta_node",
        lambda *args, **kwargs: pytest.fail("delete must not call Meta Graph"),
    )
    monkeypatch.setattr(
        meta_hierarchy_sync,
        "sync_meta_hierarchy",
        lambda *args, **kwargs: pytest.fail("delete must not call Meta sync"),
    )
    client = _client_as(
        monkeypatch,
        {"id": 31, "username": "workspace-owner", "role": "USER", "is_active": True},
    )

    business = meta_hierarchy_repo.create_local_node(
        "business", "demo", 31, None, {"name": f"{node_type} business"}
    )
    account = meta_hierarchy_repo.create_local_node(
        "ad_account",
        "demo",
        31,
        business["business_id"],
        {"name": f"{node_type} account", "currency": "USD"},
    )
    campaign = meta_hierarchy_repo.create_local_node(
        "campaign",
        "demo",
        31,
        account["ad_account_id"],
        {"name": f"{node_type} campaign", "status": "ACTIVE"},
    )
    adset = meta_hierarchy_repo.create_local_node(
        "adset",
        "demo",
        31,
        campaign["campaign_id"],
        {"name": f"{node_type} adset", "status": "ACTIVE"},
    )
    ad = meta_hierarchy_repo.create_local_node(
        "ad",
        "demo",
        31,
        adset["adset_id"],
        {"name": f"{node_type} ad", "status": "ACTIVE"},
    )
    records = {
        "business": business,
        "ad_account": account,
        "campaign": campaign,
        "adset": adset,
        "ad": ad,
    }
    target = records[node_type]
    external_id = str(target[external_id_field])

    response = client.delete(
        f"/api/meta-hierarchy/nodes/{node_type}/{external_id}?environment=demo"
    )

    assert response.status_code == 200
    assert response.json()["storage"] == "local_mysql"
    assert response.json()["deleted_counts"][node_type] == 1


def test_delete_extracted_only_campaign_without_children(
    monkeypatch: pytest.MonkeyPatch,
    memory_hierarchy: MemoryMetaHierarchy,
) -> None:
    memory_hierarchy.tables["meta_extracted_nodes"] = [{
        "id": 101,
        "owner_user_id": 31,
        "environment": "demo",
        "node_type": "campaign",
        "node_id": "1487309543288744",
        "provider_id": 7,
        "raw_json": {
            "id": "1487309543288744",
            "campaign_id": "1487309543288744",
            "name": "BIBICHproduits",
            "status": "ACTIVE",
            "ad_account_id": "act_123",
            "business_id": "999",
        },
        "synced_at": "2026-01-01T00:00:00",
    }]
    client = _client_as(
        monkeypatch,
        {"id": 31, "username": "workspace-owner", "role": "USER", "is_active": True},
    )

    response = client.delete(
        "/api/meta-hierarchy/nodes/campaign/1487309543288744?environment=demo"
    )

    assert response.status_code == 200
    assert response.json()["deleted_counts"] == {
        "business": 0,
        "ad_account": 0,
        "campaign": 1,
        "adset": 0,
        "ad": 0,
    }
    assert memory_hierarchy.tables["meta_extracted_nodes"] == []


def test_delete_extracted_only_campaign_cascades_children(
    monkeypatch: pytest.MonkeyPatch,
    memory_hierarchy: MemoryMetaHierarchy,
) -> None:
    memory_hierarchy.tables["meta_extracted_nodes"] = [
        {
            "id": 101,
            "owner_user_id": 31,
            "environment": "demo",
            "node_type": "campaign",
            "node_id": "campaign-1",
            "raw_json": {
                "id": "campaign-1",
                "campaign_id": "campaign-1",
                "name": "Campaign",
                "ad_account_id": "account-1",
                "business_id": "business-1",
            },
        },
        {
            "id": 102,
            "owner_user_id": 31,
            "environment": "demo",
            "node_type": "adset",
            "node_id": "adset-1",
            "raw_json": {
                "id": "adset-1",
                "adset_id": "adset-1",
                "name": "Adset",
                "campaign_id": "campaign-1",
                "ad_account_id": "account-1",
                "business_id": "business-1",
            },
        },
        {
            "id": 103,
            "owner_user_id": 31,
            "environment": "demo",
            "node_type": "ad",
            "node_id": "ad-1",
            "raw_json": {
                "id": "ad-1",
                "ad_id": "ad-1",
                "name": "Ad",
                "adset_id": "adset-1",
                "campaign_id": "campaign-1",
                "ad_account_id": "account-1",
                "business_id": "business-1",
            },
        },
    ]
    client = _client_as(
        monkeypatch,
        {"id": 31, "username": "workspace-owner", "role": "USER", "is_active": True},
    )

    response = client.delete(
        "/api/meta-hierarchy/nodes/campaign/campaign-1?environment=demo"
    )

    assert response.status_code == 200
    assert response.json()["deleted_counts"] == {
        "business": 0,
        "ad_account": 0,
        "campaign": 1,
        "adset": 1,
        "ad": 1,
    }
    assert memory_hierarchy.tables["meta_extracted_nodes"] == []


def test_delete_extracted_only_enforces_owner_user_id(
    monkeypatch: pytest.MonkeyPatch,
    memory_hierarchy: MemoryMetaHierarchy,
) -> None:
    memory_hierarchy.tables["meta_extracted_nodes"] = [{
        "id": 201,
        "owner_user_id": 42,
        "environment": "demo",
        "node_type": "business",
        "node_id": "foreign-business",
        "raw_json": {"id": "foreign-business", "name": "Foreign"},
    }]
    client = _client_as(
        monkeypatch,
        {"id": 31, "username": "workspace-owner", "role": "USER", "is_active": True},
    )

    response = client.delete(
        "/api/meta-hierarchy/nodes/business/foreign-business?environment=demo"
    )

    assert response.status_code == 403
    assert len(memory_hierarchy.tables["meta_extracted_nodes"]) == 1


def test_local_delete_accepts_internal_id_and_adaccount_alias(
    monkeypatch: pytest.MonkeyPatch,
    memory_hierarchy: MemoryMetaHierarchy,
) -> None:
    client = _client_as(
        monkeypatch,
        {"id": 31, "username": "workspace-owner", "role": "USER", "is_active": True},
    )
    business = meta_hierarchy_repo.create_local_node(
        "business", "demo", 31, None, {"name": "Internal ID business"}
    )
    account = meta_hierarchy_repo.create_local_node(
        "ad_account",
        "demo",
        31,
        business["business_id"],
        {"name": "Internal ID account", "currency": "USD"},
    )
    account_row = next(
        row for row in memory_hierarchy.tables["meta_ad_accounts"]
        if row["ad_account_id"] == account["ad_account_id"]
    )
    account_row["id"] = 123456

    response = client.delete(
        "/api/meta-hierarchy/nodes/adaccount/123456?environment=demo"
    )

    assert response.status_code == 200
    assert response.json()["deleted_counts"]["ad_account"] == 1


def test_local_crud_rejects_other_workspace_nodes(
    monkeypatch: pytest.MonkeyPatch,
    memory_hierarchy: MemoryMetaHierarchy,
) -> None:
    foreign_business = meta_hierarchy_repo.create_local_node(
        "business",
        "demo",
        42,
        None,
        {"name": "Other user's business"},
    )
    foreign_id = foreign_business["business_id"]
    client = _client_as(
        monkeypatch,
        {"id": 31, "username": "workspace-owner", "role": "USER", "is_active": True},
    )

    edited = client.patch(
        f"/api/meta-hierarchy/nodes/business/{foreign_id}?environment=demo",
        json={"name": "Attempted edit"},
    )
    duplicated = client.post(
        f"/api/meta-hierarchy/nodes/business/{foreign_id}/duplicate?environment=demo",
        json={"include_children": True},
    )
    deleted = client.delete(
        f"/api/meta-hierarchy/nodes/business/{foreign_id}?environment=demo",
    )

    assert [edited.status_code, duplicated.status_code, deleted.status_code] == [
        403,
        403,
        403,
    ]
    assert next(
        row for row in memory_hierarchy.tables["meta_businesses"]
        if row["business_id"] == foreign_id
    )["name"] == "Other user's business"


def test_local_crud_rejects_unscoped_workspace_override(
    monkeypatch: pytest.MonkeyPatch,
    memory_hierarchy: MemoryMetaHierarchy,
) -> None:
    client = _client_as(
        monkeypatch,
        {"id": 31, "username": "workspace-owner", "role": "USER", "is_active": True},
    )
    created = meta_hierarchy_repo.create_local_node(
        "business",
        "demo",
        42,
        None,
        {"name": "Foreign workspace"},
    )
    response = client.delete(
        f"/api/meta-hierarchy/nodes/business/{created['business_id']}"
        "?environment=demo&owner_user_id=42",
    )
    assert response.status_code == 403
