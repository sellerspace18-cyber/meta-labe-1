"""MySQL repository and password helpers for application users."""

import hashlib
import hmac
import os
import secrets
from typing import Any

import config
from database.database import fetch_all, insert_row, run_query

_PBKDF2_ITERATIONS = 600_000
_SALT_BYTES = 16


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(_SALT_BYTES)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        _PBKDF2_ITERATIONS,
    )
    return f"pbkdf2_sha256${_PBKDF2_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, password_hash: str) -> bool:
    try:
        algorithm, iterations_text, salt_hex, digest_hex = password_hash.split("$")
        if algorithm != "pbkdf2_sha256":
            return False
        iterations = int(iterations_text)
        if iterations < 1:
            return False
        salt = bytes.fromhex(salt_hex)
        expected_digest = bytes.fromhex(digest_hex)
    except (AttributeError, ValueError):
        return False

    actual_digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        iterations,
    )
    return hmac.compare_digest(actual_digest, expected_digest)


def get_user_by_username(username: str) -> dict[str, Any] | None:
    rows = fetch_all("users", {"username": username}, limit=1)
    return rows[0] if rows else None


def get_user_by_id(user_id: int) -> dict[str, Any] | None:
    rows = fetch_all("users", {"id": user_id}, limit=1)
    return rows[0] if rows else None


def list_users() -> list[dict[str, Any]]:
    return run_query(
        """
        SELECT id, username, role, permissions_json, is_active, created_by,
               created_at, updated_at
        FROM users
        ORDER BY id
        """
    )


def create_user(
    username: str,
    password: str,
    *,
    role: str = "USER",
    permissions: list[str] | None = None,
    created_by: int | None = None,
) -> dict[str, Any]:
    insert_row(
        "users",
        {
            "username": username,
            "password_hash": hash_password(password),
            "role": role,
            "permissions_json": permissions if permissions is not None else ["*"],
            "is_active": True,
            "created_by": created_by,
        },
    )
    user = get_user_by_username(username)
    if user is None:
        raise RuntimeError("The created user could not be loaded.")
    return user


def update_user_credentials(
    user_id: int,
    *,
    username: str | None = None,
    password: str | None = None,
) -> dict[str, Any] | None:
    updates: dict[str, str] = {}
    if username is not None:
        updates["username"] = username
    if password is not None:
        updates["password_hash"] = hash_password(password)
    if not updates:
        raise ValueError("At least one credential must be provided.")

    assignments = ", ".join(f"`{column}` = %s" for column in updates)
    run_query(
        f"UPDATE users SET {assignments} WHERE id = %s",
        [*updates.values(), user_id],
        fetch=False,
    )
    return get_user_by_id(user_id)


def ensure_admin_from_env() -> dict[str, Any] | None:
    config.reload_config()
    if fetch_all("users", limit=1):
        return None

    username = os.getenv("ADMIN_USERNAME", "").strip()
    password = os.getenv("ADMIN_PASSWORD", "")
    if not username or not password:
        return None
    return create_user(
        username,
        password,
        role="ADMIN",
        permissions=["*"],
    )
