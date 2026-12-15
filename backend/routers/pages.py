"""Authenticated API routes for stored Meta Pages and explicit page actions."""

from typing import Any

from fastapi import APIRouter, HTTPException, Path

from backend.schemas import (
    PageMessageRequest,
    PagePostPublishResponse,
    PageReplyResponse,
    PageSyncResponse,
)
from backend.services import pages as pages_service
from backend.services.pages import PageNotFoundError


router = APIRouter(tags=["Meta Pages"])


@router.post("/pages/sync", response_model=PageSyncResponse)
def sync_pages() -> PageSyncResponse:
    return PageSyncResponse(**pages_service.sync_pages())


@router.get("/pages")
def pages() -> list[dict[str, Any]]:
    return pages_service.list_pages()


@router.get("/pages/{page_id}/posts")
def page_posts(
    page_id: str = Path(..., min_length=1, max_length=128),
) -> list[dict[str, Any]]:
    return pages_service.list_posts(page_id)


@router.get("/pages/{page_id}/comments")
def page_comments(
    page_id: str = Path(..., min_length=1, max_length=128),
) -> list[dict[str, Any]]:
    return pages_service.list_comments(page_id)


@router.get("/pages/{page_id}/insights")
def page_insights(
    page_id: str = Path(..., min_length=1, max_length=128),
) -> list[dict[str, Any]]:
    return pages_service.list_insights(page_id)


@router.post("/pages/{page_id}/posts", response_model=PagePostPublishResponse)
def publish_page_post(
    request: PageMessageRequest,
    page_id: str = Path(..., min_length=1, max_length=128),
) -> PagePostPublishResponse:
    try:
        return PagePostPublishResponse(
            **pages_service.publish_page_post(page_id, request.message)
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
) -> PageReplyResponse:
    try:
        return PageReplyResponse(
            **pages_service.reply_to_page_comment(comment_id, request.message)
        )
    except PageNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
