"""Backend operations and generic test connections for external providers."""

from typing import Any

import httpx

from database.providers_repo import (
    create_provider as create_provider_row,
    delete_provider as delete_provider_row,
    delete_provider_variable as delete_provider_variable_row,
    get_provider,
    get_provider_variable,
    list_providers,
    list_provider_history,
    list_provider_variables,
    reveal_variable,
    update_provider as update_provider_row,
    update_provider_variable as update_provider_variable_row,
    update_provider_test_result,
    upsert_provider_variable as upsert_provider_variable_row,
)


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


def test_external_provider(provider_id: int) -> dict[str, Any]:
    provider = get_provider(provider_id)
    if provider is None:
        raise LookupError("Provider was not found.")
    if not provider.get("enabled"):
        return update_provider_test_result(
            provider_id,
            status="DISABLED",
            last_test_status="FAIL",
            last_error="Provider is disabled.",
        ) or provider

    base_url = str(provider.get("base_url") or "").rstrip("/")
    endpoint = str(provider.get("test_endpoint") or "")
    url = f"{base_url}/{endpoint.lstrip('/')}" if endpoint else base_url
    if not url:
        return update_provider_test_result(
            provider_id,
            status="FAILED",
            last_test_status="FAIL",
            last_error="Provider base URL is not configured.",
        ) or provider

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
        return update_provider_test_result(
            provider_id,
            status="FAILED",
            last_test_status="FAIL",
            last_error=f"Auth variable {auth_var_key or 'N/A'} is not configured.",
        ) or provider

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
            return update_provider_test_result(
                provider_id,
                status="ACTIVE",
                last_test_status="PASS",
                last_error=None,
            ) or provider
        if status_code == 429:
            status = "RATE_LIMITED"
        else:
            status = "FAILED"
        detail = f"HTTP {status_code}"
        return update_provider_test_result(
            provider_id,
            status=status,
            last_test_status="FAIL",
            last_error=detail,
        ) or provider
    except httpx.HTTPError as error:
        return update_provider_test_result(
            provider_id,
            status="FAILED",
            last_test_status="FAIL",
            last_error=str(error),
        ) or provider
    except Exception as error:
        return update_provider_test_result(
            provider_id,
            status="FAILED",
            last_test_status="FAIL",
            last_error=str(error),
        ) or provider
