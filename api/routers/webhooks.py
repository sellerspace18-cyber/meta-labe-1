"""Verified Meta WhatsApp webhook routes."""

import hashlib
import hmac
import json

from fastapi import APIRouter, HTTPException, Request, Response

import config
from services.whatsapp import process_incoming_messages

router = APIRouter(prefix="/webhooks", tags=["Meta webhooks"])


@router.get("/whatsapp", response_class=Response)
async def verify_whatsapp(request: Request) -> Response:
    params = request.query_params
    mode = params.get("hub.mode", "")
    token = params.get("hub.verify_token", "")
    challenge = params.get("hub.challenge", "")
    config.reload_config()
    expected = config.META_WHATSAPP_VERIFY_TOKEN
    if mode != "subscribe" or not expected or not hmac.compare_digest(token, expected):
        raise HTTPException(status_code=403, detail="Webhook verification failed.")
    return Response(content=challenge, media_type="text/plain")


@router.post("/whatsapp")
async def receive_whatsapp(request: Request) -> dict[str, bool]:
    config.reload_config()
    app_secret = config.META_APP_SECRET
    if not app_secret:
        raise HTTPException(status_code=503, detail="Webhook signature verification is not configured.")
    body = await request.body()
    signature = request.headers.get("x-hub-signature-256", "")
    expected = "sha256=" + hmac.new(app_secret.encode(), body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(signature, expected):
        raise HTTPException(status_code=403, detail="Webhook signature is invalid.")
    try:
        payload = json.loads(body)
    except (ValueError, UnicodeDecodeError) as exc:
        raise HTTPException(status_code=400, detail="Webhook payload is not valid JSON.") from exc
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Webhook payload must be a JSON object.")
    process_incoming_messages(payload)
    return {"received": True}
