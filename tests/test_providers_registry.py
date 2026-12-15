"""Focused tests for the unified external providers registry."""

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend.main import app
from backend.services import ai_agent, sandbox
from backend.services.auth import require_auth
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
    events = []
    monkeypatch.setattr(
        registry_service,
        "record_noyau_event",
        lambda **values: events.append(values),
    )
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
    assert events[-1]["event_type"] == "TEST_PASS"
    assert events[-1]["severity"] == "INFO"

    monkeypatch.setattr(
        registry_service.httpx,
        "get",
        lambda *_args, **_kwargs: SimpleNamespace(status_code=401),
    )
    failed = registry_service.test_external_provider(3)
    assert failed["status"] == "FAILED"
    assert results[-1][1]["last_test_status"] == "FAIL"
    assert events[-1]["event_type"] == "ERROR"
    assert events[-1]["severity"] == "CRITICAL"
    assert events[-1]["error_code"] == "HTTP_401"


def test_rotate_provider_variable_archives_and_records_event(monkeypatch) -> None:
    _configure_encryption(monkeypatch)
    provider = {"id": 3, "slug": "openai"}
    variable = {
        "id": 8,
        "provider_id": 3,
        "var_key": "OPENAI_API_KEY",
        "var_type": "API_KEY",
        "description": "Synthetic key",
        "encrypted_value": "encrypted-old-value",
        "last4": "old4",
        "is_secret": True,
        "status": "FAILED",
        "created_at": datetime.now(timezone.utc).replace(tzinfo=None),
        "updated_at": datetime.now(timezone.utc).replace(tzinfo=None),
    }
    statements = []

    class Cursor:
        def execute(self, sql, params=()):
            normalized = " ".join(sql.split())
            bound = tuple(params)
            statements.append((normalized, bound))
            if normalized.startswith("UPDATE provider_variables"):
                variable.update({
                    "encrypted_value": bound[0],
                    "last4": bound[1],
                    "is_secret": True,
                    "status": "ACTIVE",
                    "updated_at": bound[2],
                })

        def fetchone(self):
            sql = statements[-1][0]
            if sql.startswith("SELECT slug FROM external_providers"):
                return dict(provider)
            return dict(variable)

    cursor = Cursor()
    monkeypatch.setattr(
        providers_repo,
        "run_transaction",
        lambda operation: operation(cursor),
    )
    monkeypatch.setattr(
        providers_repo,
        "encrypt_secret",
        lambda value: f"encrypted:{value}",
    )

    rotated = providers_repo.rotate_provider_variable(
        3,
        8,
        "synthetic-new-token-9876",
        "Key rotation",
        mark_old_status="ROTATED",
        error_detail="Previous credential rejected.",
        changed_by="test-admin",
    )

    assert rotated is not None
    assert rotated["last4"] == "9876"
    assert rotated["status"] == "ACTIVE"
    history_sql, history_params = next(
        item for item in statements if item[0].startswith("INSERT INTO provider_history")
    )
    assert "'ROTATED'" in history_sql
    assert history_params[1:5] == (
        "OPENAI_API_KEY",
        "ROTATED",
        "Key rotation",
        "Previous credential rejected.",
    )
    assert history_params[5:11] == (
        "encrypted-old-value",
        "old4",
        "API_KEY",
        True,
        "FAILED",
        "test-admin",
    )
    update_sql, update_params = next(
        item for item in statements if item[0].startswith("UPDATE provider_variables")
    )
    assert "encrypted_value = %s" in update_sql
    assert update_params[0] == "encrypted:synthetic-new-token-9876"
    assert update_params[1] == "9876"
    assert any(
        sql.startswith("INSERT INTO noyau_events")
        and params[4:6] == ("ROTATED", "INFO")
        for sql, params in statements
    )
    assert all("synthetic-new-token-9876" not in str(params) for sql, params in statements if "provider_history" in sql)


def test_noyau_events_history_and_summary_routes(monkeypatch) -> None:
    event_time = datetime.now(timezone.utc).replace(tzinfo=None)
    event = {
        "id": 11,
        "provider_id": 3,
        "provider_slug": "openai",
        "var_key": "OPENAI_API_KEY",
        "source_layer": "backend.services.providers_registry",
        "event_type": "ERROR",
        "severity": "CRITICAL",
        "error_code": "HTTP_401",
        "message": "Provider authentication failed.",
        "created_at": event_time,
    }
    history = {
        "id": 12,
        "provider_id": 3,
        "var_key": "OPENAI_API_KEY",
        "action": "ROTATED",
        "status": "ROTATED",
        "summary": "Key rotation",
        "error_detail": None,
        "changed_by": "test-admin",
        "created_at": event_time,
    }
    variable = {
        "id": 8,
        "provider_id": 3,
        "var_key": "OPENAI_API_KEY",
        "var_type": "API_KEY",
        "description": "Synthetic key",
        "last4": "9876",
        "masked_value": "\u2022\u2022\u2022\u20229876",
        "is_secret": True,
        "status": "ACTIVE",
        "created_at": event_time,
        "updated_at": event_time,
    }
    rotate_calls = []
    monkeypatch.setattr(
        registry_service,
        "rotate_external_provider_variable",
        lambda *args, **kwargs: (
            rotate_calls.append((args, kwargs)),
            variable,
        )[1],
    )
    monkeypatch.setattr(
        registry_service,
        "list_external_provider_events",
        lambda **_kwargs: [event],
    )
    monkeypatch.setattr(
        registry_service,
        "list_external_provider_history",
        lambda **_kwargs: [history],
    )
    monkeypatch.setattr(
        registry_service,
        "noyau_summary",
        lambda: {
            "total_providers": 4,
            "active_providers": 1,
            "failed_providers": 1,
            "rate_limited_providers": 1,
            "disabled_providers": 1,
            "critical_events": 2,
            "warning_events": 3,
        },
    )
    app.dependency_overrides[require_auth] = lambda: {"username": "test-admin"}
    try:
        with TestClient(app) as client:
            rotate_response = client.post(
                "/api/providers/3/variables/8/rotate",
                json={
                    "new_value": "synthetic-new-token-9876",
                    "reason": "Key rotation",
                    "mark_old_status": "ROTATED",
                },
            )
            events_response = client.get(
                "/api/providers/events",
                params={"provider_id": 3, "severity": "CRITICAL", "limit": 2},
            )
            history_response = client.get(
                "/api/providers/history",
                params={"provider_id": 3, "limit": 5},
            )
            summary_response = client.get("/api/providers/summary")
    finally:
        app.dependency_overrides.pop(require_auth, None)

    assert rotate_response.status_code == 200
    assert rotate_response.json()["last4"] == "9876"
    assert rotate_calls[0][0] == (
        3,
        8,
        "synthetic-new-token-9876",
        "Key rotation",
    )
    assert rotate_calls[0][1]["changed_by"] == "test-admin"
    assert events_response.status_code == 200
    assert events_response.json()["events"][0]["error_code"] == "HTTP_401"
    assert history_response.status_code == 200
    assert history_response.json()["history"][0]["action"] == "ROTATED"
    assert summary_response.status_code == 200
    assert summary_response.json()["critical_events"] == 2
    assert summary_response.json()["rate_limited_providers"] == 1


def test_provider_presets_route_is_authenticated() -> None:
    previous_override = app.dependency_overrides.pop(require_auth, None)
    try:
        with TestClient(app) as client:
            response = client.get("/api/providers/presets")
    finally:
        if previous_override is not None:
            app.dependency_overrides[require_auth] = previous_override
    assert response.status_code == 401


def test_provider_presets_route_returns_catalog() -> None:
    app.dependency_overrides[require_auth] = lambda: {"username": "test-admin"}
    try:
        with TestClient(app) as client:
            response = client.get("/api/providers/presets")
    finally:
        app.dependency_overrides.pop(require_auth, None)

    assert response.status_code == 200
    presets = {item["slug"]: item for item in response.json()["presets"]}
    assert set(presets) == {
        "meta-production",
        "meta-sandbox",
        "meta-pages",
        "meta-whatsapp",
        "deepseek-ai",
    }
    expected_auth_keys = {
        "meta-production": "META_ADS_TOKEN",
        "meta-sandbox": "META_SANDBOX_ADS_TOKEN",
        "meta-pages": "META_PAGE_TOKEN",
        "meta-whatsapp": "META_WHATSAPP_TOKEN",
        "deepseek-ai": "DEEPSEEK_API_KEY",
    }
    expected_variables = {
        "meta-production": {
            "META_ADS_TOKEN", "META_APP_ID", "META_APP_SECRET",
            "META_API_VERSION", "META_BUSINESS_ID",
        },
        "meta-sandbox": {
            "META_SANDBOX_ADS_TOKEN", "META_SANDBOX_AD_ACCOUNT_ID",
            "META_PAGE_ID", "META_APP_ID", "META_APP_SECRET", "META_API_VERSION",
        },
        "meta-pages": {
            "META_PAGE_TOKEN", "META_PAGE_ID", "META_APP_ID",
            "META_APP_SECRET", "META_API_VERSION",
        },
        "meta-whatsapp": {
            "META_WHATSAPP_TOKEN", "META_WHATSAPP_PHONE_ID_1",
            "META_WHATSAPP_VERIFY_TOKEN", "META_API_VERSION",
        },
        "deepseek-ai": {"DEEPSEEK_API_KEY", "DEEPSEEK_MODEL"},
    }
    for slug, preset in presets.items():
        assert preset["auth_var_key"] == expected_auth_keys[slug]
        variables = {item["key"]: item for item in preset["variables"]}
        assert set(variables) == expected_variables[slug]
        assert all(
            {"key", "label", "description", "is_secret", "required", "placeholder"} <= item.keys()
            for item in variables.values()
        )
        if slug.startswith("meta-"):
            assert variables["META_API_VERSION"]["default_value"] == "v21.0"
    assert presets["meta-production"]["variables"][-1]["required"] is False
    assert presets["meta-pages"]["variables"][1]["required"] is False
    deepseek_variables = {
        item["key"]: item for item in presets["deepseek-ai"]["variables"]
    }
    assert deepseek_variables["DEEPSEEK_API_KEY"]["is_secret"] is True
    assert deepseek_variables["DEEPSEEK_API_KEY"]["required"] is True
    assert deepseek_variables["DEEPSEEK_MODEL"]["default_value"] == "deepseek-chat"


@pytest.mark.parametrize(
    ("method", "path", "auth_var_key"),
    [
        ("post", "/api/providers", "sk-fake-secret-token"),
        ("patch", "/api/providers/3", "EAAGfake-secret-token"),
        ("post", "/api/providers", "TOKEN WITH WHITESPACE"),
        ("patch", "/api/providers/3", "A" * 65),
    ],
)
def test_provider_routes_reject_secret_values_as_auth_var_key(
    method: str,
    path: str,
    auth_var_key: str,
) -> None:
    app.dependency_overrides[require_auth] = lambda: {"username": "test-admin"}
    payload = {"auth_var_key": auth_var_key}
    if method == "post":
        payload.update({"slug": "invalid-provider", "name": "Invalid Provider"})
    try:
        with TestClient(app) as client:
            response = client.request(method, path, json=payload)
    finally:
        app.dependency_overrides.pop(require_auth, None)

    assert response.status_code == 400
    assert response.json()["message"] == (
        "auth_var_key must be the variable key name "
        "(e.g. DEEPSEEK_API_KEY), not the secret value itself."
    )
    assert response.json()["error_code"] == "CONFIG_ERR"


def test_provider_api_error_event_classifies_rate_limits(monkeypatch) -> None:
    events = []
    monkeypatch.setattr(
        registry_service,
        "get_provider_by_slug",
        lambda _slug: {"id": 5},
    )
    monkeypatch.setattr(
        registry_service,
        "record_noyau_event",
        lambda **values: events.append(values),
    )
    error = SimpleNamespace(code=613, error_code="META_API_ERR")
    registry_service.record_provider_api_error(
        "meta-production",
        error,
        source_layer="backend.services.sync_service",
        var_key="META_ACCESS_TOKEN",
    )

    assert events[0]["event_type"] == "RATE_LIMIT"
    assert events[0]["severity"] == "WARNING"
    assert events[0]["error_code"] == "613"


def test_meta_and_deepseek_service_errors_are_recorded(monkeypatch) -> None:
    recorded = []

    def fail_meta(**_kwargs):
        raise sandbox.MetaProviderError("Meta request failed.", code=4)

    monkeypatch.setattr(
        sandbox,
        "_ensure_sandbox_creation_allowed",
        lambda: None,
    )
    monkeypatch.setattr(
        sandbox,
        "resolve_sandbox_provider_options",
        lambda: {"account_id": "act_123"},
    )
    monkeypatch.setattr(
        sandbox,
        "create_test_ad",
        fail_meta,
    )
    monkeypatch.setattr(
        sandbox,
        "record_meta_error",
        lambda *_args, **_kwargs: None,
    )
    monkeypatch.setattr(
        sandbox,
        "record_provider_api_error",
        lambda *args, **kwargs: recorded.append((args, kwargs)),
    )

    with pytest.raises(sandbox.MetaProviderError):
        sandbox.create_sandbox_ad()

    monkeypatch.setattr(
        ai_agent,
        "get_provider_runtime_config",
        lambda _slug: {
            "enabled": True,
            "status": "ACTIVE",
            "DEEPSEEK_MODEL": "deepseek-flash",
        },
    )
    monkeypatch.setattr(
        ai_agent.ai_messages_repo,
        "create_message",
        lambda *_args, **_kwargs: {"id": 1},
    )

    def fail_deepseek(*_args, **_kwargs):
        raise ai_agent.DeepSeekProviderError(
            "DeepSeek request failed.",
            code=401,
        )

    monkeypatch.setattr(
        ai_agent,
        "send_chat_completion",
        fail_deepseek,
    )
    monkeypatch.setattr(
        ai_agent,
        "record_provider_api_error",
        lambda *args, **kwargs: recorded.append((args, kwargs)),
    )

    with pytest.raises(ai_agent.DeepSeekProviderError):
        ai_agent.chat("Check results")

    assert recorded[0][0][0] == "meta-sandbox"
    assert recorded[0][1]["source_layer"] == "backend.services.sandbox"
    assert recorded[1][0][0] == "deepseek-ai"
    assert recorded[1][1]["source_layer"] == "backend.services.ai_agent"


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
                auth_var_key=values["auth_var_key"],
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
    assert first[0]["auth_var_key"] == "META_ADS_TOKEN"
    assert (1, "META_ACCESS_TOKEN") in variables
    assert (1, "META_ADS_TOKEN") in variables
    assert variables[(1, "META_API_VERSION")]["value"] == "v21.0"
    assert variables[(2, "META_API_VERSION")]["value"] == "v21.0"
    assert (2, "META_SANDBOX_ADS_TOKEN") in variables
    assert (3, "META_PAGE_TOKEN") in variables
    assert (4, "META_WHATSAPP_TOKEN") in variables
    assert (5, "DEEPSEEK_API_KEY") in variables
    assert variables[(5, "DEEPSEEK_MODEL")]["value"] == "deepseek-chat"
    assert variables[(5, "DEEPSEEK_API_URL")]["value"] == "https://api.deepseek.test/chat/completions"
    assert (6, "OPENAI_API_KEY") in variables
    assert len(variable_imports) == first_import_count
