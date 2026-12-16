"""Focused tests for WhatsApp Web webhook, safety, and draft approval."""

import asyncio

from fastapi.testclient import TestClient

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


def test_inbound_webhook_profile_fields_match_customer_profile_columns(monkeypatch) -> None:
    statements: list[tuple[str, tuple]] = []

    def run_query(sql: str, params=None, fetch=True, **_kwargs):
        statements.append((sql, tuple(params or ())))
        if "SELECT * FROM wa_customer_profiles" in sql:
            return [{"phone_number": "15551234567"}]
        return []

    monkeypatch.setattr(whatsapp_web_repo, "run_query", run_query)
    monkeypatch.setattr(whatsapp_web_service.config, "WA_AUTO_ANALYZE", False)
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

    insert_sql, insert_params = statements[0]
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
    monkeypatch.setattr(whatsapp_web_service, "_ensure_session_send_allowed", lambda _session: None)
    monkeypatch.setattr(
        whatsapp_web_service,
        "get_reply_draft",
        lambda _draft_id, _session_id: dict(draft),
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
        lambda session, phone, fields: updates.append((session, phone, fields))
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
        lambda session, phone: deleted.append((session, phone)) or True,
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
        lambda session, message_id: deleted.append((session, message_id)) or True,
    )

    response = TestClient(app).delete("/api/whatsapp-web/messages/42?session_id=primary")

    assert response.status_code == 200
    assert response.json() == {"deleted": True}
    assert deleted == [("primary", 42)]


def test_session_display_name_can_be_updated(monkeypatch) -> None:
    renamed: list[tuple[str, str | None]] = []
    monkeypatch.setattr(
        whatsapp_web_service,
        "update_session_display_name",
        lambda session_id, display_name: renamed.append((session_id, display_name))
        or {
            "session_id": session_id,
            "display_name": display_name,
            "status": "CONNECTED",
            "phone_number": "15551234567",
        },
    )
    monkeypatch.setattr(whatsapp_web_service, "publish_event", lambda *_args: None)

    response = TestClient(app).patch(
        "/api/whatsapp-web/sessions/wa_main",
        json={"display_name": "Main phone"},
    )

    assert response.status_code == 200
    assert response.json()["display_name"] == "Main phone"
    assert renamed == [("wa_main", "Main phone")]


def test_inbound_storage_skips_automatic_analysis_by_default(monkeypatch) -> None:
    analyzed: list[tuple] = []
    monkeypatch.setattr(whatsapp_web_service.config, "WA_AUTO_ANALYZE", False)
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
        "wa_main": {"session_id": "wa_main", "phone_number": "15551234567"},
        "wa_backup_1": {"session_id": "wa_backup_1", "phone_number": "15551234567"},
    }
    messages = {
        "wa_main": [{"session_id": "wa_main", "text": "main message"}],
        "wa_backup_1": [{"session_id": "wa_backup_1", "text": "backup message"}],
    }
    statements: list[tuple[str, tuple]] = []

    def run_query(sql: str, params=None, fetch=True, **_kwargs):
        bound = tuple(params or ())
        statements.append((sql, bound))
        if "FROM wa_customer_profiles" in sql and "WHERE session_id = %s AND phone_number = %s" in sql:
            return [profiles[bound[0]]] if bound[0] in profiles else []
        if "FROM wa_messages" in sql:
            return messages.get(bound[0], [])
        if "FROM wa_reply_drafts" in sql and "GROUP BY session_id, phone_number" not in sql:
            return []
        if "FROM wa_customer_profiles AS profiles" in sql:
            return [profiles[bound[0]]]
        return []

    monkeypatch.setattr(whatsapp_web_repo, "run_query", run_query)

    main_profile = whatsapp_web_repo.get_customer_profile("wa_main", "15551234567")
    backup_profile = whatsapp_web_repo.get_customer_profile("wa_backup_1", "15551234567")
    main_messages = whatsapp_web_repo.list_customer_messages("wa_main", "15551234567")
    backup_messages = whatsapp_web_repo.list_customer_messages("wa_backup_1", "15551234567")
    whatsapp_web_repo.list_customer_profiles("wa_main")

    assert main_profile["session_id"] == "wa_main"
    assert backup_profile["session_id"] == "wa_backup_1"
    assert main_messages[0]["text"] == "main message"
    assert backup_messages[0]["text"] == "backup message"
    profile_list_sql = statements[-1][0]
    assert "pending.session_id = profiles.session_id" in profile_list_sql
    assert "pending.phone_number = profiles.phone_number" in profile_list_sql
    assert "GROUP BY session_id, phone_number" in profile_list_sql


def test_send_rate_limit_is_per_session_and_returns_429(monkeypatch) -> None:
    sent_sessions: list[str] = []
    monkeypatch.setattr(whatsapp_web_service.config, "reload_config", lambda: None)
    monkeypatch.setattr(whatsapp_web_service.config, "is_emergency_stopped", lambda: False)
    monkeypatch.setattr(whatsapp_web_service.config, "WA_MAX_SENDS_PER_HOUR", 30)
    monkeypatch.setattr(whatsapp_web_service, "get_system_state", lambda *_args: "false")
    monkeypatch.setattr(
        whatsapp_web_service,
        "count_recent_outbound_messages",
        lambda session_id, minutes=60: 30 if session_id == "wa_main" else 0,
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
    monkeypatch.setattr(whatsapp_web_service.config, "WA_AUTO_ANALYZE", True)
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
    monkeypatch.setattr(whatsapp_web_service.config, "WA_AUTO_ANALYZE", False)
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
    monkeypatch.setattr(whatsapp_web_service, "_ensure_session_send_allowed", lambda _session: None)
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
        lambda _session: (_ for _ in ()).throw(EmergencyStopError("Emergency stop")),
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
