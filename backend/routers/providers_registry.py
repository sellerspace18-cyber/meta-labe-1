"""Authenticated external providers registry routes."""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from fastapi.responses import JSONResponse

from backend.schemas import (
    NoyauEventListResponse,
    NoyauSeverity,
    NoyauSummaryResponse,
    ProviderCreate,
    ProviderHistoryListResponse,
    ProviderImportResponse,
    ProviderListResponse,
    ProviderRevealResponse,
    ProviderResponse,
    ProviderUpdate,
    ProviderVariableCreate,
    ProviderVariableListResponse,
    ProviderVariableRotateRequest,
    ProviderVariableResponse,
    ProviderVariableUpdate,
)
from backend.services import providers_registry
from backend.services.auth import require_auth
from database.providers_repo import get_provider_presets, import_env_providers
from logger import ErrorCode, log_error


router = APIRouter(
    prefix="/providers",
    tags=["External providers"],
)


def _provider_validation_error(error: ValueError) -> JSONResponse:
    log_error(ErrorCode.CONFIG_ERR, "backend.providers_registry", error)
    return JSONResponse(
        status_code=status.HTTP_400_BAD_REQUEST,
        content={
            "error_code": ErrorCode.CONFIG_ERR.value,
            "message": str(error),
        },
    )


@router.get("", response_model=ProviderListResponse)
def get_providers() -> ProviderListResponse:
    return ProviderListResponse(
        providers=providers_registry.list_external_providers(),
    )


@router.get("/presets")
def get_provider_presets_route(
    current_user: dict[str, Any] = Depends(require_auth),
) -> dict[str, list[dict[str, Any]]]:
    return {"presets": get_provider_presets()}


@router.get("/events", response_model=NoyauEventListResponse)
def get_provider_events(
    provider_id: int | None = Query(default=None, ge=1),
    severity: NoyauSeverity | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    current_user: dict[str, Any] = Depends(require_auth),
) -> NoyauEventListResponse:
    return NoyauEventListResponse(
        events=providers_registry.list_external_provider_events(
            provider_id=provider_id,
            severity=severity,
            limit=limit,
        ),
    )


@router.get("/history", response_model=ProviderHistoryListResponse)
def get_all_provider_history(
    provider_id: int | None = Query(default=None, ge=1),
    limit: int = Query(default=100, ge=1, le=500),
    current_user: dict[str, Any] = Depends(require_auth),
) -> ProviderHistoryListResponse:
    return ProviderHistoryListResponse(
        history=providers_registry.list_external_provider_history(
            provider_id=provider_id,
            limit=limit,
        ),
    )


@router.get("/summary", response_model=NoyauSummaryResponse)
def get_provider_summary(
    current_user: dict[str, Any] = Depends(require_auth),
) -> NoyauSummaryResponse:
    return NoyauSummaryResponse(**providers_registry.noyau_summary())


@router.post("", response_model=ProviderResponse, status_code=status.HTTP_201_CREATED)
def post_provider(
    request: ProviderCreate,
    current_user: dict[str, Any] = Depends(require_auth),
) -> ProviderResponse | JSONResponse:
    try:
        return ProviderResponse(
            **providers_registry.create_external_provider(
                request.model_dump(exclude_none=True),
                changed_by=str(current_user["username"]),
            )
        )
    except ValueError as error:
        return _provider_validation_error(error)


@router.patch("/{provider_id}", response_model=ProviderResponse)
def patch_provider(
    request: ProviderUpdate,
    provider_id: int = Path(..., ge=1),
    current_user: dict[str, Any] = Depends(require_auth),
) -> ProviderResponse | JSONResponse:
    try:
        provider = providers_registry.update_external_provider(
            provider_id,
            request.model_dump(exclude_unset=True, exclude_none=True),
            changed_by=str(current_user["username"]),
        )
    except ValueError as error:
        return _provider_validation_error(error)
    if provider is None:
        raise HTTPException(status_code=404, detail="Provider was not found.")
    return ProviderResponse(**provider)


@router.delete("/{provider_id}")
def remove_provider(
    provider_id: int = Path(..., ge=1),
    current_user: dict[str, Any] = Depends(require_auth),
) -> dict[str, bool]:
    if not providers_registry.delete_external_provider(
        provider_id,
        changed_by=str(current_user["username"]),
    ):
        raise HTTPException(status_code=404, detail="Provider was not found.")
    return {"deleted": True}


@router.post("/{provider_id}/test", response_model=ProviderResponse)
def test_provider(
    provider_id: int = Path(..., ge=1),
) -> ProviderResponse:
    try:
        return ProviderResponse(**providers_registry.test_external_provider(provider_id))
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.get("/{provider_id}/variables", response_model=ProviderVariableListResponse)
def get_provider_variables(
    provider_id: int = Path(..., ge=1),
) -> ProviderVariableListResponse:
    if providers_registry.get_external_provider(provider_id) is None:
        raise HTTPException(status_code=404, detail="Provider was not found.")
    return ProviderVariableListResponse(
        variables=providers_registry.list_external_provider_variables(provider_id),
    )


@router.post(
    "/{provider_id}/variables",
    response_model=ProviderVariableResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_provider_variable(
    request: ProviderVariableCreate,
    provider_id: int = Path(..., ge=1),
    current_user: dict[str, Any] = Depends(require_auth),
) -> ProviderVariableResponse:
    if providers_registry.get_external_provider(provider_id) is None:
        raise HTTPException(status_code=404, detail="Provider was not found.")
    return ProviderVariableResponse(
        **providers_registry.upsert_external_provider_variable(
            provider_id,
            request.model_dump(exclude_none=True),
            changed_by=str(current_user["username"]),
        )
    )


@router.patch(
    "/{provider_id}/variables/{var_id}",
    response_model=ProviderVariableResponse,
)
def patch_provider_variable(
    request: ProviderVariableUpdate,
    provider_id: int = Path(..., ge=1),
    var_id: int = Path(..., ge=1),
    current_user: dict[str, Any] = Depends(require_auth),
) -> ProviderVariableResponse:
    variable = providers_registry.update_external_provider_variable(
        provider_id,
        var_id,
        request.model_dump(exclude_unset=True, exclude_none=True),
        changed_by=str(current_user["username"]),
    )
    if variable is None:
        raise HTTPException(status_code=404, detail="Provider variable was not found.")
    return ProviderVariableResponse(**variable)


@router.post(
    "/{provider_id}/variables/{var_id}/rotate",
    response_model=ProviderVariableResponse,
)
def rotate_provider_variable(
    request: ProviderVariableRotateRequest,
    provider_id: int = Path(..., ge=1),
    var_id: int = Path(..., ge=1),
    current_user: dict[str, Any] = Depends(require_auth),
) -> ProviderVariableResponse:
    variable = providers_registry.rotate_external_provider_variable(
        provider_id,
        var_id,
        request.new_value,
        request.reason,
        mark_old_status=request.mark_old_status,
        error_detail=request.error_detail,
        changed_by=str(current_user["username"]),
    )
    if variable is None:
        raise HTTPException(status_code=404, detail="Provider variable was not found.")
    return ProviderVariableResponse(**variable)


@router.delete("/{provider_id}/variables/{var_id}")
def remove_provider_variable(
    provider_id: int = Path(..., ge=1),
    var_id: int = Path(..., ge=1),
    current_user: dict[str, Any] = Depends(require_auth),
) -> dict[str, bool]:
    if not providers_registry.delete_external_provider_variable(
        provider_id,
        var_id,
        changed_by=str(current_user["username"]),
    ):
        raise HTTPException(status_code=404, detail="Provider variable was not found.")
    return {"deleted": True}


@router.post(
    "/{provider_id}/variables/{var_id}/reveal",
    response_model=ProviderRevealResponse,
)
def reveal_provider_variable(
    provider_id: int = Path(..., ge=1),
    var_id: int = Path(..., ge=1),
) -> ProviderRevealResponse:
    revealed = providers_registry.reveal_external_provider_variable(
        provider_id,
        var_id,
    )
    if revealed is None:
        raise HTTPException(status_code=404, detail="Provider variable was not found.")
    return ProviderRevealResponse(
        provider_id=provider_id,
        var_id=var_id,
        **revealed,
    )


@router.get("/{provider_id}/history", response_model=ProviderHistoryListResponse)
def get_provider_history(
    provider_id: int = Path(..., ge=1),
) -> ProviderHistoryListResponse:
    if providers_registry.get_external_provider(provider_id) is None:
        raise HTTPException(status_code=404, detail="Provider was not found.")
    return ProviderHistoryListResponse(
        history=providers_registry.provider_history(provider_id),
    )


@router.post("/import-env", response_model=ProviderImportResponse)
def post_import_env(
    current_user: dict[str, Any] = Depends(require_auth),
) -> ProviderImportResponse:
    return ProviderImportResponse(
        providers=import_env_providers(
            changed_by=str(current_user["username"]),
        ),
    )
