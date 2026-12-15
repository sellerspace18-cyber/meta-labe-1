"""Authenticated API routes for the encrypted configuration vault."""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Path

from backend.schemas import (
    VaultHistoryListResponse,
    VaultItemListResponse,
    VaultItemResponse,
    VaultRevealResponse,
    VaultSaveRequest,
    VaultStatusUpdateRequest,
)
from backend.services import vault as vault_service
from backend.services.auth import require_auth


router = APIRouter(prefix="/vault", tags=["Configuration vault"])


@router.get("", response_model=VaultItemListResponse)
def get_vault() -> VaultItemListResponse:
    return VaultItemListResponse(items=vault_service.list_vault_items())


@router.post("", response_model=VaultItemResponse)
def post_vault_item(
    request: VaultSaveRequest,
    current_user: dict[str, Any] = Depends(require_auth),
) -> VaultItemResponse:
    item = vault_service.save_vault_item(
        request.config_key,
        request.value,
        category=request.category,
        is_secret=request.is_secret,
        note=request.note,
        change_reason=request.change_reason,
        changed_by=str(current_user["username"]),
    )
    return VaultItemResponse(**item)


@router.post("/{config_key}/reveal", response_model=VaultRevealResponse)
def reveal_vault_item(
    config_key: str = Path(..., min_length=1, max_length=128),
) -> VaultRevealResponse:
    item = vault_service.reveal_vault_item(config_key)
    if item is None:
        raise HTTPException(status_code=404, detail="Configuration item was not found.")
    return VaultRevealResponse(**item)


@router.get("/{config_key}/history", response_model=VaultHistoryListResponse)
def get_vault_history(
    config_key: str = Path(..., min_length=1, max_length=128),
) -> VaultHistoryListResponse:
    return VaultHistoryListResponse(history=vault_service.list_vault_history(config_key))


@router.patch("/{config_key}/status", response_model=VaultItemResponse)
def patch_vault_status(
    request: VaultStatusUpdateRequest,
    config_key: str = Path(..., min_length=1, max_length=128),
    current_user: dict[str, Any] = Depends(require_auth),
) -> VaultItemResponse:
    item = vault_service.update_vault_status(
        config_key,
        request.status,
        last_error=request.last_error,
        changed_by=str(current_user["username"]),
    )
    if item is None:
        raise HTTPException(status_code=404, detail="Configuration item was not found.")
    return VaultItemResponse(**item)
