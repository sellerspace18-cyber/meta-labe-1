"""Authenticated AI provider connection management routes."""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Path, status

from backend.schemas import (
    AIConnectionCreate,
    AIConnectionHistoryListResponse,
    AIConnectionImportResponse,
    AIConnectionListResponse,
    AIConnectionResponse,
    AIConnectionRevealResponse,
    AIConnectionUpdate,
)
from backend.services import ai_connections as ai_connections_service
from backend.services.auth import require_auth


router = APIRouter(
    prefix="/ai-connections",
    tags=["AI provider connections"],
    dependencies=[Depends(require_auth)],
)


@router.get("", response_model=AIConnectionListResponse)
def get_ai_connections() -> AIConnectionListResponse:
    return AIConnectionListResponse(connections=ai_connections_service.list_ai_connections())


@router.post("", response_model=AIConnectionResponse, status_code=status.HTTP_201_CREATED)
def post_ai_connection(
    request: AIConnectionCreate,
) -> AIConnectionResponse:
    return AIConnectionResponse(
        **ai_connections_service.create_ai_connection(
            request.model_dump(exclude_none=True),
        )
    )


@router.patch("/{connection_id}", response_model=AIConnectionResponse)
def patch_ai_connection(
    request: AIConnectionUpdate,
    connection_id: int = Path(..., ge=1),
    current_user: dict[str, Any] = Depends(require_auth),
) -> AIConnectionResponse:
    connection = ai_connections_service.update_ai_connection(
        connection_id,
        request.model_dump(exclude_unset=True, exclude_none=True),
        changed_by=str(current_user["username"]),
    )
    if connection is None:
        raise HTTPException(status_code=404, detail="AI connection was not found.")
    return AIConnectionResponse(**connection)


@router.delete("/{connection_id}")
def remove_ai_connection(
    connection_id: int = Path(..., ge=1),
    current_user: dict[str, Any] = Depends(require_auth),
) -> dict[str, bool]:
    if not ai_connections_service.delete_ai_connection(
        connection_id,
        changed_by=str(current_user["username"]),
    ):
        raise HTTPException(status_code=404, detail="AI connection was not found.")
    return {"deleted": True}


@router.post("/import-env", response_model=AIConnectionImportResponse)
def post_ai_connection_import_env(
    current_user: dict[str, Any] = Depends(require_auth),
) -> AIConnectionImportResponse:
    return AIConnectionImportResponse(
        connections=ai_connections_service.import_env_ai_connections(
            changed_by=str(current_user["username"]),
        )
    )


@router.post("/{connection_id}/reveal", response_model=AIConnectionRevealResponse)
def reveal_ai_connection(
    connection_id: int = Path(..., ge=1),
) -> AIConnectionRevealResponse:
    credentials = ai_connections_service.reveal_ai_connection_secrets(connection_id)
    if credentials is None:
        raise HTTPException(status_code=404, detail="AI connection was not found.")
    return AIConnectionRevealResponse(connection_id=connection_id, **credentials)


@router.get("/{connection_id}/history", response_model=AIConnectionHistoryListResponse)
def get_ai_connection_history(
    connection_id: int = Path(..., ge=1),
) -> AIConnectionHistoryListResponse:
    history = ai_connections_service.get_ai_connection_history(connection_id)
    if history is None:
        raise HTTPException(status_code=404, detail="AI connection was not found.")
    return AIConnectionHistoryListResponse(history=history)
