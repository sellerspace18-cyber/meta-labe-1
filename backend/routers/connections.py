"""Meta connection management and explicit verification routes."""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Path, Query

from backend.schemas import (
    MetaConnectionRevealResponse,
    MetaConnectionCreate,
    MetaConnectionListResponse,
    MetaConnectionHistoryListResponse,
    MetaConnectionResponse,
    MetaConnectionUpdate,
    MetaConnectionVerifyResponse,
    MetaEventListResponse,
    MetaEventSeverity,
)
from backend.services.connections import (
    connection_history,
    create_connection,
    delete_connection,
    import_env_meta_connections,
    list_connections,
    recent_meta_events,
    reveal_connection_secrets,
    update_connection,
    verify_connection,
)
from backend.services.sync_service import _ensure_sync_allowed
from backend.services.auth import require_auth, resolve_workspace_owner_id


router = APIRouter(prefix="/connections", tags=["Meta connections"])


def _workspace_owner_id(
    owner_user_id: int | None = Query(default=None, ge=1),
    current_user: dict[str, Any] = Depends(require_auth),
) -> int:
    return resolve_workspace_owner_id(current_user, owner_user_id)


@router.get("", response_model=MetaConnectionListResponse)
def get_connections(
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> MetaConnectionListResponse:
    return MetaConnectionListResponse(
        connections=list_connections(workspace_owner_id),
    )


@router.post("", response_model=MetaConnectionResponse, status_code=201)
def post_connection(
    request: MetaConnectionCreate,
    current_user: dict[str, Any] = Depends(require_auth),
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> MetaConnectionResponse:
    return MetaConnectionResponse(**create_connection(
        request.model_dump(exclude_none=True),
        workspace_owner_id,
    ))


@router.patch("/{connection_id}", response_model=MetaConnectionResponse)
def patch_connection(
    request: MetaConnectionUpdate,
    current_user: dict[str, Any] = Depends(require_auth),
    connection_id: int = Path(..., ge=1),
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> MetaConnectionResponse:
    values = request.model_dump(exclude_unset=True, exclude_none=True)
    values["changed_by"] = str(current_user["username"])
    connection = update_connection(connection_id, values, workspace_owner_id)
    if connection is None:
        raise HTTPException(status_code=404, detail="Meta connection was not found.")
    return MetaConnectionResponse(**connection)


@router.post("/import-env", response_model=MetaConnectionListResponse)
def post_import_env(
    current_user: dict[str, Any] = Depends(require_auth),
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> MetaConnectionListResponse:
    return MetaConnectionListResponse(
        connections=import_env_meta_connections(
            changed_by=str(current_user["username"]),
            owner_user_id=workspace_owner_id,
        )
    )


@router.get("/{connection_id}/history", response_model=MetaConnectionHistoryListResponse)
def get_connection_history(
    connection_id: int = Path(..., ge=1),
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> MetaConnectionHistoryListResponse:
    history = connection_history(connection_id, workspace_owner_id)
    if history is None:
        raise HTTPException(status_code=404, detail="Meta connection was not found.")
    return MetaConnectionHistoryListResponse(history=history)


@router.delete("/{connection_id}")
def remove_connection(
    connection_id: int = Path(..., ge=1),
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> dict[str, bool]:
    if not delete_connection(connection_id, workspace_owner_id):
        raise HTTPException(status_code=404, detail="Meta connection was not found.")
    return {"deleted": True}


@router.post("/{connection_id}/reveal", response_model=MetaConnectionRevealResponse)
def reveal_meta_connection_token(
    connection_id: int = Path(..., ge=1),
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> MetaConnectionRevealResponse:
    credentials = reveal_connection_secrets(connection_id, workspace_owner_id)
    if credentials is None:
        raise HTTPException(status_code=404, detail="Meta connection was not found.")
    return MetaConnectionRevealResponse(connection_id=connection_id, **credentials)


@router.post("/{connection_id}/verify", response_model=MetaConnectionVerifyResponse)
def verify_meta_connection(
    connection_id: int = Path(..., ge=1),
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> MetaConnectionVerifyResponse:
    _ensure_sync_allowed()
    result = verify_connection(
        connection_id,
        before_request=_ensure_sync_allowed,
        owner_user_id=workspace_owner_id,
    )
    if result is None:
        raise HTTPException(status_code=404, detail="Meta connection was not found.")
    return MetaConnectionVerifyResponse(**result)


@router.get("/events", response_model=MetaEventListResponse)
def get_meta_events(
    account_id: str | None = Query(default=None, min_length=1, max_length=128),
    severity: MetaEventSeverity | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> MetaEventListResponse:
    events: list[dict[str, Any]] = recent_meta_events(
        account_id=account_id,
        severity=severity,
        limit=limit,
        owner_user_id=workspace_owner_id,
    )
    return MetaEventListResponse(events=events)
