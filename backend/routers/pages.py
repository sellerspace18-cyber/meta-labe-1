"""Authenticated API routes for stored Meta Pages and explicit page actions."""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Path, Query

from backend.schemas import (
    PageMessageRequest,
    PagePostPublishResponse,
    PageReplyResponse,
    PageSyncResponse,
)
from backend.services import pages as pages_service
from backend.services.pages import PageNotFoundError
from backend.services.auth import require_auth, resolve_workspace_owner_id


router = APIRouter(tags=["Meta Pages"])


def _workspace_owner_id(
    owner_user_id: int | None = Query(default=None, ge=1),
    current_user: dict[str, Any] = Depends(require_auth),
) -> int:
    return resolve_workspace_owner_id(current_user, owner_user_id)


@router.post("/pages/sync", response_model=PageSyncResponse)
def sync_pages(
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> PageSyncResponse:
    return PageSyncResponse(
        **pages_service.sync_pages(workspace_owner_id),
    )


@router.get("/pages")
def pages(
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> list[dict[str, Any]]:
    return pages_service.list_pages(workspace_owner_id)


@router.get("/pages/{page_id}/posts")
def page_posts(
    page_id: str = Path(..., min_length=1, max_length=128),
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> list[dict[str, Any]]:
    return pages_service.list_posts(page_id, workspace_owner_id)


@router.get("/pages/{page_id}/comments")
def page_comments(
    page_id: str = Path(..., min_length=1, max_length=128),
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> list[dict[str, Any]]:
    return pages_service.list_comments(page_id, workspace_owner_id)


@router.get("/pages/{page_id}/insights")
def page_insights(
    page_id: str = Path(..., min_length=1, max_length=128),
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> list[dict[str, Any]]:
    return pages_service.list_insights(page_id, workspace_owner_id)


@router.post("/pages/{page_id}/posts", response_model=PagePostPublishResponse)
def publish_page_post(
    request: PageMessageRequest,
    page_id: str = Path(..., min_length=1, max_length=128),
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> PagePostPublishResponse:
    try:
        return PagePostPublishResponse(
            **pages_service.publish_page_post(
                page_id,
                request.message,
                workspace_owner_id,
            )
        )
    except PageNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.post(
    "/pages/comments/{comment_id}/reply",
    response_model=PageReplyResponse,
)
def reply_to_comment(
    request: PageMessageRequest,
    comment_id: str = Path(..., min_length=1, max_length=128),
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> PageReplyResponse:
    try:
        return PageReplyResponse(
            **pages_service.reply_to_page_comment(
                comment_id,
                request.message,
                workspace_owner_id,
            )
        )
    except PageNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
