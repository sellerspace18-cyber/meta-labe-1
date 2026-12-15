"""Focused tests for the unified external providers registry."""

from datetime import datetime, timezone
from types import SimpleNamespace

from database import crypto, providers_repo
from backend.services import providers_registry as registry_service


def _configure_encryption(monkeypatch) -> None:
    monkeypatch.setattr(crypto.config, "reload_config", lambda: None)
    monkeypatch.setattr(crypto.config, "APP_ENCRYPTION_KEY", "synthetic-provider-key")
    monkeypatch.setattr(crypto.config, "MYSQL_PASSWORD", "synthetic-db-password")


def _provider_row(**overrides):
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    return {
        "id": 3,
        "slug": "openai",
        "name": "OpenAI",
        "category": "AI",
        "description": "Test provider",
        "job": "Chat",
        "base_url": "https://api.example.test",
        "test_endpoint": "/v1/models",
        "auth_method": "BEARER_HEADER",
        "auth_param_name": "Authorization",
        "auth_var_key": "OPENAI_API_KEY",
        "status": "UNTESTED",
        "enabled": True,
        "last_tested_at": None,
        "last_test_status": None,
        "last_error": None,
        "created_at": now,
        "updated_at": now,
        **overrides,
    }


def test_provider_crud_masks_and_reveals_variables(monkeypatch) -> None:
    _configure_encryption(monkeypatch)
    provider = _provider_row()
    variable = {
        "id": 8,
        "provider_id": 3,
        "var_key": "OPENAI_API_KEY",
        "var_type": "API_KEY",
        "description": "Synthetic key",
        "encrypted_value": "encrypted-synthetic-value",
        "last4": "1234",
        "is_secret": True,
        "status": "ACTIVE",
        "created_at": provider["created_at"],
        "updated_at": provider["updated_at"],
    }

    monkeypatch.setattr(
        providers_repo,
        "fetch_all",
        lambda table, filters=None, *_args, **_kwargs: (
            [dict(provider)]
            if table == "external_providers"
            else ([dict(variable)] if table == "provider_variables" else [])
        ),
    )
    monkeypatch.setattr(
        providers_repo,
        "decrypt_secret",
        lambda _value: "synthetic-openai-key-1234",
    )

    listed = providers_repo.list_provider_variables(3)
    revealed = providers_repo.reveal_variable(3, 8)

    assert listed[0]["masked_value"] == "\u2022\u2022\u2022\u2022" + "1234"
    assert "encrypted_value" not in listed[0]
    assert revealed == {
        "var_key": "OPENAI_API_KEY",
        "value": "synthetic-openai-key-1234",
    }


def test_provider_update_and_delete_archive(monkeypatch) -> None:
    provider = _provider_row()
    statements = []

    class Cursor:
        def execute(self, sql, params=()):
            statements.append((" ".join(sql.split()), tuple(params)))

        def fetchone(self):
            return dict(provider)

    monkeypatch.setattr(
        providers_repo,
        "run_transaction",
        lambda operation: operation(Cursor()),
    )

    updated = providers_repo.update_provider(
        3,
        {"name": "Updated OpenAI"},
        changed_by="test-admin",
    )
    deleted = providers_repo.delete_provider(3, changed_by="test-admin")

    assert updated is not None
    assert deleted is True
    assert any("INSERT INTO provider_history" in sql for sql, _ in statements)
    assert any("DELETE FROM provider_variables" in sql for sql, _ in statements)


def test_generic_test_connection_pass_and_fail(monkeypatch) -> None:
    provider = _provider_row()
    monkeypatch.setattr(registry_service, "get_provider", lambda _id: dict(provider))
    monkeypatch.setattr(
        registry_service,
        "list_provider_variables",
        lambda _id: [{
            "id": 8,
            "provider_id": 3,
            "var_key": "OPENAI_API_KEY",
        }],
    )
    monkeypatch.setattr(
        registry_service,
        "reveal_variable",
        lambda *_args: {"var_key": "OPENAI_API_KEY", "value": "synthetic-key"},
    )
    results = []
    monkeypatch.setattr(
        registry_service,
        "update_provider_test_result",
        lambda provider_id, **values: results.append((provider_id, values))
        or dict(provider, status=values["status"], last_test_status=values["last_test_status"]),
    )
    monkeypatch.setattr(
        registry_service.httpx,
        "get",
        lambda *_args, **_kwargs: SimpleNamespace(status_code=200),
    )
    passed = registry_service.test_external_provider(3)
    assert passed["status"] == "ACTIVE"
    assert results[-1][1]["last_test_status"] == "PASS"

    monkeypatch.setattr(
        registry_service.httpx,
        "get",
        lambda *_args, **_kwargs: SimpleNamespace(status_code=401),
    )
    failed = registry_service.test_external_provider(3)
    assert failed["status"] == "FAILED"
    assert results[-1][1]["last_test_status"] == "FAIL"


def test_import_env_providers_is_idempotent(monkeypatch) -> None:
    monkeypatch.setattr(providers_repo.config, "reload_config", lambda: None)
    monkeypatch.setenv("META_ACCESS_TOKEN", "synthetic-meta-token")
    monkeypatch.setenv("META_AD_ACCOUNT_ID", "act_123")
    monkeypatch.setenv("META_API_VERSION", "v22.0")
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-openai-key")
    monkeypatch.setenv("AI_PROVIDER", "openai")
    monkeypatch.setenv("AI_MODEL", "gpt-import-test")

    providers = {}
    variables = {}
    monkeypatch.setattr(
        providers_repo,
        "get_provider_by_slug",
        lambda slug: providers.get(slug),
    )
    monkeypatch.setattr(
        providers_repo,
        "create_provider",
        lambda values, **_kwargs: providers.setdefault(
            values["slug"],
            _provider_row(
                id={"meta-production": 1, "meta-sandbox": 2, "ai-provider": 3}[values["slug"]],
                slug=values["slug"],
                name=values["name"],
                category=values["category"],
            ),
        ),
    )
    monkeypatch.setattr(
        providers_repo,
        "upsert_provider_variable",
        lambda provider_id, values, **_kwargs: variables.setdefault(
            (provider_id, values["var_key"]),
            dict(values),
        ),
    )
    monkeypatch.setattr(
        providers_repo,
        "get_provider",
        lambda provider_id: next(
            (
                row
                for row in providers.values()
                if row["id"] == provider_id
            ),
            _provider_row(id=provider_id),
        ),
    )

    first = providers_repo.import_env_providers(changed_by="test-admin")
    second = providers_repo.import_env_providers(changed_by="test-admin")

    assert len(first) == 3
    assert len(second) == 3
    assert ("1", "META_ACCESS_TOKEN") not in variables
    assert (1, "META_ACCESS_TOKEN") in variables
    assert (3, "OPENAI_API_KEY") in variables
