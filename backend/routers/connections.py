"""Meta connection management and explicit verification routes."""

from typing import Any

from fastapi import APIRouter, HTTPException, Path, Query

from backend.schemas import (
    MetaConnectionRevealResponse,
    MetaConnectionCreate,
    MetaConnectionListResponse,
    MetaConnectionResponse,
    MetaConnectionUpdate,
    MetaConnectionVerifyResponse,
    MetaEventListResponse,
    MetaEventSeverity,
)
from backend.services.connections import (
    create_connection,
    delete_connection,
    list_connections,
    recent_meta_events,
    reveal_connection_token,
    update_connection,
    verify_connection,
)
from backend.services.sync_service import _ensure_sync_allowed


router = APIRouter(prefix="/connections", tags=["Meta connections"])


@router.get("", response_model=MetaConnectionListResponse)
def get_connections() -> MetaConnectionListResponse:
    return MetaConnectionListResponse(connections=list_connections())


@router.post("", response_model=MetaConnectionResponse, status_code=201)
def post_connection(request: MetaConnectionCreate) -> MetaConnectionResponse:
    return MetaConnectionResponse(**create_connection(request.model_dump(exclude_none=True)))


@router.patch("/{connection_id}", response_model=MetaConnectionResponse)
def patch_connection(
    request: MetaConnectionUpdate,
    connection_id: int = Path(..., ge=1),
) -> MetaConnectionResponse:
    values = request.model_dump(exclude_unset=True, exclude_none=True)
    connection = update_connection(connection_id, values)
    if connection is None:
        raise HTTPException(status_code=404, detail="Meta connection was not found.")
    return MetaConnectionResponse(**connection)


@router.delete("/{connection_id}")
def remove_connection(connection_id: int = Path(..., ge=1)) -> dict[str, bool]:
    if not delete_connection(connection_id):
        raise HTTPException(status_code=404, detail="Meta connection was not found.")
    return {"deleted": True}


@router.post("/{connection_id}/reveal", response_model=MetaConnectionRevealResponse)
def reveal_meta_connection_token(
    connection_id: int = Path(..., ge=1),
) -> MetaConnectionRevealResponse:
    token = reveal_connection_token(connection_id)
    if token is None:
        raise HTTPException(status_code=404, detail="Meta connection was not found.")
    return MetaConnectionRevealResponse(connection_id=connection_id, access_token=token)


@router.post("/{connection_id}/verify", response_model=MetaConnectionVerifyResponse)
def verify_meta_connection(
    connection_id: int = Path(..., ge=1),
) -> MetaConnectionVerifyResponse:
    _ensure_sync_allowed()
    result = verify_connection(connection_id, before_request=_ensure_sync_allowed)
    if result is None:
        raise HTTPException(status_code=404, detail="Meta connection was not found.")
    return MetaConnectionVerifyResponse(**result)


@router.get("/events", response_model=MetaEventListResponse)
def get_meta_events(
    account_id: str | None = Query(default=None, min_length=1, max_length=128),
    severity: MetaEventSeverity | None = None,
    limit: int = Query(default=100, ge=1, le=500),
) -> MetaEventListResponse:
    events: list[dict[str, Any]] = recent_meta_events(
        account_id=account_id,
        severity=severity,
        limit=limit,
    )
    return MetaEventListResponse(events=events)
