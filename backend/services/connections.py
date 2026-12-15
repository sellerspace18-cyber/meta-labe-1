"""Backend orchestration for Meta connections, tokens, verification, and events."""

import os
from collections.abc import Callable
from typing import Any

import config
from database.providers_repo import get_provider_runtime_config
from database.connections_repo import (
    create_connection as create_connection_row,
    delete_connection as delete_connection_row,
    get_access_token,
    get_connection,
    get_connection_by_account,
    get_connection_by_type,
    import_env_meta_connections as import_env_meta_connections_row,
    list_connection_history,
    list_connections as list_connection_rows,
    list_meta_events,
    log_meta_event,
    reveal_connection_credentials,
    update_connection as update_connection_row,
    update_status_for_account,
    update_verification,
)
from providers.meta.client import MetaAPIError, MetaProviderError, meta_get


_ERROR_STATUS = {
    "190": ("TOKEN_EXPIRED", "CRITICAL", "Meta rejected the expired access token."),
    "200": ("PERMISSION_MISSING", "WARNING", "Meta rejected the request because a permission is missing."),
    "80000": ("BANNED_RISK", "CRITICAL", "Meta reported a business or account restriction."),
    "4": ("RATE_LIMITED", "WARNING", "Meta reported an application rate limit."),
    "613": ("RATE_LIMITED", "WARNING", "Meta reported an account rate limit."),
}


def list_connections() -> list[dict[str, Any]]:
    return list_connection_rows()


def create_connection(values: dict[str, Any]) -> dict[str, Any]:
    return create_connection_row(values)


def update_connection(connection_id: int, values: dict[str, Any]) -> dict[str, Any] | None:
    change_reason = values.pop("change_reason", None)
    changed_by = values.pop("changed_by", None)
    return update_connection_row(
        connection_id,
        values,
        change_reason=change_reason,
        changed_by=changed_by,
    )


def delete_connection(connection_id: int) -> bool:
    return delete_connection_row(connection_id)


def reveal_connection_token(connection_id: int) -> str | None:
    if get_connection(connection_id) is None:
        return None
    return get_access_token(connection_id)


def reveal_connection_secrets(connection_id: int) -> dict[str, str] | None:
    return reveal_connection_credentials(connection_id)


def import_env_meta_connections(*, changed_by: str | None = None) -> list[dict[str, Any]]:
    return import_env_meta_connections_row(changed_by=changed_by)


def _account_variants(account_id: str) -> tuple[str, ...]:
    cleaned = account_id.strip()
    if cleaned.startswith("act_"):
        return cleaned, cleaned[4:]
    return cleaned, f"act_{cleaned}"


def _connection_for_account(
    account_id: str,
    *,
    account_type: str,
) -> dict[str, Any] | None:
    for candidate in _account_variants(account_id):
        connection = get_connection_by_account(candidate, account_type=account_type)
        if connection:
            return connection
    return None


def resolve_meta_credentials(
    account_id: str,
    account_type: str = "PRODUCTION",
) -> dict[str, str | int | None]:
    if account_type == "PRODUCTION":
        registry = get_provider_runtime_config("meta-production")
        if registry:
            token = str(registry.get("META_ACCESS_TOKEN") or registry.get("access_token") or "")
            if token:
                return {
                    "access_token": token,
                    "rate_limit_per_hour": None,
                    "api_version": str(registry.get("META_API_VERSION") or "v21.0"),
                    "app_id": str(registry.get("META_APP_ID") or ""),
                }
    connection = _connection_for_account(account_id, account_type=account_type)
    if connection:
        if not connection["enabled"]:
            raise MetaAPIError("The configured Meta connection is disabled.")
        return {
            "access_token": get_access_token(int(connection["id"])),
            "rate_limit_per_hour": int(connection["rate_limit_per_hour"]),
            "api_version": str(connection.get("api_version") or "v21.0"),
            "app_id": str(connection.get("app_id") or ""),
        }
    config.reload_config()
    return {
        "access_token": config.META_ADS_TOKEN,
        "rate_limit_per_hour": None,
        "api_version": config.META_API_VERSION,
        "app_id": config.META_APP_ID,
    }


def resolve_sandbox_provider_options() -> dict[str, Any] | None:
    config.reload_config()
    registry = get_provider_runtime_config("meta-sandbox")
    if registry:
        token = str(registry.get("META_SANDBOX_ADS_TOKEN") or "")
        account_id = str(registry.get("META_SANDBOX_AD_ACCOUNT_ID") or "")
        if token:
            return {
                "token": token,
                "account_id": account_id,
                "page_id": str(registry.get("META_PAGE_ID") or ""),
                "rate_limit_per_hour": None,
                "api_version": str(registry.get("META_API_VERSION") or "v21.0"),
                "app_id": str(registry.get("META_APP_ID") or ""),
            }
    configured_account_id = os.getenv("META_SANDBOX_AD_ACCOUNT_ID", "").strip()
    connection = (
        _connection_for_account(configured_account_id, account_type="SANDBOX")
        if configured_account_id
        else None
    )
    if connection is None:
        connection = get_connection_by_type("SANDBOX", enabled=True)
    if connection is None:
        disabled_connection = get_connection_by_type("SANDBOX", enabled=False)
        if disabled_connection:
            raise MetaAPIError("The configured Meta sandbox connection is disabled.")
        return None
    if not connection["enabled"]:
        raise MetaAPIError("The configured Meta sandbox connection is disabled.")
    return {
        "token": get_access_token(int(connection["id"])),
        "account_id": str(connection["account_id"]),
        "page_id": str(connection.get("page_id") or ""),
        "rate_limit_per_hour": int(connection["rate_limit_per_hour"]),
        "api_version": str(connection.get("api_version") or "v21.0"),
        "app_id": str(connection.get("app_id") or ""),
    }


def sandbox_token_configured() -> bool:
    config.reload_config()
    registry = get_provider_runtime_config("meta-sandbox")
    if registry and str(registry.get("META_SANDBOX_ADS_TOKEN") or ""):
        return True
    connection = get_connection_by_type("SANDBOX", enabled=True)
    return bool(connection and connection["has_token"]) or bool(
        os.getenv("META_SANDBOX_ADS_TOKEN", "").strip()
    )


def record_meta_error(
    account_id: str,
    error: MetaProviderError,
    *,
    account_type: str = "PRODUCTION",
) -> None:
    code = str(error.code) if error.code is not None else ""
    status, severity, message = _ERROR_STATUS.get(
        code,
        ("PAUSED", "WARNING", "Meta connection request failed."),
    )
    connection = _connection_for_account(account_id, account_type=account_type)
    if connection:
        update_status_for_account(
            str(connection["account_id"]),
            status,
            account_type=account_type,
            last_error=message,
            change_reason="Archived after Meta API error.",
        )
    log_meta_event(account_id, status, severity, code, message)


def verify_connection(
    connection_id: int,
    *,
    before_request: Callable[[], None] | None = None,
) -> dict[str, Any] | None:
    connection = get_connection(connection_id)
    if connection is None:
        return None
    if not connection["enabled"]:
        raise ValueError("A disabled Meta connection cannot be verified.")

    account_id = str(connection["account_id"])
    try:
        if before_request is not None:
            before_request()
        token = get_access_token(connection_id)
        profile = meta_get(
            "me",
            token,
            params={"fields": "id,name"},
            api_version=str(connection.get("api_version") or "v21.0"),
            app_id=str(connection.get("app_id") or ""),
        )
        if before_request is not None:
            before_request()
        permission_result = meta_get(
            "me/permissions",
            token,
            api_version=str(connection.get("api_version") or "v21.0"),
            app_id=str(connection.get("app_id") or ""),
        )
    except MetaProviderError as error:
        error_code = str(error.code) if error.code is not None else ""
        status, severity, message = _ERROR_STATUS.get(
            error_code,
            ("PAUSED", "WARNING", "Meta connection verification failed."),
        )
        record_meta_error(
            account_id,
            error,
            account_type=str(connection["account_type"]),
        )
        if error_code not in _ERROR_STATUS:
            log_meta_event(
                account_id,
                "VERIFICATION_FAILED",
                severity,
                error_code or None,
                message,
            )
        raise

    permissions = [
        {
            "permission": str(item["permission"]),
            "status": str(item.get("status", "")),
        }
        for item in permission_result.get("data", [])
        if isinstance(item, dict) and item.get("permission")
    ]
    granted = {
        permission["permission"]
        for permission in permissions
        if permission["status"].upper() == "GRANTED"
    }
    status = "ACTIVE" if {"ads_read", "ads_management"} & granted else "PERMISSION_MISSING"
    updated = update_verification(
        connection_id,
        status=status,
        permissions=permissions,
    )
    log_meta_event(
        account_id,
        "CONNECTION_VERIFIED" if status == "ACTIVE" else "PERMISSION_MISSING",
        "INFO" if status == "ACTIVE" else "WARNING",
        None,
        "Meta connection verified successfully."
        if status == "ACTIVE"
        else "Meta connection is missing ads_read or ads_management permission.",
    )
    return {"connection": updated, "profile": profile}


def connection_history(connection_id: int) -> list[dict[str, Any]] | None:
    if get_connection(connection_id) is None:
        return None
    return list_connection_history(connection_id)


def recent_meta_events(
    *,
    account_id: str | None = None,
    severity: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    return list_meta_events(account_id=account_id, severity=severity, limit=limit)


