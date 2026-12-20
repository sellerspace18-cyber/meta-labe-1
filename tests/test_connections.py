"""Focused tests for encrypted Meta connections, verification, and event logging."""

import re
from datetime import datetime, timezone
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from backend.main import app
from backend.routers import connections as connections_router
from backend.services import connections as connections_service
from database import connections_repo, crypto
from providers.meta.client import MetaAPIError


def _connection_row(**overrides: object) -> dict[str, object]:
    return {
        "id": 7,
        "token_name": "Production Token",
        "business_name": "Example Business",
        "account_id": "act_123",
        "account_type": "PRODUCTION",
        "app_id": "app-1",
        "api_version": "v21.0",
        "page_id": "page-1",
        "access_token_encrypted": "encrypted-token",
        "app_secret_encrypted": "encrypted-secret",
        "token_last4": "cret",
        "permissions_json": [],
        "token_expires_at": None,
        "status": "PAUSED",
        "rate_limit_per_hour": 30,
        "enabled": True,
        "last_verified_at": None,
        "created_at": datetime.now(timezone.utc).replace(tzinfo=None),
        "updated_at": datetime.now(timezone.utc).replace(tzinfo=None),
        **overrides,
    }


def _configure_encryption(monkeypatch) -> None:
    monkeypatch.setattr(crypto.config, "reload_config", lambda: None)
    monkeypatch.setattr(crypto.config, "APP_ENCRYPTION_KEY", "synthetic-app-encryption-key")
    monkeypatch.setattr(crypto.config, "MYSQL_PASSWORD", "synthetic-db-password")


def test_meta_runtime_credentials_require_provider_registry_token(monkeypatch) -> None:
    monkeypatch.setenv("META_ADS_TOKEN", "synthetic-env-meta-token")
    monkeypatch.setattr(
        connections_service,
        "get_provider_runtime_config",
        lambda _slug: None,
    )

    with pytest.raises(MetaAPIError, match="configured in MySQL"):
        connections_service.resolve_meta_credentials("act_123")

    monkeypatch.setattr(
        connections_service,
        "get_provider_runtime_config",
        lambda _slug: {"enabled": True, "variables": {}},
    )
    with pytest.raises(MetaAPIError, match="active ads access token"):
        connections_service.resolve_meta_credentials("act_123")


def test_sandbox_runtime_never_uses_environment_token(monkeypatch) -> None:
    monkeypatch.setenv("META_SANDBOX_ADS_TOKEN", "synthetic-env-sandbox-token")
    monkeypatch.setattr(
        connections_service,
        "get_provider_runtime_config",
        lambda _slug: None,
    )

    assert connections_service.resolve_sandbox_provider_options() is None
    assert connections_service.sandbox_token_configured() is False


def test_secret_encryption_and_password_fallback(monkeypatch) -> None:
    _configure_encryption(monkeypatch)
    encrypted = crypto.encrypt_secret("synthetic-token-value")
    assert encrypted != "synthetic-token-value"
    assert crypto.decrypt_secret(encrypted) == "synthetic-token-value"

    monkeypatch.setattr(crypto.config, "APP_ENCRYPTION_KEY", "")
    fallback_encrypted = crypto.encrypt_secret("synthetic-app-secret")
    assert crypto.decrypt_secret(fallback_encrypted) == "synthetic-app-secret"


def test_create_connection_encrypts_and_masks_credentials(monkeypatch) -> None:
    _configure_encryption(monkeypatch)
    stored: dict[str, object] = {}
    timestamp = datetime.now(timezone.utc).replace(tzinfo=None)

    def fake_fetch_all(_table, filters=None, *_args, **_kwargs):
        if filters and filters.get("account_id") == stored.get("account_id"):
            return [{
                **stored,
                "id": 12,
                "status": "PAUSED",
                "permissions_json": None,
                "created_at": timestamp,
                "updated_at": timestamp,
            }]
        return []

    monkeypatch.setattr(connections_repo, "insert_row", lambda _table, values: stored.update(values))
    monkeypatch.setattr(connections_repo, "fetch_all", fake_fetch_all)

    result = connections_repo.create_connection({
        "business_name": "Example",
        "account_id": "act_123",
        "account_type": "PRODUCTION",
        "access_token": "synthetic-token-1234",
        "app_secret": "synthetic-secret-5678",
    })

    assert stored["access_token_encrypted"] != "synthetic-token-1234"
    assert stored["app_secret_encrypted"] != "synthetic-secret-5678"
    assert result["token_last4"] == "1234"
    assert result["has_token"] is True
    assert result["has_app_secret"] is True
    assert "access_token_encrypted" not in result
    assert "app_secret_encrypted" not in result
    assert "synthetic-token-1234" not in repr(result)
    assert "synthetic-secret-5678" not in repr(result)


def test_connection_update_rotates_token_without_returning_it(monkeypatch) -> None:
    _configure_encryption(monkeypatch)
    row = _connection_row()
    monkeypatch.setattr(
        connections_repo,
        "fetch_all",
        lambda _table, filters=None, *_args, **_kwargs: (
            [dict(row)] if filters and filters.get("id") == row["id"] else []
        ),
    )

    class Cursor:
        def execute(self, sql, params=()):
            if sql.startswith("UPDATE meta_connections SET"):
                columns = re.findall(r"`([^`]+)` = %s", sql.split("WHERE", maxsplit=1)[0])
                row.update(dict(zip(columns, params)))

        def fetchone(self):
            return dict(row)

    cursor = Cursor()
    monkeypatch.setattr(connections_repo, "run_transaction", lambda operation: operation(cursor))
    result = connections_repo.update_connection(7, {"access_token": "rotated-token-4321"})

    assert result is not None
    assert row["access_token_encrypted"] != "rotated-token-4321"
    assert result["token_last4"] == "4321"
    assert result["has_token"] is True
    assert result["status"] == "PAUSED"
    assert "access_token_encrypted" not in result
    assert "rotated-token-4321" not in repr(result)


def test_meta_update_archives_previous_encrypted_state(monkeypatch) -> None:
    row = _connection_row()
    statements = []

    class Cursor:
        def execute(self, sql, params=()):
            statements.append((" ".join(sql.split()), params))

        def fetchone(self):
            return dict(row)

    cursor = Cursor()
    monkeypatch.setattr(connections_repo, "run_transaction", lambda operation: operation(cursor))

    connections_repo.update_connection(
        7,
        {"token_name": "Rotated Token"},
        change_reason="Scheduled rotation",
        changed_by="test-user",
    )

    archive_sql, archive_params = statements[1]
    assert "INSERT INTO meta_connection_history" in archive_sql
    assert archive_params[0] == 7
    assert archive_params[7] == "encrypted-token"
    assert archive_params[11:14] == ("Scheduled rotation", None, "test-user")


def test_meta_env_import_creates_named_connections_idempotently(monkeypatch) -> None:
    monkeypatch.setattr(connections_repo.config, "reload_config", lambda: None)
    monkeypatch.setenv("META_ACCESS_TOKEN", "synthetic-prod-token")
    monkeypatch.setenv("META_SANDBOX_ADS_TOKEN", "synthetic-sandbox-token")
    monkeypatch.setenv("META_AD_ACCOUNT_ID", "act_123")
    monkeypatch.setenv("META_APP_ID", "app-123")
    monkeypatch.setenv("META_APP_SECRET", "synthetic-app-secret")
    monkeypatch.setenv("META_API_VERSION", "v22.0")
    monkeypatch.setenv("META_PAGE_ID", "page-123")
    monkeypatch.delenv("META_SANDBOX_AD_ACCOUNT_ID", raising=False)
    monkeypatch.delenv("META_SANDBOX_PAGE_ID", raising=False)
    created = []
    monkeypatch.setattr(
        connections_repo,
        "fetch_all",
        lambda *_args, **_kwargs: [],
    )
    monkeypatch.setattr(
        connections_repo,
        "create_connection",
        lambda values: created.append(dict(values)) or {"token_name": values["token_name"]},
    )

    imported = connections_repo.import_env_meta_connections()

    assert [row["token_name"] for row in imported] == [
        "Primary Production Token",
        "Sandbox Ads Token",
    ]
    assert [row["account_type"] for row in created] == ["PRODUCTION", "SANDBOX"]
    assert all(row["api_version"] == "v22.0" for row in created)
    assert created[1]["page_id"] == "page-123"


def test_meta_env_imports_sandbox_token_without_account_id(monkeypatch) -> None:
    monkeypatch.setattr(connections_repo.config, "reload_config", lambda: None)
    monkeypatch.setenv("META_SANDBOX_ADS_TOKEN", "synthetic-sandbox-token")
    monkeypatch.setenv("META_APP_ID", "app-123")
    monkeypatch.setenv("META_APP_SECRET", "synthetic-app-secret")
    monkeypatch.delenv("META_ACCESS_TOKEN", raising=False)
    monkeypatch.delenv("META_SANDBOX_AD_ACCOUNT_ID", raising=False)
    monkeypatch.delenv("META_SANDBOX_ADS_ACCOUNT_ID", raising=False)
    monkeypatch.delenv("META_AD_ACCOUNT_ID", raising=False)
    created = []
    monkeypatch.setattr(connections_repo, "fetch_all", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(
        connections_repo,
        "create_connection",
        lambda values: created.append(dict(values)) or {"token_name": values["token_name"]},
    )

    imported = connections_repo.import_env_meta_connections()

    assert [row["token_name"] for row in imported] == ["Sandbox Ads Token"]
    assert created == [{
        "token_name": "Sandbox Ads Token",
        "business_name": "Sandbox Ads Token",
        "account_id": "",
        "account_type": "SANDBOX",
        "app_id": "app-123",
        "api_version": "v21.0",
        "page_id": "",
        "access_token": "synthetic-sandbox-token",
        "app_secret": "synthetic-app-secret",
        "enabled": True,
        "rate_limit_per_hour": 30,
    }]


def test_meta_env_import_uses_first_enabled_account_for_production(monkeypatch) -> None:
    monkeypatch.setattr(connections_repo.config, "reload_config", lambda: None)
    monkeypatch.setenv("META_ACCESS_TOKEN", "synthetic-prod-token")
    monkeypatch.delenv("META_AD_ACCOUNT_ID", raising=False)
    monkeypatch.delenv("META_SANDBOX_ADS_TOKEN", raising=False)
    created = []

    def fake_fetch_all(table, filters=None, order_by=None, limit=None):
        if table == "accounts":
            assert filters == {"enabled": True}
            assert order_by == "name ASC, account_id ASC"
            assert limit == 1
            return [{"account_id": "act_enabled"}]
        return []

    monkeypatch.setattr(connections_repo, "fetch_all", fake_fetch_all)
    monkeypatch.setattr(
        connections_repo,
        "create_connection",
        lambda values: created.append(dict(values)) or {"token_name": values["token_name"]},
    )

    imported = connections_repo.import_env_meta_connections()

    assert [row["token_name"] for row in imported] == ["Primary Production Token"]
    assert created[0]["account_id"] == "act_enabled"


def test_meta_env_import_preserves_manual_connection_controls(monkeypatch) -> None:
    monkeypatch.setattr(connections_repo.config, "reload_config", lambda: None)
    monkeypatch.setenv("META_ACCESS_TOKEN", "synthetic-prod-token")
    monkeypatch.setenv("META_AD_ACCOUNT_ID", "act_123")
    monkeypatch.setenv("META_APP_ID", "app-123")
    monkeypatch.setenv("META_APP_SECRET", "synthetic-app-secret")
    monkeypatch.setenv("META_API_VERSION", "v22.0")
    monkeypatch.setenv("META_PAGE_ID", "page-123")
    monkeypatch.delenv("META_SANDBOX_ADS_TOKEN", raising=False)
    row = _connection_row(
        token_name="Primary Production Token",
        business_name="Primary Production Token",
        app_id="app-123",
        api_version="v22.0",
        page_id="page-123",
        enabled=False,
    )
    updated = Mock()
    monkeypatch.setattr(connections_repo, "fetch_all", lambda *_args, **_kwargs: [row])
    monkeypatch.setattr(connections_repo, "get_access_token", lambda _id: "synthetic-prod-token")
    monkeypatch.setattr(connections_repo, "decrypt_secret", lambda _value: "synthetic-app-secret")
    monkeypatch.setattr(connections_repo, "update_connection", updated)

    imported = connections_repo.import_env_meta_connections()

    assert len(imported) == 1
    assert imported[0]["enabled"] is False
    updated.assert_not_called()


def test_connection_crud_routes_return_masked_metadata(monkeypatch) -> None:
    row = {
        key: value
        for key, value in _connection_row().items()
        if key not in {"access_token_encrypted", "app_secret_encrypted"}
    }
    row.update({"has_token": True, "has_app_secret": True})
    current = dict(row)
    owner_ids: list[int] = []
    monkeypatch.setattr(
        connections_router,
        "list_connections",
        lambda owner_user_id: (owner_ids.append(owner_user_id), [dict(current)])[1],
    )
    monkeypatch.setattr(
        connections_router,
        "create_connection",
        lambda _values, owner_user_id: (
            owner_ids.append(owner_user_id),
            dict(current),
        )[1],
    )
    monkeypatch.setattr(
        connections_router,
        "update_connection",
        lambda _id, values, owner_user_id: (
            owner_ids.append(owner_user_id),
            current.update(values),
            dict(current),
        )[-1],
    )
    monkeypatch.setattr(
        connections_router,
        "delete_connection",
        lambda _id, owner_user_id: (owner_ids.append(owner_user_id), True)[1],
    )
    client = TestClient(app)

    created = client.post("/api/connections", json={
        "business_name": "Example Business",
        "account_id": "act_123",
        "account_type": "PRODUCTION",
        "access_token": "synthetic-token-not-returned",
        "app_secret": "synthetic-secret-not-returned",
    })
    assert created.status_code == 201
    assert created.json()["has_token"] is True
    assert "access_token" not in created.text
    assert "synthetic-token-not-returned" not in created.text

    listed = client.get("/api/connections")
    assert listed.status_code == 200
    assert listed.json()["connections"][0]["token_last4"] == "cret"

    patched = client.patch("/api/connections/7", json={"enabled": False})
    assert patched.status_code == 200
    assert patched.json()["enabled"] is False
    assert client.delete("/api/connections/7").json() == {"deleted": True}
    assert owner_ids == [1, 1, 1, 1]


def test_verify_route_calls_meta_only_on_explicit_request(monkeypatch) -> None:
    connection = {
        key: value
        for key, value in _connection_row().items()
        if key not in {"access_token_encrypted", "app_secret_encrypted"}
    }
    connection.update({"has_token": True, "has_app_secret": True})
    calls = []

    def fake_meta_get(endpoint, token, params=None, **_kwargs):
        calls.append((endpoint, token, params, _kwargs))
        if endpoint == "me":
            return {"id": "profile-1", "name": "Example Business"}
        return {"data": [{"permission": "ads_read", "status": "granted"}]}

    monkeypatch.setattr(connections_router, "_ensure_sync_allowed", lambda: None)
    monkeypatch.setattr(connections_router, "list_connections", lambda *_args: [dict(connection)])
    monkeypatch.setattr(connections_service, "get_connection", lambda _id, *_args: dict(connection))
    monkeypatch.setattr(
        connections_service,
        "get_access_token",
        lambda _id, *_args: "synthetic-verify-token",
    )
    monkeypatch.setattr(connections_service, "meta_get", fake_meta_get)
    monkeypatch.setattr(
        connections_service,
        "update_verification",
        lambda _id, **values: {**connection, **values, "status": values["status"]},
    )
    logged = Mock()
    monkeypatch.setattr(connections_service, "log_meta_event", logged)

    client = TestClient(app)
    assert client.get("/api/connections").status_code == 200
    assert calls == []
    response = client.post("/api/connections/7/verify")
    assert response.status_code == 200
    assert response.json()["connection"]["status"] == "ACTIVE"
    assert response.json()["profile"]["id"] == "profile-1"
    assert [call[0] for call in calls] == ["me", "me/permissions"]
    assert all(call[1] == "synthetic-verify-token" for call in calls)
    assert all(call[3] == {"api_version": "v21.0", "app_id": "app-1"} for call in calls)
    assert "synthetic-verify-token" not in response.text
    logged.assert_called_once()


@pytest.mark.parametrize(
    ("code", "status", "severity"),
    [
        (190, "TOKEN_EXPIRED", "CRITICAL"),
        (200, "PERMISSION_MISSING", "WARNING"),
        (80000, "BANNED_RISK", "CRITICAL"),
        (4, "RATE_LIMITED", "WARNING"),
        (613, "RATE_LIMITED", "WARNING"),
    ],
)
def test_meta_error_updates_status_and_event(
    monkeypatch,
    code: int,
    status: str,
    severity: str,
) -> None:
    connection = {"account_id": "123", "id": 7}
    status_update = Mock()
    event_log = Mock()
    monkeypatch.setattr(
        connections_service,
        "_connection_for_account",
        lambda *_args, **_kwargs: connection,
    )
    monkeypatch.setattr(connections_service, "update_status_for_account", status_update)
    monkeypatch.setattr(connections_service, "log_meta_event", event_log)

    connections_service.record_meta_error(
        "act_123",
        MetaAPIError("Meta request failed.", code=code),
    )

    status_update.assert_called_once_with(
        "123",
        status,
        account_type="PRODUCTION",
        last_error=connections_service._ERROR_STATUS[str(code)][2],
        change_reason="Archived after Meta API error.",
    )
    assert event_log.call_args.args[0:4] == ("act_123", status, severity, str(code))
    assert event_log.call_args.args[4]


def test_meta_import_and_history_routes(monkeypatch) -> None:
    connection = {
        key: value
        for key, value in _connection_row().items()
        if key not in {"access_token_encrypted", "app_secret_encrypted"}
    }
    connection.update({"has_token": True, "has_app_secret": True})
    history = {
        "id": 19,
        "connection_id": 7,
        "token_name": "Production Token",
        "business_name": "Example Business",
        "account_id": "act_123",
        "account_type": "PRODUCTION",
        "app_id": "app-1",
        "api_version": "v21.0",
        "token_last4": "cret",
        "status": "PAUSED",
        "change_reason": "Credential rotation",
        "last_error": None,
        "changed_by": "test-user",
        "has_app_secret": True,
        "created_at": datetime.now(timezone.utc).replace(tzinfo=None),
    }
    monkeypatch.setattr(
        connections_router,
        "import_env_meta_connections",
        lambda **_kwargs: [dict(connection)],
    )
    monkeypatch.setattr(
        connections_router,
        "connection_history",
        lambda _id, *_args: [history],
    )

    client = TestClient(app)
    imported = client.post("/api/connections/import-env")
    assert imported.status_code == 200
    assert imported.json()["connections"][0]["token_name"] == "Production Token"
    assert imported.json()["connections"][0]["api_version"] == "v21.0"

    response = client.get("/api/connections/7/history")
    assert response.status_code == 200
    assert response.json()["history"][0]["change_reason"] == "Credential rotation"
    assert "access_token" not in response.text


def test_event_logging_and_filters(monkeypatch) -> None:
    inserted = {}
    selected = {}
    monkeypatch.setattr(
        connections_repo,
        "insert_row",
        lambda table, values: (inserted.update({"table": table, **values}) or 1),
    )
    monkeypatch.setattr(
        connections_repo,
        "fetch_all",
        lambda table, filters, order_by, limit: selected.update({
            "table": table,
            "filters": filters,
            "order_by": order_by,
            "limit": limit,
        }) or [],
    )

    connections_repo.log_meta_event("act_123", "RATE_LIMITED", "WARNING", 613, "Rate limited.")
    connections_repo.list_meta_events(account_id="act_123", severity="WARNING", limit=20)

    assert inserted["table"] == "meta_events_log"
    assert inserted["meta_error_code"] == "613"
    assert selected == {
        "table": "meta_events_log",
        "filters": {"account_id": "act_123", "severity": "WARNING"},
        "order_by": "created_at DESC, id DESC",
        "limit": 20,
    }
