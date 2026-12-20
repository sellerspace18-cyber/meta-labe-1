"""Focused tests for the unified external providers registry."""

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend.main import app
from backend.services import ai_agent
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


def test_connection_input_normalization() -> None:
    assert registry_service.normalize_provider_value(
        "OPENAI_API_KEY",
        " \r\nBearer  sk-synthetic-key \n",
    ) == "sk-synthetic-key"
    assert registry_service.normalize_provider_value(
        "META_AD_ACCOUNT_ID",
        " 123 - 456 ",
    ) == "act_123456"
    assert registry_service.normalize_provider_value(
        "WHATSAPP_PHONE_NUMBER_ID",
        " 123 - 456 \n",
    ) == "123456"


@pytest.mark.parametrize(
    ("preset_id", "values", "expected_url", "expected_header", "expected_value"),
    [
        (
            "meta-ads-business",
            {
                "name": "Ads",
                "access_token": "Bearer synthetic-meta-key",
                "business_id": "1 2-3",
                "ad_account_id": "1 2-3",
            },
            "https://graph.facebook.com/v26.0/me",
            "Authorization",
            "Bearer synthetic-meta-key",
        ),
        (
            "meta-page",
            {"name": "Page", "page_token": "synthetic-page-key", "page_id": "1 2-3"},
            "https://graph.facebook.com/v26.0/123?fields=id,name",
            "Authorization",
            "Bearer synthetic-page-key",
        ),
        (
            "whatsapp-cloud-api",
            {
                "name": "WhatsApp",
                "access_token": "synthetic-whatsapp-key",
                "phone_number_id": "1 2-3",
                "waba_id": "4 5-6",
            },
            "https://graph.facebook.com/v26.0/123?fields=id,display_phone_number,verified_name",
            "Authorization",
            "Bearer synthetic-whatsapp-key",
        ),
        (
            "openai",
            {"name": "OpenAI", "api_key": "synthetic-openai-key"},
            "https://api.openai.com/v1/models",
            "Authorization",
            "Bearer synthetic-openai-key",
        ),
        (
            "deepseek",
            {"name": "DeepSeek", "api_key": "synthetic-deepseek-key"},
            "https://api.deepseek.com/models",
            "Authorization",
            "Bearer synthetic-deepseek-key",
        ),
        (
            "anthropic-claude",
            {"name": "Claude", "api_key": "synthetic-claude-key"},
            "https://api.anthropic.com/v1/models",
            "x-api-key",
            "synthetic-claude-key",
        ),
        (
            "google-gemini",
            {"name": "Gemini", "api_key": "synthetic-gemini-key"},
            "https://generativelanguage.googleapis.com/v1beta/models",
            "x-goog-api-key",
            "synthetic-gemini-key",
        ),
    ],
)
def test_official_connection_presets_build_urls_and_auth_headers(
    monkeypatch,
    preset_id,
    values,
    expected_url,
    expected_header,
    expected_value,
) -> None:
    monkeypatch.setattr(registry_service, "get_provider_by_slug", lambda *_args: None)
    provider, variable_rows = registry_service.build_connection_configuration(
        preset_id,
        values,
    )
    variables = {row["var_key"]: row["value"] for row in variable_rows}
    credential = variables[provider["auth_var_key"]]
    request_url, headers, params = registry_service._connection_test_requests(
        provider,
        variables,
        credential,
    )[0]

    assert request_url == expected_url
    assert headers[expected_header] == expected_value
    assert params == {}
    if preset_id == "anthropic-claude":
        assert headers["anthropic-version"] == "2026-10-21"
    if preset_id == "google-gemini":
        assert "key" not in request_url
    if preset_id == "meta-ads-business":
        assert [url for url, _headers, _params in registry_service._connection_test_requests(
            provider,
            variables,
            credential,
        )] == [
            "https://graph.facebook.com/v26.0/me",
            "https://graph.facebook.com/v26.0/123?fields=id,name",
            "https://graph.facebook.com/v26.0/act_123?fields=id,name",
        ]


@pytest.mark.parametrize(
    ("region", "expected_base_url"),
    [
        ("international", "https://dashscope-intl.aliyuncs.com/compatible-mode/v1"),
        ("china", "https://dashscope.aliyuncs.com/compatible-mode/v1"),
        ("us", "https://dashscope-us.aliyuncs.com/compatible-mode/v1"),
        ("hong-kong", "https://cn-hongkong.dashscope.aliyuncs.com/compatible-mode/v1"),
    ],
)
def test_qwen_preset_uses_selected_region(
    monkeypatch,
    region,
    expected_base_url,
) -> None:
    monkeypatch.setattr(registry_service, "get_provider_by_slug", lambda *_args: None)
    provider, variable_rows = registry_service.build_connection_configuration(
        "qwen-dashscope",
        {"name": "Qwen", "region": region, "api_key": "synthetic-qwen-key"},
    )
    variables = {row["var_key"]: row["value"] for row in variable_rows}
    request_url, headers, params = registry_service._connection_test_requests(
        provider,
        variables,
        variables["QWEN_API_KEY"],
    )[0]

    assert provider["base_url"] == expected_base_url
    assert request_url == f"{expected_base_url}/models"
    assert headers["Authorization"] == "Bearer synthetic-qwen-key"
    assert params == {}


def test_anthropic_advanced_auth_can_use_bearer_header(monkeypatch) -> None:
    monkeypatch.setattr(registry_service, "get_provider_by_slug", lambda *_args: None)
    provider, variable_rows = registry_service.build_connection_configuration(
        "anthropic-claude",
        {
            "name": "Claude",
            "api_key": "synthetic-claude-key",
            "anthropic_auth_method": "BEARER_HEADER",
        },
    )
    variables = {row["var_key"]: row["value"] for row in variable_rows}
    request_url, headers, _params = registry_service._connection_test_requests(
        provider,
        variables,
        variables["ANTHROPIC_API_KEY"],
    )[0]

    assert request_url == "https://api.anthropic.com/v1/models"
    assert headers["Authorization"] == "Bearer synthetic-claude-key"
    assert headers["anthropic-version"] == "2026-10-21"


def test_connection_preset_catalog_has_three_meta_and_five_ai_presets() -> None:
    presets = registry_service.get_connection_presets()

    assert {preset["family"] for preset in presets} == {"META", "AI", "CUSTOM"}
    assert sum(preset["family"] == "META" for preset in presets) == 3
    assert sum(preset["family"] == "AI" for preset in presets) == 5


def test_connection_test_errors_give_provider_specific_next_steps() -> None:
    qwen = {"category": "AI", "base_url": "https://dashscope-intl.aliyuncs.com"}
    gemini = {"category": "AI", "base_url": "https://generativelanguage.googleapis.com/v1beta"}
    meta = {"category": "MESSAGING", "base_url": "https://graph.facebook.com/v26.0"}

    assert "selected Qwen region" in registry_service._connection_test_error(qwen, 401)
    assert "wait about 1 minute" in registry_service._connection_test_error(gemini, 401)
    assert "Assign Assets" in registry_service._connection_test_error(meta, 403)
    assert "Phone Number ID" in registry_service._connection_test_error(meta, 404)


def test_guided_connection_removes_provider_if_credential_save_fails(monkeypatch) -> None:
    deleted = []
    monkeypatch.setattr(
        registry_service,
        "build_connection_configuration",
        lambda *_args: (
            {"slug": "test-provider", "name": "Test"},
            [{"var_key": "API_KEY", "value": "synthetic", "var_type": "API_KEY"}],
        ),
    )
    monkeypatch.setattr(
        registry_service,
        "create_external_provider",
        lambda *_args, **_kwargs: {"id": 14},
    )
    monkeypatch.setattr(
        registry_service,
        "upsert_external_provider_variable",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("storage failure")),
    )
    monkeypatch.setattr(
        registry_service,
        "delete_external_provider",
        lambda provider_id, **_kwargs: deleted.append(provider_id) or True,
    )

    with pytest.raises(RuntimeError, match="incomplete connection was removed"):
        registry_service.create_guided_connection(
            "test",
            {"name": "Test"},
            changed_by="test-user",
            owner_user_id=31,
        )
    assert deleted == [14]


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
        lambda *_args: {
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


def test_connection_presets_route_returns_wizard_catalog() -> None:
    app.dependency_overrides[require_auth] = lambda: {"username": "test-admin"}
    try:
        with TestClient(app) as client:
            response = client.get("/api/providers/connection-presets")
    finally:
        app.dependency_overrides.pop(require_auth, None)

    assert response.status_code == 200
    presets = response.json()["presets"]
    assert sum(item["family"] == "META" for item in presets) == 3
    assert sum(item["family"] == "AI" for item in presets) == 5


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


def test_deepseek_service_errors_are_recorded(monkeypatch) -> None:
    monkeypatch.setattr(
        ai_agent,
        "resolve_provider_runtime",
        lambda *_args: {
            "provider_id": 5,
            "slug": "deepseek-test",
            "name": "DeepSeek",
            "preset": "deepseek",
            "base_url": "https://api.deepseek.com",
            "headers": {},
            "params": {},
            "decrypted_vars": {"DEEPSEEK_MODEL": "deepseek-flash"},
            "capabilities": ["ai_chat"],
        },
    )
    saved = []
    monkeypatch.setattr(
        ai_agent.ai_messages_repo,
        "create_message",
        lambda _slug, _model, role, _content, status="SENT", **_kwargs: (
            saved.append((role, status)) or {"id": len(saved)}
        ),
    )

    def fail_deepseek(*_args, **_kwargs):
        raise ai_agent.AIAgentProviderError(
            "DeepSeek request failed.",
        )

    monkeypatch.setattr(
        ai_agent,
        "_send_runtime_chat",
        fail_deepseek,
    )
    monkeypatch.setattr(ai_agent, "execute_external_call", lambda _p, _o, action, **_kw: action())

    with pytest.raises(ai_agent.AIAgentProviderError):
        ai_agent.chat("Check results", owner_user_id=23, provider_id=5)

    assert saved == [("user", "SENT"), ("assistant", "FAILED")]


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
