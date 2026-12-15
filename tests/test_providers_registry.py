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


def test_runtime_config_omits_disabled_providers_and_inactive_variables(monkeypatch) -> None:
    provider = _provider_row()
    variables = [
        {"id": 8, "var_key": "META_ACCESS_TOKEN", "status": "FAILED"},
        {"id": 9, "var_key": "META_API_VERSION", "status": "ACTIVE"},
    ]
    reveals = []
    monkeypatch.setattr(
        providers_repo,
        "get_provider_by_slug",
        lambda _slug: dict(provider),
    )
    monkeypatch.setattr(
        providers_repo,
        "list_provider_variables",
        lambda _provider_id: variables,
    )
    monkeypatch.setattr(
        providers_repo,
        "reveal_variable",
        lambda _provider_id, var_id: (
            reveals.append(var_id)
            or {"var_key": "META_API_VERSION", "value": "v22.0"}
        ),
    )

    assert providers_repo.get_provider_runtime_config("meta-production")["variables"] == {
        "META_API_VERSION": "v22.0",
    }
    assert reveals == [9]

    provider["enabled"] = False
    assert providers_repo.get_provider_runtime_config("meta-production") is None
    provider["enabled"] = True
    provider["status"] = "DISABLED"
    assert providers_repo.get_provider_runtime_config("meta-production") is None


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
    for key in (
        "META_ADS_TOKEN",
        "META_ACCESS_TOKEN",
        "META_AD_ACCOUNT_ID",
        "META_BUSINESS_ID",
        "META_SANDBOX_ADS_TOKEN",
        "META_SANDBOX_AD_ACCOUNT_ID",
        "META_PAGE_TOKEN",
        "META_PAGE_ID",
        "META_IG_ACCOUNT_ID",
        "META_WHATSAPP_TOKEN",
        "META_WHATSAPP_VERIFY_TOKEN",
        "META_WHATSAPP_PHONE_ID_1",
        "META_WHATSAPP_PHONE_ID_2",
        "META_WHATSAPP_PHONE_ID_3",
        "META_APP_ID",
        "META_APP_SECRET",
        "META_API_VERSION",
        "DEEPSEEK_API_KEY",
        "DEEPSEEK_API_URL",
        "DEEPSEEK_MODEL",
    ):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("META_ADS_TOKEN", "synthetic-legacy-meta-token")
    monkeypatch.setenv("META_ACCESS_TOKEN", "synthetic-meta-token")
    monkeypatch.setenv("META_AD_ACCOUNT_ID", "act_123")
    monkeypatch.setenv("META_BUSINESS_ID", "business-123")
    monkeypatch.setenv("META_SANDBOX_ADS_TOKEN", "synthetic-sandbox-token")
    monkeypatch.setenv("META_SANDBOX_AD_ACCOUNT_ID", "act_456")
    monkeypatch.setenv("META_PAGE_TOKEN", "synthetic-page-token")
    monkeypatch.setenv("META_PAGE_ID", "page-123")
    monkeypatch.setenv("META_IG_ACCOUNT_ID", "ig-123")
    monkeypatch.setenv("META_WHATSAPP_TOKEN", "synthetic-whatsapp-token")
    monkeypatch.setenv("META_WHATSAPP_VERIFY_TOKEN", "synthetic-verify-token")
    monkeypatch.setenv("META_WHATSAPP_PHONE_ID_1", "phone-1")
    monkeypatch.setenv("META_WHATSAPP_PHONE_ID_2", "phone-2")
    monkeypatch.setenv("META_WHATSAPP_PHONE_ID_3", "phone-3")
    monkeypatch.setenv("META_APP_ID", "app-123")
    monkeypatch.setenv("META_APP_SECRET", "synthetic-app-secret")
    monkeypatch.setenv("META_API_VERSION", "v22.0")
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-openai-key")
    monkeypatch.setenv("AI_PROVIDER", "openai")
    monkeypatch.setenv("AI_MODEL", "gpt-import-test")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "synthetic-deepseek-key")
    monkeypatch.setenv("DEEPSEEK_API_URL", "https://api.deepseek.test/chat/completions")

    providers = {}
    variables = {}
    variable_imports = []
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
                id={
                    "meta-production": 1,
                    "meta-sandbox": 2,
                    "meta-pages": 3,
                    "meta-whatsapp": 4,
                    "deepseek-ai": 5,
                    "ai-provider": 6,
                }[values["slug"]],
                slug=values["slug"],
                name=values["name"],
                category=values["category"],
            ),
        ),
    )
    monkeypatch.setattr(
        providers_repo,
        "list_provider_variables",
        lambda provider_id: [
            {"var_key": var_key}
            for existing_provider_id, var_key in variables
            if existing_provider_id == provider_id
        ],
    )
    monkeypatch.setattr(
        providers_repo,
        "upsert_provider_variable",
        lambda provider_id, values, **_kwargs: (
            variable_imports.append((provider_id, values["var_key"])),
            variables.setdefault((provider_id, values["var_key"]), dict(values)),
        )[1],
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
    first_import_count = len(variable_imports)
    second = providers_repo.import_env_providers(changed_by="test-admin")

    assert len(first) == 6
    assert len(second) == 6
    assert (1, "META_ACCESS_TOKEN") in variables
    assert (1, "META_ADS_TOKEN") in variables
    assert (2, "META_SANDBOX_ADS_TOKEN") in variables
    assert (3, "META_PAGE_TOKEN") in variables
    assert (4, "META_WHATSAPP_TOKEN") in variables
    assert (5, "DEEPSEEK_API_KEY") in variables
    assert variables[(5, "DEEPSEEK_MODEL")]["value"] == "deepseek-flash"
    assert variables[(5, "DEEPSEEK_API_URL")]["value"] == "https://api.deepseek.test/chat/completions"
    assert (6, "OPENAI_API_KEY") in variables
    assert len(variable_imports) == first_import_count
