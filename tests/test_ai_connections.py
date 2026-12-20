"""Focused tests for encrypted AI provider connections and their routes."""

from datetime import datetime, timezone
import re
from unittest.mock import Mock

from fastapi.testclient import TestClient

from backend.main import app
from backend.routers import ai_connections as ai_connections_router
from backend.services import ai_agent
from backend.services.auth import require_auth
from database import ai_connections_repo, crypto


def _ai_row(**overrides: object) -> dict[str, object]:
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    return {
        "id": 12,
        "provider_name": "OPENAI",
        "token_name": "OpenAI API Key",
        "model_name": "gpt-test",
        "base_url": "https://api.example.test",
        "api_key_encrypted": "encrypted-openai-key",
        "key_last4": "cret",
        "status": "ACTIVE",
        "enabled": True,
        "is_default": True,
        "last_verified_at": None,
        "created_at": now,
        "updated_at": now,
        **overrides,
    }


def _configure_encryption(monkeypatch) -> None:
    monkeypatch.setattr(crypto.config, "reload_config", lambda: None)
    monkeypatch.setattr(crypto.config, "APP_ENCRYPTION_KEY", "synthetic-ai-encryption-key")
    monkeypatch.setattr(crypto.config, "MYSQL_PASSWORD", "synthetic-db-password")


def test_ai_create_encrypts_and_masks_api_key(monkeypatch) -> None:
    _configure_encryption(monkeypatch)
    encrypted_key = crypto.encrypt_secret("synthetic-openai-key-1234")
    saved = _ai_row(api_key_encrypted=encrypted_key, key_last4="1234")
    archived_default = _ai_row(id=5, provider_name="GEMINI", token_name="Gemini Key")
    statements: list[str] = []

    class Cursor:
        lastrowid = 12

        def execute(self, sql, *_args, **_kwargs):
            statements.append(" ".join(sql.split()))

        def fetchone(self):
            return dict(saved)

        def fetchall(self):
            return [dict(archived_default)]

    cursor = Cursor()
    monkeypatch.setattr(ai_connections_repo, "run_transaction", lambda operation: operation(cursor))

    result = ai_connections_repo.create_ai_connection({
        "provider_name": "OPENAI",
        "token_name": "OpenAI API Key",
        "model_name": "gpt-test",
        "api_key": "synthetic-openai-key-1234",
        "is_default": True,
    })

    assert result["key_last4"] == "1234"
    assert result["has_api_key"] is True
    assert "api_key_encrypted" not in result
    assert "synthetic-openai-key-1234" not in repr(result)
    assert any("INSERT INTO ai_connection_history" in sql for sql in statements)


def test_ai_update_archives_previous_key_transactionally(monkeypatch) -> None:
    current = _ai_row()
    statements: list[tuple[str, tuple[object, ...]]] = []

    class Cursor:
        def execute(self, sql, params=()):
            statements.append((" ".join(sql.split()), tuple(params)))
            if sql.startswith("UPDATE ai_connections SET") and "WHERE id = %s" in sql:
                columns = re.findall(r"`([^`]+)` = %s", sql.split("WHERE", maxsplit=1)[0])
                current.update(dict(zip(columns, params)))

        def fetchone(self):
            return dict(current)

    cursor = Cursor()
    monkeypatch.setattr(ai_connections_repo, "run_transaction", lambda operation: operation(cursor))

    result = ai_connections_repo.update_ai_connection(
        12,
        {"api_key": "synthetic-rotated-key-9876", "model_name": "gpt-new"},
        change_reason="Key rotation",
        changed_by="test-user",
    )

    archive_sql, archive_params = statements[1]
    assert "INSERT INTO ai_connection_history" in archive_sql
    assert archive_params[0] == 12
    assert archive_params[5] == "encrypted-openai-key"
    assert archive_params[8:11] == ("Key rotation", None, "test-user")
    assert result is not None
    assert result["key_last4"] == "9876"
    assert result["model_name"] == "gpt-new"


def test_ai_delete_archives_before_removal(monkeypatch) -> None:
    statements: list[str] = []

    class Cursor:
        def execute(self, sql, _params=()):
            statements.append(" ".join(sql.split()))

        def fetchone(self):
            return _ai_row()

    cursor = Cursor()
    monkeypatch.setattr(ai_connections_repo, "run_transaction", lambda operation: operation(cursor))

    assert ai_connections_repo.delete_ai_connection(12, changed_by="test-user") is True
    assert "INSERT INTO ai_connection_history" in statements[1]
    assert statements[2] == "DELETE FROM ai_connections WHERE id = %s"


def test_ai_env_import_creates_default_and_is_idempotent(monkeypatch) -> None:
    monkeypatch.setattr(ai_connections_repo.config, "reload_config", lambda: None)
    monkeypatch.setattr(
        ai_connections_repo.config,
        "AI_ENDPOINTS",
        {"openai": "https://api.example.test/v1"},
    )
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-openai-import-key")
    monkeypatch.setenv("AI_MODEL", "gpt-import-test")
    monkeypatch.setenv("AI_PROVIDER", "openai")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    existing: dict[str, object] = {}
    created: list[dict[str, object]] = []
    updated = Mock()

    def fetch_all(_table, *_args, **_kwargs):
        return [dict(existing)] if existing else []

    def create(values):
        created.append(dict(values))
        existing.update({
            "id": 12,
            "provider_name": values["provider_name"],
            "token_name": values["token_name"],
            "model_name": values["model_name"],
            "base_url": values["base_url"],
            "api_key_encrypted": "synthetic-encrypted-key",
            "key_last4": "key",
            "status": values["status"],
            "enabled": values["enabled"],
            "is_default": values["is_default"],
            "last_verified_at": None,
            "created_at": datetime.now(timezone.utc).replace(tzinfo=None),
            "updated_at": datetime.now(timezone.utc).replace(tzinfo=None),
        })
        return {"id": 12, "provider_name": values["provider_name"]}

    monkeypatch.setattr(ai_connections_repo, "fetch_all", fetch_all)
    monkeypatch.setattr(ai_connections_repo, "create_ai_connection", create)
    monkeypatch.setattr(ai_connections_repo, "update_ai_connection", updated)
    monkeypatch.setattr(
        ai_connections_repo,
        "decrypt_secret",
        lambda _value: "synthetic-openai-import-key",
    )

    first = ai_connections_repo.import_env_ai_connections()
    second = ai_connections_repo.import_env_ai_connections()

    assert first == [{"id": 12, "provider_name": "OPENAI"}]
    assert len(created) == 1
    assert created[0]["is_default"] is True
    assert created[0]["model_name"] == "gpt-import-test"
    assert second[0]["id"] == 12
    updated.assert_not_called()


def test_ai_connection_routes_support_crud_without_returning_key(monkeypatch) -> None:
    item = {
        key: value
        for key, value in _ai_row().items()
        if key != "api_key_encrypted"
    }
    item["has_api_key"] = True
    service = ai_connections_router.ai_connections_service
    monkeypatch.setattr(service, "list_ai_connections", lambda *_args: [dict(item)])
    monkeypatch.setattr(
        service,
        "create_ai_connection",
        lambda _values, *_args: dict(item),
    )
    monkeypatch.setattr(
        service,
        "update_ai_connection",
        lambda _id, _values, **_kwargs: dict(item),
    )
    monkeypatch.setattr(service, "delete_ai_connection", lambda *_args, **_kwargs: True)

    client = TestClient(app)
    listed = client.get("/api/ai-connections")
    assert listed.status_code == 200
    assert listed.json()["connections"][0]["has_api_key"] is True
    assert "api_key_encrypted" not in listed.text
    assert "encrypted-openai-key" not in listed.text

    created = client.post("/api/ai-connections", json={
        "provider_name": "OPENAI",
        "token_name": "OpenAI API Key",
        "api_key": "synthetic-create-key",
    })
    assert created.status_code == 201
    assert "synthetic-create-key" not in created.text

    updated = client.patch("/api/ai-connections/12", json={
        "token_name": "Rotated OpenAI Key",
        "change_reason": "Rotation",
    })
    assert updated.status_code == 200
    assert client.delete("/api/ai-connections/12").json() == {"deleted": True}


def test_authenticated_ai_reveal_and_history_routes(monkeypatch) -> None:
    monkeypatch.setattr(
        ai_connections_router.ai_connections_service,
        "reveal_ai_connection_secrets",
        lambda _id, *_args: {"api_key": "synthetic-explicit-ai-key"},
    )
    monkeypatch.setattr(
        ai_connections_router.ai_connections_service,
        "get_ai_connection_history",
        lambda _id, *_args: [{
            "id": 4,
            "connection_id": 12,
            "provider_name": "OPENAI",
            "token_name": "OpenAI API Key",
            "model_name": "gpt-test",
            "base_url": "https://api.example.test",
            "key_last4": "cret",
            "status": "ACTIVE",
            "change_reason": "Key rotation",
            "last_error": None,
            "changed_by": "test-user",
            "created_at": datetime.now(timezone.utc).replace(tzinfo=None),
        }],
    )

    client = TestClient(app)
    revealed = client.post("/api/ai-connections/12/reveal")
    assert revealed.status_code == 200
    assert revealed.json() == {
        "connection_id": 12,
        "api_key": "synthetic-explicit-ai-key",
    }
    history = client.get("/api/ai-connections/12/history")
    assert history.status_code == 200
    assert history.json()["history"][0]["change_reason"] == "Key rotation"


def test_ai_reveal_requires_authentication(monkeypatch) -> None:
    app.dependency_overrides.pop(require_auth, None)
    monkeypatch.setattr(
        ai_connections_router.ai_connections_service,
        "reveal_ai_connection_secrets",
        lambda _id: {"api_key": "synthetic-explicit-ai-key"},
    )

    response = TestClient(app).post("/api/ai-connections/12/reveal")

    assert response.status_code == 401


def test_ai_agent_resolves_and_uses_deepseek_from_noyau(monkeypatch) -> None:
    runtime = {
        "provider_id": 41,
        "slug": "deepseek-workspace",
        "name": "DeepSeek",
        "preset": "deepseek",
        "base_url": "https://api.deepseek.com",
        "headers": {
            "Authorization": "Bearer synthetic-noyau-deepseek-key",
            "Content-Type": "application/json",
        },
        "params": {},
        "decrypted_vars": {
            "DEEPSEEK_API_KEY": "synthetic-noyau-deepseek-key",
            "AI_MODEL_NAME": "deepseek-chat",
        },
        "capabilities": ["ai_chat"],
    }
    resolve = Mock(return_value=runtime)
    monkeypatch.setattr(ai_agent, "resolve_provider_runtime", resolve)
    monkeypatch.setattr(
        ai_agent,
        "execute_external_call",
        lambda _provider, _operation, action, **_kwargs: action(),
    )
    saved_messages = []

    def create_message(provider_slug, model_name, role, content, status="SENT", error_detail=None):
        saved = {
            "id": len(saved_messages) + 1,
            "provider_slug": provider_slug,
            "model_name": model_name,
            "role": role,
            "content": content,
            "status": status,
            "error_detail": error_detail,
        }
        saved_messages.append(saved)
        return saved

    monkeypatch.setattr(ai_agent.ai_messages_repo, "create_message", create_message)
    response = Mock()
    response.raise_for_status = Mock()
    response.json.return_value = {
        "choices": [{"message": {"content": "DeepSeek reply"}}],
    }
    post = Mock(return_value=response)
    monkeypatch.setattr(ai_agent.httpx, "post", post)

    result = ai_agent.chat("Hello", owner_user_id=23, provider_id=41)

    resolve.assert_called_once_with(23, "ai_chat", 41)
    assert result.reply == "DeepSeek reply"
    assert result.mode == "deepseek"
    assert result.model == "deepseek-chat"
    assert [row["role"] for row in saved_messages] == ["user", "assistant"]
    assert post.call_args.args[0] == "https://api.deepseek.com/chat/completions"
    assert post.call_args.kwargs["headers"]["Authorization"] == (
        "Bearer synthetic-noyau-deepseek-key"
    )
