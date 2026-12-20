"""Authenticated AI provider connection management routes."""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status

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
from backend.services.auth import require_auth, resolve_workspace_owner_id


router = APIRouter(
    prefix="/ai-connections",
    tags=["AI provider connections"],
    dependencies=[Depends(require_auth)],
)


def _workspace_owner_id(
    owner_user_id: int | None = Query(default=None, ge=1),
    current_user: dict[str, Any] = Depends(require_auth),
) -> int:
    return resolve_workspace_owner_id(current_user, owner_user_id)


@router.get("", response_model=AIConnectionListResponse)
def get_ai_connections(
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> AIConnectionListResponse:
    return AIConnectionListResponse(
        connections=ai_connections_service.list_ai_connections(workspace_owner_id)
    )


@router.get("/available")
def get_available_ai_providers(
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> dict[str, list[dict[str, Any]]]:
    return {
        "providers": ai_connections_service.list_available_ai_providers(
            workspace_owner_id
        )
    }


@router.post("", response_model=AIConnectionResponse, status_code=status.HTTP_201_CREATED)
def post_ai_connection(
    request: AIConnectionCreate,
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> AIConnectionResponse:
    return AIConnectionResponse(
        **ai_connections_service.create_ai_connection(
            request.model_dump(exclude_none=True),
            workspace_owner_id,
        )
    )


@router.patch("/{connection_id}", response_model=AIConnectionResponse)
def patch_ai_connection(
    request: AIConnectionUpdate,
    connection_id: int = Path(..., ge=1),
    current_user: dict[str, Any] = Depends(require_auth),
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> AIConnectionResponse:
    connection = ai_connections_service.update_ai_connection(
        connection_id,
        request.model_dump(exclude_unset=True, exclude_none=True),
        changed_by=str(current_user["username"]),
        owner_user_id=workspace_owner_id,
    )
    if connection is None:
        raise HTTPException(status_code=404, detail="AI connection was not found.")
    return AIConnectionResponse(**connection)


@router.delete("/{connection_id}")
def remove_ai_connection(
    connection_id: int = Path(..., ge=1),
    current_user: dict[str, Any] = Depends(require_auth),
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> dict[str, bool]:
    if not ai_connections_service.delete_ai_connection(
        connection_id,
        changed_by=str(current_user["username"]),
        owner_user_id=workspace_owner_id,
    ):
        raise HTTPException(status_code=404, detail="AI connection was not found.")
    return {"deleted": True}


@router.post("/import-env", response_model=AIConnectionImportResponse)
def post_ai_connection_import_env(
    current_user: dict[str, Any] = Depends(require_auth),
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> AIConnectionImportResponse:
    return AIConnectionImportResponse(
        connections=ai_connections_service.import_env_ai_connections(
            changed_by=str(current_user["username"]),
            owner_user_id=workspace_owner_id,
        )
    )


@router.post("/{connection_id}/reveal", response_model=AIConnectionRevealResponse)
def reveal_ai_connection(
    connection_id: int = Path(..., ge=1),
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> AIConnectionRevealResponse:
    credentials = ai_connections_service.reveal_ai_connection_secrets(
        connection_id,
        workspace_owner_id,
    )
    if credentials is None:
        raise HTTPException(status_code=404, detail="AI connection was not found.")
    return AIConnectionRevealResponse(connection_id=connection_id, **credentials)


@router.get("/{connection_id}/history", response_model=AIConnectionHistoryListResponse)
def get_ai_connection_history(
    connection_id: int = Path(..., ge=1),
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> AIConnectionHistoryListResponse:
    history = ai_connections_service.get_ai_connection_history(
        connection_id,
        workspace_owner_id,
    )
    if history is None:
        raise HTTPException(status_code=404, detail="AI connection was not found.")
    return AIConnectionHistoryListResponse(history=history)
