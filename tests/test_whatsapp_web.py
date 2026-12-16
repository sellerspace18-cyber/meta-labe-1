"""Focused tests for WhatsApp Web webhook, safety, and draft approval."""

from fastapi.testclient import TestClient

from backend.main import app
from backend.routers import whatsapp_web as whatsapp_web_router
from backend.services import whatsapp_web as whatsapp_web_service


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
        lambda phone, values, **kwargs: profile_updates.append({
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
        "conversation_id": "15551234567@s.whatsapp.net",
        "phone_number": "15551234567",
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
    assert profile_updates[0]["phone"] == "15551234567"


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
    monkeypatch.setattr(whatsapp_web_service, "_ensure_send_allowed", lambda: None)
    monkeypatch.setattr(
        whatsapp_web_service,
        "get_reply_draft",
        lambda _draft_id: dict(draft),
    )

    def update_draft(draft_id: int, **values: object) -> dict:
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
        json={"edited_text": "Edited response"},
    )

    assert response.status_code == 200
    assert sent == [("primary", "15551234567", "Edited response")]
    assert messages[0]["direction"] == "OUTBOUND"
    assert messages[0]["text"] == "Edited response"
    assert updates[-1]["status"] == "APPROVED_SENT"
    assert updates[-1]["final_sent"] == "Edited response"
