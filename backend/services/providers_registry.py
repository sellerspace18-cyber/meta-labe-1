"""Backend operations and generic test connections for external providers."""

from typing import Any

import httpx

from database.providers_repo import (
    create_provider as create_provider_row,
    delete_provider as delete_provider_row,
    delete_provider_variable as delete_provider_variable_row,
    get_provider,
    get_provider_by_slug,
    get_provider_variable,
    get_noyau_summary as get_noyau_summary_row,
    list_all_provider_history,
    list_noyau_events as list_noyau_events_row,
    list_providers,
    list_provider_history,
    list_provider_variables,
    record_noyau_event,
    reveal_variable,
    rotate_provider_variable as rotate_provider_variable_row,
    update_provider as update_provider_row,
    update_provider_variable as update_provider_variable_row,
    update_provider_test_result,
    upsert_provider_variable as upsert_provider_variable_row,
)
from logger import redact


def list_external_providers() -> list[dict[str, Any]]:
    return list_providers()


def create_external_provider(
    values: dict[str, Any],
    *,
    changed_by: str,
) -> dict[str, Any]:
    return create_provider_row(values, changed_by=changed_by)


def update_external_provider(
    provider_id: int,
    values: dict[str, Any],
    *,
    changed_by: str,
) -> dict[str, Any] | None:
    return update_provider_row(provider_id, values, changed_by=changed_by)


def delete_external_provider(provider_id: int, *, changed_by: str) -> bool:
    return delete_provider_row(provider_id, changed_by=changed_by)


def get_external_provider(provider_id: int) -> dict[str, Any] | None:
    return get_provider(provider_id)


def list_external_provider_variables(provider_id: int) -> list[dict[str, Any]]:
    return list_provider_variables(provider_id)


def upsert_external_provider_variable(
    provider_id: int,
    values: dict[str, Any],
    *,
    changed_by: str,
) -> dict[str, Any]:
    return upsert_provider_variable_row(
        provider_id,
        values,
        changed_by=changed_by,
    )


def update_external_provider_variable(
    provider_id: int,
    var_id: int,
    values: dict[str, Any],
    *,
    changed_by: str,
) -> dict[str, Any] | None:
    return update_provider_variable_row(
        provider_id,
        var_id,
        values,
        changed_by=changed_by,
    )


def delete_external_provider_variable(
    provider_id: int,
    var_id: int,
    *,
    changed_by: str,
) -> bool:
    return delete_provider_variable_row(
        provider_id,
        var_id,
        changed_by=changed_by,
    )


def reveal_external_provider_variable(
    provider_id: int,
    var_id: int,
) -> dict[str, str] | None:
    if get_provider_variable(provider_id, var_id) is None:
        return None
    return reveal_variable(provider_id, var_id)


def provider_history(provider_id: int) -> list[dict[str, Any]]:
    return list_provider_history(provider_id)


def rotate_external_provider_variable(
    provider_id: int,
    var_id: int,
    new_value: str,
    reason: str,
    *,
    mark_old_status: str = "ROTATED",
    error_detail: str | None = None,
    changed_by: str | None = None,
) -> dict[str, Any] | None:
    return rotate_provider_variable_row(
        provider_id,
        var_id,
        new_value,
        reason,
        mark_old_status=mark_old_status,
        error_detail=error_detail,
        changed_by=changed_by,
    )


def list_external_provider_events(
    *,
    provider_id: int | None = None,
    severity: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    return list_noyau_events_row(
        provider_id=provider_id,
        severity=severity,
        limit=limit,
    )


def list_external_provider_history(
    *,
    provider_id: int | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    return list_all_provider_history(provider_id=provider_id, limit=limit)


def noyau_summary() -> dict[str, int]:
    return get_noyau_summary_row()


def record_provider_api_error(
    provider_slug: str,
    error: Exception,
    *,
    source_layer: str,
    var_key: str | None = None,
) -> None:
    provider = get_provider_by_slug(provider_slug)
    provider_code = getattr(error, "code", None)
    status_code = getattr(error, "status_code", None)
    code = str(provider_code if provider_code is not None else status_code or "")
    error_code = str(getattr(error, "error_code", "") or "")
    if (
        code in {"190", "200", "401", "403"}
        or status_code in {401, 403}
        or error_code == "META_AUTH_200"
    ):
        event_type = "ERROR"
        severity = "CRITICAL"
        event_error_code = error_code or f"HTTP_{code}"
    elif code in {"80000", "4", "613", "429"} or status_code == 429:
        event_type = "RATE_LIMIT"
        severity = "WARNING"
        event_error_code = code or "HTTP_429"
    elif code in {"368", "459"}:
        event_type = "BAN_RISK"
        severity = "CRITICAL"
        event_error_code = code
    else:
        event_type = "ERROR"
        severity = "WARNING"
        event_error_code = error_code or code or "META_API_ERR"

    record_noyau_event(
        provider_id=int(provider["id"]) if provider else None,
        provider_slug=provider_slug,
        var_key=var_key,
        source_layer=source_layer,
        event_type=event_type,
        severity=severity,
        error_code=event_error_code,
        message=redact(str(error)),
    )


def test_external_provider(provider_id: int) -> dict[str, Any]:
    provider = get_provider(provider_id)
    if provider is None:
        raise LookupError("Provider was not found.")
    if not provider.get("enabled"):
        result = update_provider_test_result(
            provider_id,
            status="DISABLED",
            last_test_status="FAIL",
            last_error="Provider is disabled.",
        ) or provider
        record_noyau_event(
            provider_id=provider_id,
            provider_slug=str(provider["slug"]),
            source_layer="backend.services.providers_registry",
            event_type="TEST_FAIL",
            severity="WARNING",
            error_code="CONFIG_ERR",
            message="Provider is disabled.",
        )
        return result

    base_url = str(provider.get("base_url") or "").rstrip("/")
    endpoint = str(provider.get("test_endpoint") or "")
    url = f"{base_url}/{endpoint.lstrip('/')}" if endpoint else base_url
    if not url:
        result = update_provider_test_result(
            provider_id,
            status="FAILED",
            last_test_status="FAIL",
            last_error="Provider base URL is not configured.",
        ) or provider
        record_noyau_event(
            provider_id=provider_id,
            provider_slug=str(provider["slug"]),
            source_layer="backend.services.providers_registry",
            event_type="TEST_FAIL",
            severity="WARNING",
            error_code="CONFIG_ERR",
            message="Provider base URL is not configured.",
        )
        return result

    headers: dict[str, str] = {}
    params: dict[str, str] = {}
    auth_method = str(provider.get("auth_method") or "NONE")
    auth_var_key = str(provider.get("auth_var_key") or "")
    credential: str | None = None
    if auth_method != "NONE" and auth_var_key:
        for variable in list_provider_variables(provider_id):
            if str(variable["var_key"]) == auth_var_key:
                revealed = reveal_variable(provider_id, int(variable["id"]))
                if revealed:
                    credential = revealed["value"]
                break

    if auth_method != "NONE" and not credential:
        result = update_provider_test_result(
            provider_id,
            status="FAILED",
            last_test_status="FAIL",
            last_error=f"Auth variable {auth_var_key or 'N/A'} is not configured.",
        ) or provider
        record_noyau_event(
            provider_id=provider_id,
            provider_slug=str(provider["slug"]),
            var_key=auth_var_key or None,
            source_layer="backend.services.providers_registry",
            event_type="TEST_FAIL",
            severity="CRITICAL",
            error_code="META_AUTH_200",
            message="Provider authentication variable is not configured.",
        )
        return result

    if auth_method == "BEARER_HEADER":
        headers["Authorization"] = f"Bearer {credential}"
    elif auth_method == "QUERY_PARAM":
        params[str(provider.get("auth_param_name") or auth_var_key)] = credential or ""
    elif auth_method == "CUSTOM_HEADER":
        headers[str(provider.get("auth_param_name") or auth_var_key)] = credential or ""

    try:
        response = httpx.get(url, headers=headers, params=params, timeout=10.0)
        status_code = int(getattr(response, "status_code", 0))
        if 200 <= status_code < 400:
            result = update_provider_test_result(
                provider_id,
                status="ACTIVE",
                last_test_status="PASS",
                last_error=None,
            ) or provider
            record_noyau_event(
                provider_id=provider_id,
                provider_slug=str(provider["slug"]),
                var_key=auth_var_key or None,
                source_layer="backend.services.providers_registry",
                event_type="TEST_PASS",
                severity="INFO",
                message="Provider connection test passed.",
            )
            return result
        if status_code == 429:
            status = "RATE_LIMITED"
            event_type = "RATE_LIMIT"
            severity = "WARNING"
            error_code = "HTTP_429"
        elif status_code in {401, 403}:
            status = "FAILED"
            event_type = "ERROR"
            severity = "CRITICAL"
            error_code = f"HTTP_{status_code}"
        else:
            status = "FAILED"
            event_type = "ERROR"
            severity = "WARNING"
            error_code = f"HTTP_{status_code}"
        detail = f"HTTP {status_code}"
        result = update_provider_test_result(
            provider_id,
            status=status,
            last_test_status="FAIL",
            last_error=detail,
        ) or provider
        record_noyau_event(
            provider_id=provider_id,
            provider_slug=str(provider["slug"]),
            var_key=auth_var_key or None,
            source_layer="backend.services.providers_registry",
            event_type=event_type,
            severity=severity,
            error_code=error_code,
            message=f"Provider connection test failed ({detail}).",
        )
        return result
    except httpx.HTTPError as error:
        detail = f"Provider connection test failed ({type(error).__name__})."
        result = update_provider_test_result(
            provider_id,
            status="FAILED",
            last_test_status="FAIL",
            last_error=detail,
        ) or provider
        record_noyau_event(
            provider_id=provider_id,
            provider_slug=str(provider["slug"]),
            var_key=auth_var_key or None,
            source_layer="backend.services.providers_registry",
            event_type="TEST_FAIL",
            severity="WARNING",
            error_code="META_API_ERR",
            message=detail,
        )
        return result
    except Exception as error:
        detail = f"Provider connection test failed ({type(error).__name__})."
        result = update_provider_test_result(
            provider_id,
            status="FAILED",
            last_test_status="FAIL",
            last_error=detail,
        ) or provider
        record_noyau_event(
            provider_id=provider_id,
            provider_slug=str(provider["slug"]),
            var_key=auth_var_key or None,
            source_layer="backend.services.providers_registry",
            event_type="TEST_FAIL",
            severity="WARNING",
            error_code="META_API_ERR",
            message=detail,
        )
        return result
