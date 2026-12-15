"""API contract and error-mapping tests without MySQL or live Meta calls."""

import json
from datetime import datetime
from typing import Any
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from mysql.connector import Error as MySQLError

from backend.main import app
from backend.services import sync_service
from database import DatabaseError
from database.database import _import_accounts_json_once
from logger import ErrorCode
from providers.meta.client import MetaAPIError, MetaAuthError, meta_get


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


def test_health(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "meta-lab-api"}


def test_ai_agent_chat_valid_message(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "backend.routers.ai_agent.chat",
        lambda message, account_id: {
            "reply": "MySQL summary: spend $125.50.",
            "mode": "mysql_summary",
            "account_id": account_id,
            "metrics_used": {"campaign_totals": {"spend": 125.5}},
            "timestamp": datetime.now().astimezone().isoformat(),
        },
    )
    response = client.post(
        "/api/ai-agent/chat",
        json={"message": "What is my total spend?"},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["reply"] == "MySQL summary: spend $125.50."
    assert payload["mode"] == "mysql_summary"
    assert payload["account_id"] is None
    assert datetime.fromisoformat(payload["timestamp"]).tzinfo is not None


def test_ai_agent_chat_account_filter(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    chat = Mock(
        return_value={
            "reply": "MySQL summary for act_test.",
            "mode": "mysql_summary",
            "account_id": "act_test",
            "metrics_used": {"accounts": [{"account_id": "act_test", "enabled": True}]},
            "timestamp": datetime.now().astimezone().isoformat(),
        },
    )
    monkeypatch.setattr("backend.routers.ai_agent.chat", chat)
    response = client.post(
        "/api/ai-agent/chat",
        json={"message": "Show account status", "account_id": "act_test"},
    )
    assert response.status_code == 200
    assert response.json()["account_id"] == "act_test"
    chat.assert_called_once_with("Show account status", "act_test")


@pytest.mark.parametrize(
    "payload",
    [
        {"message": ""},
        {"message": "   "},
        {"message": "valid", "account_id": ""},
        {"account_id": "act_test"},
    ],
)
def test_ai_agent_chat_rejects_invalid_message(
    client: TestClient,
    payload: dict[str, str],
) -> None:
    response = client.post("/api/ai-agent/chat", json=payload)
    assert response.status_code == 422
    assert response.json()["error_code"] == "CONFIG_ERR"


def test_accounts_json_import_ignores_existing_rows_and_marks_imported(
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import_file = tmp_path / "import-fixture.json"
    import_file.write_text(
        json.dumps({"ad_accounts": [{"id": "act_existing", "name": "Existing"}]}),
        encoding="utf-8",
    )
    statements: list[tuple[str, tuple[object, ...] | None]] = []
    import_state = {"value": "skipped_non_empty"}
    insert_attempts = []

    class ExistingAccountCursor:
        def execute(self, query: str, params: tuple[object, ...] | None = None) -> None:
            statements.append((query, params))
            if query and "ON DUPLICATE KEY UPDATE" in query and params:
                if "`value` = VALUES(`value`)" in query:
                    import_state["value"] = str(params[1])

        def executemany(self, query: str, rows: list[tuple[object, ...]]) -> None:
            statements.append((query, tuple(rows[0])))
            insert_attempts.append(query)
            if "INSERT IGNORE INTO accounts" not in query:
                raise MySQLError("Duplicate account ID")

        def fetchone(self) -> dict[str, str]:
            return {"value": import_state["value"]}

    cursor = ExistingAccountCursor()
    connection = Mock()
    monkeypatch.setattr("database.database.config.ACCOUNTS_FILE", import_file)
    monkeypatch.setattr("database.database._connect", lambda: connection)
    monkeypatch.setattr("database.database._cursor", lambda *_args, **_kwargs: cursor)
    monkeypatch.setattr("database.database._close_cursor", lambda _: None)
    monkeypatch.setattr("database.database._close_connection", lambda _: None)

    _import_accounts_json_once()
    _import_accounts_json_once()

    import_query = next(query for query, _ in statements if "INSERT IGNORE INTO accounts" in query)
    state_update = next(
        (query, params)
        for query, params in statements
        if query and "`value` = VALUES(`value`)" in query
    )
    assert "INSERT IGNORE INTO accounts" in import_query
    assert "ON DUPLICATE KEY UPDATE" in state_update[0]
    assert state_update[1][1] == "imported"
    assert import_state["value"] == "imported"
    assert len(insert_attempts) == 1
    assert connection.commit.call_count == 2


def test_status(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "backend.routers.health.application_status",
        lambda **_: {
            "safety_mode": "READ_ONLY",
            "configured_safety_mode": "READ_ONLY",
            "emergency_stop": False,
            "database": {"connected": True, "campaign_rows": 2},
            "secrets": {"meta_ads_token": False},
        },
    )
    response = client.get("/api/status")
    assert response.status_code == 200
    assert response.json()["emergency_stop"] is False


def test_emergency_stop_persists_state(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    persist = Mock()
    monkeypatch.setattr("backend.services.health.set_system_state", persist)
    response = client.post("/api/emergency-stop")
    assert response.status_code == 200
    assert response.json() == {"emergency_stop": True, "safety_mode": "READ_ONLY"}
    persist.assert_called_once_with("emergency_stop", "true")


def test_get_accounts(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    rows = [{"account_id": "act_test", "name": "Test", "enabled": False}]
    monkeypatch.setattr("backend.routers.ads.list_accounts", lambda: rows)
    response = client.get("/api/accounts")
    assert response.status_code == 200
    assert response.json() == {"accounts": rows}


def test_toggle_account(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    toggle = Mock(return_value={"account_id": "act_test", "enabled": True})
    monkeypatch.setattr("backend.routers.ads.toggle_account", toggle)
    response = client.patch(
        "/api/accounts/act_test/toggle",
        json={"enabled": True},
    )
    assert response.status_code == 200
    assert response.json() == {"account_id": "act_test", "enabled": True}
    toggle.assert_called_once_with("act_test", True)


def test_toggle_missing_account_is_structured(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("backend.routers.ads.toggle_account", lambda *_: None)
    response = client.patch(
        "/api/accounts/missing/toggle",
        json={"enabled": False},
    )
    assert response.status_code == 404
    assert set(response.json()) == {
        "error_code", "message", "layer", "endpoint", "timestamp",
    }


def test_campaigns_filters(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    loader = Mock(return_value={"campaigns": [{"campaign_id": "c1"}]})
    monkeypatch.setattr("backend.routers.ads.load_ads_data", loader)
    response = client.get(
        "/api/ads/campaigns",
        params={"date_preset": "yesterday", "account_id": "act_test", "status": "ACTIVE"},
    )
    assert response.status_code == 200
    assert response.json() == [{"campaign_id": "c1"}]
    loader.assert_called_once_with(
        date_preset="yesterday",
        account_id="act_test",
        status="ACTIVE",
    )


def test_adsets_filters(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    loader = Mock(return_value={"ad_sets": [{"ad_set_id": "s1"}]})
    monkeypatch.setattr("backend.routers.ads.load_ads_data", loader)
    response = client.get(
        "/api/ads/adsets",
        params={"date_preset": "last_30d", "account_id": "act_test"},
    )
    assert response.status_code == 200
    assert response.json() == [{"ad_set_id": "s1"}]
    loader.assert_called_once_with(date_preset="last_30d", account_id="act_test")


def test_insights_filters(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    query = Mock(return_value=[{"ad_id": "a1"}])
    monkeypatch.setattr("backend.routers.ads.get_daily_insights", query)
    response = client.get(
        "/api/ads/insights",
        params={
            "date_preset": "last_7d",
            "account_id": "act_test",
            "date_start": "2026-01-03",
            "date_stop": "2026-01-08",
        },
    )
    assert response.status_code == 200
    assert response.json() == [{"ad_id": "a1"}]
    query.assert_called_once_with("act_test", "2026-01-03", "2026-01-08")


def test_insights_rejects_invalid_range(client: TestClient) -> None:
    response = client.get(
        "/api/ads/insights",
        params={"date_start": "2026-01-08", "date_stop": "2026-01-03"},
    )
    assert response.status_code == 422
    assert response.json()["error_code"] == "CONFIG_ERR"


def test_sync_persists_provider_data(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("backend.services.sync_service.config.reload_config", lambda: None)
    monkeypatch.setattr("backend.services.sync_service.config.META_API_VERSION", "v22.0")
    monkeypatch.setattr("backend.services.sync_service.config.META_APP_ID", "synthetic-app-id")
    monkeypatch.setattr("backend.services.sync_service.get_system_state", lambda *_: "false")
    monkeypatch.setattr(
        "backend.services.sync_service.enabled_accounts",
        lambda: [{"account_id": "act_test", "name": "Test", "rate_limit_per_hour": 10}],
    )
    monkeypatch.setattr(
        "backend.services.sync_service.resolve_meta_credentials",
        lambda _account_id: {
            "access_token": "synthetic-sync-token",
            "rate_limit_per_hour": None,
            "api_version": "v22.0",
            "app_id": "synthetic-app-id",
        },
    )
    provider_payload: dict[str, Any] = {
        "account": {"account_id": "act_test", "name": "Test"},
        "campaigns": [{"campaign_id": "c1", "conversions": 2, "results": 2}],
        "ad_sets": [],
        "ads": [],
        "daily_insights": [],
        "platform_insights": [],
        "audience_insights": [],
        "classified": {},
        "account_name": "Test",
    }

    def fetch_provider(*_: Any, **kwargs: Any) -> dict[str, Any]:
        callback = kwargs["on_breakdowns_started"]
        callback()
        assert sync_service.get_sync_progress()["step"] == 3
        return provider_payload

    provider = Mock(side_effect=fetch_provider)
    monkeypatch.setattr("backend.services.sync_service.fetch_ad_account", provider)
    monkeypatch.setattr("backend.services.sync_service.upsert_ad_account_info", Mock())
    upsert_campaigns = Mock(return_value=1)
    monkeypatch.setattr("backend.services.sync_service.upsert_campaigns", upsert_campaigns)
    monkeypatch.setattr("backend.services.sync_service.upsert_ad_sets", Mock())
    monkeypatch.setattr("backend.services.sync_service.upsert_ads_creatives", Mock())
    monkeypatch.setattr("backend.services.sync_service.upsert_rows", Mock())
    create_snapshot = Mock()
    monkeypatch.setattr("backend.services.sync_service.create_snapshot", create_snapshot)
    monkeypatch.setattr("backend.services.sync_service.add_log", Mock())

    response = client.post("/api/ads/sync", params={"date_preset": "yesterday"})
    assert response.status_code == 200
    assert response.json()["accounts_synced"] == 1
    assert response.json()["campaigns_saved"] == 1
    progress = client.get("/api/ads/sync/status")
    assert progress.status_code == 200
    assert progress.json()["step"] == 5
    assert progress.json()["stage"] == "Sync completed"
    assert progress.json()["in_progress"] is False
    provider.assert_called_once()
    assert provider.call_args.kwargs["api_version"] == "v22.0"
    assert provider.call_args.kwargs["app_id"] == "synthetic-app-id"
    upsert_campaigns.assert_called_once_with([{"campaign_id": "c1", "results": 2}])
    create_snapshot.assert_called_once_with(
        "act_test",
        [{
            "campaign_id": "c1",
            "campaign_name": "",
            "status": "",
            "objective": "",
            "daily_budget": 0,
            "spend": 0,
            "impressions": 0,
            "clicks": 0,
            "reach": 0,
            "frequency": 0,
            "cpc": 0,
            "cpm": 0,
            "ctr": 0,
            "conversions": 2,
            "roas": 0,
        }],
        source="manual",
        total_campaigns=1,
        date_preset="yesterday",
        classified_data={},
    )


def test_sync_status_is_in_memory_only(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_state = Mock(side_effect=AssertionError("sync status must not query MySQL"))
    meta_fetch = Mock(side_effect=AssertionError("sync status must not call Meta"))
    monkeypatch.setattr("backend.services.sync_service.get_system_state", db_state)
    monkeypatch.setattr("backend.services.sync_service.fetch_ad_account", meta_fetch)

    response = client.get("/api/ads/sync/status")

    assert response.status_code == 200
    assert set(response.json()) == {
        "in_progress",
        "step",
        "total_steps",
        "stage",
        "detail",
        "started_at",
        "completed_at",
        "error",
    }
    db_state.assert_not_called()
    meta_fetch.assert_not_called()


def test_duplicate_sync_returns_conflict_without_calling_meta(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    meta_fetch = Mock()
    monkeypatch.setattr("backend.services.sync_service.fetch_ad_account", meta_fetch)
    assert sync_service._sync_lock.acquire(blocking=False)
    try:
        response = client.post("/api/ads/sync")
    finally:
        sync_service._sync_lock.release()

    assert response.status_code == 409
    assert response.json()["message"] == "A Meta sync is already in progress."
    meta_fetch.assert_not_called()


def test_sync_refuses_when_emergency_stop_is_persisted(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("backend.services.sync_service.config.reload_config", lambda: None)
    monkeypatch.setattr("backend.services.sync_service.get_system_state", lambda *_: "true")
    fetch = Mock()
    monkeypatch.setattr("backend.services.sync_service.fetch_ad_account", fetch)
    response = client.post("/api/ads/sync")
    assert response.status_code == 423
    assert response.json()["error_code"] == "CONFIG_ERR"
    assert response.json()["message"] == "Meta sync is blocked while emergency stop is active."
    assert response.json()["layer"] == "backend.sync"
    assert response.json()["endpoint"] == "/api/ads/sync"
    fetch.assert_not_called()


def test_app_info(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("backend.services.info.config.reload_config", lambda: None)
    monkeypatch.setattr("backend.services.info.config.is_emergency_stopped", lambda: False)
    monkeypatch.setattr("backend.services.info.config.get_ai_key", lambda: "")
    monkeypatch.setattr("backend.services.info.config.META_ADS_TOKEN", "")
    monkeypatch.setattr("backend.services.info.config.SAFETY_MODE", "READ_ONLY")
    monkeypatch.setattr("backend.services.info.get_system_state", lambda *_: "false")
    monkeypatch.setattr(
        "backend.services.info.get_info_table_counts",
        lambda: {"accounts": 2, "ads": 3, "insights": 4, "system_state": 1},
    )

    response = client.get("/api/info")

    assert response.status_code == 200
    payload = response.json()
    assert payload["mysql"] == {
        "connected": True,
        "table_counts": {"accounts": 2, "ads": 3, "insights": 4, "system_state": 1},
    }
    assert payload["active_providers"] == []
    assert payload["ai_agent"] == {"available": False, "external_llm": "unconfigured"}
    assert {route["path"] for route in payload["endpoints"]} >= {
        "/api/info",
    }


def test_app_info_reports_mysql_unavailable(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("backend.services.info.config.reload_config", lambda: None)
    monkeypatch.setattr("backend.services.info.config.is_emergency_stopped", lambda: False)
    monkeypatch.setattr("backend.services.info.config.get_ai_key", lambda: "")
    monkeypatch.setattr("backend.services.info.config.META_ADS_TOKEN", "")
    monkeypatch.setattr("backend.services.info.config.SAFETY_MODE", "READ_ONLY")
    monkeypatch.setattr(
        "backend.services.info.get_system_state",
        Mock(side_effect=DatabaseError(ErrorCode.DB_CONN_ERR, "database unavailable")),
    )

    response = client.get("/api/info")

    assert response.status_code == 200
    assert response.json()["mysql"] == {
        "connected": False,
        "table_counts": {
            "accounts": None,
            "ads": None,
            "insights": None,
            "system_state": None,
        },
    }


def test_settings_get_and_put(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    status = {
        "safety_mode": "READ_ONLY",
        "emergency_stop": False,
        "secrets": {"meta_ads_token": False},
    }
    values = {
        "AUTO_SYNC_ENABLED": False,
        "AUTO_SYNC_INTERVAL_MINUTES": 30,
        "SANDBOX_ADS_ENABLED": False,
        "DEFAULT_DATE_PRESET": "last_7d",
        "ALERT_MAX_CPA": 25.0,
        "ALERT_MIN_SPEND": 0.0,
        "ALERT_MAX_FREQUENCY": 3.0,
        "LOW_DATA_CLICKS": 20,
    }
    monkeypatch.setattr("backend.routers.settings.application_status", lambda **_: status)
    monkeypatch.setattr("backend.routers.settings.operational_settings", lambda: values)
    get_response = client.get("/api/settings")
    assert get_response.status_code == 200
    assert get_response.json()["secret_status"] == {"meta_ads_token": False}
    assert "meta_ads_token" not in get_response.json()

    update = Mock(return_value={**values, "ALERT_MAX_CPA": 30.0})
    monkeypatch.setattr("backend.routers.settings.update_operational_settings", update)
    put_response = client.put("/api/settings", json={"alert_max_cpa": 30})
    assert put_response.status_code == 200
    assert put_response.json()["alert_max_cpa"] == 30.0
    update.assert_called_once_with({"ALERT_MAX_CPA": 30.0})


def test_settings_reject_secret_fields(client: TestClient) -> None:
    response = client.put("/api/settings", json={"meta_ads_token": "synthetic-token"})
    assert response.status_code == 422
    assert response.json()["error_code"] == "CONFIG_ERR"
    assert "synthetic-token" not in response.text


def test_meta_error_200_is_typed_and_redacted(monkeypatch: pytest.MonkeyPatch) -> None:
    provider_token = "synthetic-provider-token"
    logged = Mock()

    class ErrorResponse:
        ok = False
        status_code = 400

        def json(self) -> dict[str, object]:
            return {"error": {"code": 200, "message": f"Invalid token: {provider_token}"}}

    monkeypatch.setattr("providers.meta.client.config.reload_config", lambda: None)
    monkeypatch.setattr("providers.meta.client.requests.get", lambda *_, **__: ErrorResponse())
    monkeypatch.setattr("providers.meta.client.log_error", logged)
    with pytest.raises(MetaAuthError) as error:
        meta_get("me", provider_token)
    assert error.value.error_code == "META_AUTH_200"
    assert provider_token not in str(error.value)
    assert provider_token not in repr(logged.call_args)


@pytest.mark.parametrize(
    ("error", "status_code", "error_code", "expected_layer", "expected_endpoint"),
    [
        (
            MetaAuthError("authorization rejected", code=200),
            403,
            "META_AUTH_200",
            "providers.meta",
            "/api/ads/sync",
        ),
        (
            MetaAPIError("provider unavailable"),
            502,
            "META_API_ERR",
            "providers.meta",
            "/api/ads/sync",
        ),
        (
            DatabaseError(ErrorCode.DB_QUERY_ERR, "database query failed"),
            500,
            "DB_QUERY_ERR",
            "database",
            "/api/accounts",
        ),
    ],
)
def test_errors_are_structured(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    error: Exception,
    status_code: int,
    error_code: str,
    expected_layer: str,
    expected_endpoint: str,
) -> None:
    if isinstance(error, DatabaseError):
        monkeypatch.setattr("backend.routers.ads.list_accounts", Mock(side_effect=error))
        response = client.get("/api/accounts")
    else:
        monkeypatch.setattr("backend.routers.ads.sync_enabled_accounts", Mock(side_effect=error))
        response = client.post("/api/ads/sync")
    assert response.status_code == status_code
    payload = response.json()
    assert payload["error_code"] == error_code
    assert payload["layer"] == expected_layer
    assert payload["endpoint"] == expected_endpoint
    assert datetime.fromisoformat(payload["timestamp"]).tzinfo is not None
    assert set(payload) == {
        "error_code", "message", "layer", "endpoint", "timestamp",
    }
