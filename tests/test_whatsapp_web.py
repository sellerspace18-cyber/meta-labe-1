"""Focused tests for WhatsApp Web webhook, safety, and draft approval."""

import asyncio

from fastapi import HTTPException
from fastapi.testclient import TestClient
import pytest

from backend.main import app
from backend.routers import whatsapp_web as whatsapp_web_router
from backend.services import whatsapp_web as whatsapp_web_service
from backend.services import whatsapp_analyzer
from database import whatsapp_web_repo
from database import database as database_module
from providers.deepseek.client import DeepSeekAPIError
from backend.services.whatsapp_events import publish_event, subscribe, unsubscribe
from backend.services.sync_service import EmergencyStopError


def test_webhook_rejects_mismatched_bridge_secret(monkeypatch) -> None:
    monkeypatch.setattr(whatsapp_web_router.config, "reload_config", lambda: None)
    monkeypatch.setattr(whatsapp_web_router.config, "WA_BRIDGE_SECRET", "bridge-secret")
    client = TestClient(app)
    payload = {"event_type": "session_status", "session_id": "main", "status": "CONNECTED"}

    rejected = client.post("/api/whatsapp-web/webhook", json=payload)

    assert rejected.status_code == 401


def test_inbound_webhook_deduplicates_before_profile_upsert(monkeypatch) -> None:
    saved_messages: dict[str, dict] = {}
    profile_updates: list[dict] = []

    def insert_message(message: dict) -> tuple[dict, bool]:
        external_id = message["external_message_id"]
        if external_id in saved_messages:
            return saved_messages[external_id], False
        stored = {"id": 17, **message}
        saved_messages[external_id] = stored
        return stored, True

    monkeypatch.setattr(whatsapp_web_router.config, "reload_config", lambda: None)
    monkeypatch.setattr(whatsapp_web_router.config, "WA_BRIDGE_SECRET", "")
    monkeypatch.setattr(whatsapp_web_service, "insert_message", insert_message)
    monkeypatch.setattr(
        whatsapp_web_service,
        "upsert_customer_profile",
        lambda session_id, phone, values, **kwargs: profile_updates.append({
            "session_id": session_id,
            "phone": phone,
            "values": values,
            **kwargs,
        }),
    )
    client = TestClient(app)
    payload = {
        "event_type": "inbound_message",
        "session_id": "primary",
        "message_id": "message-123",
        "conversation_id": "12345678901234567890@lid",
        "phone_number": "12345678901234567890",
        "text": "Hello",
        "timestamp": 1765843200,
    }

    first = client.post("/api/whatsapp-web/webhook", json=payload)
    duplicate = client.post("/api/whatsapp-web/webhook", json=payload)

    assert first.status_code == 200
    assert first.json()["inserted"] is True
    assert duplicate.status_code == 200
    assert duplicate.json()["inserted"] is False
    assert len(profile_updates) == 1
    assert profile_updates[0]["increment_messages"] is True
    assert profile_updates[0]["session_id"] == "primary"
    assert profile_updates[0]["phone"] == "12345678901234567890"


def test_inbound_interactive_reply_text_is_stored(monkeypatch) -> None:
    stored: list[dict] = []
    monkeypatch.setattr(whatsapp_web_router.config, "reload_config", lambda: None)
    monkeypatch.setattr(whatsapp_web_router.config, "WA_BRIDGE_SECRET", "")
    monkeypatch.setattr(
        whatsapp_web_service,
        "insert_message",
        lambda message: stored.append(dict(message)) or ({"id": 18, **message}, True),
    )
    monkeypatch.setattr(whatsapp_web_service, "upsert_customer_profile", lambda *_args, **_kwargs: None)

    response = TestClient(app).post(
        "/api/whatsapp-web/webhook",
        json={
            "event_type": "inbound_message",
            "session_id": "primary",
            "message_id": "button-1",
            "conversation_id": "15551234567@s.whatsapp.net",
            "phone_number": "15551234567",
            "button_reply": {"title": "Track my order"},
        },
    )

    assert response.status_code == 200
    assert stored[0]["text"] == "Track my order"


def test_inbound_webhook_persists_push_name_and_avatar(monkeypatch) -> None:
    profile_updates: list[dict] = []
    monkeypatch.setattr(
        whatsapp_web_service,
        "insert_message",
        lambda message: ({"id": 16, **message}, True),
    )
    monkeypatch.setattr(
        whatsapp_web_service,
        "upsert_customer_profile",
        lambda session_id, phone, values, **kwargs: profile_updates.append({
            "session_id": session_id,
            "phone": phone,
            "values": values,
        }),
    )
    monkeypatch.setattr(whatsapp_web_service, "analyze_inbound_message", lambda *_args, **_kwargs: None)

    response = whatsapp_web_service.process_webhook({
        "event_type": "inbound_message",
        "session_id": "primary",
        "message_id": "message-contact-fields",
        "conversation_id": "15551234567@s.whatsapp.net",
        "phone_number": "15551234567",
        "text": "Hello",
        "timestamp": 1765843200,
        "push_name": "Sara Ahmed",
        "avatar_url": "https://example.invalid/avatar.jpg",
    })

    assert response["inserted"] is True
    assert profile_updates
    assert profile_updates[0]["values"]["display_name"] == "Sara Ahmed"
    assert profile_updates[0]["values"]["avatar_url"] == "https://example.invalid/avatar.jpg"


def test_customer_manual_update_never_accepts_push_name_as_custom_name() -> None:
    allowed = {
        "extracted_name",
        "last_product",
        "last_intent",
        "last_tone",
        "anomaly_flag",
        "anomaly_reason",
        "ai_paused",
    }
    try:
        whatsapp_web_repo.update_customer_profile_manual(
            "primary",
            "15551234567",
            {"display_name": "Should not persist"},
            owner_user_id=1,
        )
    except ValueError:
        assert True
    else:
        assert False
    assert "display_name" not in allowed


def test_inbound_webhook_profile_fields_match_customer_profile_columns(monkeypatch) -> None:
    statements: list[tuple[str, tuple]] = []

    def run_query(sql: str, params=None, fetch=True, **_kwargs):
        statements.append((sql, tuple(params or ())))
        if "SELECT * FROM wa_customer_profiles" in sql:
            return [{"phone_number": "15551234567"}]
        return []

    monkeypatch.setattr(whatsapp_web_repo, "run_query", run_query)
    monkeypatch.setattr(
        whatsapp_web_service,
        "insert_message",
        lambda message: ({"id": 17, **message}, True),
    )
    monkeypatch.setattr(whatsapp_web_service, "analyze_inbound_message", lambda *_args, **_kwargs: None)

    response = whatsapp_web_service.process_webhook({
        "event_type": "inbound_message",
        "session_id": "primary",
        "message_id": "message-profile-fields",
        "conversation_id": "15551234567@s.whatsapp.net",
        "phone_number": "15551234567",
        "text": "Hello",
        "timestamp": 1765843200,
        "extracted_name": "Sara",
        "extracted_product": "dress",
        "extracted_intent": "price_inquiry",
        "extracted_tone": "neutral",
        "anomaly_flag": True,
        "anomaly_reason": "unusual request",
    })

    profile_statements = [
        (sql, params)
        for sql, params in statements
        if "INSERT INTO wa_customer_profiles" in sql
    ]
    assert profile_statements
    insert_sql, insert_params = profile_statements[0]
    assert response["inserted"] is True
    assert "`last_product`" in insert_sql
    assert "`last_intent`" in insert_sql
    assert "`last_tone`" in insert_sql
    assert "`extracted_product`" not in insert_sql
    assert "`extracted_intent`" not in insert_sql
    assert "`extracted_tone`" not in insert_sql
    assert "dress" in insert_params
    assert "price_inquiry" in insert_params
    assert "neutral" in insert_params


def test_send_route_returns_423_when_emergency_stop_is_active(monkeypatch) -> None:
    monkeypatch.setattr(whatsapp_web_service, "_assert_session_owner", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(whatsapp_web_service.config, "reload_config", lambda: None)
    monkeypatch.setattr(whatsapp_web_service.config, "EMERGENCY_STOP", False)
    monkeypatch.setattr(
        whatsapp_web_service,
        "get_system_state",
        lambda _key, _default: "true",
    )
    monkeypatch.setattr(
        whatsapp_web_service,
        "send_bridge_message",
        lambda *_args: (_ for _ in ()).throw(AssertionError("Must not send.")),
    )

    response = TestClient(app).post(
        "/api/whatsapp-web/messages/send",
        json={
            "session_id": "primary",
            "phone_number": "15551234567",
            "text": "Blocked",
        },
    )

    assert response.status_code == 423


def test_draft_approval_sends_edited_text_and_persists_outbound(monkeypatch) -> None:
    draft = {
        "id": 8,
        "session_id": "primary",
        "phone_number": "15551234567",
        "channel_type": "whatsapp_web",
        "original_draft": "Original response",
        "edited_draft": None,
        "trigger_message_id": 5,
        "status": "PENDING_APPROVAL",
    }
    updates: list[dict] = []
    sent: list[tuple[str, str, str]] = []
    messages: list[dict] = []
    monkeypatch.setattr(whatsapp_web_service, "_assert_session_owner", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(whatsapp_web_service, "_ensure_session_send_allowed", lambda *_args: None)
    monkeypatch.setattr(
        whatsapp_web_service,
        "get_reply_draft",
        lambda _draft_id, _session_id, _owner=None: dict(draft),
    )

    def update_draft(draft_id: int, _session_id: str, **values: object) -> dict:
        updates.append({"id": draft_id, **values})
        draft.update(values)
        return dict(draft)

    monkeypatch.setattr(whatsapp_web_service, "update_reply_draft", update_draft)
    monkeypatch.setattr(
        whatsapp_web_service,
        "send_bridge_message",
        lambda session, phone, text: sent.append((session, phone, text))
        or {"message_id": "outbound-1"},
    )
    monkeypatch.setattr(
        whatsapp_web_service,
        "insert_message",
        lambda message: (messages.append(dict(message)) or {"id": 22, **message}, True),
    )
    monkeypatch.setattr(whatsapp_web_service, "upsert_customer_profile", lambda *_args, **_kwargs: None)

    response = TestClient(app).post(
        "/api/whatsapp-web/drafts/8/approve",
        json={"edited_text": "Edited response", "session_id": "primary"},
    )

    assert response.status_code == 200
    assert sent == [("primary", "15551234567", "Edited response")]
    assert messages[0]["direction"] == "OUTBOUND"
    assert messages[0]["text"] == "Edited response"
    assert updates[-1]["status"] == "APPROVED_SENT"
    assert updates[-1]["final_sent"] == "Edited response"


def test_deepseek_analysis_creates_pending_draft(monkeypatch) -> None:
    updates: list[tuple] = []
    draft_rows: list[dict] = []

    monkeypatch.setattr(
        whatsapp_analyzer,
        "get_provider_runtime_config",
        lambda _slug: {
            "enabled": True,
            "status": "ACTIVE",
            "DEEPSEEK_MODEL": "deepseek-flash",
        },
    )
    monkeypatch.setattr(
        whatsapp_analyzer,
        "get_customer_profile",
        lambda _session, _phone: {"phone_number": "15551234567", "extracted_name": "Sara"},
    )
    monkeypatch.setattr(
        whatsapp_analyzer,
        "list_customer_messages",
        lambda _session, _phone, limit=15: [{"id": 9, "direction": "INBOUND", "text": "Salam"}],
    )
    monkeypatch.setattr(
        whatsapp_analyzer,
        "list_recent_style_examples",
        lambda _session, limit=5: [{"original_draft": "Hello!", "final_sent": "Salaam, kif dayr?"}],
    )
    monkeypatch.setattr(
        whatsapp_analyzer,
        "send_chat_completion",
        lambda *_args, **_kwargs: {
            "reply": '{"extracted_name":"Sara","product":"dress","intent":"price_inquiry","tone":"darija_casual","anomaly_flag":false,"anomaly_reason":null,"suggested_reply":"Bghiti chi produit?","model":"deepseek-flash"}'
        },
    )
    monkeypatch.setattr(
        whatsapp_analyzer,
        "update_message_analysis",
        lambda *args: updates.append(("message", *args)),
    )
    monkeypatch.setattr(
        whatsapp_analyzer,
        "update_customer_analysis",
        lambda *args: updates.append(("customer", *args)),
    )
    monkeypatch.setattr(
        whatsapp_analyzer,
        "create_reply_draft",
        lambda draft: draft_rows.append(dict(draft)) or {"id": 31, **draft},
    )

    draft = whatsapp_analyzer.analyze_inbound_message(
        "15551234567",
        "primary",
        9,
    )

    assert draft is not None
    assert draft["status"] == "PENDING_APPROVAL"
    assert draft["original_draft"] == "Bghiti chi produit?"
    assert draft_rows[0]["status"] == "PENDING_APPROVAL"
    assert updates[0][1:] == ("primary", 9, "dress", "price_inquiry", "darija_casual", False, None)


def test_deepseek_prompt_includes_style_examples(monkeypatch) -> None:
    calls: list[list[dict[str, str]]] = []
    monkeypatch.setattr(
        whatsapp_analyzer,
        "get_provider_runtime_config",
        lambda _slug: {"enabled": True, "status": "ACTIVE", "DEEPSEEK_MODEL": "deepseek-flash"},
    )
    monkeypatch.setattr(whatsapp_analyzer, "get_customer_profile", lambda _session, _phone: {})
    monkeypatch.setattr(whatsapp_analyzer, "list_customer_messages", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(
        whatsapp_analyzer,
        "list_recent_style_examples",
        lambda _session, limit=5: [{"original_draft": "Old draft", "final_sent": "My preferred reply"}],
    )
    monkeypatch.setattr(
        whatsapp_analyzer,
        "send_chat_completion",
        lambda messages, **_kwargs: calls.append(messages) or {
            "reply": '{"extracted_name":null,"product":null,"intent":"greeting","tone":"neutral","anomaly_flag":false,"anomaly_reason":null,"suggested_reply":"Hello"}'
        },
    )
    monkeypatch.setattr(whatsapp_analyzer, "update_message_analysis", lambda *_args: None)
    monkeypatch.setattr(whatsapp_analyzer, "update_customer_analysis", lambda *_args: None)
    monkeypatch.setattr(
        whatsapp_analyzer,
        "create_reply_draft",
        lambda draft: {"id": 1, **draft},
    )

    whatsapp_analyzer.analyze_inbound_message("15551234567", "primary", 1)

    assert "My preferred reply" in calls[0][1]["content"]


def test_customer_name_is_not_cleared_by_empty_analysis(monkeypatch) -> None:
    statements: list[tuple[str, tuple]] = []
    monkeypatch.setattr(
        whatsapp_web_repo,
        "run_query",
        lambda sql, params=None, fetch=True, **_kwargs: (
            statements.append((sql, tuple(params or ())))
            or ([{"phone_number": "15551234567", "extracted_name": "Sara"}] if "SELECT" in sql else [])
        ),
    )

    result = whatsapp_web_repo.update_customer_analysis(
        "primary",
        "15551234567",
        None,
        "dress",
        "price_inquiry",
        "neutral",
        False,
        None,
    )

    update_sql = statements[0][0]
    assert "CASE" in update_sql
    assert result["extracted_name"] == "Sara"


def test_update_customer_route_passes_only_provided_fields(monkeypatch) -> None:
    updates: list[tuple[str, str, dict]] = []
    monkeypatch.setattr(
        whatsapp_web_service,
        "update_customer",
        lambda session, phone, fields, _owner=None: updates.append((session, phone, fields))
        or {"phone_number": phone, **fields},
    )

    response = TestClient(app).patch(
        "/api/whatsapp-web/customers/15551234567?session_id=primary",
        json={"extracted_name": "Sara", "anomaly_flag": False},
    )

    assert response.status_code == 200
    assert updates == [(
        "primary",
        "15551234567",
        {"extracted_name": "Sara", "anomaly_flag": False},
    )]
    assert response.json()["extracted_name"] == "Sara"


def test_delete_customer_route_deletes_thread(monkeypatch) -> None:
    deleted: list[tuple[str, str]] = []
    monkeypatch.setattr(
        whatsapp_web_service,
        "delete_customer",
        lambda session, phone, _owner=None: deleted.append((session, phone)) or True,
    )

    response = TestClient(app).delete(
        "/api/whatsapp-web/customers/15551234567?session_id=primary",
    )

    assert response.status_code == 200
    assert response.json() == {"deleted": True}
    assert deleted == [("primary", "15551234567")]


def test_delete_message_route_deletes_single_message(monkeypatch) -> None:
    deleted: list[tuple[str, int]] = []
    monkeypatch.setattr(
        whatsapp_web_service,
        "delete_message",
        lambda session, message_id, _owner=None: deleted.append((session, message_id)) or True,
    )

    response = TestClient(app).delete("/api/whatsapp-web/messages/42?session_id=primary")

    assert response.status_code == 200
    assert response.json() == {"deleted": True}
    assert deleted == [("primary", 42)]


def test_session_display_name_can_be_updated(monkeypatch) -> None:
    renamed: list[tuple[str, str | None, int | None]] = []
    monkeypatch.setattr(
        whatsapp_web_service,
        "get_session",
        lambda session_id, owner_user_id=None: {
            "session_id": session_id,
            "owner_user_id": owner_user_id,
        },
    )
    monkeypatch.setattr(
        whatsapp_web_service,
        "update_session_display_name",
        lambda session_id, display_name, owner=None: renamed.append(
            (session_id, display_name, owner),
        )
        or {
            "session_id": session_id,
            "display_name": display_name,
            "status": "CONNECTED",
            "phone_number": "15551234567",
            "owner_user_id": owner,
        },
    )
    monkeypatch.setattr(whatsapp_web_service, "publish_event", lambda *_args: None)

    response = TestClient(app).patch(
        "/api/whatsapp-web/sessions/wa_main",
        json={"display_name": "Main phone"},
    )

    assert response.status_code == 200
    assert response.json()["display_name"] == "Main phone"
    assert renamed == [("wa_main", "Main phone", 1)]


@pytest.mark.parametrize(
    ("delete_messages", "expected_messages", "expected_drafts"),
    [(False, 0, 0), (True, 4, 3)],
)
def test_delete_session_transaction_is_scoped_and_optionally_removes_history(
    monkeypatch,
    delete_messages: bool,
    expected_messages: int,
    expected_drafts: int,
) -> None:
    statements: list[tuple[str, tuple]] = []

    class Cursor:
        rowcount = 0

        def execute(self, sql, parameters=()):
            statements.append((sql, tuple(parameters)))
            if sql.lstrip().startswith("SELECT"):
                self.rowcount = 1
            elif "DELETE FROM wa_reply_drafts" in sql:
                self.rowcount = 3
            elif "DELETE FROM wa_messages" in sql:
                self.rowcount = 4
            else:
                self.rowcount = 1

        def fetchone(self):
            return {"session_id": "wa_main"}

    monkeypatch.setattr(
        whatsapp_web_repo,
        "run_transaction",
        lambda operation: operation(Cursor()),
    )

    deleted = whatsapp_web_repo.delete_session(
        "wa_main",
        1,
        delete_messages=delete_messages,
    )

    assert deleted == {
        "deleted_messages": expected_messages,
        "deleted_drafts": expected_drafts,
    }
    assert len(statements) == (4 if delete_messages else 2)
    for sql, parameters in statements:
        assert "owner_user_id = %s" in sql
        assert parameters == (1, "wa_main")
    assert any("DELETE FROM wa_messages" in sql for sql, _ in statements) is delete_messages


def test_delete_session_continues_when_bridge_logout_fails(monkeypatch) -> None:
    monkeypatch.setattr(
        whatsapp_web_service,
        "get_session",
        lambda session_id, owner_user_id=None: {
            "session_id": session_id,
            "owner_user_id": owner_user_id,
        },
    )
    monkeypatch.setattr(
        whatsapp_web_service,
        "logout_bridge_session",
        lambda _session_id: (_ for _ in ()).throw(ConnectionError("bridge offline")),
    )
    deleted: list[tuple[str, int, bool]] = []
    monkeypatch.setattr(
        whatsapp_web_service,
        "delete_session_record",
        lambda session_id, owner_user_id, *, delete_messages: (
            deleted.append((session_id, owner_user_id, delete_messages))
            or {"deleted_messages": 0, "deleted_drafts": 0}
        ),
    )
    monkeypatch.setattr(whatsapp_web_service, "log_error", lambda *_args: None)

    result = whatsapp_web_service.delete_session("wa_main", 1)

    assert result == {
        "deleted": True,
        "session_id": "wa_main",
        "deleted_messages": 0,
        "deleted_drafts": 0,
        "bridge_disconnected": False,
    }
    assert deleted == [("wa_main", 1, False)]


@pytest.mark.parametrize("delete_messages", [False, True])
def test_delete_session_route_passes_history_option_and_returns_counts(
    monkeypatch,
    delete_messages: bool,
) -> None:
    calls: list[tuple[str, int, bool]] = []
    monkeypatch.setattr(
        whatsapp_web_service,
        "delete_session",
        lambda session_id, owner_user_id, *, delete_messages: (
            calls.append((session_id, owner_user_id, delete_messages))
            or {
                "deleted": True,
                "session_id": session_id,
                "deleted_messages": 4 if delete_messages else 0,
                "deleted_drafts": 3 if delete_messages else 0,
                "bridge_disconnected": False,
            }
        ),
    )

    response = TestClient(app).delete(
        f"/api/whatsapp-web/sessions/wa_main?delete_messages={str(delete_messages).lower()}",
    )

    assert response.status_code == 200
    assert response.json()["deleted_messages"] == (4 if delete_messages else 0)
    assert calls == [("wa_main", 1, delete_messages)]


def test_session_mutation_rejects_other_workspace_and_foreign_session(monkeypatch) -> None:
    forbidden = TestClient(app).patch(
        "/api/whatsapp-web/sessions/wa_main?owner_user_id=2",
        json={"display_name": "Other user's session"},
    )
    assert forbidden.status_code == 403

    monkeypatch.setattr(whatsapp_web_service, "get_session", lambda *_args: None)
    not_found = TestClient(app).patch(
        "/api/whatsapp-web/sessions/wa_main",
        json={"display_name": "Foreign session"},
    )
    assert not_found.status_code == 404

    delete_not_found = TestClient(app).delete("/api/whatsapp-web/sessions/wa_main")
    assert delete_not_found.status_code == 404


def test_inbound_storage_skips_automatic_analysis_by_default(monkeypatch) -> None:
    analyzed: list[tuple] = []
    monkeypatch.setattr(
        whatsapp_web_service,
        "insert_message",
        lambda message: ({"id": 13, **message}, True),
    )
    monkeypatch.setattr(whatsapp_web_service, "upsert_customer_profile", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(
        whatsapp_web_service,
        "analyze_inbound_message",
        lambda *args, **kwargs: analyzed.append((args, kwargs)),
    )

    response = whatsapp_web_service.process_webhook({
        "event_type": "inbound_message",
        "session_id": "wa_main",
        "message_id": "inbound-13",
        "conversation_id": "15551234567@s.whatsapp.net",
        "phone_number": "15551234567",
        "text": "Stored without analysis",
    })

    assert response["inserted"] is True
    assert analyzed == []


def test_customer_data_is_scoped_by_session_and_phone(monkeypatch) -> None:
    profiles = {
        (1, "wa_main", "15551234567"): {
            "session_id": "wa_main", "phone_number": "15551234567",
        },
        (1, "wa_backup_1", "15551234567"): {
            "session_id": "wa_backup_1", "phone_number": "15551234567",
        },
    }
    messages = {
        (1, "wa_main", "15551234567"): [
            {"session_id": "wa_main", "text": "main message"},
        ],
        (1, "wa_backup_1", "15551234567"): [
            {"session_id": "wa_backup_1", "text": "backup message"},
        ],
    }
    statements: list[tuple[str, tuple]] = []

    def run_query(sql: str, params=None, fetch=True, **_kwargs):
        bound = tuple(params or ())
        statements.append((sql, bound))
        if (
            "FROM wa_customer_profiles AS profiles" in sql
            and "WHERE profiles.session_id = %s AND profiles.phone_number = %s" in sql
        ):
            profile_key = (bound[2], bound[0], bound[1])
            return [profiles[profile_key]] if profile_key in profiles else []
        if "FROM wa_messages" in sql:
            message_key = (bound[2], bound[0], bound[1])
            return messages.get(message_key, [])
        if "FROM wa_reply_drafts" in sql and "GROUP BY session_id, phone_number" not in sql:
            return []
        if "FROM wa_customer_profiles AS profiles" in sql:
            return [profiles[(bound[0], bound[1], "15551234567")]]
        return []

    monkeypatch.setattr(whatsapp_web_repo, "run_query", run_query)

    main_profile = whatsapp_web_repo.get_customer_profile("wa_main", "15551234567", 1)
    backup_profile = whatsapp_web_repo.get_customer_profile("wa_backup_1", "15551234567", 1)
    main_messages = whatsapp_web_repo.list_customer_messages(
        "wa_main", "15551234567", owner_user_id=1
    )
    backup_messages = whatsapp_web_repo.list_customer_messages(
        "wa_backup_1", "15551234567", owner_user_id=1
    )
    whatsapp_web_repo.list_customer_profiles("wa_main", owner_user_id=1)

    assert main_profile["session_id"] == "wa_main"
    assert backup_profile["session_id"] == "wa_backup_1"
    assert main_messages[0]["text"] == "main message"
    assert backup_messages[0]["text"] == "backup message"
    assert main_messages[0]["session_id"] != backup_messages[0]["session_id"]
    profile_list_sql = statements[-1][0]
    profile_list_params = statements[-1][1]
    assert "sessions.owner_user_id = %s" in profile_list_sql
    assert "owner_user_id = %s" in profile_list_sql
    assert profile_list_params == (1, "wa_main", 1, 200)
    assert "pending.session_id = profiles.session_id" in profile_list_sql
    assert "pending.phone_number = profiles.phone_number" in profile_list_sql
    assert "GROUP BY session_id, phone_number" in profile_list_sql


def test_customer_thread_rejects_cross_user_and_keeps_number_sessions_separate(monkeypatch) -> None:
    phone = "15551234567"
    profiles = {
        (1, "session_1", phone): {"session_id": "session_1", "phone_number": phone},
        (1, "session_2", phone): {"session_id": "session_2", "phone_number": phone},
    }
    messages = {
        (1, "session_1", phone): [{"session_id": "session_1", "text": "Session one"}],
        (1, "session_2", phone): [{"session_id": "session_2", "text": "Session two"}],
    }
    monkeypatch.setattr(
        whatsapp_web_service,
        "get_session",
        lambda session_id, owner_user_id=None: (
            {"owner_user_id": 1}
            if owner_user_id == 1 and session_id in {"session_1", "session_2"}
            else None
        ),
    )
    monkeypatch.setattr(
        whatsapp_web_service,
        "get_customer_profile",
        lambda session_id, phone_number, owner: profiles.get((owner, session_id, phone_number)),
    )
    monkeypatch.setattr(
        whatsapp_web_service,
        "list_customer_messages",
        lambda session_id, phone_number, owner_user_id=None: messages.get(
            (owner_user_id, session_id, phone_number),
            [],
        ),
    )
    monkeypatch.setattr(
        whatsapp_web_service,
        "list_customer_drafts",
        lambda *_args, **_kwargs: [],
    )

    session_one = whatsapp_web_service.customer_thread("session_1", phone, owner_user_id=1)
    session_two = whatsapp_web_service.customer_thread("session_2", phone, owner_user_id=1)

    assert session_one["customer"] != session_two["customer"]
    assert session_one["messages"] == [{"session_id": "session_1", "text": "Session one"}]
    assert session_two["messages"] == [{"session_id": "session_2", "text": "Session two"}]
    with pytest.raises(LookupError):
        whatsapp_web_service.customer_thread("session_1", phone, owner_user_id=2)


def test_customer_listing_route_passes_workspace_owner(monkeypatch) -> None:
    calls: list[tuple[str, int, int]] = []
    monkeypatch.setattr(
        whatsapp_web_service,
        "customers",
        lambda session_id, *, limit, owner_user_id: calls.append(
            (session_id, limit, owner_user_id),
        ) or [],
    )

    response = TestClient(app).get(
        "/api/whatsapp-web/customers?session_id=session_1",
    )

    assert response.status_code == 200
    assert calls == [("session_1", 200, 1)]


def test_send_rate_limit_is_per_session_and_returns_429(monkeypatch) -> None:
    sent_sessions: list[str] = []
    monkeypatch.setattr(whatsapp_web_service.config, "reload_config", lambda: None)
    monkeypatch.setattr(whatsapp_web_service.config, "is_emergency_stopped", lambda: False)
    monkeypatch.setattr(whatsapp_web_service.config, "WA_MAX_SENDS_PER_HOUR", 30)
    monkeypatch.setattr(whatsapp_web_service, "get_system_state", lambda *_args: "false")
    monkeypatch.setattr(whatsapp_web_service, "_assert_session_owner", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(
        whatsapp_web_service,
        "count_recent_outbound_messages",
        lambda session_id, minutes=60, owner_user_id=None: 30 if session_id == "wa_main" else 0,
    )
    monkeypatch.setattr(
        whatsapp_web_service,
        "send_bridge_message",
        lambda session_id, *_args, **_kwargs: sent_sessions.append(session_id)
        or {"message_id": f"outbound-{session_id}"},
    )
    monkeypatch.setattr(
        whatsapp_web_service,
        "insert_message",
        lambda message: ({"id": 1, **message}, True),
    )
    monkeypatch.setattr(whatsapp_web_service, "upsert_customer_profile", lambda *_args, **_kwargs: None)

    client = TestClient(app)
    blocked = client.post(
        "/api/whatsapp-web/messages/send",
        json={
            "session_id": "wa_main",
            "phone_number": "15551234567",
            "text": "At the limit",
        },
    )
    allowed = client.post(
        "/api/whatsapp-web/messages/send",
        json={
            "session_id": "wa_backup_1",
            "phone_number": "15551234567",
            "text": "Separate session quota",
        },
    )

    assert blocked.status_code == 429
    assert "hourly send limit" in blocked.json()["message"]
    assert allowed.status_code == 200
    assert sent_sessions == ["wa_backup_1"]


def test_deepseek_failure_does_not_drop_inbound(monkeypatch) -> None:
    monkeypatch.setattr(whatsapp_web_router.config, "reload_config", lambda: None)
    monkeypatch.setattr(whatsapp_web_router.config, "WA_BRIDGE_SECRET", "")
    monkeypatch.setattr(whatsapp_web_service.config, "reload_config", lambda: None)
    monkeypatch.setattr(
        whatsapp_web_service,
        "insert_message",
        lambda message: ({"id": 44, **message}, True),
    )
    monkeypatch.setattr(whatsapp_web_service, "upsert_customer_profile", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(
        whatsapp_web_service,
        "analyze_inbound_message",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(DeepSeekAPIError("failure")),
    )

    response = TestClient(app).post(
        "/api/whatsapp-web/webhook",
        json={
            "event_type": "inbound_message",
            "session_id": "primary",
            "message_id": "message-failure",
            "conversation_id": "15551234567@s.whatsapp.net",
            "phone_number": "15551234567",
            "text": "I need help",
            "timestamp": 1765843200,
        },
    )

    assert response.status_code == 200
    assert response.json()["inserted"] is True


def test_sse_event_publishing_from_sync_thread() -> None:
    async def verify_event() -> None:
        event_queue = subscribe()
        try:
            await asyncio.to_thread(
                publish_event,
                "inbound_message",
                {"phone_number": "15551234567", "text": "Photo"},
            )
            event = await asyncio.wait_for(event_queue.get(), timeout=1)
            assert event == {
                "event_type": "inbound_message",
                "data": {"phone_number": "15551234567", "text": "Photo"},
            }
        finally:
            unsubscribe(event_queue)

    asyncio.run(verify_event())


def test_media_webhook_stores_media_metadata_and_publishes(monkeypatch) -> None:
    saved: list[dict] = []
    published: list[tuple[str, dict]] = []
    monkeypatch.setattr(
        whatsapp_web_service,
        "insert_message",
        lambda message: (saved.append(dict(message)) or {"id": 51, **message}, True),
    )
    monkeypatch.setattr(whatsapp_web_service, "upsert_customer_profile", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(whatsapp_web_service, "analyze_inbound_message", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(
        whatsapp_web_service,
        "publish_event",
        lambda event_type, data: published.append((event_type, data)),
    )

    result = whatsapp_web_service.process_webhook({
        "event_type": "inbound_message",
        "session_id": "primary",
        "message_id": "photo-1",
        "conversation_id": "15551234567@s.whatsapp.net",
        "phone_number": "15551234567",
        "text": "Product photo",
        "message_type": "image",
        "media_filename": "primary_photo-1.jpg",
        "media_mime": "image/jpeg",
        "timestamp": 1765843200,
    })

    assert result["inserted"] is True
    assert saved[0]["message_type"] == "image"
    assert saved[0]["media_filename"] == "primary_photo-1.jpg"
    assert saved[0]["media_mime"] == "image/jpeg"
    assert published[0][0] == "inbound_message"
    assert published[0][1]["message_id"] == 51


def test_media_send_stores_outbound_and_emergency_stop_blocks_first(monkeypatch) -> None:
    sent: list[tuple] = []
    stored: list[dict] = []
    monkeypatch.setattr(whatsapp_web_service, "_assert_session_owner", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(whatsapp_web_service, "_ensure_session_send_allowed", lambda *_args: None)
    monkeypatch.setattr(
        whatsapp_web_service,
        "send_bridge_message",
        lambda *args, **kwargs: sent.append((args, kwargs))
        or {"message_id": "audio-1", "media_filename": "primary_audio-1.ogg"},
    )
    monkeypatch.setattr(
        whatsapp_web_service,
        "insert_message",
        lambda message: (stored.append(dict(message)) or {"id": 52, **message}, True),
    )
    monkeypatch.setattr(whatsapp_web_service, "upsert_customer_profile", lambda *_args, **_kwargs: None)

    response = TestClient(app).post(
        "/api/whatsapp-web/messages/send-media",
        data={
            "session_id": "primary",
            "phone_number": "15551234567",
            "media_type": "audio",
            "caption": "Voice note",
        },
        files={"file": ("voice.ogg", b"audio-bytes", "audio/ogg")},
    )

    assert response.status_code == 200
    assert sent[0][0] == ("primary", "15551234567", "Voice note")
    assert sent[0][1]["media_type"] == "audio"
    assert stored[0]["direction"] == "OUTBOUND"
    assert stored[0]["message_type"] == "audio"
    assert stored[0]["media_filename"] == "primary_audio-1.ogg"
    assert stored[0]["media_mime"] == "audio/ogg"

    monkeypatch.setattr(
        whatsapp_web_service,
        "_ensure_session_send_allowed",
        lambda *_args: (_ for _ in ()).throw(EmergencyStopError("Emergency stop")),
    )
    response = TestClient(app).post(
        "/api/whatsapp-web/messages/send-media",
        data={
            "session_id": "primary",
            "phone_number": "15551234567",
            "media_type": "image",
        },
        files={"file": ("photo.jpg", b"image-bytes", "image/jpeg")},
    )
    assert response.status_code == 423
    assert len(sent) == 1


def test_wa_messages_media_migration_checks_information_schema(monkeypatch) -> None:
    executed: list[tuple[str, tuple]] = []

    class Cursor:
        def execute(self, statement: str, params=None) -> None:
            executed.append((statement, tuple(params or ())))

        def fetchone(self):
            return None

    monkeypatch.setattr(database_module.config, "MYSQL_DATABASE", "unit_test_db")

    database_module._migrate_whatsapp_media_columns(Cursor())

    checks = [statement for statement, _params in executed if "information_schema.columns" in statement]
    alters = [statement for statement, _params in executed if statement.startswith("ALTER TABLE")]
    assert len(checks) == 3
    assert len(alters) == 3
    assert all("table_schema = %s" in statement for statement in checks)


def test_whatsapp_session_migration_backfills_and_rekeys_legacy_profiles(monkeypatch) -> None:
    executed: list[tuple[str, tuple]] = []

    class LegacyCursor:
        def execute(self, statement: str, params=None) -> None:
            executed.append((statement, tuple(params or ())))

        def fetchone(self):
            return None

        def fetchall(self):
            return [("phone_number",)]

    monkeypatch.setattr(database_module.config, "MYSQL_DATABASE", "unit_test_db")

    database_module._migrate_whatsapp_session_columns(LegacyCursor())

    statements = [statement for statement, _params in executed]
    assert any("ADD COLUMN `display_name` VARCHAR(100) NULL" in statement for statement in statements)
    assert any("ADD COLUMN `session_id` VARCHAR(64) NOT NULL DEFAULT 'wa_main'" in statement for statement in statements)
    assert any(
        "COALESCE(NULLIF(last_session_id, ''), 'wa_main')" in statement
        for statement in statements
    )
    assert any(
        "DROP PRIMARY KEY, ADD PRIMARY KEY (`session_id`, `phone_number`)" in statement
        for statement in statements
    )
    assert any("information_schema.statistics" in statement for statement in statements)


def test_whatsapp_session_migration_is_idempotent_for_composite_key(monkeypatch) -> None:
    executed: list[tuple[str, tuple]] = []

    class CurrentCursor:
        def execute(self, statement: str, params=None) -> None:
            executed.append((statement, tuple(params or ())))

        def fetchone(self):
            return ("present",)

        def fetchall(self):
            return [("session_id",), ("phone_number",)]

    monkeypatch.setattr(database_module.config, "MYSQL_DATABASE", "unit_test_db")

    database_module._migrate_whatsapp_session_columns(CurrentCursor())

    assert not any(statement.startswith("ALTER TABLE") for statement, _params in executed)


def test_captioned_image_is_one_bridge_call_and_one_stored_row(monkeypatch) -> None:
    sent: list[tuple] = []
    stored: list[dict] = []
    monkeypatch.setattr(whatsapp_web_service, "_assert_session_owner", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(whatsapp_web_service, "_ensure_session_send_allowed", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(
        whatsapp_web_service,
        "send_bridge_message",
        lambda *args, **kwargs: sent.append((args, kwargs))
        or {"message_id": "image-caption-1", "media_filename": "primary_image-caption-1.jpg"},
    )
    monkeypatch.setattr(
        whatsapp_web_service,
        "insert_message",
        lambda message: (stored.append(dict(message)) or {"id": 90, **message}, True),
    )
    monkeypatch.setattr(whatsapp_web_service, "upsert_customer_profile", lambda *_args, **_kwargs: None)

    result = whatsapp_web_service.send_media_message(
        "primary",
        "15551234567",
        "image",
        b"jpeg",
        "image/jpeg",
        "This is the caption",
        owner_user_id=1,
    )

    assert result["status"] == "sent"
    assert len(sent) == 1
    assert sent[0][0][2] == "This is the caption"
    assert sent[0][1]["caption"] == "This is the caption"
    assert len(stored) == 1
    assert stored[0]["text"] == "This is the caption"
    assert stored[0]["media_filename"] == "primary_image-caption-1.jpg"


def test_media_download_headers_and_traversal_and_cross_owner(monkeypatch) -> None:
    monkeypatch.setattr(
        whatsapp_web_service,
        "fetch_bridge_media",
        lambda filename: (b"media", "image/jpeg"),
    )
    monkeypatch.setattr(
        whatsapp_web_service,
        "get_media_owner",
        lambda filename: 1,
    )
    response = whatsapp_web_router.fetch_media(
        "primary_photo-1.jpg",
        session_id=None,
        workspace_owner_id=1,
    )

    assert response.media_type == "image/jpeg"
    assert "attachment" in response.headers["Content-Disposition"]
    assert 'filename="primary_photo-1.jpg"' in response.headers["Content-Disposition"]

    monkeypatch.setattr(whatsapp_web_service, "get_media_owner", lambda filename: 2)
    with pytest.raises(HTTPException) as cross_owner:
        whatsapp_web_router.fetch_media(
            "primary_photo-1.jpg",
            session_id=None,
            workspace_owner_id=1,
        )
    assert cross_owner.value.status_code == 404

    with pytest.raises(HTTPException):
        whatsapp_web_router.fetch_media(
            "../secret.jpg",
            session_id=None,
            workspace_owner_id=1,
        )


def test_auto_reply_filters_from_me_groups_status_and_duplicates(monkeypatch) -> None:
    stored: list[dict] = []
    monkeypatch.setattr(
        whatsapp_web_service,
        "insert_message",
        lambda message: (stored.append(dict(message)) or {"id": 91, **message}, True),
    )
    monkeypatch.setattr(whatsapp_web_service, "upsert_customer_profile", lambda *_args, **_kwargs: None)

    base = {
        "event_type": "inbound_message",
        "session_id": "primary",
        "conversation_id": "15551234567@s.whatsapp.net",
        "phone_number": "15551234567",
        "text": "Hello",
    }
    assert whatsapp_web_service.process_webhook({
        **base,
        "message_id": "from-me",
        "from_me": True,
    })["inserted"] is False
    assert whatsapp_web_service.process_webhook({
        **base,
        "message_id": "group",
        "conversation_id": "12345@g.us",
    })["inserted"] is False
    assert whatsapp_web_service.process_webhook({
        **base,
        "message_id": "status",
        "conversation_id": "status@broadcast",
    })["inserted"] is False
    assert stored == []


def test_auto_reply_debounce_combines_rapid_messages(monkeypatch) -> None:
    flushed: list[tuple] = []
    monkeypatch.setattr(
        whatsapp_web_service,
        "get_session",
        lambda *_args, **_kwargs: {"debounce_seconds": 1},
    )

    def flush(owner_user_id: int, session_id: str, phone_number: str) -> dict:
        key = (owner_user_id, session_id, phone_number)
        combined = " ".join(whatsapp_web_service._AI_DEBOUNCE_MESSAGES.pop(key, []))
        flushed.append((owner_user_id, session_id, phone_number, combined))
        return {"sent": False}

    monkeypatch.setattr(whatsapp_web_service, "_flush_ai_auto_reply", flush)
    whatsapp_web_service._schedule_ai_auto_reply(1, "primary", "15551234567", "First")
    whatsapp_web_service._schedule_ai_auto_reply(1, "primary", "15551234567", "Second")

    import time
    time.sleep(1.1)

    assert flushed == [(1, "primary", "15551234567", "First Second")]


def test_explicit_customer_pause_and_resume(monkeypatch) -> None:
    states: list[tuple[int, str, str, bool]] = []
    monkeypatch.setattr(
        whatsapp_web_service,
        "set_customer_ai_paused",
        lambda owner, session, phone, paused: states.append((owner, session, phone, paused))
        or {"paused": paused},
    )
    monkeypatch.setattr(whatsapp_web_service, "_assert_session_owner", lambda *_args, **_kwargs: None)

    paused = whatsapp_web_service.pause_ai_for_conversation(1, "primary", "15551234567")
    resumed = whatsapp_web_service.resume_ai_for_conversation(1, "primary", "15551234567")

    assert paused["paused"] is True
    assert resumed["paused"] is False
    assert states == [
        (1, "primary", "15551234567", True),
        (1, "primary", "15551234567", False),
    ]


def test_ai_unconfigured_visible_error(monkeypatch) -> None:
    from backend.services.capability_hub import CapabilityHubError

    published: list[tuple[str, dict]] = []
    monkeypatch.setattr(
        whatsapp_web_service,
        "ai_is_paused",
        lambda *_args: False,
    )
    monkeypatch.setattr(
        whatsapp_web_service,
        "resolve_provider_runtime",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            CapabilityHubError(
                "missing_secret",
                "No ai_chat socket is configured.",
                capability="ai_chat",
            )
        ),
    )
    monkeypatch.setattr(
        whatsapp_web_service,
        "publish_event",
        lambda event_type, data: published.append((event_type, data)),
    )
    whatsapp_web_service._AI_DEBOUNCE_MESSAGES[(1, "primary", "15551234567")] = [
        "I need help",
    ]

    result = whatsapp_web_service._flush_ai_auto_reply(
        1,
        "primary",
        "15551234567",
    )

    assert result["sent"] is False
    assert "configured" in result["reason"] or "ai_chat" in result["reason"]
    assert published
    assert published[0][0] == "ai_error"


def test_send_media_accepts_caption_within_16mb_and_rejects_oversized(monkeypatch) -> None:
    sent: list[dict] = []
    monkeypatch.setattr(whatsapp_web_service, "_assert_session_owner", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(whatsapp_web_service, "_ensure_session_send_allowed", lambda *_args: None)
    monkeypatch.setattr(
        whatsapp_web_service,
        "send_bridge_message",
        lambda _session, _phone, text, **kwargs: sent.append({
            "text": text,
            "media_type": kwargs["media_type"],
        }) or {"message_id": "media-ok", "media_filename": "primary_photo.jpg"},
    )
    monkeypatch.setattr(
        whatsapp_web_service,
        "insert_message",
        lambda message: ({"id": 99, **message}, True),
    )
    monkeypatch.setattr(whatsapp_web_service, "upsert_customer_profile", lambda *_args, **_kwargs: None)

    client = TestClient(app)
    within = client.post(
        "/api/whatsapp-web/messages/send-media",
        data={
            "session_id": "primary",
            "phone_number": "15551234567",
            "media_type": "image",
            "caption": "A caption",
        },
        files={"file": ("photo.jpg", b"\x00" * 1024, "image/jpeg")},
    )
    assert within.status_code == 200
    assert sent[-1] == {"text": "A caption", "media_type": "image"}

    oversized = client.post(
        "/api/whatsapp-web/messages/send-media",
        data={
            "session_id": "primary",
            "phone_number": "15551234567",
            "media_type": "image",
            "caption": "Too large",
        },
        files={"file": ("photo.jpg", b"\x00" * (16 * 1024 * 1024 + 1), "image/jpeg")},
    )
    assert oversized.status_code == 413
    assert oversized.json()["message"] == "Media file is too large (max 16 MB)."


def test_manual_outbound_reply_does_not_auto_pause(monkeypatch) -> None:
    monkeypatch.setattr(whatsapp_web_service, "_assert_session_owner", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(whatsapp_web_service, "_ensure_session_send_allowed", lambda *_args: None)
    monkeypatch.setattr(
        whatsapp_web_service,
        "send_bridge_message",
        lambda *_args, **_kwargs: {"message_id": "manual-1"},
    )
    monkeypatch.setattr(
        whatsapp_web_service,
        "insert_message",
        lambda message: ({"id": 100, **message}, True),
    )
    monkeypatch.setattr(whatsapp_web_service, "upsert_customer_profile", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(
        whatsapp_web_service,
        "pause_ai_for_conversation",
        lambda *_args: (_ for _ in ()).throw(AssertionError("Manual reply must not pause AI")),
    )

    result = whatsapp_web_service.send_message({
        "session_id": "primary",
        "phone_number": "15551234567",
        "text": "Manual reply",
    }, owner_user_id=1)
    assert result["status"] == "sent"


def test_customer_ai_routes_accept_composite_identifier(monkeypatch) -> None:
    calls: list[tuple[int, str, str]] = []
    monkeypatch.setattr(
        whatsapp_web_service,
        "customer_thread",
        lambda session_id, phone, owner: {"customer": {"session_id": session_id, "phone_number": phone}},
    )
    monkeypatch.setattr(
        whatsapp_web_service,
        "pause_ai_for_conversation",
        lambda owner, session, phone: calls.append((owner, session, phone)) or {"paused": True},
    )
    monkeypatch.setattr(
        whatsapp_web_service,
        "resume_ai_for_conversation",
        lambda owner, session, phone: calls.append((owner, session, phone)) or {"paused": False},
    )

    paused = whatsapp_web_router.pause_customer_ai(
        "primary:15551234567",
        "primary",
        7,
    )
    resumed = whatsapp_web_router.resume_customer_ai(
        "+15551234567",
        "primary",
        7,
    )

    assert paused["ai_paused"] is True
    assert resumed["ai_paused"] is False
    assert calls == [
        (7, "primary", "15551234567"),
        (7, "primary", "15551234567"),
    ]

    with pytest.raises(HTTPException) as mismatch:
        whatsapp_web_router.pause_customer_ai("other:15551234567", "primary", 7)
    assert mismatch.value.status_code == 400
    assert "does not belong" in mismatch.value.detail

    with pytest.raises(HTTPException) as missing:
        whatsapp_web_router.resume_customer_ai("", "primary", 7)
    assert missing.value.status_code == 400
    assert "phone number is required" in missing.value.detail


def test_session_auto_reply_persists_owner_and_session(monkeypatch) -> None:
    states: list[tuple[int, str, bool]] = []
    monkeypatch.setattr(
        whatsapp_web_service,
        "set_session_auto_reply_enabled",
        lambda owner, session, enabled: states.append((owner, session, enabled))
        or {"auto_reply_enabled": enabled},
    )
    monkeypatch.setattr(whatsapp_web_service, "_assert_session_owner", lambda *_args, **_kwargs: None)

    assert whatsapp_web_service.pause_ai_for_session(7, "session_a")["auto_reply_enabled"] is False
    assert whatsapp_web_service.resume_ai_for_session(7, "session_a")["auto_reply_enabled"] is True
    assert whatsapp_web_service.pause_ai_for_session(8, "session_a")["auto_reply_enabled"] is False
    assert states == [
        (7, "session_a", False),
        (7, "session_a", True),
        (8, "session_a", False),
    ]


def test_self_message_commands_toggle_ai_without_ai(monkeypatch) -> None:
    monkeypatch.setattr(
        whatsapp_web_service,
        "get_session",
        lambda session_id, owner=None: {
            "session_id": session_id,
            "owner_user_id": 1,
            "phone_number": "15551234567",
        },
    )
    states: list[bool] = []
    monkeypatch.setattr(
        whatsapp_web_service,
        "set_session_auto_reply_enabled",
        lambda owner, session, enabled: states.append(not enabled) or {"auto_reply_enabled": enabled},
    )
    monkeypatch.setattr(
        whatsapp_web_service,
        "_schedule_ai_auto_reply",
        lambda *_args: (_ for _ in ()).throw(AssertionError("AI must not run for self commands")),
    )

    base = {
        "event_type": "inbound_message",
        "session_id": "primary",
        "conversation_id": "15551234567@s.whatsapp.net",
        "phone_number": "15551234567",
        "from_me": True,
    }
    assert whatsapp_web_service.process_webhook({**base, "text": " pause "})["ai_paused"] is True
    assert whatsapp_web_service.process_webhook({**base, "text": "resume"})["ai_paused"] is False
    assert whatsapp_web_service.process_webhook({**base, "text": "ON"})["ai_paused"] is False
    assert states == [True, False, False]


def test_external_client_pause_message_does_not_pause_ai(monkeypatch) -> None:
    monkeypatch.setattr(
        whatsapp_web_service,
        "get_session",
        lambda session_id, owner=None: {
            "session_id": session_id,
            "owner_user_id": 1,
            "phone_number": "15551234567",
        },
    )
    monkeypatch.setattr(
        whatsapp_web_service,
        "set_session_auto_reply_enabled",
        lambda *_args: (_ for _ in ()).throw(AssertionError("External client must not control AI")),
    )

    result = whatsapp_web_service.process_webhook({
        "event_type": "inbound_message",
        "session_id": "primary",
        "conversation_id": "19998887777@s.whatsapp.net",
        "phone_number": "19998887777",
        "text": "pause",
        "from_me": True,
    })
    assert result["ignored"] == "fromMe external"


def test_phone_normalization_moroccan_formats() -> None:
    assert whatsapp_web_service.normalize_whatsapp_phone("2120709807943") == "212709807943"
    assert whatsapp_web_service.normalize_whatsapp_phone("+212 07 0980 7943") == "212709807943"
    assert whatsapp_web_service.normalize_whatsapp_phone("0709807943") == "212709807943"


def test_admin_phone_pause_resume_status_commands(monkeypatch) -> None:
    states: list[bool] = []
    session_row = {
        "session_id": "primary",
        "owner_user_id": 1,
        "phone_number": "15551234567",
        "admin_phone": "212709807943",
        "display_name": "Main",
        "auto_reply_enabled": True,
    }
    monkeypatch.setattr(
        whatsapp_web_service,
        "get_session",
        lambda session_id, owner=None: dict(session_row),
    )
    monkeypatch.setattr(
        whatsapp_web_service,
        "set_session_auto_reply_enabled",
        lambda owner, session, enabled: (
            states.append(enabled)
            or session_row.update(auto_reply_enabled=enabled)
            or {"auto_reply_enabled": enabled}
        ),
    )
    monkeypatch.setattr(
        whatsapp_web_service,
        "execute_external_call",
        lambda *_args, **_kwargs: {"status": "sent"},
    )
    assert whatsapp_web_service.process_webhook({
        "event_type": "inbound_message",
        "session_id": "primary",
        "conversation_id": "212709807943@s.whatsapp.net",
        "phone_number": "+212 07 0980 7943",
        "text": "pause",
        "from_me": False,
    })["ai_paused"] is True
    assert whatsapp_web_service.process_webhook({
        "event_type": "inbound_message",
        "session_id": "primary",
        "conversation_id": "212709807943@s.whatsapp.net",
        "phone_number": "212709807943",
        "text": "status",
        "from_me": False,
    })["ai_paused"] is True
    assert states == [False]


def test_auto_reply_trace_reports_success_and_send_failure(monkeypatch) -> None:
    monkeypatch.setattr(whatsapp_web_service, "ai_is_paused", lambda *_args: False)
    monkeypatch.setattr(
        whatsapp_web_service,
        "resolve_provider_runtime",
        lambda *_args, **_kwargs: {
            "provider_id": 1,
            "preset": "deepseek",
            "slug": "deepseek",
            "decrypted_vars": {"AI_MODEL_NAME": "deepseek-chat"},
        },
    )
    monkeypatch.setattr(
        whatsapp_web_service,
        "_send_runtime_chat",
        lambda *_args, **_kwargs: "Hello from AI",
    )
    monkeypatch.setattr(
        whatsapp_web_service,
        "_grounded_ai_prompt",
        lambda *_args, **_kwargs: "prompt",
    )
    monkeypatch.setattr(
        whatsapp_web_service,
        "_ensure_session_send_allowed",
        lambda *_args: None,
    )
    monkeypatch.setattr(
        whatsapp_web_service,
        "execute_external_call",
        lambda *_args, **_kwargs: {"message_id": "sent-1"},
    )
    monkeypatch.setattr(
        whatsapp_web_service,
        "insert_message",
        lambda message: ({"id": 99, **message}, True),
    )
    monkeypatch.setattr(whatsapp_web_service, "upsert_customer_profile", lambda *_args, **_kwargs: None)
    persisted_trace: dict = {}
    monkeypatch.setattr(
        whatsapp_web_service,
        "set_auto_reply_trace",
        lambda *_args, **kwargs: persisted_trace.update(kwargs) or dict(persisted_trace),
    )
    whatsapp_web_service._AI_DEBOUNCE_MESSAGES[(1, "primary", "15551234567")] = ["Hello"]
    sent = whatsapp_web_service._flush_ai_auto_reply(1, "primary", "15551234567")
    trace = persisted_trace
    assert sent["sent"] is True
    assert trace["step"] == "4_outbound_send"
    assert trace["status"] == "sent"

    monkeypatch.setattr(
        whatsapp_web_service,
        "execute_external_call",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("bridge unavailable")),
    )
    whatsapp_web_service._AI_DEBOUNCE_MESSAGES[(1, "primary", "15551234567")] = ["Hello again"]
    failed = whatsapp_web_service._flush_ai_auto_reply(1, "primary", "15551234567")
    trace = persisted_trace
    assert failed["sent"] is False
    assert trace["status"] == "failed"
    assert "bridge unavailable" in trace["reason"]


def test_bulk_normalization_dedup_and_cancel(monkeypatch) -> None:
    assert whatsapp_web_service.normalize_bulk_phone_list([
        "2120709807943",
        "+212 07 0980 7943",
        "0709807943",
        "15551234567",
    ]) == ["212709807943", "15551234567"]
    monkeypatch.setattr(whatsapp_web_service, "_assert_session_owner", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(
        whatsapp_web_service,
        "create_bulk_job",
        lambda job_id, owner, session, text, media, mime, dmin, dmax, recipients: {
            "id": job_id,
            "status": "PENDING",
            "recipients": recipients,
        },
    )
    monkeypatch.setattr(whatsapp_web_service, "update_bulk_job", lambda *args, **kwargs: None)
    monkeypatch.setattr(whatsapp_web_service, "get_bulk_job", lambda job_id, owner: {
        "id": job_id,
        "status": "CANCELLED",
        "recipients": [],
        "cancel_requested": True,
    })
    job = whatsapp_web_service.create_bulk_send(
        1,
        "primary",
        ["2120709807943", "2120709807943"],
        "Hello",
    )
    assert job["status"] == "CANCELLED"


def test_non_admin_inbound_triggers_ai_reply_and_records_full_trace(monkeypatch) -> None:
    monkeypatch.setattr(
        whatsapp_web_service,
        "get_session",
        lambda session_id, owner=None: {
            "session_id": session_id,
            "owner_user_id": 1,
            "phone_number": "212600000000",
            "admin_phone": "212611111111",
            "auto_reply_enabled": True,
        },
    )
    monkeypatch.setattr(whatsapp_web_service, "insert_message", lambda message: ({"id": 101, **message}, True))
    monkeypatch.setattr(whatsapp_web_service, "upsert_customer_profile", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(whatsapp_web_service, "ai_is_paused", lambda *_args: False)
    monkeypatch.setattr(whatsapp_web_service, "analyze_inbound_message", lambda *_args, **_kwargs: None)
    scheduled: list[tuple] = []
    monkeypatch.setattr(
        whatsapp_web_service,
        "_schedule_ai_auto_reply",
        lambda owner, session, phone, text: scheduled.append((owner, session, phone, text)),
    )

    result = whatsapp_web_service.process_webhook({
        "event_type": "inbound_message",
        "session_id": "primary",
        "message_id": "normal-client-1",
        "conversation_id": "212700000000@s.whatsapp.net",
        "phone_number": "212700000000",
        "text": "How much is delivery?",
        "timestamp": 1765843200,
    })

    assert result["inserted"] is True
    assert scheduled == [(1, "primary", "212700000000", "How much is delivery?")]
    trace = whatsapp_web_service.get_auto_reply_trace(1, "primary")
    assert trace["step"] == "gate_check"
    assert any(item["step"] == "received" for item in trace["steps"])
    assert any(item["step"] == "gate_check" for item in trace["steps"])


def test_quick_reply_crud_uses_owner_scoped_repository(monkeypatch) -> None:
    rows = [
        {"id": 7, "owner_user_id": 1, "title": "Welcome", "body": "Hello"},
    ]
    monkeypatch.setattr(
        whatsapp_web_service,
        "create_quick_reply",
        lambda owner, title, body: rows.append({
            "id": 8,
            "owner_user_id": owner,
            "title": title,
            "body": body,
        }) or rows[-1],
    )
    monkeypatch.setattr(
        whatsapp_web_service,
        "update_quick_reply",
        lambda owner, reply_id, title, body: next((
            row.update(title=title, body=body) or row
            for row in rows
            if row["owner_user_id"] == owner and row["id"] == reply_id
        ), None),
    )
    monkeypatch.setattr(
        whatsapp_web_service,
        "delete_quick_reply",
        lambda owner, reply_id: next((rows.pop(index) for index, row in enumerate(rows)
                                       if row["owner_user_id"] == owner and row["id"] == reply_id), None) is not None,
    )
    monkeypatch.setattr(whatsapp_web_service, "list_quick_replies", lambda owner: [row for row in rows if row["owner_user_id"] == owner])

    created = whatsapp_web_service.save_quick_reply(1, "New", "Response")
    updated = whatsapp_web_service.update_saved_reply(1, created["id"], "Edited", "Edited response")
    assert updated["title"] == "Edited"
    assert whatsapp_web_service.remove_quick_reply(1, created["id"]) == {"deleted": True}
    assert all(row["owner_user_id"] == 1 for row in whatsapp_web_service.list_saved_replies(1))


def test_session_and_admin_auto_reply_state_stay_synchronized(monkeypatch) -> None:
    monkeypatch.setattr(whatsapp_web_service, "_assert_session_owner", lambda *_args, **_kwargs: None)
    states: list[tuple[int, str, bool]] = []
    session_rows: dict[tuple[int, str], dict] = {(1, "primary"): {
        "owner_user_id": 1,
        "session_id": "primary",
        "auto_reply_enabled": True,
    }}

    monkeypatch.setattr(
        whatsapp_web_service,
        "set_session_auto_reply_enabled",
        lambda owner, session, enabled: (
            states.append((owner, session, enabled))
            or session_rows[(owner, session)].update(
                auto_reply_enabled=enabled,
                ai_paused=not enabled,
            )
            or dict(session_rows[(owner, session)])
        ),
    )

    paused = whatsapp_web_service.pause_ai_for_session(1, "primary")
    assert paused["auto_reply_enabled"] is False
    assert session_rows[(1, "primary")]["ai_paused"] is True
    resumed = whatsapp_web_service.resume_ai_for_session(1, "primary")
    assert resumed["auto_reply_enabled"] is True
    assert states == [(1, "primary", False), (1, "primary", True)]


def test_unknown_customer_inbound_runs_ai_and_sends_reply_without_auto_analyze_setting(monkeypatch) -> None:
    sent: list[tuple[str, str, str]] = []
    ai_calls: list[str] = []
    monkeypatch.setattr(
        whatsapp_web_service,
        "get_session",
        lambda session_id, owner=None: {
            "session_id": session_id,
            "owner_user_id": 1,
            "phone_number": "15550000000",
            "auto_reply_enabled": True,
            "debounce_seconds": 0,
            "ai_system_prompt": "Custom MySQL instructions",
        },
    )
    monkeypatch.setattr(whatsapp_web_service, "ai_is_paused", lambda *_args: False)
    monkeypatch.setattr(
        whatsapp_web_service,
        "insert_message",
        lambda message: ({"id": 321, **message}, True),
    )
    monkeypatch.setattr(whatsapp_web_service, "upsert_customer_profile", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(
        whatsapp_web_service,
        "resolve_provider_runtime",
        lambda *_args, **_kwargs: {
            "provider_id": 9,
            "preset": "deepseek",
            "slug": "deepseek",
            "decrypted_vars": {"AI_MODEL_NAME": "deepseek-chat"},
        },
    )
    monkeypatch.setattr(
        whatsapp_web_service,
        "_grounded_ai_prompt",
        lambda *_args, **_kwargs: "customer prompt",
    )

    def send_runtime_chat(_runtime, _prompt, _model, *, system_prompt=None):
        ai_calls.append(system_prompt or "")
        return "Generated reply"

    monkeypatch.setattr(whatsapp_web_service, "_send_runtime_chat", send_runtime_chat)
    monkeypatch.setattr(whatsapp_web_service, "_ensure_session_send_allowed", lambda *_args: None)
    monkeypatch.setattr(
        whatsapp_web_service,
        "execute_external_call",
        lambda _slug, _operation, callback, **_kwargs: callback(),
    )
    monkeypatch.setattr(
        whatsapp_web_service,
        "send_bridge_message",
        lambda session_id, phone, text: sent.append((session_id, phone, text))
        or {"message_id": "reply-321"},
    )
    monkeypatch.setattr(whatsapp_web_service, "set_auto_reply_trace", lambda *_args, **kwargs: dict(kwargs))
    monkeypatch.setattr(whatsapp_web_service, "publish_event", lambda *_args, **_kwargs: None)

    response = whatsapp_web_service.process_webhook({
        "event_type": "inbound_message",
        "session_id": "primary",
        "message_id": "unknown-1",
        "conversation_id": "19998887777@s.whatsapp.net",
        "phone_number": "19998887777",
        "text": "Hello",
        "timestamp": 1765843200,
    })

    assert response["inserted"] is True
    assert ai_calls == ["Custom MySQL instructions"]
    assert sent == [("primary", "19998887777", "Generated reply")]
