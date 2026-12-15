"""Focused tests for Step 2 snapshot, settings, metrics, and Sandbox features."""

import json
from decimal import Decimal
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from backend.main import app
from backend.services import sandbox as sandbox_service
from backend.services import settings as settings_service
from backend.services import snapshots as snapshots_service
from providers.meta import ads, sandbox
from providers.meta.client import MetaAPIError


def test_snapshot_and_sandbox_routes_use_isolated_services(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "backend.routers.snapshots.saved_snapshots",
        lambda account_id=None: [{
            "id": 4,
            "account_id": "act_1",
            "synced_at": "2026-01-01",
            "source": "manual",
            "total_campaigns": 1,
            "total_spend": 10,
        }],
    )
    monkeypatch.setattr(
        "backend.routers.snapshots.compare_saved_snapshots",
        lambda *args: {"old_snapshot_id": None, "new_snapshot_id": 4, "items": []},
    )
    monkeypatch.setattr(
        "backend.routers.snapshots.edit_snapshot_item",
        lambda item_id, updates: {"id": item_id, **updates},
    )
    monkeypatch.setattr("backend.routers.snapshots.remove_snapshot_item", lambda _: True)
    monkeypatch.setattr(
        "backend.routers.sandbox.sandbox_status",
        lambda: {"token_configured": True, "sandbox_ads_enabled": True},
    )
    monkeypatch.setattr(
        "backend.routers.sandbox.create_sandbox_ad",
        lambda: {
            "campaign_id": "c1",
            "ad_set_id": "s1",
            "creative_id": "cr1",
            "ad_id": "a1",
        },
    )
    client = TestClient(app)

    assert client.get("/api/snapshots").json()[0]["id"] == 4
    assert client.get("/api/snapshots/compare").json()["new_snapshot_id"] == 4
    patched = client.patch("/api/snapshots/items/7", json={"user_note": "Reviewed"})
    assert patched.json() == {"id": 7, "user_note": "Reviewed"}
    assert client.delete("/api/snapshots/items/7").json() == {"deleted": True}
    assert client.get("/api/sandbox/status").json() == {
        "token_configured": True,
        "sandbox_ads_enabled": True,
    }
    assert client.post("/api/sandbox/ads").json()["ad_id"] == "a1"


def test_snapshot_comparison_returns_metric_deltas(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        snapshots_service,
        "get_snapshot_items",
        lambda snapshot_id: (
            [
                {"id": 1, "campaign_id": "c1", "spend": Decimal("12.50"), "clicks": 2}
            ]
            if snapshot_id == 10
            else [
                {"id": 2, "campaign_id": "c1", "spend": Decimal("15.00"), "clicks": 5},
                {"id": 3, "campaign_id": "c2", "spend": Decimal("3.00"), "clicks": 1},
            ]
        ),
    )

    compared = snapshots_service.compare_saved_snapshots(10, 11)

    first = next(item for item in compared["items"] if item["key"] == "campaign_id:c1")
    added = next(item for item in compared["items"] if item["key"] == "campaign_id:c2")
    assert first["delta"]["spend"] == 2.5
    assert first["delta"]["clicks"] == 3
    assert added["old"] is None
    assert added["delta"]["spend"] == 3


def test_snapshot_item_crud_updates_user_note(monkeypatch: pytest.MonkeyPatch) -> None:
    current = {"id": 7, "status": "ACTIVE", "user_note": None}
    monkeypatch.setattr(snapshots_service, "get_snapshot_item", lambda _: current.copy())
    update = Mock(side_effect=lambda _, values: current.update(values))
    monkeypatch.setattr(snapshots_service, "update_snapshot_item", update)

    item = snapshots_service.edit_snapshot_item(7, {"status": "PAUSED", "user_note": "Reviewed"})

    update.assert_called_once_with(7, {"status": "PAUSED", "user_note": "Reviewed"})
    assert item["user_note"] == "Reviewed"
    monkeypatch.setattr(snapshots_service, "delete_snapshot_item", lambda _: True)
    assert snapshots_service.remove_snapshot_item(7)


def test_control_settings_persist_and_clamp_auto_sync_interval(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state: dict[str, str] = {}
    monkeypatch.setattr(settings_service.config, "reload_config", lambda: None)
    monkeypatch.setattr(settings_service.config, "EMERGENCY_STOP", False)
    monkeypatch.setattr(settings_service, "get_all_settings", lambda: {})
    monkeypatch.setattr(
        settings_service,
        "get_system_state",
        lambda key, default=None: state.get(key, default),
    )
    monkeypatch.setattr(
        settings_service,
        "set_system_state",
        lambda key, value: state.__setitem__(key, value),
    )

    below_range = settings_service.update_operational_settings({
        "AUTO_SYNC_ENABLED": True,
        "AUTO_SYNC_INTERVAL_MINUTES": 5,
        "SANDBOX_ADS_ENABLED": True,
    })
    assert below_range["AUTO_SYNC_INTERVAL_MINUTES"] == 20
    assert below_range["AUTO_SYNC_ENABLED"] is True
    assert below_range["SANDBOX_ADS_ENABLED"] is True
    assert state["auto_sync_interval_minutes"] == "20"

    above_range = settings_service.update_operational_settings({
        "AUTO_SYNC_INTERVAL_MINUTES": 90,
    })
    assert above_range["AUTO_SYNC_INTERVAL_MINUTES"] == 60
    assert state["auto_sync_interval_minutes"] == "60"


def test_campaign_metrics_are_normalized_from_actions_and_purchase_roas(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    token = "synthetic-read-token"
    monkeypatch.setattr(ads, "check_and_record", lambda *_: None)
    monkeypatch.setattr(
        ads,
        "meta_get",
        lambda *_args, **_kwargs: {
            "id": "act_1",
            "name": f"Test {token}",
            "currency": "USD",
        },
    )

    def get_all(endpoint: str, *_args: object, **_kwargs: object) -> list[dict[str, object]]:
        if endpoint.endswith("/campaigns"):
            return [{
                "id": "campaign_1",
                "name": "Sales campaign",
                "status": "ACTIVE",
                "objective": "OUTCOME_SALES",
                "daily_budget": "1500",
                "insights": {"data": [{
                    "spend": "10",
                    "impressions": "100",
                    "reach": "80",
                    "clicks": "5",
                    "frequency": "1.25",
                    "cpc": "2",
                    "cpm": "100",
                    "ctr": "5",
                    "actions": [{"action_type": "purchase", "value": "2"}],
                    "purchase_roas": [{"action_type": "omni_purchase", "value": "3.75"}],
                }]},
            }]
        return []

    monkeypatch.setattr(ads, "meta_get_all", get_all)

    result = ads.fetch_ad_account(
        {"id": "act_1", "name": "Test"},
        access_token=token,
    )
    campaign = result["campaigns"][0]

    assert campaign["status"] == "ACTIVE"
    assert campaign["objective"] == "OUTCOME_SALES"
    assert campaign["daily_budget"] == 15
    assert campaign["conversions"] == 2
    assert campaign["roas"] == 3.75
    assert result["account"]["name"] == "Test [REDACTED]"


def test_sandbox_ad_creation_uses_dedicated_token_and_paused_objects(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sandbox_token = "synthetic-sandbox-token"
    monkeypatch.setattr(sandbox.config, "META_GRAPH_BASE_URL", "https://graph.test")
    ids = iter(("campaign_1", "adset_1", "creative_1", "ad_1"))
    requests: list[tuple[str, dict[str, object]]] = []

    class Response:
        ok = True
        status_code = 200

        def __init__(self, object_id: str) -> None:
            self.object_id = object_id

        def json(self) -> dict[str, str]:
            return {"id": self.object_id}

    def post(url: str, **kwargs: object) -> Response:
        requests.append((url, kwargs))
        return Response(next(ids))

    monkeypatch.setattr("providers.meta.sandbox.requests.post", post)
    before_request = Mock()

    result = sandbox.create_test_ad(
        token=sandbox_token,
        account_id="act_123",
        page_id="456",
        before_request=before_request,
        api_version="v20.0",
        app_id="synthetic-meta-app-id",
    )

    assert result == {
        "campaign_id": "campaign_1",
        "ad_set_id": "adset_1",
        "creative_id": "creative_1",
        "ad_id": "ad_1",
    }
    assert len(requests) == 4
    assert before_request.call_count == 4
    assert all(
        kwargs["headers"]["Authorization"] == f"Bearer {sandbox_token}"
        for _, kwargs in requests
    )
    assert all("/act_123/" in url for url, _ in requests)
    assert all("/v20.0/" in url for url, _ in requests)
    assert all(
        kwargs["headers"]["User-Agent"] == "MetaLab/synthetic-meta-app-id"
        for _, kwargs in requests
    )
    assert (
        requests[0][1]["data"]["is_adset_budget_sharing_enabled"]
        == "false"
    )
    assert requests[0][1]["data"]["status"] == "PAUSED"
    assert requests[1][1]["data"]["status"] == "PAUSED"
    assert requests[3][1]["data"]["status"] == "PAUSED"
    creative = json.loads(requests[2][1]["data"]["object_story_spec"])
    assert creative["page_id"] == "456"
    assert sandbox_token not in repr(result)


def test_sandbox_post_400_error_includes_endpoint_and_safe_meta_diagnostics(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sandbox_token = "synthetic-sandbox-token"
    monkeypatch.setattr(sandbox.config, "META_GRAPH_BASE_URL", "https://graph.test")
    monkeypatch.setattr(sandbox, "check_and_record", lambda *_: None)

    class Response:
        ok = False
        status_code = 400

        def json(self) -> dict[str, object]:
            return {
                "error": {
                    "code": 100,
                    "error_subcode": 33,
                    "error_user_msg": "Invalid campaign parameter",
                    "message": "Detailed internal message",
                }
            }

    monkeypatch.setattr(
        "providers.meta.sandbox.requests.post",
        lambda *_args, **_kwargs: Response(),
    )

    with pytest.raises(MetaAPIError) as error:
        sandbox._post(
            "act_123/campaigns",
            sandbox_token,
            {"name": "Test"},
            api_version="v20.0",
        )

    diagnostic = str(error.value)
    assert "act_123/campaigns" in diagnostic
    assert "Invalid campaign parameter" in diagnostic
    assert "code=100" in diagnostic
    assert "error_subcode=33" in diagnostic
    assert sandbox_token not in diagnostic


def test_sandbox_creation_is_refused_when_emergency_stop_is_active(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        sandbox_service,
        "control_settings",
        lambda: {"EMERGENCY_STOP": True, "SANDBOX_ADS_ENABLED": True},
    )
    create = Mock()
    monkeypatch.setattr(sandbox_service, "create_test_ad", create)

    with pytest.raises(sandbox_service.EmergencyStopError):
        sandbox_service.create_sandbox_ad()

    create.assert_not_called()


def test_sandbox_creation_requires_the_explicit_enable_setting(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        sandbox_service,
        "control_settings",
        lambda: {"EMERGENCY_STOP": False, "SANDBOX_ADS_ENABLED": False},
    )
    create = Mock()
    monkeypatch.setattr(sandbox_service, "create_test_ad", create)

    with pytest.raises(sandbox_service.SandboxAdsDisabledError):
        sandbox_service.create_sandbox_ad()

    create.assert_not_called()


def test_sandbox_creation_requires_registry_token_even_when_environment_has_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        sandbox_service,
        "control_settings",
        lambda: {"EMERGENCY_STOP": False, "SANDBOX_ADS_ENABLED": True},
    )
    monkeypatch.setattr(
        "backend.services.connections.get_provider_runtime_config",
        lambda _slug: None,
    )
    monkeypatch.setenv("META_SANDBOX_ADS_TOKEN", "synthetic-env-sandbox-token")

    with pytest.raises(MetaAPIError, match="configured in MySQL") as error:
        sandbox_service.create_sandbox_ad()

    assert error.value.error_code == "META_API_ERR"
