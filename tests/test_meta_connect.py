"""Focused tests for Meta onboarding and Noyau credential isolation."""

import json
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from backend.services import capability_hub
from backend.main import app
from backend.services import meta_connect
from backend.services.auth import require_auth
from providers.meta.client import MetaAPIError


USER_TOKEN = "synthetic-user-token-never-return"
PAGE_TOKEN = "synthetic-page-token-never-return"


def _graph_rows(endpoint: str) -> list[dict[str, object]]:
    if endpoint == "me/businesses":
        return [{"id": "business-1", "name": "Business One"}]
    if endpoint == "me/adaccounts":
        return [{
            "id": "act_100",
            "account_id": "100",
            "name": "Ad Account",
            "currency": "USD",
            "account_status": 1,
        }]
    if endpoint == "me/accounts":
        return [{
            "id": "page-1",
            "name": "Page One",
            "category": "Local service",
            "access_token": PAGE_TOKEN,
        }]
    if endpoint == "business-1/owned_whatsapp_business_accounts":
        return [{"id": "waba-1", "name": "WhatsApp Account"}]
    raise AssertionError(f"Unexpected Graph edge: {endpoint}")


def test_discovery_strips_page_tokens_and_returns_all_assets(monkeypatch) -> None:
    monkeypatch.setattr(
        meta_connect,
        "meta_get",
        lambda endpoint, *_args, **_kwargs: {
            "id": "profile-1",
            "name": "Profile One",
        } if endpoint == "me" else {},
    )
    monkeypatch.setattr(
        meta_connect,
        "meta_get_all",
        lambda endpoint, *_args, **_kwargs: _graph_rows(endpoint),
    )

    discovered = meta_connect.discover_assets_from_token(USER_TOKEN)

    assert discovered["profile"] == {"id": "profile-1", "name": "Profile One"}
    assert discovered["businesses"] == [{"id": "business-1", "name": "Business One"}]
    assert discovered["ad_accounts"][0]["id"] == "act_100"
    assert discovered["pages"] == [{
        "id": "page-1",
        "name": "Page One",
        "category": "Local service",
    }]
    assert discovered["whatsapp_accounts"] == [{
        "id": "waba-1",
        "name": "WhatsApp Account",
        "business_id": "business-1",
    }]
    assert PAGE_TOKEN not in json.dumps(discovered)
    assert USER_TOKEN not in json.dumps(discovered)


def test_discovery_uses_account_business_links_when_business_edge_is_empty(
    monkeypatch,
) -> None:
    business = {"id": "business-fallback", "name": "Fallback business"}

    def graph_rows(endpoint: str, *_args, **_kwargs):
        if endpoint == "me/businesses":
            return []
        if endpoint == "me/adaccounts":
            return [{
                "id": "act_100",
                "account_id": "100",
                "name": "Ad Account",
                "currency": "USD",
                "account_status": 1,
                "business": business,
            }]
        if endpoint == "me/accounts":
            return []
        return []

    monkeypatch.setattr(
        meta_connect,
        "meta_get",
        lambda *_args, **_kwargs: {"id": "profile-1", "name": "Profile One"},
    )
    monkeypatch.setattr(meta_connect, "meta_get_all", graph_rows)

    discovered = meta_connect.discover_assets_from_token(USER_TOKEN)

    assert discovered["businesses"] == [business]
    assert discovered["ad_accounts"][0]["business"] == business
    assert discovered["warnings"] == []


def test_whatsapp_permission_failure_does_not_hide_other_branches(monkeypatch) -> None:
    monkeypatch.setattr(
        meta_connect,
        "meta_get",
        lambda *_args, **_kwargs: {"id": "profile-1", "name": "Profile One"},
    )

    def graph_rows(endpoint, *_args, **_kwargs):
        if endpoint.endswith("owned_whatsapp_business_accounts"):
            raise MetaAPIError("Permission missing.")
        return _graph_rows(endpoint)

    monkeypatch.setattr(meta_connect, "meta_get_all", graph_rows)

    discovered = meta_connect.discover_assets_from_token(USER_TOKEN)

    assert discovered["businesses"]
    assert discovered["ad_accounts"]
    assert discovered["pages"]
    assert discovered["whatsapp_accounts"] == []
    assert any("WhatsApp permission" in warning for warning in discovered["warnings"])


def test_oauth_state_is_signed_expiring_and_owner_bound(monkeypatch) -> None:
    monkeypatch.setattr(meta_connect, "list_external_providers", lambda _owner: [])
    monkeypatch.setenv("META_APP_ID", "synthetic-app-id")
    monkeypatch.setenv("META_APP_SECRET", "synthetic-app-secret")
    monkeypatch.setenv("META_REDIRECT_URI", "https://example.test/api/meta-connect/oauth/callback")

    state = meta_connect.create_oauth_state(27)

    assert meta_connect.verify_oauth_state(state) == 27
    assert meta_connect.verify_oauth_state(state, 27) == 27
    with pytest.raises(meta_connect.OAuthStateError):
        meta_connect.verify_oauth_state(state, 28)
    with pytest.raises(meta_connect.OAuthStateError):
        meta_connect.verify_oauth_state(f"{state[:-1]}x")


def test_unconfigured_oauth_lists_missing_environment_names(monkeypatch) -> None:
    monkeypatch.setattr(meta_connect, "list_external_providers", lambda _owner: [])
    for key in ("META_APP_ID", "META_APP_SECRET", "META_REDIRECT_URI"):
        monkeypatch.delenv(key, raising=False)

    result = meta_connect.build_oauth_url(27)

    assert result == {
        "auth_url": None,
        "configured": False,
        "missing": ["META_APP_ID", "META_APP_SECRET", "META_REDIRECT_URI"],
    }


def test_oauth_start_sets_browser_bound_state_cookie(monkeypatch) -> None:
    monkeypatch.setattr(meta_connect, "list_external_providers", lambda _owner: [])
    monkeypatch.setenv("META_APP_ID", "synthetic-app-id")
    monkeypatch.setenv("META_APP_SECRET", "synthetic-app-secret")
    monkeypatch.setenv("META_REDIRECT_URI", "https://example.test/api/meta-connect/oauth/callback")

    with TestClient(app) as client:
        started = client.get("/api/meta-connect/oauth/start")
        assert started.status_code == 200
        assert started.json()["auth_url"].startswith("https://www.facebook.com/")
        assert "meta_oauth_state" in started.headers["set-cookie"]
        assert "httponly" in started.headers["set-cookie"].lower()

    with TestClient(app) as client:
        callback = client.get(
            "/api/meta-connect/oauth/callback",
            params={"code": "synthetic-code", "state": "forged-state"},
            follow_redirects=False,
        )
    assert callback.status_code == 303
    assert "reason=invalid_state" in callback.headers["location"]


def test_oauth_callback_returns_to_frontend_origin_from_start(monkeypatch) -> None:
    monkeypatch.setattr(meta_connect, "list_external_providers", lambda _owner: [])
    monkeypatch.setattr(
        meta_connect,
        "handle_oauth_callback",
        lambda *_args, **_kwargs: {},
    )
    monkeypatch.setenv("META_APP_ID", "synthetic-app-id")
    monkeypatch.setenv("META_APP_SECRET", "synthetic-app-secret")
    monkeypatch.setenv(
        "META_REDIRECT_URI",
        "https://example.test/api/meta-connect/oauth/callback",
    )
    monkeypatch.delenv("PUBLIC_APP_URL", raising=False)
    previous_auth_dependency = app.dependency_overrides.get(require_auth)
    app.dependency_overrides[require_auth] = lambda: {"id": 27}
    try:
        with TestClient(app) as client:
            started = client.get(
                "/api/meta-connect/oauth/start",
                headers={"Origin": "https://frontend.example.com"},
            )
            state = parse_qs(urlparse(started.json()["auth_url"]).query)["state"][0]
            callback = client.get(
                "/api/meta-connect/oauth/callback",
                params={"code": "synthetic-code", "state": state},
                follow_redirects=False,
            )
    finally:
        if previous_auth_dependency is None:
            app.dependency_overrides.pop(require_auth, None)
        else:
            app.dependency_overrides[require_auth] = previous_auth_dependency

    assert started.status_code == 200
    assert callback.status_code == 303
    assert callback.headers["location"] == (
        "https://frontend.example.com/ads-configuration?meta_connect=success"
    )


def test_oauth_redirect_uses_proxy_origin_unless_vault_or_environment_overrides(
    monkeypatch,
) -> None:
    monkeypatch.setattr(meta_connect, "list_external_providers", lambda _owner: [])
    monkeypatch.setenv("META_APP_ID", "synthetic-app-id")
    monkeypatch.setenv("META_APP_SECRET", "synthetic-app-secret")
    monkeypatch.delenv("META_REDIRECT_URI", raising=False)
    monkeypatch.delenv("PUBLIC_API_BASE_URL", raising=False)
    previous_auth_dependency = app.dependency_overrides.get(require_auth)
    app.dependency_overrides[require_auth] = lambda: {"id": 27}
    try:
        with TestClient(app) as client:
            forwarded = client.get(
                "/api/meta-connect/oauth/start",
                headers={
                    "X-Forwarded-Proto": "https",
                    "X-Forwarded-Host": "app.example.com",
                },
            )
        assert parse_qs(urlparse(forwarded.json()["auth_url"]).query)["redirect_uri"] == [
            "https://app.example.com/api/meta-connect/oauth/callback"
        ]

        monkeypatch.setenv(
            "META_REDIRECT_URI",
            "https://env.example.com/api/meta-connect/oauth/callback",
        )
        with TestClient(app) as client:
            environment = client.get(
                "/api/meta-connect/oauth/start",
                headers={
                    "X-Forwarded-Proto": "https",
                    "X-Forwarded-Host": "app.example.com",
                },
            )
        assert parse_qs(urlparse(environment.json()["auth_url"]).query)["redirect_uri"] == [
            "https://env.example.com/api/meta-connect/oauth/callback"
        ]

        provider = {
            "id": 41,
            "category": "META",
            "enabled": True,
            "status": "ACTIVE",
        }
        variable = {
            "id": 1,
            "var_key": "META_REDIRECT_URI",
            "status": "ACTIVE",
            "enabled": True,
        }
        monkeypatch.setattr(
            meta_connect,
            "list_external_providers",
            lambda owner: [provider] if owner == 27 else [],
        )
        monkeypatch.setattr(
            meta_connect,
            "list_external_provider_variables",
            lambda provider_id, owner: [variable]
            if (provider_id, owner) == (41, 27)
            else [],
        )
        monkeypatch.setattr(
            meta_connect,
            "reveal_variable",
            lambda provider_id, variable_id, owner: {
                "value": "https://vault.example.com/api/meta-connect/oauth/callback"
            }
            if (provider_id, variable_id, owner) == (41, 1, 27)
            else None,
        )
        with TestClient(app) as client:
            vault = client.get(
                "/api/meta-connect/oauth/start",
                headers={
                    "X-Forwarded-Proto": "https",
                    "X-Forwarded-Host": "app.example.com",
                },
            )
        assert parse_qs(urlparse(vault.json()["auth_url"]).query)["redirect_uri"] == [
            "https://vault.example.com/api/meta-connect/oauth/callback"
        ]
    finally:
        if previous_auth_dependency is None:
            app.dependency_overrides.pop(require_auth, None)
        else:
            app.dependency_overrides[require_auth] = previous_auth_dependency


def test_oauth_status_and_url_use_owner_noyau_credentials(monkeypatch) -> None:
    monkeypatch.delenv("META_APP_ID", raising=False)
    monkeypatch.delenv("META_APP_SECRET", raising=False)
    monkeypatch.delenv("META_REDIRECT_URI", raising=False)
    monkeypatch.setenv("PUBLIC_API_BASE_URL", "https://api.example.test")
    provider = {
        "id": 41,
        "category": "META",
        "enabled": True,
        "status": "ACTIVE",
    }
    variables = [
        {
            "id": 1,
            "var_key": "META_APP_ID",
            "status": "ACTIVE",
            "enabled": True,
        },
        {
            "id": 2,
            "var_key": "META_APP_SECRET",
            "status": "ACTIVE",
            "enabled": True,
        },
    ]
    monkeypatch.setattr(
        meta_connect,
        "list_external_providers",
        lambda owner: [provider] if owner == 27 else [],
    )
    monkeypatch.setattr(
        meta_connect,
        "list_external_provider_variables",
        lambda provider_id, owner: variables if (provider_id, owner) == (41, 27) else [],
    )
    credentials = {
        1: "mysql-app-id",
        2: "mysql-app-secret",
    }
    monkeypatch.setattr(
        meta_connect,
        "reveal_variable",
        lambda provider_id, variable_id, owner: {
            "value": credentials[variable_id]
        } if (provider_id, owner) == (41, 27) else None,
    )
    previous_auth_dependency = app.dependency_overrides.get(
        require_auth,
    )
    app.dependency_overrides[require_auth] = lambda: {"id": 27}
    try:
        with TestClient(app) as client:
            status = client.get("/api/meta-connect/oauth/status")
        started = meta_connect.build_oauth_url(27)
    finally:
        if previous_auth_dependency is None:
            app.dependency_overrides.pop(require_auth, None)
        else:
            app.dependency_overrides[require_auth] = previous_auth_dependency

    assert status.status_code == 200
    assert status.json() == {"configured": True, "missing": [], "source": "noyau"}
    assert "mysql-app-secret" not in status.text
    assert started["configured"] is True
    query = parse_qs(urlparse(started["auth_url"]).query)
    assert query["client_id"] == ["mysql-app-id"]
    assert query["redirect_uri"] == [
        "https://api.example.test/api/meta-connect/oauth/callback"
    ]
    assert "mysql-app-secret" not in started["auth_url"]


def test_save_keeps_owner_and_secret_values_in_noyau_only(monkeypatch) -> None:
    discovered = {
        "profile": {"id": "profile-1", "name": "Profile One"},
        "businesses": [{"id": "business-1", "name": "Business One"}],
        "ad_accounts": [{"id": "act_100", "account_id": "100", "name": "Ad Account"}],
        "pages": [{"id": "page-1", "name": "Page One", "category": "Local service"}],
        "whatsapp_accounts": [{
            "id": "waba-1",
            "name": "WhatsApp Account",
            "business_id": "business-1",
        }],
        "warnings": [],
    }
    monkeypatch.setattr(meta_connect, "discover_assets_from_token", lambda *_args: discovered)
    monkeypatch.setattr(
        meta_connect,
        "meta_get_all",
        lambda endpoint, *_args, **_kwargs: [{
            "id": "page-1",
            "access_token": PAGE_TOKEN,
        }] if endpoint == "me/accounts" else [],
    )
    monkeypatch.setattr(meta_connect, "get_provider_by_slug", lambda _slug, _owner: None)
    monkeypatch.setattr(meta_connect, "list_external_providers", lambda _owner: [])
    created: list[tuple[dict[str, object], int | None]] = []

    def create_provider(values, *, changed_by, owner_user_id):
        created.append((values, owner_user_id))
        return {"id": 41, **values}

    monkeypatch.setattr(meta_connect, "create_external_provider", create_provider)
    monkeypatch.setattr(meta_connect, "list_external_provider_variables", lambda *_args: [])
    stored: list[tuple[int, dict[str, object], int | None]] = []

    def upsert_variable(provider_id, values, *, changed_by, owner_user_id):
        stored.append((provider_id, values, owner_user_id))
        return {"id": len(stored), "var_key": values["var_key"]}

    monkeypatch.setattr(meta_connect, "upsert_external_provider_variable", upsert_variable)

    result = meta_connect.save_discovered_connection(
        73,
        "Team Meta",
        USER_TOKEN,
        {
            "selected_business_ids": ["business-1"],
            "selected_ad_account_ids": ["act_100"],
            "selected_page_ids": ["page-1"],
            "selected_waba_ids": ["waba-1"],
        },
    )

    assert created[0][1] == 73
    assert result["provider_id"] == 41
    assert result["capabilities"] == ["meta_ads_read", "meta_pages", "whatsapp_cloud"]
    assert capability_hub.provider_capabilities(created[0][0]) == result["capabilities"]
    assert all(provider_id == 41 and owner_id == 73 for provider_id, _, owner_id in stored)
    stored_values = {item["var_key"]: item for _, item, _ in stored}
    assert stored_values["META_ACCESS_TOKEN"]["is_secret"] is True
    assert stored_values["META_PAGE_TOKEN"]["is_secret"] is True
    assert stored_values["META_PAGE_TOKEN_page_1"]["value"] == PAGE_TOKEN
    assert USER_TOKEN not in json.dumps(result)
    assert PAGE_TOKEN not in json.dumps(result)


def test_saving_same_connection_reuses_one_parent_when_capabilities_change(monkeypatch) -> None:
    discovered = {
        "profile": {"id": "profile-1", "name": "Profile One"},
        "businesses": [],
        "ad_accounts": [],
        "pages": [],
        "whatsapp_accounts": [],
        "warnings": [],
    }
    monkeypatch.setattr(meta_connect, "discover_assets_from_token", lambda *_args: discovered)
    existing = {
        "id": 52,
        "slug": "meta-connect-ads-pages-my-meta-app",
        "name": "My Meta App",
    }
    monkeypatch.setattr(meta_connect, "get_provider_by_slug", lambda *_args: None)
    monkeypatch.setattr(meta_connect, "list_external_providers", lambda _owner: [existing])
    monkeypatch.setattr(meta_connect, "list_external_provider_variables", lambda *_args: [])
    updated: list[tuple[int, dict[str, object], int | None]] = []
    monkeypatch.setattr(
        meta_connect,
        "update_external_provider",
        lambda provider_id, values, *, changed_by, owner_user_id: (
            updated.append((provider_id, values, owner_user_id))
            or {"id": provider_id, **values}
        ),
    )
    monkeypatch.setattr(
        meta_connect,
        "create_external_provider",
        lambda *_args, **_kwargs: pytest.fail("A duplicate parent provider was created."),
    )
    monkeypatch.setattr(
        meta_connect,
        "upsert_external_provider_variable",
        lambda *_args, **_kwargs: {},
    )

    saved = meta_connect.save_discovered_connection(
        73,
        "My Meta App",
        USER_TOKEN,
        {},
    )

    assert saved["provider_id"] == 52
    assert updated[0][0] == 52
    assert updated[0][2] == 73
    assert updated[0][1]["slug"].startswith("meta-connect-ads-my-meta-app-")
    assert saved["capabilities"] == ["meta_ads_read"]
