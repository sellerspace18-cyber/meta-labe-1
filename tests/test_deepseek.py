from datetime import datetime, timezone
from unittest.mock import Mock

from fastapi.testclient import TestClient

from backend.main import app
from database import ai_messages_repo
from providers.deepseek import client as deepseek_client


def _message_row(message_id: int = 1, **overrides: object) -> dict[str, object]:
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    row = {
        "id": message_id,
        "provider_slug": "deepseek-ai",
        "model_name": "deepseek-flash",
        "role": "user",
        "content": "Hello",
        "status": "SENT",
        "error_detail": None,
        "created_at": now,
        "updated_at": now,
    }
    row.update(overrides)
    return row


def test_deepseek_send_chat_completion_uses_registry(monkeypatch) -> None:
    monkeypatch.setattr(
        deepseek_client,
        "get_provider_runtime_config",
        lambda slug: {
            "enabled": True,
            "status": "ACTIVE",
            "DEEPSEEK_API_KEY": "synthetic-deepseek-key",
            "DEEPSEEK_API_URL": "https://api.deepseek.com",
            "DEEPSEEK_MODEL": "deepseek-test",
        },
    )
    response = Mock()
    response.raise_for_status = Mock()
    response.json.return_value = {
        "choices": [{"message": {"content": "Synthetic reply"}}],
    }
    post = Mock(return_value=response)
    monkeypatch.setattr(deepseek_client.httpx, "post", post)

    result = deepseek_client.send_chat_completion(
        [{"role": "user", "content": "Hello"}],
        temperature=0.3,
    )

    assert result == {"reply": "Synthetic reply", "model": "deepseek-test"}
    call = post.call_args
    assert call.args[0] == "https://api.deepseek.com/chat/completions"
    assert call.kwargs["headers"]["Authorization"] == "Bearer synthetic-deepseek-key"
    assert call.kwargs["json"]["model"] == "deepseek-test"
    assert "synthetic-deepseek-key" not in repr(result)


def test_deepseek_missing_registry_key_is_structured(monkeypatch) -> None:
    monkeypatch.setattr(
        deepseek_client,
        "get_provider_runtime_config",
        lambda _slug: {
            "enabled": True,
            "status": "ACTIVE",
        },
    )

    try:
        deepseek_client.send_chat_completion([{"role": "user", "content": "Hello"}])
        assert False, "Expected DeepSeekConfigurationError"
    except deepseek_client.DeepSeekProviderError as error:
        assert error.error_code == "CONFIG_ERR"


def test_ai_message_crud_create_list_edit_delete(monkeypatch) -> None:
    row = _message_row()
    statements: list[tuple[str, tuple[object, ...]]] = []

    class Cursor:
        lastrowid = 1

        def execute(self, sql, params=()):
            statements.append((" ".join(sql.split()), tuple(params)))

        def fetchone(self):
            return dict(row)

        def fetchall(self):
            return [dict(row)]

        rowcount = 1

    cursor = Cursor()
    monkeypatch.setattr(
        ai_messages_repo,
        "run_transaction",
        lambda operation: operation(cursor),
    )

    created = ai_messages_repo.create_message(
        "deepseek-ai",
        "deepseek-flash",
        "user",
        "Hello",
        status="SENT",
    )
    assert created["id"] == 1

    listed = ai_messages_repo.list_messages()
    assert listed == [dict(row)]

    row.update({"content": "Edited", "status": "EDITED"})
    updated = ai_messages_repo.update_message(1, {"content": "Edited"})
    assert updated is not None
    assert updated["content"] == "Edited"
    assert updated["status"] == "EDITED"

    assert ai_messages_repo.delete_message(1) is True
    assert any("status = 'EDITED'" in sql for sql, _params in statements)


def test_ai_agent_chat_stores_user_and_assistant(monkeypatch) -> None:
    from backend.services import ai_agent

    monkeypatch.setattr(
        ai_agent,
        "resolve_provider_runtime",
        lambda _owner, _capability, _provider_id: {
            "provider_id": 41,
            "slug": "deepseek-workspace",
            "name": "DeepSeek",
            "preset": "deepseek",
            "base_url": "https://api.deepseek.com",
            "headers": {
                "Authorization": "Bearer synthetic-deepseek-key",
                "Content-Type": "application/json",
            },
            "params": {},
            "decrypted_vars": {
                "DEEPSEEK_API_KEY": "synthetic-deepseek-key",
                "AI_MODEL_NAME": "deepseek-flash",
            },
            "capabilities": ["ai_chat"],
        },
    )
    monkeypatch.setattr(
        ai_agent,
        "execute_external_call",
        lambda _provider, _operation, action, **_kwargs: action(),
    )
    created: list[dict[str, object]] = []

    def create_message(provider_slug, model_name, role, content, status="SENT", error_detail=None):
        saved = _message_row(
            len(created) + 1,
            provider_slug=provider_slug,
            model_name=model_name,
            role=role,
            content=content,
            status=status,
            error_detail=error_detail,
        )
        created.append(saved)
        return saved

    monkeypatch.setattr(ai_messages_repo, "create_message", create_message)
    response_data = Mock()
    response_data.raise_for_status = Mock()
    response_data.json.return_value = {
        "choices": [{"message": {"content": "Synthetic DeepSeek reply"}}],
    }
    monkeypatch.setattr(ai_agent.httpx, "post", Mock(return_value=response_data))

    client = TestClient(app)
    response = client.post("/api/ai-agent/chat", json={"message": "Hello"})

    assert response.status_code == 200
    body = response.json()
    assert body["reply"] == "Synthetic DeepSeek reply"
    assert body["mode"] == "deepseek"
    assert body["model"] == "deepseek-flash"
    assert body["user_message_id"] == 1
    assert body["assistant_message_id"] == 2
    assert [item["role"] for item in created] == ["user", "assistant"]
