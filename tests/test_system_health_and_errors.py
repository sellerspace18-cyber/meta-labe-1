"""System health, error tracking, pooling configuration, and media cleanup tests."""

from unittest.mock import Mock

from fastapi import Request
from fastapi.testclient import TestClient
from mysql.connector import Error as MySQLError

from backend import main as main_module
from backend.main import app
from backend.routers import system as system_router
from backend.services import error_tracker, whatsapp_web
from database import database as database_module
from database import schema
from database import whatsapp_web_repo


def test_error_tracker_redacts_tokens_and_secrets(monkeypatch) -> None:
    insert = Mock(return_value=12)
    monkeypatch.setattr(error_tracker, "insert_service_error", insert)

    error_id = error_tracker.record_service_error(
        "meta",
        "fetch",
        "Bearer bearer-value EAAG12345678901234567890 "
        "sk-1234567890abcdefghijkl sk-short API_KEY=private password: hidden",
        request_id="request-1",
    )

    stored_message = insert.call_args.kwargs["error_message"]
    assert error_id == 12
    assert "bearer-value" not in stored_message
    assert "EAAG12345678901234567890" not in stored_message
    assert "sk-1234567890abcdefghijkl" not in stored_message
    assert "sk-short" not in stored_message
    assert "private" not in stored_message
    assert "hidden" not in stored_message
    assert insert.call_args.kwargs["request_id"] == "request-1"


def test_error_tracker_database_failure_does_not_escape(monkeypatch) -> None:
    monkeypatch.setattr(
        error_tracker,
        "insert_service_error",
        Mock(side_effect=RuntimeError("database unavailable")),
    )
    log_failure = Mock()
    monkeypatch.setattr(error_tracker, "log_error", log_failure)

    result = error_tracker.record_service_error("backend", "save", "failure")

    assert result is None
    log_failure.assert_called_once()


def test_system_health_reports_database_bridge_gateway_and_errors(monkeypatch) -> None:
    monkeypatch.setattr(system_router, "check_database_connection", lambda: True)
    monkeypatch.setattr(
        system_router,
        "fetch_all",
        lambda *_args, **_kwargs: [
            {"provider_key": "meta_ads", "circuit_open": 1, "consecutive_failures": 3}
        ],
    )
    monkeypatch.setattr(
        system_router,
        "count_unresolved_by_service",
        lambda: {"backend": 2},
    )
    monkeypatch.setattr(system_router, "check_bridge_health", lambda: True)
    request_id = "00000000-0000-0000-0000-000000000123"

    response = TestClient(app).get(
        "/api/system/health",
        headers={"X-Request-ID": request_id},
    )

    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == request_id
    assert response.json() == {
        "status": "ok",
        "mysql": {"connected": True},
        "wa_bridge": {"reachable": True},
        "gateway_circuits": [
            {
                "provider_key": "meta_ads",
                "circuit_open": True,
                "consecutive_failures": 3,
            }
        ],
        "unresolved_errors": {"backend": 2},
    }


def test_system_errors_filters_and_admin_actions(monkeypatch) -> None:
    listed = Mock(return_value=[{"id": 7, "service_name": "backend"}])
    resolved = Mock(return_value=True)
    pruned = Mock(return_value=4)
    monkeypatch.setattr(system_router, "list_service_errors", listed)
    monkeypatch.setattr(system_router, "resolve_service_error", resolved)
    monkeypatch.setattr(system_router, "prune_service_errors", pruned)
    client = TestClient(app)

    response = client.get(
        "/api/system/errors?service_name=backend&resolved=false&limit=25"
    )
    resolve_response = client.post("/api/system/errors/7/resolve")
    prune_response = client.delete("/api/system/errors/prune")

    assert response.status_code == 200
    assert response.json() == {"errors": [{"id": 7, "service_name": "backend"}]}
    listed.assert_called_once_with(service_name="backend", resolved=False, limit=25)
    assert resolve_response.status_code == 200
    assert resolve_response.json() == {"id": 7, "resolved": True}
    resolved.assert_called_once_with(7)
    assert prune_response.status_code == 200
    assert prune_response.json() == {"deleted": 4}
    pruned.assert_called_once_with(14)


def test_system_resolve_returns_not_found_for_unknown_error(monkeypatch) -> None:
    monkeypatch.setattr(system_router, "resolve_service_error", lambda _error_id: False)

    response = TestClient(app).post("/api/system/errors/99/resolve")

    assert response.status_code == 404


def test_unhandled_error_is_correlated_and_returns_clean_json(monkeypatch) -> None:
    request_id = "00000000-0000-0000-0000-000000000456"
    recorded = Mock()
    monkeypatch.setattr(main_module, "record_service_error", recorded)

    async def fail(_request: Request) -> dict[str, str]:
        raise RuntimeError("sensitive exception detail")

    app.add_api_route("/api/test-unhandled-error-tracking", fail, methods=["GET"])
    response = TestClient(app, raise_server_exceptions=False).get(
        "/api/test-unhandled-error-tracking",
        headers={"X-Request-ID": request_id},
    )

    assert response.status_code == 500
    assert response.headers["X-Request-ID"] == request_id
    assert response.json()["request_id"] == request_id
    assert response.json()["message"] == "An unexpected API error occurred."
    recorded.assert_called_once()
    assert recorded.call_args.kwargs["request_id"] == request_id
    assert "sensitive exception detail" not in response.text


def test_media_cleanup_preserves_referenced_files_and_deletes_orphans(
    tmp_path,
    monkeypatch,
) -> None:
    project_root = tmp_path
    media_directory = project_root / "whatsapp_web_bridge" / "media"
    media_directory.mkdir(parents=True)
    service_file = project_root / "backend" / "services" / "whatsapp_web.py"
    service_file.parent.mkdir(parents=True)
    service_file.touch()
    outside_file = project_root / "whatsapp_web_bridge" / "outside.jpg"
    outside_file.write_bytes(b"outside")
    monkeypatch.setattr(whatsapp_web, "__file__", str(service_file))
    referenced_filename = "primary_message-1.jpg"
    orphan_filename = "primary_message-2.jpg"
    (media_directory / referenced_filename).write_bytes(b"referenced")
    (media_directory / orphan_filename).write_bytes(b"orphan")
    monkeypatch.setattr(
        whatsapp_web,
        "media_filename_is_referenced",
        lambda filename: filename == referenced_filename,
    )

    whatsapp_web._cleanup_orphan_media(
        [referenced_filename, orphan_filename, "../outside.jpg"]
    )

    assert (media_directory / referenced_filename).is_file()
    assert not (media_directory / orphan_filename).exists()
    assert outside_file.is_file()


def test_message_delete_removes_triggered_drafts_in_same_transaction(
    monkeypatch,
) -> None:
    statements: list[tuple[str, tuple[object, ...]]] = []

    class Cursor:
        rowcount = 1

        def execute(self, query: str, params: tuple[object, ...]) -> None:
            statements.append((query, params))

        def fetchone(self) -> dict[str, str] | None:
            if len(statements) == 1:
                return {"media_filename": "primary_message-3.jpg"}
            return None

    cursor = Cursor()
    monkeypatch.setattr(
        whatsapp_web_repo,
        "run_transaction",
        lambda operation: operation(cursor),
    )

    deleted, orphaned = whatsapp_web_repo.delete_message_with_media("primary", 23)

    assert deleted is True
    assert orphaned == ["primary_message-3.jpg"]
    assert "DELETE FROM wa_reply_drafts" in statements[1][0]
    assert statements[1][1] == ("primary", 23)
    assert "DELETE FROM wa_messages" in statements[2][0]


def test_mysql_pool_configuration_and_additive_schema_indexes(monkeypatch) -> None:
    monkeypatch.setattr(database_module.config, "MYSQL_POOL_SIZE", 6)
    pool_factory = Mock(return_value=object())
    monkeypatch.setattr(database_module, "MySQLConnectionPool", pool_factory)
    monkeypatch.setattr(database_module, "_CONNECTION_POOL", None)
    monkeypatch.setattr(database_module, "_CONNECTION_POOL_SETTINGS", None)
    options = {
        "host": "localhost",
        "port": 3306,
        "user": "test-user",
        "password": "unprinted-test-secret",
        "database": "test_db",
    }

    database_module._connection_pool(options)

    assert pool_factory.call_args.kwargs["pool_size"] == 6
    assert pool_factory.call_args.kwargs["pool_reset_session"] is True
    assert schema.TABLES["wa_messages"]["add_indexes"][
        "idx_wa_messages_session_phone_created"
    ].endswith("(`session_id`, `phone_number`, `created_at`)")
    assert schema.TABLES["wa_reply_drafts"]["add_indexes"][
        "idx_wa_reply_drafts_session_phone_status"
    ].endswith("(`session_id`, `phone_number`, `status`)")
    error_table = schema.TABLES["service_error_logs"]["create_sql"]
    assert "idx_service_error_service_created (service_name, created_at)" in error_table
    assert "idx_service_error_resolved_created (resolved, created_at)" in error_table


def test_mysql_pool_retries_after_a_connection_ping_fails(monkeypatch) -> None:
    class Connection:
        def __init__(self, fails_ping: bool) -> None:
            self.fails_ping = fails_ping
            self.closed = False

        def ping(self, **_kwargs) -> None:
            if self.fails_ping:
                raise MySQLError("connection dropped")

        def close(self) -> None:
            self.closed = True

    first = Connection(fails_ping=True)
    recovered = Connection(fails_ping=False)

    class Pool:
        def __init__(self) -> None:
            self.connections = [first, recovered]

        def get_connection(self) -> Connection:
            return self.connections.pop(0)

    pool = Pool()
    monkeypatch.setattr(database_module.config, "reload_config", lambda: None)
    monkeypatch.setattr(database_module, "_connection_pool", lambda _options: pool)

    assert database_module._connect() is recovered
    assert first.closed is True
