"""Focused tests for provider capability discovery and runtime isolation."""

import pytest

from backend.services import capability_hub, gateway, providers_registry


def _provider(provider_id: int, slug: str, category: str, **overrides):
    return {
        "id": provider_id,
        "slug": slug,
        "name": slug,
        "category": category,
        "base_url": "https://provider.example.test",
        "auth_method": "BEARER_HEADER",
        "auth_param_name": "Authorization",
        "auth_var_key": "DEEPSEEK_API_KEY" if slug.startswith("deepseek") else "META_ACCESS_TOKEN",
        "status": "UNTESTED",
        "enabled": True,
        **overrides,
    }


def _secret_variable(provider_id: int, key: str, value: str = "synthetic-secret"):
    return {
        "id": provider_id * 10,
        "provider_id": provider_id,
        "var_key": key,
        "status": "ACTIVE",
        "is_secret": True,
        "last4": value[-4:],
    }


def test_future_socket_capability_registers_without_core_changes(monkeypatch) -> None:
    capability_hub.register_socket({
        "preset": "test-carrier",
        "slug_prefixes": ["test-carrier"],
        "capabilities": ["shipping_carrier"],
        "required_vars": ["CARRIER_TOKEN"],
    })
    provider = _provider(
        41,
        "test-carrier-shop",
        "CUSTOM",
        auth_var_key="CARRIER_TOKEN",
    )
    monkeypatch.setattr(capability_hub, "list_providers", lambda owner: [provider] if owner == 9 else [])
    monkeypatch.setattr(
        capability_hub,
        "list_provider_variables",
        lambda provider_id, owner: [_secret_variable(provider_id, "CARRIER_TOKEN")]
        if owner == 9 else [],
    )
    monkeypatch.setattr(
        capability_hub,
        "get_provider",
        lambda provider_id, owner: provider if (provider_id, owner) == (41, 9) else None,
    )
    monkeypatch.setattr(
        capability_hub,
        "reveal_variable",
        lambda _provider_id, _var_id, _owner: {
            "var_key": "CARRIER_TOKEN",
            "value": "synthetic-carrier-secret",
        },
    )

    discovered = capability_hub.list_active_for_capability(9, "shipping_carrier")
    runtime = capability_hub.resolve_provider_runtime(9, "shipping_carrier", 41)

    assert discovered[0]["preset"] == "test-carrier"
    assert discovered[0]["capabilities"] == ["shipping_carrier"]
    assert runtime["decrypted_vars"]["CARRIER_TOKEN"] == "synthetic-carrier-secret"


def test_deepseek_discovery_is_owner_scoped_and_secret_free(monkeypatch) -> None:
    provider = _provider(5, "deepseek-team", "AI", auth_var_key="DEEPSEEK_API_KEY")
    secret_value = "synthetic-deepseek-secret"
    monkeypatch.setattr(
        capability_hub,
        "list_providers",
        lambda owner: [provider] if owner == 23 else [],
    )
    monkeypatch.setattr(
        capability_hub,
        "list_provider_variables",
        lambda provider_id, owner: [_secret_variable(provider_id, "DEEPSEEK_API_KEY", secret_value)]
        if (provider_id, owner) == (5, 23) else [],
    )
    monkeypatch.setattr(
        capability_hub,
        "reveal_variable",
        lambda *_args: {"var_key": "DEEPSEEK_API_KEY", "value": secret_value},
    )

    same_owner = capability_hub.list_active_for_capability(23, "ai_chat")
    other_owner = capability_hub.list_active_for_capability(24, "ai_chat")

    assert [item["slug"] for item in same_owner] == ["deepseek-team"]
    assert other_owner == []
    assert same_owner[0]["ready"] is True
    assert secret_value not in repr(same_owner)


def test_disabled_ai_provider_does_not_affect_meta_ads_discovery(monkeypatch) -> None:
    providers = [
        _provider(1, "deepseek-disabled", "AI", enabled=False),
        _provider(2, "meta-ads-team", "META", auth_var_key="META_ACCESS_TOKEN"),
    ]
    monkeypatch.setattr(capability_hub, "list_providers", lambda _owner: providers)
    monkeypatch.setattr(
        capability_hub,
        "list_provider_variables",
        lambda provider_id, _owner: [
            _secret_variable(provider_id, "META_ACCESS_TOKEN", "synthetic-meta-secret")
        ] if provider_id == 2 else [],
    )

    assert capability_hub.list_active_for_capability(7, "ai_chat") == []
    meta_ads = capability_hub.list_active_for_capability(7, "meta_ads_read")

    assert [item["provider_id"] for item in meta_ads] == [2]
    assert "synthetic-meta-secret" not in repr(meta_ads)


def test_new_deepseek_provider_gets_gateway_rule_without_manual_setup(monkeypatch) -> None:
    slug = "deepseek-deepseek-ai"
    rules: dict[str, dict[str, object]] = {}
    created = _provider(52, slug, "AI")

    def insert_rule(sql, params, *, fetch):
        assert "INSERT IGNORE INTO external_traffic_rules" in sql
        assert fetch is False
        provider_key, max_per_minute, max_per_hour = params
        rules.setdefault(
            provider_key,
            {
                "provider_key": provider_key,
                "enabled": True,
                "max_per_minute": max_per_minute,
                "max_per_hour": max_per_hour,
                "circuit_open": False,
            },
        )

    monkeypatch.setattr(providers_registry, "create_provider_row", lambda *_args, **_kwargs: created)
    monkeypatch.setattr(providers_registry, "run_query", insert_rule)
    monkeypatch.setattr(
        gateway,
        "fetch_all",
        lambda _table, filters, **_kwargs: [rules[filters["provider_key"]]]
        if filters["provider_key"] in rules else [],
    )
    monkeypatch.setattr(gateway, "_emergency_stopped", lambda: False)
    monkeypatch.setattr(gateway, "count_traffic_window", lambda *_args: 0)
    traffic_events = []
    monkeypatch.setattr(gateway, "record_traffic_event", lambda *args, **kwargs: traffic_events.append(args))

    provider = providers_registry.create_external_provider(
        {"slug": slug, "category": "AI"},
        changed_by="test-user",
    )
    result = gateway.execute_external_call(slug, "chat_completion", lambda: "ok")

    assert provider["slug"] == slug
    assert rules[slug]["max_per_minute"] == 15
    assert rules[slug]["max_per_hour"] == 120
    assert result == "ok"
    assert traffic_events[0][0:2] == (slug, "chat_completion")

    rules[slug]["enabled"] = False
    with pytest.raises(
        gateway.GatewayBlockedError,
        match="disabled by Traffic & Shield",
    ) as blocked:
        gateway.execute_external_call(slug, "chat_completion", lambda: "blocked")
    assert blocked.value.status == 403
