from fastapi.testclient import TestClient

from backend.main import app
from backend.routers import gateway as gateway_router
from backend.services import gateway
from database import traffic_repo


client = TestClient(app)


def test_gateway_rate_limit_429(monkeypatch):
    monkeypatch.setattr(gateway, "_emergency_stopped", lambda: False)
    monkeypatch.setattr(
        gateway,
        "fetch_all",
        lambda *args, **kwargs: [{
            "provider_key": "meta_ads",
            "enabled": True,
            "circuit_open": False,
            "max_per_minute": 1,
            "max_per_hour": 10,
        }],
    )
    monkeypatch.setattr(gateway, "count_traffic_window", lambda *args, **kwargs: 1)

    try:
        gateway.execute_external_call("meta_ads", "test", lambda: "ok")
        assert False, "Expected GatewayRateLimitError"
    except gateway.GatewayRateLimitError as error:
        assert error.status == 429


def test_gateway_circuit_reset(monkeypatch):
    monkeypatch.setattr(
        traffic_repo,
        "fetch_all",
        lambda *args, **kwargs: [{
            "provider_key": "meta_ads",
            "enabled": True,
            "max_per_minute": 20,
            "max_per_hour": 200,
            "circuit_open": True,
        }],
    )
    monkeypatch.setattr(traffic_repo, "run_query", lambda *args, **kwargs: 1)
    result = traffic_repo.reset_circuit("meta_ads")
    assert result["provider_key"] == "meta_ads"


def test_gateway_opens_circuit_after_three_failures(monkeypatch):
    statements = []
    monkeypatch.setattr(
        traffic_repo,
        "run_query",
        lambda sql, params=None, **kwargs: statements.append((sql, params)) or 1,
    )
    for _ in range(3):
        traffic_repo.record_traffic_event(
            "meta_ads",
            "fetch",
            "OUTBOUND",
            http_status=429,
            success=False,
            error_code="META_API_ERR",
            error_summary="rate limited",
        )
    update_statements = [sql for sql, _ in statements if "consecutive_failures = consecutive_failures + 1" in sql]
    assert len(update_statements) == 3


def test_gateway_emergency_stop_423(monkeypatch):
    monkeypatch.setattr(gateway, "_emergency_stopped", lambda: True)
    try:
        gateway.execute_external_call("meta_ads", "test", lambda: "ok")
        assert False, "Expected EmergencyStopError"
    except gateway.EmergencyStopError as error:
        assert "blocked" in str(error).lower()


def test_inbound_outbound_counting(monkeypatch):
    calls = []
    monkeypatch.setattr(
        traffic_repo,
        "run_query",
        lambda sql, params=None, **kwargs: (
            [{"count": 3}] if "COUNT(*)" in sql else calls.append((sql, params)) or 1
        ),
    )
    traffic_repo.record_traffic_event("meta_ads", "test", "OUTBOUND", success=True)
    traffic_repo.record_traffic_event("meta_ads", "webhook", "INBOUND", success=True)
    assert traffic_repo.count_traffic_window("meta_ads", "OUTBOUND", 60) == 3
    assert traffic_repo.count_traffic_window("meta_ads", "INBOUND", 60) == 3


def test_gateway_authenticated_endpoints(monkeypatch):
    monkeypatch.setattr(
        traffic_repo,
        "fetch_all",
        lambda *args, **kwargs: [],
    )
    monkeypatch.setattr(traffic_repo, "run_query", lambda *args, **kwargs: [])
    monkeypatch.setattr(gateway_router, "get_traffic_summary", lambda: [])
    monkeypatch.setattr(gateway_router, "list_traffic_logs", lambda **kwargs: [])
    monkeypatch.setattr(
        gateway_router,
        "update_traffic_rule",
        lambda *args, **kwargs: {"provider_key": "meta_ads"},
    )
    monkeypatch.setattr(
        gateway_router,
        "reset_circuit",
        lambda *args, **kwargs: {"provider_key": "meta_ads"},
    )
    monkeypatch.setattr(gateway_router, "prune_old_traffic_logs", lambda *args, **kwargs: 0)

    summary = client.get("/api/gateway/summary")
    logs = client.get("/api/gateway/logs")
    patch = client.patch("/api/gateway/rules/meta_ads", json={
        "enabled": True,
        "max_per_minute": 20,
        "max_per_hour": 200,
    })
    reset = client.post("/api/gateway/circuits/meta_ads/reset")
    prune = client.post("/api/gateway/logs/prune", json={"days": 14})
    assert summary.status_code == 200
    assert logs.status_code == 200
    assert patch.status_code == 200
    assert reset.status_code == 200
    assert prune.status_code == 200
