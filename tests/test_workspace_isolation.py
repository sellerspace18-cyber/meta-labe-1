from fastapi import HTTPException

from backend.services.auth import (
    assert_workspace_write_access,
    is_alpha_admin,
    resolve_workspace_owner_id,
)


def _user(user_id: int, username: str, role: str = "USER") -> dict:
    return {
        "id": user_id,
        "username": username,
        "role": role,
        "permissions_json": ["*"],
        "is_active": True,
    }


def test_regular_user_is_scoped_to_own_workspace() -> None:
    user_a = _user(1, "alice")
    assert resolve_workspace_owner_id(user_a) == 1
    try:
        resolve_workspace_owner_id(user_a, 2)
    except HTTPException as error:
        assert error.status_code == 403
    else:
        raise AssertionError("A regular user was allowed to select another workspace.")


def test_alpha_admin_bibich_scopes_and_writes_both_workspaces() -> None:
    bibich = _user(99, "BiBiCh", "admin")
    assert is_alpha_admin(bibich)
    assert resolve_workspace_owner_id(bibich) == 99
    assert resolve_workspace_owner_id(bibich, 1) == 1
    assert resolve_workspace_owner_id(bibich, 2) == 2
    assert_workspace_write_access(bibich, 1)
    assert_workspace_write_access(bibich, 2)


def test_cross_workspace_write_is_forbidden() -> None:
    user_a = _user(1, "alice")
    try:
        assert_workspace_write_access(user_a, 2)
    except HTTPException as error:
        assert error.status_code == 403
    else:
        raise AssertionError("User A was allowed to modify User B's resource.")


def test_alpha_admin_definition_requires_exact_role_and_username() -> None:
    assert not is_alpha_admin(_user(1, "bibich", "USER"))
    assert not is_alpha_admin(_user(1, "someone", "ADMIN"))
