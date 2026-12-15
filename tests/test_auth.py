"""Authentication and user-management route tests."""

from datetime import datetime, timezone
from typing import Any
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from backend.main import app
from backend.routers import auth as auth_router
from backend.services import auth as auth_service
from backend.services.auth import SESSION_COOKIE_NAME, require_auth
from database import users_repo


def _user(
    *,
    user_id: int = 1,
    username: str = "admin",
    role: str = "ADMIN",
    password_hash: str | None = None,
) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    return {
        "id": user_id,
        "username": username,
        "role": role,
        "permissions_json": ["*"],
        "is_active": True,
        "created_by": None,
        "created_at": now,
        "updated_at": now,
        "password_hash": password_hash or users_repo.hash_password("correct-password"),
    }


def _configure_session(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(auth_service.config, "reload_config", lambda: None)
    monkeypatch.setattr(auth_service.config, "AUTH_SECRET_KEY", "synthetic-session-secret")


def test_login_logout_and_current_user(monkeypatch: pytest.MonkeyPatch) -> None:
    _configure_session(monkeypatch)
    user = _user()
    monkeypatch.setattr(auth_router, "get_user_by_username", lambda _: user)
    monkeypatch.setattr(auth_service, "get_user_by_id", lambda _: user)
    client = TestClient(app)
    response = client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "correct-password"},
    )
    assert response.status_code == 200
    assert response.json() == {
        "id": 1,
        "username": "admin",
        "role": "ADMIN",
        "permissions": ["*"],
    }
    assert "httponly" in response.headers["set-cookie"].lower()
    assert "samesite=lax" in response.headers["set-cookie"].lower()

    app.dependency_overrides.pop(require_auth, None)
    current_user = client.get("/api/auth/me")
    assert current_user.status_code == 200
    assert current_user.json()["username"] == "admin"

    logged_out = client.post("/api/auth/logout")
    assert logged_out.status_code == 204
    assert logged_out.headers["set-cookie"].lower().find("max-age=0") >= 0
    assert client.get("/api/auth/me").status_code == 401


def test_protected_route_returns_401_without_session() -> None:
    app.dependency_overrides.pop(require_auth, None)
    response = TestClient(app).get("/api/accounts")
    assert response.status_code == 401


def test_user_creation_is_admin_only(monkeypatch: pytest.MonkeyPatch) -> None:
    _configure_session(monkeypatch)
    app.dependency_overrides.pop(require_auth, None)
    current = _user(role="USER")
    monkeypatch.setattr(auth_service, "get_user_by_id", lambda _: current)
    client = TestClient(app)
    client.cookies.set(SESSION_COOKIE_NAME, auth_service.create_session_token(1))

    response = client.post(
        "/api/auth/users",
        json={"username": "another", "password": "valid-password"},
    )
    assert response.status_code == 403


def test_user_can_update_own_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    _configure_session(monkeypatch)
    current = _user()
    monkeypatch.setattr(auth_service, "get_user_by_id", lambda _: current)
    monkeypatch.setattr(auth_router, "get_user_by_id", lambda _: current)
    monkeypatch.setattr(auth_router, "get_user_by_username", lambda name: current if name == "admin" else None)

    updated = {**current, "username": "renamed"}
    update = lambda _user_id, **_values: updated
    monkeypatch.setattr(auth_router, "update_user_credentials", update)
    client = TestClient(app)
    client.cookies.set(SESSION_COOKIE_NAME, auth_service.create_session_token(1))

    response = client.patch(
        "/api/auth/credentials",
        json={"username": "renamed", "password": "new-password"},
    )
    assert response.status_code == 200
    assert response.json()["username"] == "renamed"
    assert "password_hash" not in response.json()


def test_admin_is_seeded_only_when_users_table_is_empty(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(users_repo.config, "reload_config", lambda: None)
    monkeypatch.setenv("ADMIN_USERNAME", "bootstrap-admin")
    monkeypatch.setenv("ADMIN_PASSWORD", "synthetic-bootstrap-password")
    rows: list[dict[str, Any]] = []
    monkeypatch.setattr(users_repo, "fetch_all", lambda *_args, **_kwargs: rows)
    create = Mock(return_value={"id": 1, "username": "bootstrap-admin"})
    monkeypatch.setattr(users_repo, "create_user", create)

    seeded = users_repo.ensure_admin_from_env()
    assert seeded == {"id": 1, "username": "bootstrap-admin"}
    create.assert_called_once_with(
        "bootstrap-admin",
        "synthetic-bootstrap-password",
        role="ADMIN",
        permissions=["*"],
    )

    rows.append({"id": 1})
    assert users_repo.ensure_admin_from_env() is None
    create.assert_called_once()
