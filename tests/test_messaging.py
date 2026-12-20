"""Focused tests for Meta messaging webhooks and outbound delivery."""

from fastapi.testclient import TestClient

from backend.main import app
from backend.services import messaging as messaging_service
from backend.services.sync_service import EmergencyStopError
from providers.meta import messaging as meta_messaging


def test_messaging_credentials_use_top_level_decrypted_provider_variables(
    monkeypatch,
) -> None:
    registry = {
        "provider": {"id": 42},
        "variables": [
            {"var_key": "META_WHATSAPP_TOKEN", "masked_value": "****token"},
            {"var_key": "META_API_VERSION", "masked_value": "****version"},
            {"var_key": "META_APP_ID", "masked_value": "****app"},
            {
                "var_key": "META_WHATSAPP_PHONE_ID_1",
                "masked_value": "****phone",
            },
            {
                "var_key": "META_WHATSAPP_VERIFY_TOKEN",
                "masked_value": "****verify",
            },
        ],
        "META_WHATSAPP_TOKEN": "synthetic-whatsapp-token",
        "META_API_VERSION": "v22.0",
        "META_APP_ID": "synthetic-app-id",
        "META_WHATSAPP_PHONE_ID_1": "synthetic-phone-id",
        "META_WHATSAPP_VERIFY_TOKEN": "synthetic-verify-token",
    }
    monkeypatch.setattr(
        meta_messaging,
        "get_provider_runtime_config",
        lambda provider_key: registry if provider_key == "meta-whatsapp" else None,
    )

    credentials = meta_messaging.resolve_messaging_credentials("WHATSAPP")

    assert credentials == {
        "provider_id": 42,
        "access_token": "synthetic-whatsapp-token",
        "api_version": "v22.0",
        "app_id": "synthetic-app-id",
        "phone_number_ids": ["synthetic-phone-id"],
        "verify_token": "synthetic-verify-token",
    }


def test_messaging_variables_map_uses_value_fallback_and_top_level_keys() -> None:
    variables = meta_messaging._variables_map({
        "variables": [
            {"var_key": "META_APP_ID", "value": "synthetic-item-app-id"},
            {"var_key": "META_API_VERSION", "masked_value": "****version"},
        ],
        "META_API_VERSION": "v22.0",
        "META_ACCESS_TOKEN": "synthetic-top-level-token",
    })

    assert variables == {
        "META_APP_ID": "synthetic-item-app-id",
        "META_API_VERSION": "v22.0",
        "META_ACCESS_TOKEN": "synthetic-top-level-token",
    }


def test_outbound_messaging_resolves_owner_scoped_noyau_socket(monkeypatch) -> None:
    monkeypatch.setattr(
        messaging_service,
        "resolve_provider_runtime",
        lambda owner, capability: {
            "provider_id": 58,
            "decrypted_vars": {
                "WHATSAPP_ACCESS_TOKEN": "synthetic-noyau-whatsapp-token",
                "WHATSAPP_PHONE_NUMBER_ID": "phone-58",
                "WHATSAPP_WEBHOOK_VERIFY_TOKEN": "synthetic-verify-token",
                "META_API_VERSION": "v26.0",
            },
        } if (owner, capability) == (58, "whatsapp_cloud") else None,
    )

    credentials = messaging_service.resolve_messaging_credentials("WHATSAPP", 58)

    assert credentials["provider_id"] == 58
    assert credentials["access_token"] == "synthetic-noyau-whatsapp-token"
    assert credentials["phone_number_ids"] == ["phone-58"]
    assert credentials["verify_token"] == "synthetic-verify-token"


def test_webhook_challenge_verification(monkeypatch) -> None:
    monkeypatch.setattr(
        messaging_service,
        "get_webhook_verify_token",
        lambda: "synthetic-webhook-token",
    )
    with TestClient(app) as client:
        matched = client.get(
            "/api/messaging/webhook",
            params={
                "hub.mode": "subscribe",
                "hub.verify_token": "synthetic-webhook-token",
                "hub.challenge": "challenge-123",
            },
        )
        rejected = client.get(
            "/api/messaging/webhook",
            params={
                "hub.mode": "subscribe",
                "hub.verify_token": "wrong-token",
                "hub.challenge": "challenge-123",
            },
        )

    assert matched.status_code == 200
    assert matched.text == "challenge-123"
    assert rejected.status_code == 403


def test_inbound_whatsapp_webhook_stores_message(monkeypatch) -> None:
    channels: list[dict] = []
    messages: list[dict] = []
    monkeypatch.setattr(
        messaging_service,
        "upsert_channel",
        lambda channel: channels.append(dict(channel)) or {"id": 7, **channel},
    )
    monkeypatch.setattr(
        messaging_service,
        "insert_message",
        lambda message: messages.append(dict(message)) or {"id": 11, **message},
    )

    payload = {
        "entry": [{
            "changes": [{
                "value": {
                    "metadata": {"phone_number_id": "phone-123"},
                    "messages": [{
                        "id": "wamid-123",
                        "from": "15551234567",
                        "type": "text",
                        "text": {"body": "Hello from WhatsApp"},
                    }],
                }
            }]
        }]
    }
    with TestClient(app) as client:
        response = client.post("/api/messaging/webhook", json=payload)

    assert response.status_code == 200
    assert response.json() == {"stored": 1}
    assert channels[0]["platform"] == "WHATSAPP"
    assert messages[0]["external_message_id"] == "wamid-123"
    assert messages[0]["body"] == "Hello from WhatsApp"


def test_outbound_whatsapp_send_is_mocked_and_stored(monkeypatch) -> None:
    monkeypatch.setattr(
        messaging_service,
        "resolve_messaging_credentials",
        lambda platform, _owner_user_id=None: {
            "provider_id": 9,
            "access_token": "synthetic-whatsapp-token",
            "phone_number_ids": ["phone-123"],
        },
    )
    sent: dict = {}
    monkeypatch.setattr(
        messaging_service,
        "send_whatsapp_text",
        lambda phone, recipient, text, token: sent.update({
            "phone": phone,
            "recipient": recipient,
            "text": text,
            "token": token,
        }) or {"messages": [{"id": "wamid-outbound"}]},
    )
    monkeypatch.setattr(
        messaging_service,
        "upsert_channel",
        lambda channel: {"id": 14, **channel},
    )
    monkeypatch.setattr(
        messaging_service,
        "insert_message",
        lambda message: {"id": 22, **message},
    )

    with TestClient(app) as client:
        response = client.post(
            "/api/messaging/send",
            json={
                "platform": "WHATSAPP",
                "to_number": "15559876543",
                "text": "Outbound test",
            },
        )

    assert response.status_code == 200
    assert sent["phone"] == "phone-123"
    assert sent["recipient"] == "15559876543"
    assert response.json()["message_id"] == "wamid-outbound"


def test_outbound_facebook_send_is_mocked(monkeypatch) -> None:
    monkeypatch.setattr(
        messaging_service,
        "resolve_messaging_credentials",
        lambda platform, _owner_user_id=None: {
            "provider_id": 10,
            "access_token": "synthetic-page-token",
        },
    )
    sent: dict = {}
    monkeypatch.setattr(
        messaging_service,
        "send_page_message",
        lambda recipient, text, token: sent.update({
            "recipient": recipient,
            "text": text,
            "token": token,
        }) or {"message_id": "fb-outbound"},
    )
    monkeypatch.setattr(
        messaging_service,
        "upsert_channel",
        lambda channel: {"id": 15, **channel},
    )
    monkeypatch.setattr(
        messaging_service,
        "insert_message",
        lambda message: {"id": 23, **message},
    )

    with TestClient(app) as client:
        response = client.post(
            "/api/messaging/send",
            json={
                "platform": "FACEBOOK",
                "recipient_id": "page-recipient",
                "text": "Facebook test",
            },
        )

    assert response.status_code == 200
    assert sent["recipient"] == "page-recipient"
    assert response.json()["message_id"] == "fb-outbound"


def test_emergency_stop_blocks_messaging_send(monkeypatch) -> None:
    monkeypatch.setattr(messaging_service.config, "reload_config", lambda: None)
    monkeypatch.setattr(messaging_service.config, "EMERGENCY_STOP", False)
    monkeypatch.setattr(
        messaging_service,
        "get_system_state",
        lambda _key, _default: "true",
    )

    try:
        messaging_service.send_message({
            "platform": "WHATSAPP",
            "recipient_id": "15551234567",
            "text": "Blocked",
        })
    except EmergencyStopError:
        pass
    else:
        raise AssertionError("Emergency stop should block messaging sends.")
