"""Authenticated WhatsApp Web operations and the bridge webhook."""

import asyncio
import hmac
import json
from typing import Any

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Path, Query, Request, UploadFile
from fastapi.responses import Response, StreamingResponse

import config
from backend.schemas import (
    WhatsAppWebCustomerUpdate,
    WhatsAppWebDraftApproveRequest,
    WhatsAppWebSendRequest,
    WhatsAppWebSessionUpdate,
    WhatsAppWebWebhookRequest,
)
from backend.services import whatsapp_web as whatsapp_web_service
from backend.services.whatsapp_events import subscribe, unsubscribe
from backend.services.auth import (
    assert_workspace_write_access,
    require_auth,
    resolve_workspace_owner_id,
)


router = APIRouter(prefix="/whatsapp-web", tags=["WhatsApp Web"])
MAX_MEDIA_BYTES = 16 * 1024 * 1024


def _workspace_owner_id(
    owner_user_id: int | None = Query(default=None, ge=1),
    current_user: dict[str, Any] = Depends(require_auth),
) -> int:
    return resolve_workspace_owner_id(current_user, owner_user_id)


@router.get("/events")
async def whatsapp_events(
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> StreamingResponse:
    async def stream():
        event_queue = subscribe()
        try:
            while True:
                try:
                    event = await asyncio.wait_for(
                        event_queue.get(),
                        timeout=20,
                    )
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
                    continue
                session_id = str(event["data"].get("session_id") or "")
                if not session_id or not whatsapp_web_service.session_is_owned(
                    session_id,
                    workspace_owner_id,
                ):
                    continue
                data = json.dumps(event["data"], default=str, separators=(",", ":"))
                yield f"event: {event['event_type']}\ndata: {data}\n\n"
        finally:
            unsubscribe(event_queue)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/webhook")
async def receive_webhook(
    request: Request,
    payload: WhatsAppWebWebhookRequest,
    bridge_secret: str | None = Header(default=None, alias="X-Bridge-Secret"),
) -> dict[str, Any]:
    config.reload_config()
    expected_secret = config.WA_BRIDGE_SECRET
    if expected_secret and not hmac.compare_digest(bridge_secret or "", expected_secret):
        raise HTTPException(status_code=401, detail="Bridge authentication failed.")
    values = payload.model_dump(exclude_none=True)
    raw_payload = await request.json()
    if isinstance(raw_payload, dict):
        for field in ("button_reply", "list_reply", "interactive_reply", "interactive"):
            if field in raw_payload:
                values[field] = raw_payload[field]
    return whatsapp_web_service.process_webhook(values)


@router.get("/sessions")
def list_sessions(
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> list[dict[str, Any]]:
    return whatsapp_web_service.list_sessions_with_bridge(workspace_owner_id)


@router.post("/sessions/{session_id}/start")
def start_session(
    session_id: str,
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> dict[str, Any]:
    try:
        return whatsapp_web_service.start_session(session_id, workspace_owner_id)
    except LookupError:
        raise HTTPException(status_code=404, detail="WhatsApp session was not found.") from None


@router.get("/sessions/{session_id}/status")
def get_session_status(
    session_id: str,
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> dict[str, Any]:
    try:
        return whatsapp_web_service.session_status(session_id, workspace_owner_id)
    except LookupError:
        raise HTTPException(status_code=404, detail="WhatsApp session was not found.") from None


@router.post("/sessions/{session_id}/logout")
def logout_session(
    session_id: str,
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> dict[str, Any]:
    try:
        return whatsapp_web_service.logout_session(session_id, workspace_owner_id)
    except LookupError:
        raise HTTPException(status_code=404, detail="WhatsApp session was not found.") from None


@router.patch("/sessions/{session_id}")
def update_session(
    session_id: str,
    request: WhatsAppWebSessionUpdate,
    workspace_owner_id: int = Depends(_workspace_owner_id),
    current_user: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    assert_workspace_write_access(current_user, workspace_owner_id)
    try:
        return whatsapp_web_service.rename_session(
            session_id,
            request.display_name,
            workspace_owner_id,
        )
    except LookupError:
        raise HTTPException(status_code=404, detail="WhatsApp session was not found.") from None
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None


@router.delete("/sessions/{session_id}")
def delete_session(
    session_id: str,
    delete_messages: bool = Query(default=False),
    workspace_owner_id: int = Depends(_workspace_owner_id),
    current_user: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    assert_workspace_write_access(current_user, workspace_owner_id)
    try:
        return whatsapp_web_service.delete_session(
            session_id,
            workspace_owner_id,
            delete_messages=delete_messages,
        )
    except LookupError:
        raise HTTPException(status_code=404, detail="WhatsApp session was not found.") from None
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None


@router.get("/customers")
def list_customers(
    session_id: str = Query(..., min_length=2, max_length=40),
    limit: int = Query(default=200, ge=1, le=1000),
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> list[dict[str, Any]]:
    try:
        return whatsapp_web_service.customers(
            session_id,
            limit=limit,
            owner_user_id=workspace_owner_id,
        )
    except LookupError:
        raise HTTPException(status_code=404, detail="WhatsApp session was not found.") from None


@router.get("/customers/{phone_number}/thread")
def get_customer_thread(
    phone_number: str,
    session_id: str = Query(..., min_length=2, max_length=40),
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> dict[str, Any]:
    try:
        return whatsapp_web_service.customer_thread(
            session_id,
            phone_number,
            workspace_owner_id,
        )
    except LookupError:
        raise HTTPException(status_code=404, detail="Customer was not found.") from None


@router.patch("/customers/{phone_number}")
def update_customer(
    phone_number: str,
    request: WhatsAppWebCustomerUpdate,
    session_id: str = Query(..., min_length=2, max_length=40),
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> dict[str, Any]:
    try:
        customer = whatsapp_web_service.update_customer(
            session_id,
            phone_number,
            request.model_dump(exclude_unset=True),
            workspace_owner_id,
        )
    except LookupError:
        raise HTTPException(status_code=404, detail="WhatsApp session was not found.") from None
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    if customer is None:
        raise HTTPException(status_code=404, detail="Customer was not found.")
    return customer


@router.delete("/customers/{phone_number}")
def delete_customer(
    phone_number: str,
    session_id: str = Query(..., min_length=2, max_length=40),
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> dict[str, bool]:
    try:
        deleted = whatsapp_web_service.delete_customer(
            session_id,
            phone_number,
            workspace_owner_id,
        )
    except LookupError:
        raise HTTPException(status_code=404, detail="WhatsApp session was not found.") from None
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    if not deleted:
        raise HTTPException(status_code=404, detail="Customer was not found.")
    return {"deleted": True}


@router.post("/customers/{phone_number}/ai/pause")
def pause_customer_ai(
    phone_number: str,
    session_id: str = Query(..., min_length=2, max_length=40),
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> dict[str, Any]:
    try:
        result = whatsapp_web_service.pause_ai_for_session(
            workspace_owner_id,
            session_id,
        )
        return {"ai_paused": True, "handoff": result}
    except LookupError:
        raise HTTPException(status_code=404, detail="WhatsApp session was not found.") from None


@router.post("/customers/{phone_number}/ai/resume")
def resume_customer_ai(
    phone_number: str,
    session_id: str = Query(..., min_length=2, max_length=40),
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> dict[str, Any]:
    try:
        result = whatsapp_web_service.resume_ai_for_session(
            workspace_owner_id,
            session_id,
        )
        return {"ai_paused": False, "handoff": result}
    except LookupError:
        raise HTTPException(status_code=404, detail="WhatsApp session was not found.") from None


@router.post("/customers/{phone_number}/analyze")
def analyze_customer(
    phone_number: str,
    session_id: str = Query(..., min_length=2, max_length=40),
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> dict[str, Any]:
    try:
        return whatsapp_web_service.analyze_customer(
            session_id,
            phone_number,
            workspace_owner_id,
        )
    except LookupError:
        raise HTTPException(status_code=404, detail="Latest inbound message was not found.") from None
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None


@router.delete("/messages/{message_id}")
def delete_message(
    message_id: int = Path(..., ge=1),
    session_id: str = Query(..., min_length=2, max_length=40),
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> dict[str, bool]:
    try:
        deleted = whatsapp_web_service.delete_message(
            session_id,
            message_id,
            workspace_owner_id,
        )
    except LookupError:
        raise HTTPException(status_code=404, detail="WhatsApp session was not found.") from None
    if not deleted:
        raise HTTPException(status_code=404, detail="Message was not found.")
    return {"deleted": True}


@router.post(
    "/drafts/{draft_id}/approve",
    dependencies=[Depends(require_auth)],
)
def approve_draft(
    draft_id: int,
    request: WhatsAppWebDraftApproveRequest,
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> dict[str, Any]:
    try:
        return whatsapp_web_service.approve_draft(
            draft_id,
            request.session_id,
            request.edited_text,
            workspace_owner_id,
        )
    except LookupError:
        raise HTTPException(status_code=404, detail="Reply draft was not found.") from None
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from None
    except whatsapp_web_service.WhatsAppSendRateLimitError as error:
        raise HTTPException(status_code=429, detail=str(error)) from None


@router.post(
    "/drafts/{draft_id}/discard",
    dependencies=[Depends(require_auth)],
)
def discard_draft(
    draft_id: int,
    session_id: str = Query(..., min_length=2, max_length=40),
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> dict[str, Any]:
    try:
        return whatsapp_web_service.discard_draft(
            draft_id,
            session_id,
            workspace_owner_id,
        )
    except LookupError:
        raise HTTPException(status_code=404, detail="Reply draft was not found.") from None
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from None


@router.post("/messages/send")
def send_message(
    request: WhatsAppWebSendRequest,
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> dict[str, Any]:
    try:
        return whatsapp_web_service.send_message(
            request.model_dump(exclude_none=True),
            workspace_owner_id,
        )
    except LookupError:
        raise HTTPException(status_code=404, detail="WhatsApp session was not found.") from None
    except whatsapp_web_service.WhatsAppSendRateLimitError as error:
        raise HTTPException(status_code=429, detail=str(error)) from None


@router.get("/media/{filename}")
def fetch_media(
    filename: str,
    session_id: str | None = Query(default=None, min_length=2, max_length=40),
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> Response:
    try:
        content, media_type = whatsapp_web_service.media(
            filename,
            workspace_owner_id,
            session_id=session_id,
        )
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error)) from None
    if not media_type.startswith(("image/", "audio/", "video/", "application/")):
        raise HTTPException(status_code=502, detail="Bridge returned an unsupported media type.")
    safe_filename = "".join(
        character if character.isalnum() or character in "._- " else "_"
        for character in filename
    ).strip() or "whatsapp-media"
    return Response(
        content=content,
        media_type=media_type,
        headers={
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": f'attachment; filename="{safe_filename}"',
        },
    )


@router.post("/messages/send-media")
async def send_media(
    session_id: str = Form(...),
    phone_number: str = Form(...),
    media_type: str = Form(...),
    caption: str | None = Form(default=None),
    file: UploadFile = File(...),
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> dict[str, Any]:
    if media_type not in {"image", "video", "audio", "document"}:
        raise HTTPException(
            status_code=422,
            detail="Media type must be image, video, audio, or document.",
        )
    content = await file.read(MAX_MEDIA_BYTES + 1)
    if len(content) > MAX_MEDIA_BYTES:
        raise HTTPException(status_code=413, detail="Media file is too large (max 16 MB).")
    mime_type = file.content_type or "application/octet-stream"
    mime_matches = (
        mime_type.startswith("application/")
        if media_type == "document"
        else mime_type.startswith(f"{media_type}/")
    )
    if not mime_matches:
        raise HTTPException(status_code=422, detail="Uploaded file type does not match media_type.")
    try:
        return whatsapp_web_service.send_media_message(
            session_id,
            phone_number,
            media_type,
            content,
            mime_type,
            caption,
            workspace_owner_id,
        )
    except LookupError:
        raise HTTPException(status_code=404, detail="WhatsApp session was not found.") from None
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    except whatsapp_web_service.WhatsAppSendRateLimitError as error:
        raise HTTPException(status_code=429, detail=str(error)) from None
