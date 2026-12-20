"""Focused tests for encrypted configuration vault persistence."""

from datetime import datetime, timezone
from unittest.mock import Mock

from fastapi.testclient import TestClient

from backend.main import app
from backend.routers import connections as connections_router
from backend.routers import vault as vault_router
from backend.services.auth import require_auth
from backend.services import vault as vault_service
from database import crypto, vault_repo


def _configure_encryption(monkeypatch) -> None:
    monkeypatch.setattr(crypto.config, "reload_config", lambda: None)
    monkeypatch.setattr(crypto.config, "APP_ENCRYPTION_KEY", "synthetic-vault-encryption-key")
    monkeypatch.setattr(crypto.config, "MYSQL_PASSWORD", "synthetic-db-password")


def _vault_row(**overrides: object) -> dict[str, object]:
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    return {
        "id": 3,
        "config_key": "OPENAI_API_KEY",
        "category": "AI",
        "encrypted_value": "encrypted-value",
        "last4": "cret",
        "is_secret": True,
        "status": "ACTIVE",
        "note": None,
        "updated_by": "test-admin",
        "created_at": now,
        "updated_at": now,
        **overrides,
    }


def test_vault_encrypts_and_explicit_reveal_decrypts(monkeypatch) -> None:
    _configure_encryption(monkeypatch)
    stored = _vault_row(encrypted_value=crypto.encrypt_secret("synthetic-key-1234"))
    monkeypatch.setattr(
        vault_repo,
        "fetch_all",
        lambda _table, *_args, **_kwargs: [stored],
    )

    revealed = vault_repo.reveal_vault_item("OPENAI_API_KEY")

    assert revealed == {"config_key": "OPENAI_API_KEY", "value": "synthetic-key-1234"}
    assert stored["encrypted_value"] != revealed["value"]


def test_rotation_archives_previous_value_before_update(monkeypatch) -> None:
    _configure_encryption(monkeypatch)
    previous = _vault_row()
    updated = _vault_row(encrypted_value="new-encrypted-value", last4="9876")
    cursor = Mock()
    cursor.fetchone.side_effect = [previous, updated]
    statements: list[str] = []

    def execute(statement, _params=()):
        statements.append(" ".join(statement.split()))

    cursor.execute.side_effect = execute
    monkeypatch.setattr(
        vault_repo,
        "run_transaction",
        lambda operation: operation(cursor),
    )

    result = vault_repo.save_vault_item(
        "OPENAI_API_KEY",
        "synthetic-new-key-9876",
        category="AI",
        changed_by="test-admin",
    )

    assert "INSERT INTO config_vault_history" in statements[1]
    assert "UPDATE config_vault" in statements[2]
    assert cursor.execute.call_args_list[1].args[1][4] == "ROTATED"
    assert result["value"] == "••••9876"
    assert "synthetic-new-key-9876" not in repr(result)


def test_vault_listing_never_returns_plaintext(monkeypatch) -> None:
    monkeypatch.setattr(
        vault_repo,
        "fetch_all",
        lambda _table, **_kwargs: [
            _vault_row(encrypted_value="synthetic-encrypted-secret", last4="abcd"),
            _vault_row(
                id=4,
                config_key="AI_MODEL",
                category="AI",
                encrypted_value="synthetic-encrypted-model",
                last4="mini",
                is_secret=False,
            ),
        ],
    )

    items = vault_repo.list_vault_items()

    assert [item["value"] for item in items] == ["••••abcd", "••••mini"]
    assert all("encrypted_value" not in item for item in items)
    assert "synthetic-encrypted-secret" not in repr(items)


def test_authenticated_vault_reveal_returns_secret_only_on_request(monkeypatch) -> None:
    monkeypatch.setattr(
        vault_router.vault_service,
        "reveal_vault_item",
        lambda config_key: {
            "config_key": config_key,
            "value": "synthetic-explicit-reveal-value",
        },
    )

    response = TestClient(app).post("/api/vault/OPENAI_API_KEY/reveal")

    assert response.status_code == 200
    assert response.json() == {
        "config_key": "OPENAI_API_KEY",
        "value": "synthetic-explicit-reveal-value",
    }


def test_vault_reveal_requires_authentication() -> None:
    app.dependency_overrides.pop(require_auth, None)

    response = TestClient(app).post("/api/vault/OPENAI_API_KEY/reveal")

    assert response.status_code == 401


def test_authenticated_meta_token_reveal_route(monkeypatch) -> None:
    monkeypatch.setattr(
        connections_router,
        "reveal_connection_secrets",
        lambda connection_id, _workspace_owner_id: {
            "access_token": "synthetic-meta-reveal-token",
            "app_secret": "synthetic-meta-reveal-secret",
        },
    )

    response = TestClient(app).post("/api/connections/7/reveal")

    assert response.status_code == 200
    assert response.json() == {
        "connection_id": 7,
        "access_token": "synthetic-meta-reveal-token",
        "app_secret": "synthetic-meta-reveal-secret",
    }


def test_ai_settings_prefer_vault_over_environment(monkeypatch) -> None:
    monkeypatch.setattr(vault_service.config, "reload_config", lambda: None)
    monkeypatch.setattr(vault_service.config, "AI_PROVIDER", "gemini")
    monkeypatch.setattr(vault_service.config, "AI_MODEL", "environment-model")
    values = {
        "AI_PROVIDER": "openai",
        "AI_MODEL": "vault-model",
        "OPENAI_API_KEY": "synthetic-vault-openai-key",
    }
    monkeypatch.setattr(
        vault_service,
        "get_vault_value",
        lambda config_key: values.get(config_key),
    )

    settings = vault_service.resolve_ai_settings()

    assert settings == {
        "provider": "openai",
        "model": "vault-model",
        "api_key": "synthetic-vault-openai-key",
    }
