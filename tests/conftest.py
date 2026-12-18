"""Default authenticated principal for API tests outside auth-specific cases."""

import pytest

from backend.main import app
from backend.services.auth import require_auth
import database.error_logs_repo as error_logs_repo
import database.traffic_repo as traffic_repo


@pytest.fixture(autouse=True)
def isolate_live_mysql(monkeypatch):
    """Block unmocked writes to traffic/error audit tables during pytest."""

    def guarded_run_query(table_name):
        def guard(sql, parameters=None, *, fetch=True):
            statement = str(sql).lstrip().upper()
            mutating = statement.startswith(("INSERT", "UPDATE", "DELETE"))
            if mutating and table_name in str(sql).lower():
                return 1
            return repository_run_queries[table_name](sql, parameters, fetch=fetch)

        return guard

    repository_run_queries = {
        "external_traffic_logs": traffic_repo.run_query,
        "service_error_logs": error_logs_repo.run_query,
    }
    monkeypatch.setattr(
        traffic_repo,
        "run_query",
        guarded_run_query("external_traffic_logs"),
    )
    monkeypatch.setattr(
        error_logs_repo,
        "run_query",
        guarded_run_query("service_error_logs"),
    )
    yield


@pytest.fixture(autouse=True)
def authenticate_api_requests():
    previous_overrides = app.dependency_overrides.copy()
    app.dependency_overrides[require_auth] = lambda: {
        "id": 1,
        "username": "test-admin",
        "role": "ADMIN",
        "permissions_json": ["*"],
        "is_active": True,
    }
    yield
    app.dependency_overrides.clear()
    app.dependency_overrides.update(previous_overrides)
