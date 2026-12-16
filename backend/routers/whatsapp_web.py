"""Authenticated WhatsApp Web operations and the bridge webhook."""

import hmac
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Path, Query

import config
from backend.schemas import (
    WhatsAppWebCustomerUpdate,
    WhatsAppWebDraftApproveRequest,
    WhatsAppWebSendRequest,
    WhatsAppWebWebhookRequest,
)
from backend.services import whatsapp_web as whatsapp_web_service
from backend.services.auth import require_auth


router = APIRouter(prefix="/whatsapp-web", tags=["WhatsApp Web"])


@router.post("/webhook")
def receive_webhook(
    payload: WhatsAppWebWebhookRequest,
    bridge_secret: str | None = Header(default=None, alias="X-Bridge-Secret"),
) -> dict[str, Any]:
    config.reload_config()
    expected_secret = config.WA_BRIDGE_SECRET
    if expected_secret and not hmac.compare_digest(bridge_secret or "", expected_secret):
        raise HTTPException(status_code=401, detail="Bridge authentication failed.")
    return whatsapp_web_service.process_webhook(payload.model_dump(exclude_none=True))


@router.get("/sessions", dependencies=[Depends(require_auth)])
def list_sessions() -> list[dict[str, Any]]:
    return whatsapp_web_service.list_sessions_with_bridge()


@router.post("/sessions/{session_id}/start", dependencies=[Depends(require_auth)])
def start_session(session_id: str) -> dict[str, Any]:
    return whatsapp_web_service.start_session(session_id)


@router.get("/sessions/{session_id}/status", dependencies=[Depends(require_auth)])
def get_session_status(session_id: str) -> dict[str, Any]:
    return whatsapp_web_service.session_status(session_id)


@router.post("/sessions/{session_id}/logout", dependencies=[Depends(require_auth)])
def logout_session(session_id: str) -> dict[str, Any]:
    return whatsapp_web_service.logout_session(session_id)


@router.get("/customers", dependencies=[Depends(require_auth)])
def list_customers(
    limit: int = Query(default=200, ge=1, le=1000),
) -> list[dict[str, Any]]:
    return whatsapp_web_service.customers(limit=limit)


@router.get("/customers/{phone_number}/thread", dependencies=[Depends(require_auth)])
def get_customer_thread(phone_number: str) -> dict[str, Any]:
    try:
        return whatsapp_web_service.customer_thread(phone_number)
    except LookupError:
        raise HTTPException(status_code=404, detail="Customer was not found.") from None


@router.patch("/customers/{phone_number}", dependencies=[Depends(require_auth)])
def update_customer(
    phone_number: str,
    request: WhatsAppWebCustomerUpdate,
) -> dict[str, Any]:
    try:
        customer = whatsapp_web_service.update_customer(
            phone_number,
            request.model_dump(exclude_unset=True),
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    if customer is None:
        raise HTTPException(status_code=404, detail="Customer was not found.")
    return customer


@router.delete("/customers/{phone_number}", dependencies=[Depends(require_auth)])
def delete_customer(phone_number: str) -> dict[str, bool]:
    try:
        deleted = whatsapp_web_service.delete_customer(phone_number)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    if not deleted:
        raise HTTPException(status_code=404, detail="Customer was not found.")
    return {"deleted": True}


@router.post("/customers/{phone_number}/analyze", dependencies=[Depends(require_auth)])
def analyze_customer(phone_number: str) -> dict[str, Any]:
    try:
        return whatsapp_web_service.analyze_customer(phone_number)
    except LookupError:
        raise HTTPException(status_code=404, detail="Latest inbound message was not found.") from None
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None


@router.delete("/messages/{message_id}", dependencies=[Depends(require_auth)])
def delete_message(message_id: int = Path(..., ge=1)) -> dict[str, bool]:
    if not whatsapp_web_service.delete_message(message_id):
        raise HTTPException(status_code=404, detail="Message was not found.")
    return {"deleted": True}


@router.post(
    "/drafts/{draft_id}/approve",
    dependencies=[Depends(require_auth)],
)
def approve_draft(
    draft_id: int,
    request: WhatsAppWebDraftApproveRequest | None = None,
) -> dict[str, Any]:
    try:
        return whatsapp_web_service.approve_draft(
            draft_id,
            request.edited_text if request else None,
        )
    except LookupError:
        raise HTTPException(status_code=404, detail="Reply draft was not found.") from None
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from None


@router.post(
    "/drafts/{draft_id}/discard",
    dependencies=[Depends(require_auth)],
)
def discard_draft(draft_id: int) -> dict[str, Any]:
    try:
        return whatsapp_web_service.discard_draft(draft_id)
    except LookupError:
        raise HTTPException(status_code=404, detail="Reply draft was not found.") from None
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from None


@router.post("/messages/send", dependencies=[Depends(require_auth)])
def send_message(request: WhatsAppWebSendRequest) -> dict[str, Any]:
    return whatsapp_web_service.send_message(
        request.model_dump(exclude_none=True)
    )
