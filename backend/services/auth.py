"""Signed cookie sessions and authentication dependencies."""

import base64
import hashlib
import hmac
import json
import time
from typing import Any

from fastapi import Depends, HTTPException, Request, status

import config
from database.users_repo import get_user_by_id

SESSION_COOKIE_NAME = "meta_lab_session"
SESSION_MAX_AGE = 7 * 24 * 60 * 60


def _session_key() -> bytes:
    config.reload_config()
    secret = config.AUTH_SECRET_KEY or config.APP_ENCRYPTION_KEY or config.MYSQL_PASSWORD
    if not secret:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication is not configured.",
        )
    return secret.encode("utf-8")


def create_session_token(user_id: int, *, now: int | None = None) -> str:
    expires_at = (int(time.time()) if now is None else now) + SESSION_MAX_AGE
    payload = f"{user_id}:{expires_at}".encode("ascii")
    encoded_payload = base64.urlsafe_b64encode(payload).rstrip(b"=")
    signature = hmac.new(_session_key(), encoded_payload, hashlib.sha256).digest()
    encoded_signature = base64.urlsafe_b64encode(signature).rstrip(b"=")
    return f"{encoded_payload.decode('ascii')}.{encoded_signature.decode('ascii')}"


def _decode_session_token(token: str, *, now: int | None = None) -> int | None:
    try:
        encoded_payload, encoded_signature = token.split(".", 1)
        payload_bytes = encoded_payload.encode("ascii")
        supplied_signature = base64.urlsafe_b64decode(
            encoded_signature + "=" * (-len(encoded_signature) % 4)
        )
        expected_signature = hmac.new(
            _session_key(),
            payload_bytes,
            hashlib.sha256,
        ).digest()
        if not hmac.compare_digest(supplied_signature, expected_signature):
            return None
        decoded_payload = base64.urlsafe_b64decode(
            payload_bytes + b"=" * (-len(payload_bytes) % 4)
        ).decode("ascii")
        user_id_text, expires_at_text = decoded_payload.split(":", 1)
        user_id = int(user_id_text)
        expires_at = int(expires_at_text)
        current_time = int(time.time()) if now is None else now
        if user_id < 1 or expires_at <= current_time:
            return None
        return user_id
    except (ValueError, UnicodeDecodeError):
        return None


def _permissions(user: dict[str, Any]) -> list[str]:
    permissions = user.get("permissions_json", ["*"])
    if isinstance(permissions, str):
        permissions = json.loads(permissions)
    return permissions if isinstance(permissions, list) else ["*"]


def public_user(user: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": int(user["id"]),
        "username": user["username"],
        "role": user["role"],
        "permissions": _permissions(user),
    }


def public_user_record(user: dict[str, Any]) -> dict[str, Any]:
    return {
        **public_user(user),
        "is_active": bool(user["is_active"]),
        "created_by": user.get("created_by"),
        "created_at": user["created_at"],
        "updated_at": user["updated_at"],
    }


def require_auth(request: Request) -> dict[str, Any]:
    token = request.cookies.get(SESSION_COOKIE_NAME)
    user_id = _decode_session_token(token) if token else None
    user = get_user_by_id(user_id) if user_id is not None else None
    if user is None or not user.get("is_active"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication is required.",
        )
    return user


def is_alpha_admin(user: dict[str, Any]) -> bool:
    return (
        str(user.get("role") or "").upper() == "ADMIN"
        and str(user.get("username") or "").casefold() == "bibich"
    )


def resolve_workspace_owner_id(
    current_user: dict[str, Any],
    requested_owner_user_id: int | None = None,
) -> int:
    user_id = int(current_user.get("id") or 1)
    if requested_owner_user_id is None:
        return user_id
    requested_id = int(requested_owner_user_id)
    if requested_id != user_id and not is_alpha_admin(current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access to another workspace is forbidden.",
        )
    return requested_id


def assert_workspace_write_access(
    current_user: dict[str, Any],
    resource_owner_user_id: int | None,
) -> None:
    if (
        resource_owner_user_id is None
        or int(current_user["id"]) != int(resource_owner_user_id)
    ) and not is_alpha_admin(current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Write access to this workspace is forbidden.",
        )


def require_admin(user: dict[str, Any] = Depends(require_auth)) -> dict[str, Any]:
    if user.get("role") != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator access is required.",
        )
    return user
