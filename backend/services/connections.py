"""Backend orchestration for Meta connections, tokens, verification, and events."""

from collections.abc import Callable
import re
from typing import Any

from database.providers_repo import get_provider_runtime_config
from backend.services.capability_hub import (
    CapabilityHubError,
    resolve_provider_runtime,
)
from database.connections_repo import (
    create_connection as create_connection_row,
    delete_connection as delete_connection_row,
    get_access_token,
    get_connection,
    get_connection_by_account,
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


def _normalize_connection_values(values: dict[str, Any]) -> dict[str, Any]:
    data = dict(values)
    if "access_token" in data and data["access_token"] is not None:
        token = re.sub(
            r"^Bearer\s+",
            "",
            str(data["access_token"]).strip(),
            count=1,
            flags=re.IGNORECASE,
        ).strip()
        data["access_token"] = token
    if "account_id" in data and data["account_id"] is not None:
        account_id = re.sub(r"[\s-]+", "", str(data["account_id"]).strip())
        if account_id.isdigit():
            account_id = f"act_{account_id}"
        data["account_id"] = account_id
    return data


_ERROR_STATUS = {
    "190": ("TOKEN_EXPIRED", "CRITICAL", "Meta rejected the expired access token."),
    "200": ("PERMISSION_MISSING", "WARNING", "Meta rejected the request because a permission is missing."),
    "80000": ("BANNED_RISK", "CRITICAL", "Meta reported a business or account restriction."),
    "4": ("RATE_LIMITED", "WARNING", "Meta reported an application rate limit."),
    "613": ("RATE_LIMITED", "WARNING", "Meta reported an account rate limit."),
}


def list_connections(owner_user_id: int | None = None) -> list[dict[str, Any]]:
    return list_connection_rows(owner_user_id)


def create_connection(
    values: dict[str, Any],
    owner_user_id: int | None = None,
) -> dict[str, Any]:
    return create_connection_row(_normalize_connection_values(values), owner_user_id)


def update_connection(
    connection_id: int,
    values: dict[str, Any],
    owner_user_id: int | None = None,
) -> dict[str, Any] | None:
    data = _normalize_connection_values(values)
    change_reason = data.pop("change_reason", None)
    changed_by = data.pop("changed_by", None)
    return update_connection_row(
        connection_id,
        data,
        change_reason=change_reason,
        changed_by=changed_by,
        owner_user_id=owner_user_id,
    )


def delete_connection(
    connection_id: int,
    owner_user_id: int | None = None,
) -> bool:
    return delete_connection_row(connection_id, owner_user_id)


def reveal_connection_token(
    connection_id: int,
    owner_user_id: int | None = None,
) -> str | None:
    if get_connection(connection_id, owner_user_id) is None:
        return None
    return get_access_token(connection_id, owner_user_id)


def reveal_connection_secrets(
    connection_id: int,
    owner_user_id: int | None = None,
) -> dict[str, str] | None:
    return reveal_connection_credentials(connection_id, owner_user_id)


def import_env_meta_connections(
    *,
    changed_by: str | None = None,
    owner_user_id: int | None = None,
) -> list[dict[str, Any]]:
    return import_env_meta_connections_row(
        changed_by=changed_by,
        owner_user_id=owner_user_id,
    )


def _account_variants(account_id: str) -> tuple[str, ...]:
    cleaned = account_id.strip()
    if cleaned.startswith("act_"):
        return cleaned, cleaned[4:]
    return cleaned, f"act_{cleaned}"


def _connection_for_account(
    account_id: str,
    *,
    account_type: str,
    owner_user_id: int | None = None,
) -> dict[str, Any] | None:
    for candidate in _account_variants(account_id):
        connection = get_connection_by_account(
            candidate,
            account_type=account_type,
            **(
                {"owner_user_id": owner_user_id}
                if owner_user_id is not None else {}
            ),
        )
        if connection:
            return connection
    return None


def resolve_meta_credentials(
    account_id: str,
    account_type: str = "PRODUCTION",
    owner_user_id: int | None = None,
) -> dict[str, str | int | None]:
    if account_type == "PRODUCTION":
        if owner_user_id is not None:
            try:
                runtime = resolve_provider_runtime(owner_user_id, "meta_ads_read")
            except CapabilityHubError as error:
                raise MetaAPIError(str(error)) from error
            variables = runtime["decrypted_vars"]
            token = str(
                variables.get("META_ACCESS_TOKEN")
                or variables.get("META_ADS_TOKEN")
                or ""
            ).strip()
            if not token:
                raise MetaAPIError(
                    "The enabled Meta Ads provider has no active access token. "
                    "Configure it in Noyau Connections."
                )
            return {
                "access_token": token,
                "rate_limit_per_hour": None,
                "api_version": str(variables.get("META_API_VERSION") or "v26.0"),
                "app_id": str(variables.get("META_APP_ID") or ""),
                "provider_id": int(runtime["provider_id"]),
            }
        registry = (
            get_provider_runtime_config("meta-production")
            if owner_user_id is None
            else get_provider_runtime_config("meta-production", owner_user_id)
        )
        variables = registry or {}
        token = str(
            variables.get("META_ACCESS_TOKEN")
            or variables.get("META_ADS_TOKEN")
            or ""
        )
        if not token:
            raise MetaAPIError(
                "The enabled Meta Production provider is not configured in MySQL "
                "with an active ads access token."
            )
        return {
            "access_token": token,
            "rate_limit_per_hour": None,
            "api_version": str(variables.get("META_API_VERSION") or "v21.0"),
            "app_id": str(variables.get("META_APP_ID") or ""),
        }
    raise MetaAPIError("The requested Meta connection type is not supported.")


def resolve_sandbox_provider_options() -> dict[str, Any] | None:
    registry = get_provider_runtime_config("meta-sandbox")
    variables = registry or {}
    token = str(variables.get("META_SANDBOX_ADS_TOKEN") or "")
    if not token:
        return None
    return {
        "token": token,
        "account_id": str(variables.get("META_SANDBOX_AD_ACCOUNT_ID") or ""),
        "page_id": str(variables.get("META_PAGE_ID") or ""),
        "rate_limit_per_hour": None,
        "api_version": str(variables.get("META_API_VERSION") or "v21.0"),
        "app_id": str(variables.get("META_APP_ID") or ""),
    }


def sandbox_token_configured() -> bool:
    registry = get_provider_runtime_config("meta-sandbox")
    return bool(registry and str(registry.get("META_SANDBOX_ADS_TOKEN") or ""))


def record_meta_error(
    account_id: str,
    error: MetaProviderError,
    *,
    account_type: str = "PRODUCTION",
    owner_user_id: int | None = None,
) -> None:
    code = str(error.code) if error.code is not None else ""
    status, severity, message = _ERROR_STATUS.get(
        code,
        ("PAUSED", "WARNING", "Meta connection request failed."),
    )
    connection = _connection_for_account(
        account_id,
        account_type=account_type,
        owner_user_id=owner_user_id,
    )
    if connection:
        status_kwargs: dict[str, Any] = {
            "account_type": account_type,
            "last_error": message,
            "change_reason": "Archived after Meta API error.",
        }
        if owner_user_id is not None:
            status_kwargs["owner_user_id"] = owner_user_id
        update_status_for_account(
            str(connection["account_id"]),
            status,
            **status_kwargs,
        )
    log_meta_event(account_id, status, severity, code, message)


def verify_connection(
    connection_id: int,
    *,
    before_request: Callable[[], None] | None = None,
    owner_user_id: int | None = None,
) -> dict[str, Any] | None:
    connection = (
        get_connection(connection_id)
        if owner_user_id is None
        else get_connection(connection_id, owner_user_id)
    )
    if connection is None:
        return None
    if not connection["enabled"]:
        raise ValueError("A disabled Meta connection cannot be verified.")

    account_id = str(connection["account_id"])
    try:
        if before_request is not None:
            before_request()
        token = (
            get_access_token(connection_id)
            if owner_user_id is None
            else get_access_token(connection_id, owner_user_id)
        )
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
            owner_user_id=owner_user_id,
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
    updated = (
        update_verification(
            connection_id,
            status=status,
            permissions=permissions,
        )
        if owner_user_id is None
        else update_verification(
            connection_id,
            status=status,
            permissions=permissions,
            owner_user_id=owner_user_id,
        )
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


def connection_history(
    connection_id: int,
    owner_user_id: int | None = None,
) -> list[dict[str, Any]] | None:
    if get_connection(connection_id, owner_user_id) is None:
        return None
    return list_connection_history(connection_id)


def recent_meta_events(
    *,
    account_id: str | None = None,
    severity: str | None = None,
    limit: int = 100,
    owner_user_id: int | None = None,
) -> list[dict[str, Any]]:
    if owner_user_id is None:
        return list_meta_events(account_id=account_id, severity=severity, limit=limit)
    owned_account_ids = {
        str(connection["account_id"])
        for connection in list_connection_rows(owner_user_id)
    }
    if account_id is not None and account_id not in owned_account_ids:
        return []
    events = list_meta_events(
        account_id=account_id,
        severity=severity,
        limit=500,
    )
    return [
        event for event in events
        if str(event.get("account_id") or "") in owned_account_ids
    ][:limit]


