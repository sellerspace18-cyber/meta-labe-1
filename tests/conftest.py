"""Default authenticated principal for API tests outside auth-specific cases."""

import pytest

from backend.main import app
from backend.services.auth import require_auth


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
