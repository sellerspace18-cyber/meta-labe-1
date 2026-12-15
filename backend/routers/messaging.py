"""Public Meta webhooks and authenticated messaging routes."""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Query
from fastapi.responses import PlainTextResponse

from backend.schemas import MessagingChannelVerifyRequest, MessagingSendRequest
from backend.services import messaging as messaging_service
from backend.services.auth import require_auth


router = APIRouter(tags=["Messaging"])


@router.get("/messaging/webhook")
def verify_webhook(
    hub_mode: str | None = Query(default=None, alias="hub.mode"),
    hub_verify_token: str | None = Query(default=None, alias="hub.verify_token"),
    hub_challenge: str | None = Query(default=None, alias="hub.challenge"),
) -> PlainTextResponse:
    challenge = messaging_service.verify_webhook(
        hub_mode or "",
        hub_verify_token or "",
        hub_challenge or "",
    )
    if challenge is None:
        raise HTTPException(status_code=403, detail="Webhook verification failed.")
    return PlainTextResponse(challenge)


@router.post("/messaging/webhook")
async def receive_webhook(request: Request) -> dict[str, int]:
    payload = await request.json()
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Webhook payload must be an object.")
    return messaging_service.process_inbound_webhook(payload)


@router.get(
    "/messaging/channels",
    dependencies=[Depends(require_auth)],
)
def list_channels() -> list[dict[str, Any]]:
    return messaging_service.list_messaging_channels()


@router.post(
    "/messaging/channels/verify",
    dependencies=[Depends(require_auth)],
)
def verify_channel(request: MessagingChannelVerifyRequest) -> dict[str, Any]:
    return messaging_service.verify_channel(
        request.model_dump(exclude_none=True)
    )


@router.get(
    "/messaging/messages",
    dependencies=[Depends(require_auth)],
)
def list_messages(
    channel_id: int | None = Query(default=None, ge=1),
    platform: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=1000),
) -> list[dict[str, Any]]:
    return messaging_service.list_messaging_messages(
        channel_id=channel_id,
        platform=platform,
        limit=limit,
    )


@router.post(
    "/messaging/send",
    dependencies=[Depends(require_auth)],
)
def send_message(request: MessagingSendRequest) -> dict[str, Any]:
    return messaging_service.send_message(
        request.model_dump(exclude_none=True)
    )
