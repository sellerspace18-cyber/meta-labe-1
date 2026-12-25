"""Conversation storage and approved sending for the WhatsApp Web bridge."""

import base64
import json
import re
import threading
import random
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import config
from backend.services.sync_service import EmergencyStopError
from database.repo import get_system_state
from database.whatsapp_web_repo import (
    delete_customer_thread_with_media,
    delete_message_with_media,
    count_recent_outbound_messages,
    get_customer_profile,
    get_media_owner,
    get_media_record,
    get_session,
    get_latest_inbound_message,
    get_reply_draft,
    delete_session as delete_session_record,
    insert_message,
    list_customer_drafts,
    list_customer_messages,
    list_customer_profiles,
    list_sessions,
    media_filename_is_referenced,
    update_customer_profile_manual,
    update_session_display_name,
    update_reply_draft,
    upsert_customer_profile,
    upsert_session,
    update_session_settings,
    set_session_auto_reply_enabled,
    set_customer_ai_paused,
    is_customer_ai_paused,
    set_auto_reply_trace,
    get_auto_reply_trace as get_persisted_auto_reply_trace,
    list_quick_replies,
    create_quick_reply,
    update_quick_reply,
    delete_quick_reply,
    create_bulk_job,
    get_bulk_job,
    update_bulk_job,
)
from backend.services.ai_agent import AIAgentProviderError, _send_runtime_chat
from backend.services.capability_hub import CapabilityHubError, resolve_provider_runtime
from backend.services.whatsapp_analyzer import analyze_inbound_message
from backend.services.whatsapp_events import publish_event
from backend.services.gateway import execute_external_call, record_inbound_traffic
from providers.whatsapp_web import (
    fetch_bridge_media,
    get_bridge_session_status,
    list_bridge_sessions,
    logout_bridge_session,
    send_bridge_message,
    start_bridge_session,
)
from logger import ErrorCode, log_error


_SESSION_ID_PATTERN = re.compile(r"^[a-zA-Z0-9_-]{2,40}$")
_PHONE_NUMBER_PATTERN = re.compile(r"^\+?[0-9]{6,20}$")
_MEDIA_FILENAME_PATTERN = re.compile(
    r"^[A-Za-z0-9_-]{2,40}_[A-Za-z0-9._-]+\."
    r"(?:jpg|jpeg|png|webp|gif|ogg|mp3|m4a|wav|aac|opus|mp4|mov|pdf|doc|docx|txt|csv|zip)$",
    re.IGNORECASE,
)


class WhatsAppSendRateLimitError(RuntimeError):
    """Raised when a session has reached its hourly outbound send limit."""


_AI_DEBOUNCE_TIMERS: dict[tuple[int, str, str], threading.Timer] = {}
_AI_DEBOUNCE_MESSAGES: dict[tuple[int, str, str], list[str]] = {}


def normalize_whatsapp_phone(value: str) -> str:
    """Normalize Moroccan and international identifiers to digits-only WhatsApp JIDs."""
    cleaned = str(value or "").strip()
    cleaned = cleaned.split("@", 1)[0].split(":", 1)[-1].strip()
    digits = re.sub(r"\D", "", cleaned)
    if digits.startswith("2120") and len(digits) >= 13:
        digits = "212" + digits[4:]
    elif digits.startswith("212") and len(digits) >= 13:
        digits = "212" + digits[3:].lstrip("0")
    elif digits.startswith("0") and len(digits) == 10:
        digits = "212" + digits[1:]
    return digits


def _set_auto_reply_trace(
    owner_user_id: int,
    session_id: str,
    *,
    incoming_timestamp: str | None = None,
    phone_number: str | None = None,
    step: str,
    status: str,
    reason: str | None = None,
) -> dict[str, Any]:
    timestamp = None
    if incoming_timestamp:
        timestamp = datetime.fromisoformat(incoming_timestamp)
    try:
        return set_auto_reply_trace(
            owner_user_id,
            session_id,
            phone_number=phone_number,
            incoming_timestamp=timestamp,
            step=step,
            status=status,
            reason=reason,
        )
    except Exception as error:
        log_error(
            ErrorCode.DB_QUERY_ERR,
            "backend.services.whatsapp_web",
            f"Auto-reply trace persistence failed: {error}",
        )
        return {
            "incoming_timestamp": incoming_timestamp,
            "step": step,
            "status": status,
            "reason": reason,
            "updated_at": datetime.now(timezone.utc).replace(tzinfo=None).isoformat(),
            "steps": [],
        }


def get_auto_reply_trace(
    owner_user_id: int,
    session_id: str,
) -> dict[str, Any]:
    _assert_session_owner(session_id, owner_user_id)
    return get_persisted_auto_reply_trace(owner_user_id, session_id)


def pause_ai_for_conversation(
    owner_user_id: int,
    session_id: str,
    phone_number: str,
) -> dict[str, Any]:
    session_id = _validate_session_id(session_id)
    phone_number = normalize_whatsapp_phone(phone_number)
    _assert_session_owner(session_id, owner_user_id)
    return set_customer_ai_paused(owner_user_id, session_id, phone_number, True) or {}


def resume_ai_for_conversation(
    owner_user_id: int,
    session_id: str,
    phone_number: str,
) -> dict[str, Any]:
    session_id = _validate_session_id(session_id)
    phone_number = normalize_whatsapp_phone(phone_number)
    _assert_session_owner(session_id, owner_user_id)
    return set_customer_ai_paused(owner_user_id, session_id, phone_number, False) or {}


def ai_is_paused(
    owner_user_id: int,
    session_id: str,
    phone_number: str,
) -> bool:
    session_id = _validate_session_id(session_id)
    _assert_session_owner(session_id, owner_user_id)
    session = get_session(session_id, owner_user_id)
    if session is not None and bool(session.get("auto_reply_enabled", True)) is False:
        return True
    phone_number = str(phone_number).strip().lstrip("+")
    return bool(phone_number) and is_customer_ai_paused(owner_user_id, session_id, phone_number)


def pause_ai_for_session(owner_user_id: int, session_id: str) -> dict[str, Any]:
    session_id = _validate_session_id(session_id)
    _assert_session_owner(session_id, owner_user_id)
    session = set_session_auto_reply_enabled(owner_user_id, session_id, False)
    return {
        **(session or {}),
        "owner_user_id": owner_user_id,
        "session_id": session_id,
        "auto_reply_enabled": False,
        "ai_paused": True,
        "paused": True,
    }


def resume_ai_for_session(owner_user_id: int, session_id: str) -> dict[str, Any]:
    session_id = _validate_session_id(session_id)
    _assert_session_owner(session_id, owner_user_id)
    session = set_session_auto_reply_enabled(owner_user_id, session_id, True)
    return {
        **(session or {}),
        "owner_user_id": owner_user_id,
        "session_id": session_id,
        "auto_reply_enabled": True,
        "ai_paused": False,
        "paused": False,
    }


def _publish_ai_status(
    event_type: str,
    owner_user_id: int,
    session_id: str,
    phone_number: str,
    reason: str,
) -> None:
    publish_event(event_type, {
        "owner_user_id": owner_user_id,
        "session_id": session_id,
        "phone_number": phone_number,
        "reason": reason,
    })


def _grounded_ai_prompt(
    owner_user_id: int,
    session_id: str,
    phone_number: str,
    combined_message: str,
) -> str:
    history = list_customer_messages(
        session_id,
        phone_number,
        limit=10,
        owner_user_id=owner_user_id,
    )
    profile = get_customer_profile(session_id, phone_number, owner_user_id)
    store_context = {
        "store_name": None,
        "product": profile.get("last_product") if profile else None,
        "intent": profile.get("last_intent") if profile else None,
        "delivery": None,
        "prices": None,
        "stock": None,
    }
    recent = [
        {
            "direction": item.get("direction"),
            "text": str(item.get("text") or "")[:800],
        }
        for item in history[-10:]
    ]
    return (
        "You are a WhatsApp COD store assistant. Match the client's language. "
        "Reply briefly and politely. Never invent prices, stock, delivery times, "
        "store policies, or customer facts. If information is missing, ask a short "
        "human follow-up or mark it for human follow-up. "
        "For confirmation use clean numbered options only when useful: "
        "1 Confirm / 2 Edit city or address / 3 Cancel. "
        "Recognize 1, 2, 3 and natural words such as confirm, edit, address, cancel. "
        f"Store context: {json.dumps(store_context, ensure_ascii=True)}\n"
        f"Recent thread (exact owner/session/contact): {json.dumps(recent, ensure_ascii=True)}\n"
        f"Rapid inbound messages combined: {combined_message}"
    )


def _flush_ai_auto_reply(
    owner_user_id: int,
    session_id: str,
    phone_number: str,
) -> dict[str, Any]:
    key = (owner_user_id, session_id, phone_number)
    combined = " ".join(_AI_DEBOUNCE_MESSAGES.pop(key, [])).strip()
    _AI_DEBOUNCE_TIMERS.pop(key, None)
    if not combined:
        _set_auto_reply_trace(owner_user_id, session_id, step="gate_check", status="error", reason="Empty message")
        return {"sent": False, "reason": "Empty message"}
    if ai_is_paused(owner_user_id, session_id, phone_number):
        _set_auto_reply_trace(owner_user_id, session_id, step="gate_check", status="skipped", reason="AI paused")
        return {"sent": False, "reason": "AI paused"}
    session_record = get_session(session_id, owner_user_id)
    if session_record is not None and session_record.get("auto_reply_enabled") is False:
        _set_auto_reply_trace(owner_user_id, session_id, step="gate_check", status="skipped", reason="Session auto-reply is OFF")
        return {"sent": False, "reason": "Session auto-reply is OFF"}
    send_started = False
    try:
        _set_auto_reply_trace(owner_user_id, session_id, step="gate_check", status="passed")
        _set_auto_reply_trace(owner_user_id, session_id, step="ai_call", status="generating")
        runtime = resolve_provider_runtime(owner_user_id, "ai_chat")
        variables = runtime["decrypted_vars"]
        model = str(
            variables.get("AI_MODEL_NAME")
            or variables.get("DEEPSEEK_MODEL")
            or {
                "openai": "gpt-4o-mini",
                "deepseek": "deepseek-chat",
                "anthropic-claude": "claude-3-5-sonnet-latest",
                "google-gemini": "gemini-2.5-flash",
                "qwen-dashscope": "qwen-plus",
            }.get(runtime["preset"], "")
        ).strip()
        if not model:
            raise CapabilityHubError(
                "missing_secret",
                "Set a model name for this provider in Noyau Connections.",
                capability="ai_chat",
                provider_id=runtime["provider_id"],
            )
        prompt = _grounded_ai_prompt(
            owner_user_id,
            session_id,
            phone_number,
            combined,
        )
        reply = execute_external_call(
            runtime["slug"],
            "whatsapp_ai_auto_reply",
            lambda: _send_runtime_chat(
                runtime,
                prompt,
                model,
                system_prompt=str(
                    (session_record or {}).get("ai_system_prompt")
                    or "Reply to the WhatsApp customer only. Never claim unavailable facts."
                ).strip(),
            ),
        )
        reply = str(reply).strip()
        if not reply:
            raise AIAgentProviderError("The AI provider returned an empty reply.")
        send_started = True
        _set_auto_reply_trace(owner_user_id, session_id, step="4_outbound_send", status="sending")
        _ensure_session_send_allowed(session_id, owner_user_id)
        result = execute_external_call(
            "whatsapp_web",
            "send_ai_auto_reply",
            lambda: send_bridge_message(session_id, phone_number, reply),
            account_or_session=session_id,
        )
        timestamp = datetime.now(timezone.utc).replace(tzinfo=None)
        message, inserted = insert_message({
            "owner_user_id": owner_user_id,
            "channel_type": "whatsapp_web",
            "session_id": session_id,
            "phone_number": phone_number,
            "conversation_id": f"{phone_number}@s.whatsapp.net",
            "external_message_id": result.get("message_id"),
            "direction": "OUTBOUND",
            "text": reply,
            "message_type": "text",
            "message_timestamp": timestamp,
        })
        if inserted:
            upsert_customer_profile(
                session_id,
                phone_number,
                {
                    "last_channel_type": "whatsapp_web",
                    "last_session_id": session_id,
                    "last_message_at": timestamp,
                    "last_message_preview": str(reply or "")[:500],
                },
                increment_messages=True,
            )
        publish_event("ai_reply_sent", {
            "owner_user_id": owner_user_id,
            "session_id": session_id,
            "phone_number": phone_number,
            "message_id": message.get("id"),
        })
        _set_auto_reply_trace(owner_user_id, session_id, step="ai_call", status="received")
        _set_auto_reply_trace(owner_user_id, session_id, step="sent", status="sent")
        _set_auto_reply_trace(owner_user_id, session_id, step="4_outbound_send", status="sent")
        return {"sent": True, "reply": reply}
    except (CapabilityHubError, AIAgentProviderError, WhatsAppSendRateLimitError, LookupError, ValueError, Exception) as error:
        reason = str(error).strip() or "Unknown AI or send error"
        _set_auto_reply_trace(
            owner_user_id,
            session_id,
            incoming_timestamp=message_timestamp.isoformat() if "message_timestamp" in locals() else None,
            phone_number=phone_number,
            step="sent" if send_started else "ai_call",
            status="error",
            reason=reason,
        )
        event_type = (
            "send_failed"
            if send_started or isinstance(
                error,
                (LookupError, WhatsAppSendRateLimitError),
            )
            else "ai_error"
        )
        _set_auto_reply_trace(
            owner_user_id,
            session_id,
            step="error",
            status="failed",
            reason=reason,
        )
        log_error(
            ErrorCode.INTERNAL_ERR,
            "backend.services.whatsapp_web",
            f"{event_type}: {reason}",
        )
        _publish_ai_status(
            event_type,
            owner_user_id,
            session_id,
            phone_number,
            reason,
        )
        return {"sent": False, "reason": reason}


def _run_scheduled_ai_auto_reply(
    owner_user_id: int,
    session_id: str,
    phone_number: str,
) -> None:
    try:
        _flush_ai_auto_reply(owner_user_id, session_id, phone_number)
    except Exception as error:
        reason = str(error).strip() or "Scheduled AI reply failed unexpectedly"
        _set_auto_reply_trace(
            owner_user_id,
            session_id,
            step="error",
            status="failed",
            reason=reason,
        )
        log_error(
            ErrorCode.INTERNAL_ERR,
            "backend.services.whatsapp_web",
            f"Scheduled AI reply failed: {reason}",
        )
        _publish_ai_status(
            "ai_error",
            owner_user_id,
            session_id,
            phone_number,
            reason,
        )


def _schedule_ai_auto_reply(
    owner_user_id: int,
    session_id: str,
    phone_number: str,
    text: str,
) -> None:
    if owner_user_id is None:
        return
    key = (owner_user_id, session_id, phone_number)
    messages = _AI_DEBOUNCE_MESSAGES.setdefault(key, [])
    cleaned = str(text).strip()
    if cleaned:
        messages.append(cleaned)
    existing = _AI_DEBOUNCE_TIMERS.get(key)
    if existing is not None:
        existing.cancel()
    session_record = get_session(session_id, owner_user_id)
    try:
        debounce_seconds = int((session_record or {}).get("debounce_seconds", 2))
    except (TypeError, ValueError):
        debounce_seconds = 2
    debounce_seconds = max(0, min(debounce_seconds, 10))
    if debounce_seconds == 0:
        _run_scheduled_ai_auto_reply(owner_user_id, session_id, phone_number)
        return
    timer = threading.Timer(
        float(debounce_seconds),
        _run_scheduled_ai_auto_reply,
        args=(owner_user_id, session_id, phone_number),
    )
    timer.daemon = True
    timer.start()
    _AI_DEBOUNCE_TIMERS[key] = timer


def _validate_session_id(session_id: str) -> str:
    if not _SESSION_ID_PATTERN.fullmatch(session_id):
        raise ValueError("Session ID must contain 2 to 40 letters, numbers, underscores, or hyphens.")
    return session_id


def _timestamp(value: int | None) -> datetime:
    if value is None:
        return datetime.now(timezone.utc).replace(tzinfo=None)
    try:
        return datetime.fromtimestamp(value, timezone.utc).replace(tzinfo=None)
    except (OverflowError, OSError, ValueError):
        raise ValueError("WhatsApp Web message timestamp is invalid.") from None


def _interactive_reply_text(payload: dict[str, Any]) -> str:
    candidates = [
        payload.get("button_reply"),
        payload.get("list_reply"),
        payload.get("interactive_reply"),
        payload.get("interactive"),
    ]
    for candidate in candidates:
        if isinstance(candidate, str) and candidate.strip():
            return candidate.strip()
        if not isinstance(candidate, dict):
            continue
        nested_candidates = [
            candidate.get("button_reply"),
            candidate.get("list_reply"),
            candidate,
        ]
        for nested in nested_candidates:
            if not isinstance(nested, dict):
                continue
            for field in ("title", "text", "description"):
                value = nested.get(field)
                if isinstance(value, str) and value.strip():
                    return value.strip()
    return ""


def _ensure_send_allowed() -> None:
    config.reload_config()
    if (
        config.is_emergency_stopped()
        or get_system_state("emergency_stop", "false") == "true"
    ):
        raise EmergencyStopError(
            "WhatsApp Web sending is blocked while emergency stop is active."
        )


def _ensure_session_send_allowed(
    session_id: str,
    owner_user_id: int | None = None,
) -> None:
    _ensure_send_allowed()
    sent_count = count_recent_outbound_messages(
        session_id,
        minutes=60,
        owner_user_id=owner_user_id,
    )
    if sent_count >= config.WA_MAX_SENDS_PER_HOUR:
        raise WhatsAppSendRateLimitError(
            f"Session {session_id} has reached its hourly send limit "
            f"({config.WA_MAX_SENDS_PER_HOUR} messages). Try again later."
        )


def _assert_session_owner(
    session_id: str,
    owner_user_id: int | None,
    *,
    allow_unowned: bool = False,
) -> None:
    if owner_user_id is None:
        return
    session = get_session(session_id, owner_user_id)
    if session is not None:
        return
    if allow_unowned:
        unscoped_session = get_session(session_id)
        if (
            unscoped_session is None or unscoped_session.get("owner_user_id") is None
        ):
            return
    raise LookupError("WhatsApp session was not found.")


def session_is_owned(session_id: str, owner_user_id: int) -> bool:
    session = get_session(session_id, owner_user_id)
    return bool(
        session
        and session.get("owner_user_id") is not None
        and int(session["owner_user_id"]) == owner_user_id
    )


def process_webhook(payload: dict[str, Any]) -> dict[str, Any]:
    event_type = payload.get("event_type")
    session_id = _validate_session_id(str(payload.get("session_id") or ""))
    if event_type == "session_status":
        status = str(payload.get("status") or "").strip().upper()
        if not status:
            raise ValueError("WhatsApp Web session status is required.")
        session = upsert_session(
            session_id,
            status,
            phone_number=payload.get("phone_number"),
            last_error=payload.get("last_error"),
        )
        publish_event("session_status", session)
        record_inbound_traffic("whatsapp_web", "session_status", session_id)
        return {"received": True, "session": session}
    if event_type == "manual_reply":
        return {"received": True, "ai_paused": False, "ignored": "manual_reply is not an AI control"}
    if event_type != "inbound_message":
        raise ValueError("WhatsApp Web webhook event type is invalid.")

    session_record = get_session(session_id)
    owner_user_id = (
        int(session_record["owner_user_id"])
        if session_record and session_record.get("owner_user_id") is not None
        else None
    )
    if payload.get("from_me") is True:
        if owner_user_id is None:
            return {"received": True, "inserted": False, "ignored": "fromMe"}
        own_number = normalize_whatsapp_phone(str(session_record.get("phone_number") or ""))
        conversation_number = normalize_whatsapp_phone(str(payload.get("conversation_id") or ""))
        payload_number = normalize_whatsapp_phone(str(payload.get("phone_number") or ""))
        admin_number = normalize_whatsapp_phone(str(session_record.get("admin_phone") or ""))
        admin_number = admin_number or own_number
        is_own_self_message = bool(
            own_number
            and (
                own_number == conversation_number
                or own_number == payload_number
                or admin_number == conversation_number
                or admin_number == payload_number
            )
        )
        if not is_own_self_message:
            return {"received": True, "inserted": False, "ignored": "fromMe external"}
        command = str(payload.get("text") or "").strip().lower()
        if command not in {"pause", "resume", "on", "status"}:
            return {"received": True, "inserted": False, "ignored": "fromMe"}
        if command == "pause":
            pause_ai_for_session(owner_user_id, session_id)
            paused = True
            confirmation = "Auto-reply paused."
        elif command in {"resume", "on"}:
            resume_ai_for_session(owner_user_id, session_id)
            paused = False
            confirmation = "Auto-reply resumed."
        else:
            paused = not bool((get_session(session_id, owner_user_id) or {}).get("auto_reply_enabled", True))
            confirmation = f"Auto-reply {'OFF' if paused else 'ON'} - {session_record.get('display_name') or session_id}"
        try:
            execute_external_call(
                "whatsapp_web",
                "send_admin_command_confirmation",
                lambda: send_bridge_message(session_id, admin_number or own_number, confirmation),
                account_or_session=session_id,
            )
        except Exception as error:
            log_error(ErrorCode.META_API_ERR, "backend.services.whatsapp_web", f"Admin command confirmation send failed: {error}")
        return {
            "received": True,
            "inserted": False,
            "ai_paused": paused,
            "ignored": "admin-self-message command",
        }
    phone_number = str(payload.get("phone_number") or "").strip()
    conversation_id = str(payload.get("conversation_id") or "").strip()
    if (
        conversation_id.endswith("@g.us")
        or conversation_id == "status@broadcast"
    ):
        return {"received": True, "inserted": False, "ignored": "unsupported conversation"}
    normalized_sender = normalize_whatsapp_phone(phone_number)
    normalized_conversation = normalize_whatsapp_phone(conversation_id)
    if owner_user_id is not None:
        admin_number = normalize_whatsapp_phone(str(session_record.get("admin_phone") or ""))
        own_number = normalize_whatsapp_phone(str(session_record.get("phone_number") or ""))
        command = str(payload.get("text") or "").strip().lower()
        is_admin_sender = bool(admin_number) and normalized_sender == admin_number
        is_self_chat = bool(own_number) and (
            normalized_sender == own_number
            or normalized_conversation == own_number
        )
        if command in {"pause", "resume", "on", "status"} and (is_admin_sender or is_self_chat):
            if command == "pause":
                pause_ai_for_session(owner_user_id, session_id)
                paused = True
                confirmation = "Auto-reply paused."
            elif command in {"resume", "on"}:
                resume_ai_for_session(owner_user_id, session_id)
                paused = False
                confirmation = "Auto-reply resumed."
            else:
                paused = not bool((get_session(session_id, owner_user_id) or {}).get("auto_reply_enabled", True))
                confirmation = f"Auto-reply {'OFF' if paused else 'ON'} - {session_record.get('display_name') or session_id}"
            try:
                execute_external_call(
                    "whatsapp_web",
                    "send_admin_command_confirmation",
                    lambda: send_bridge_message(session_id, normalized_sender or normalized_conversation, confirmation),
                    account_or_session=session_id,
                )
            except Exception as error:
                log_error(ErrorCode.META_API_ERR, "backend.services.whatsapp_web", f"Admin command confirmation send failed: {error}")
            return {"received": True, "inserted": False, "ai_paused": paused, "ignored": "admin command"}
        if command in {"pause", "resume", "on", "status"}:
            return {"received": True, "inserted": False, "ignored": "control command from non-admin"}
    text = str(payload.get("text") or "").strip() or _interactive_reply_text(payload)
    message_type = str(payload.get("message_type") or "text").strip().lower()
    if message_type not in {"text", "image", "video", "audio", "document"}:
        raise ValueError("WhatsApp Web message type is invalid.")
    if not text and message_type == "text":
        raise ValueError("WhatsApp Web inbound message is missing valid conversation data.")
    if (
        not phone_number
        or not _PHONE_NUMBER_PATTERN.fullmatch(phone_number)
        or not conversation_id
    ):
        raise ValueError("WhatsApp Web inbound message is missing valid conversation data.")
    phone_number = normalize_whatsapp_phone(phone_number)
    if not phone_number:
        raise ValueError("WhatsApp Web inbound message is missing valid conversation data.")
    session_record = get_session(session_id)
    owner_user_id = (
        int(session_record["owner_user_id"])
        if session_record and session_record.get("owner_user_id") is not None
        else None
    )
    record_inbound_traffic("whatsapp_web", "inbound_message", session_id)

    message_timestamp = _timestamp(payload.get("timestamp"))
    if owner_user_id is not None:
        _set_auto_reply_trace(
            owner_user_id,
            session_id,
            incoming_timestamp=message_timestamp.isoformat(),
            step="received",
            status="received",
        )
    extracted_fields = {
        "extracted_product": payload.get("extracted_product"),
        "extracted_intent": payload.get("extracted_intent"),
        "extracted_tone": payload.get("extracted_tone"),
        "anomaly_flag": bool(payload.get("anomaly_flag", False)),
        "anomaly_reason": payload.get("anomaly_reason"),
    }
    message, inserted = insert_message({
        **({"owner_user_id": owner_user_id} if owner_user_id is not None else {}),
        "channel_type": "whatsapp_web",
        "session_id": session_id,
        "phone_number": phone_number,
        "conversation_id": conversation_id,
        "external_message_id": payload.get("message_id"),
        "direction": "INBOUND",
        "text": text,
        "message_type": message_type,
        "media_filename": payload.get("media_filename"),
        "media_mime": payload.get("media_mime"),
        **extracted_fields,
        "message_timestamp": message_timestamp,
    })
    if inserted:
        profile_fields = {
            "last_channel_type": "whatsapp_web",
            "last_session_id": session_id,
            "last_message_at": message_timestamp,
            "last_message_preview": text[:500],
            "last_product": extracted_fields["extracted_product"],
            "last_intent": extracted_fields["extracted_intent"],
            "last_tone": extracted_fields["extracted_tone"],
            "anomaly_flag": extracted_fields["anomaly_flag"],
            "anomaly_reason": extracted_fields["anomaly_reason"],
        }
        if payload.get("push_name"):
            profile_fields["display_name"] = str(payload["push_name"]).strip()[:255]
        if payload.get("avatar_url"):
            profile_fields["avatar_url"] = str(payload["avatar_url"]).strip()[:1024]
        if payload.get("extracted_name"):
            profile_fields["extracted_name"] = payload["extracted_name"]
        upsert_customer_profile(
            session_id,
            phone_number,
            profile_fields,
            increment_messages=True,
        )
        publish_event("inbound_message", {
            "session_id": session_id,
            "phone_number": phone_number,
            "message_id": message.get("id"),
            "external_message_id": payload.get("message_id"),
            "message_type": message_type,
            "text": text,
        })
        if (
            owner_user_id is not None
            and not ai_is_paused(owner_user_id, session_id, phone_number)
        ):
            _set_auto_reply_trace(
                owner_user_id,
                session_id,
                incoming_timestamp=message_timestamp.isoformat(),
                step="gate_check",
                status="passed",
            )
            _schedule_ai_auto_reply(
                owner_user_id,
                session_id,
                phone_number,
                text,
            )
        elif owner_user_id is not None:
            reason = "AI paused for session/thread"
            session_record = get_session(session_id, owner_user_id)
            if session_record is not None and session_record.get("auto_reply_enabled") is False:
                reason = "Session auto-reply is OFF"
            _set_auto_reply_trace(
                owner_user_id,
                session_id,
                incoming_timestamp=message_timestamp.isoformat(),
                step="gate_check",
                status="skipped",
                reason=reason,
            )
    return {"received": True, "inserted": inserted, "message_id": message.get("id")}


def analyze_customer(
    session_id: str,
    phone_number: str,
    owner_user_id: int | None = None,
) -> dict[str, Any]:
    session_id = _validate_session_id(session_id)
    _assert_session_owner(session_id, owner_user_id)
    phone_number = str(phone_number).strip().lstrip("+")
    if not _PHONE_NUMBER_PATTERN.fullmatch(phone_number):
        raise ValueError("Phone number must contain 6 to 20 digits.")
    message = get_latest_inbound_message(session_id, phone_number, owner_user_id)
    if message is None:
        raise LookupError("Latest inbound message was not found.")
    draft = analyze_inbound_message(
        phone_number,
        session_id,
        int(message["id"]),
        channel_type=str(message.get("channel_type") or "whatsapp_web"),
    )
    if draft is None:
        return {"analyzed": False, "draft": None, "message_id": int(message["id"])}
    return {"analyzed": True, "draft": draft, "message_id": int(message["id"])}


def list_sessions_with_bridge(
    owner_user_id: int | None = None,
) -> list[dict[str, Any]]:
    bridge_sessions = list_bridge_sessions()
    stored_sessions = {
        str(session["session_id"]): session
        for session in (
            list_sessions()
            if owner_user_id is None
            else list_sessions(owner_user_id)
        )
    }
    for session in bridge_sessions:
        session_id = _validate_session_id(str(session.get("session_id") or ""))
        stored = stored_sessions.get(session_id)
        if stored is None:
            continue
        upsert_session(
            session_id,
            str(session.get("status") or "UNKNOWN"),
            phone_number=session.get("phone_number"),
            last_error=session.get("last_error"),
        )
        stored_sessions[session_id] = {
            **stored,
            **session,
            "display_name": stored_sessions.get(session_id, {}).get("display_name"),
        }
    rows = sorted(stored_sessions.values(), key=lambda session: str(session["session_id"]))
    if owner_user_id is None:
        return rows
    return [
        {
            **session,
            "auto_reply_enabled": bool(session.get("auto_reply_enabled", True)),
            "ai_paused": ai_is_paused(
                owner_user_id,
                str(session["session_id"]),
                "",
            ),
        }
        for session in rows
    ]


def start_session(
    session_id: str,
    owner_user_id: int | None = None,
) -> dict[str, Any]:
    session_id = _validate_session_id(session_id)
    _assert_session_owner(session_id, owner_user_id, allow_unowned=True)
    result = start_bridge_session(session_id)
    upsert_session(
        session_id,
        str(result.get("status") or "CONNECTING"),
        phone_number=result.get("phone_number"),
        last_error=result.get("last_error"),
        owner_user_id=owner_user_id,
    )
    return result


def session_status(
    session_id: str,
    owner_user_id: int | None = None,
) -> dict[str, Any]:
    session_id = _validate_session_id(session_id)
    _assert_session_owner(session_id, owner_user_id)
    result = get_bridge_session_status(session_id)
    upsert_session(
        session_id,
        str(result.get("status") or "UNKNOWN"),
        phone_number=result.get("phone_number"),
        last_error=result.get("last_error"),
        owner_user_id=owner_user_id,
    )
    session = get_session(session_id, owner_user_id)
    return {
        **result,
        **(session or {}),
        "auto_reply_enabled": bool((session or {}).get("auto_reply_enabled", True)),
        "ai_paused": ai_is_paused(owner_user_id, session_id, "") if owner_user_id is not None else False,
    }


def logout_session(
    session_id: str,
    owner_user_id: int | None = None,
) -> dict[str, Any]:
    session_id = _validate_session_id(session_id)
    _assert_session_owner(session_id, owner_user_id)
    result = logout_bridge_session(session_id)
    upsert_session(
        session_id,
        str(result.get("status") or "LOGGED_OUT"),
        phone_number=result.get("phone_number"),
        last_error=result.get("last_error"),
        owner_user_id=owner_user_id,
    )
    return result


def rename_session(
    session_id: str,
    display_name: str | None,
    owner_user_id: int | None = None,
    admin_phone: str | None = None,
    auto_reply_enabled: bool | None = None,
    ai_system_prompt: str | None = None,
    debounce_seconds: int | None = None,
) -> dict[str, Any]:
    session_id = _validate_session_id(session_id)
    _assert_session_owner(session_id, owner_user_id)
    cleaned_name = display_name.strip() if display_name else None
    if cleaned_name is not None and len(cleaned_name) > 100:
        raise ValueError("Display name must be 100 characters or fewer.")
    cleaned_admin = normalize_whatsapp_phone(admin_phone) if admin_phone else None
    if admin_phone and not cleaned_admin:
        raise ValueError("Admin phone must contain a valid international or local number.")
    if (
        cleaned_admin is None
        and auto_reply_enabled is None
        and ai_system_prompt is None
        and debounce_seconds is None
    ):
        session = (
            update_session_display_name(session_id, cleaned_name)
            if owner_user_id is None
            else update_session_display_name(session_id, cleaned_name, owner_user_id)
        )
    else:
        session = update_session_settings(
            session_id,
            display_name=cleaned_name,
            admin_phone=cleaned_admin,
            auto_reply_enabled=auto_reply_enabled,
            ai_system_prompt=ai_system_prompt,
            debounce_seconds=debounce_seconds,
            owner_user_id=owner_user_id,
        )
    if session is None:
        raise LookupError("WhatsApp session was not found.")
    publish_event("session_status", session)
    return session


def delete_session(
    session_id: str,
    owner_user_id: int,
    *,
    delete_messages: bool = False,
) -> dict[str, Any]:
    session_id = _validate_session_id(session_id)
    _assert_session_owner(session_id, owner_user_id)
    bridge_disconnected = False
    try:
        logout_bridge_session(session_id)
        bridge_disconnected = True
    except Exception:
        log_error(
            ErrorCode.META_API_ERR,
            "backend.services.whatsapp_web",
            f"Best-effort bridge logout failed for session {session_id}.",
        )

    deleted = delete_session_record(
        session_id,
        owner_user_id,
        delete_messages=delete_messages,
    )
    if deleted is None:
        raise LookupError("WhatsApp session was not found.")
    return {
        "deleted": True,
        "session_id": session_id,
        **deleted,
        "bridge_disconnected": bridge_disconnected,
    }


def customers(
    session_id: str | None = None,
    *,
    limit: int = 200,
    owner_user_id: int | None = None,
) -> list[dict[str, Any]]:
    if session_id is not None:
        session_id = _validate_session_id(session_id)
        _assert_session_owner(session_id, owner_user_id)
    profiles = list_customer_profiles(
        session_id,
        limit=limit,
        owner_user_id=owner_user_id,
    )
    return [
        {
            **profile,
            "ai_paused": bool(profile.get("ai_paused", False))
            or bool(ai_is_paused(owner_user_id, session_id, str(profile.get("phone_number") or ""))),
        }
        for profile in profiles
    ]


def customer_thread(
    session_id: str,
    phone_number: str,
    owner_user_id: int | None = None,
) -> dict[str, Any]:
    session_id = _validate_session_id(session_id)
    _assert_session_owner(session_id, owner_user_id)
    profile = get_customer_profile(session_id, phone_number, owner_user_id)
    if profile is None:
        raise LookupError("Customer was not found.")
    ai_paused = (
        ai_is_paused(owner_user_id, session_id, phone_number)
        if owner_user_id is not None
        else False
    )
    return {
        "customer": {**profile, "ai_paused": ai_paused},
        "messages": list_customer_messages(
            session_id,
            phone_number,
            owner_user_id=owner_user_id,
        ),
        "drafts": list_customer_drafts(
            session_id,
            phone_number,
            owner_user_id=owner_user_id,
        ),
    }


def update_customer(
    session_id: str,
    phone_number: str,
    fields: dict[str, Any],
    owner_user_id: int | None = None,
) -> dict[str, Any] | None:
    session_id = _validate_session_id(session_id)
    _assert_session_owner(session_id, owner_user_id)
    phone_number = str(phone_number).strip().lstrip("+")
    if not _PHONE_NUMBER_PATTERN.fullmatch(phone_number):
        raise ValueError("Phone number must contain 6 to 20 digits.")
    return update_customer_profile_manual(
        session_id,
        phone_number,
        fields,
        owner_user_id,
    )


def delete_customer(
    session_id: str,
    phone_number: str,
    owner_user_id: int | None = None,
) -> bool:
    session_id = _validate_session_id(session_id)
    _assert_session_owner(session_id, owner_user_id)
    phone_number = str(phone_number).strip().lstrip("+")
    if not _PHONE_NUMBER_PATTERN.fullmatch(phone_number):
        raise ValueError("Phone number must contain 7 to 15 digits.")
    deleted, orphan_filenames = delete_customer_thread_with_media(
        session_id,
        phone_number,
        owner_user_id,
    )
    _cleanup_orphan_media(orphan_filenames)
    return deleted


def delete_message(
    session_id: str,
    message_id: int,
    owner_user_id: int | None = None,
) -> bool:
    _assert_session_owner(_validate_session_id(session_id), owner_user_id)
    deleted, orphan_filenames = delete_message_with_media(
        _validate_session_id(session_id),
        message_id,
        owner_user_id,
    )
    _cleanup_orphan_media(orphan_filenames)
    return deleted


def _cleanup_orphan_media(filenames: list[str]) -> None:
    media_directory = (
        Path(__file__).resolve().parents[2]
        / "whatsapp_web_bridge"
        / "media"
    ).resolve()
    for filename in set(filenames):
        if (
            Path(filename).name != filename
            or not _MEDIA_FILENAME_PATTERN.fullmatch(filename)
        ):
            log_error(
                ErrorCode.CONFIG_ERR,
                "backend.whatsapp_web",
                "Refused to delete an invalid media filename.",
            )
            continue
        candidate = media_directory / filename
        resolved = candidate.resolve()
        if candidate.is_symlink() or resolved.parent != media_directory:
            log_error(
                ErrorCode.CONFIG_ERR,
                "backend.whatsapp_web",
                "Refused to delete a media path outside the bridge media directory.",
            )
            continue
        if media_filename_is_referenced(filename):
            continue
        try:
            resolved.unlink()
        except FileNotFoundError:
            continue
        except OSError:
            log_error(
                ErrorCode.INTERNAL_ERR,
                "backend.whatsapp_web",
                "Unable to remove an orphaned WhatsApp media file.",
            )


def list_saved_replies(owner_user_id: int) -> list[dict[str, Any]]:
    return list_quick_replies(owner_user_id)


def save_quick_reply(owner_user_id: int, title: str, body: str) -> dict[str, Any]:
    cleaned_title = str(title or "").strip()
    cleaned_body = str(body or "").strip()
    if not cleaned_title or not cleaned_body:
        raise ValueError("Quick-reply title and body are required.")
    if len(cleaned_title) > 100 or len(cleaned_body) > 2000:
        raise ValueError("Quick-reply title or body is too long.")
    return create_quick_reply(owner_user_id, cleaned_title, cleaned_body)


def update_saved_reply(
    owner_user_id: int,
    reply_id: int,
    title: str,
    body: str,
) -> dict[str, Any]:
    cleaned_title = str(title or "").strip()
    cleaned_body = str(body or "").strip()
    if not cleaned_title or not cleaned_body:
        raise ValueError("Quick-reply title and body are required.")
    if len(cleaned_title) > 100 or len(cleaned_body) > 2000:
        raise ValueError("Quick-reply title or body is too long.")
    updated = update_quick_reply(owner_user_id, reply_id, cleaned_title, cleaned_body)
    if updated is None:
        raise LookupError("Quick reply was not found.")
    return updated


def remove_quick_reply(owner_user_id: int, reply_id: int) -> dict[str, bool]:
    return {"deleted": delete_quick_reply(owner_user_id, reply_id)}


def ai_socket_status(owner_user_id: int) -> dict[str, Any]:
    try:
        runtime = resolve_provider_runtime(owner_user_id, "ai_chat")
        return {
            "configured": True,
            "connected": True,
            "provider": runtime.get("name") or runtime.get("preset") or "AI",
            "preset": runtime.get("preset"),
            "slug": runtime.get("slug"),
        }
    except CapabilityHubError as error:
        return {
            "configured": False,
            "connected": False,
            "provider": None,
            "preset": None,
            "slug": None,
            "reason": str(error),
        }


def normalize_bulk_phone_list(values: list[str]) -> list[str]:
    normalized: list[str] = []
    seen: set[str] = set()
    for raw in values:
        phone = normalize_whatsapp_phone(str(raw or ""))
        if phone and phone not in seen:
            seen.add(phone)
            normalized.append(phone)
    return normalized


def create_bulk_send(
    owner_user_id: int,
    session_id: str,
    recipients: list[str],
    text: str | None,
    delay_min: int = 12,
    delay_max: int = 25,
) -> dict[str, Any]:
    _assert_session_owner(session_id, owner_user_id)
    delay_min = max(5, int(delay_min))
    delay_max = max(delay_min, int(delay_max))
    phones = normalize_bulk_phone_list(recipients)
    if not phones:
        raise ValueError("At least one valid phone number is required.")
    cleaned_text = str(text or "").strip()
    if not cleaned_text:
        raise ValueError("Bulk message text is required.")
    recipient_rows = [{"phone_number": phone, "name": "", "status": "Pending", "reason": None} for phone in phones]
    job_id = uuid.uuid4().hex
    job = create_bulk_job(
        job_id,
        owner_user_id,
        session_id,
        cleaned_text,
        None,
        None,
        delay_min,
        delay_max,
        recipient_rows,
    )
    update_bulk_job(job_id, owner_user_id, status="RUNNING")

    def worker() -> None:
        job_state = get_bulk_job(job_id, owner_user_id)
        if not job_state:
            return
        rows = job_state.get("recipients") or []
        for index, row in enumerate(rows):
            latest = get_bulk_job(job_id, owner_user_id)
            if latest and (latest.get("cancel_requested") or latest.get("status") == "CANCELLED"):
                break
            phone = str(row.get("phone_number") or "")
            personalized = cleaned_text.replace("{name}", str(row.get("name") or "").strip())
            try:
                send_message({
                    "session_id": session_id,
                    "phone_number": phone,
                    "text": personalized,
                }, owner_user_id)
                row["status"] = "Sent"
                row["reason"] = None
            except Exception as error:
                row["status"] = "Failed"
                row["reason"] = str(error).strip() or "Bulk send failed"
            update_bulk_job(job_id, owner_user_id, recipients=rows)
            if index < len(rows) - 1:
                threading.Event().wait(random.randint(delay_min, delay_max))
        latest = get_bulk_job(job_id, owner_user_id)
        if latest and latest.get("cancel_requested"):
            update_bulk_job(job_id, owner_user_id, status="CANCELLED")
        else:
            update_bulk_job(job_id, owner_user_id, status="COMPLETED")

    threading.Thread(target=worker, daemon=True, name=f"wa-bulk-{job_id[:8]}").start()
    return get_bulk_job(job_id, owner_user_id) or {}


def get_bulk_send(owner_user_id: int, job_id: str) -> dict[str, Any] | None:
    return get_bulk_job(job_id, owner_user_id)


def cancel_bulk_send(owner_user_id: int, job_id: str) -> dict[str, Any]:
    job = get_bulk_job(job_id, owner_user_id)
    if job is None:
        raise LookupError("Bulk send job was not found.")
    return update_bulk_job(job_id, owner_user_id, status="CANCELLED", cancel_requested=True) or job


def send_message(
    values: dict[str, Any],
    owner_user_id: int | None = None,
) -> dict[str, Any]:
    session_id = _validate_session_id(str(values["session_id"]))
    _assert_session_owner(session_id, owner_user_id)
    phone_number = normalize_whatsapp_phone(str(values["phone_number"]))
    if not _PHONE_NUMBER_PATTERN.fullmatch(phone_number):
        raise ValueError("Phone number must contain 7 to 15 digits.")
    text = str(values["text"]).strip()
    _ensure_session_send_allowed(session_id, owner_user_id)
    result = execute_external_call(
        "whatsapp_web",
        "send_message",
        lambda: send_bridge_message(session_id, phone_number, text),
        account_or_session=session_id,
    )
    message_timestamp = datetime.now(timezone.utc).replace(tzinfo=None)
    message, inserted = insert_message({
        **({"owner_user_id": owner_user_id} if owner_user_id is not None else {}),
        "channel_type": "whatsapp_web",
        "session_id": session_id,
        "phone_number": phone_number,
        "conversation_id": f"{phone_number.lstrip('+')}@s.whatsapp.net",
        "external_message_id": result.get("message_id"),
        "direction": "OUTBOUND",
        "text": text,
        "message_type": "text",
        "message_timestamp": message_timestamp,
    })
    if inserted:
        upsert_customer_profile(
            session_id,
            phone_number,
            {
                "last_channel_type": "whatsapp_web",
                "last_session_id": session_id,
                "last_message_at": message_timestamp,
                "last_message_preview": str(text or "")[:500],
            },
            increment_messages=True,
        )
    return {"status": "sent", "message_id": result.get("message_id"), "stored": bool(message)}


def send_media_message(
    session_id: str,
    phone_number: str,
    media_type: str,
    media_bytes: bytes,
    mime_type: str,
    caption: str | None = None,
    owner_user_id: int | None = None,
) -> dict[str, Any]:
    session_id = _validate_session_id(session_id)
    _assert_session_owner(session_id, owner_user_id)
    phone_number = normalize_whatsapp_phone(phone_number)
    if not _PHONE_NUMBER_PATTERN.fullmatch(phone_number):
        raise ValueError("Phone number must contain 7 to 15 digits.")
    if media_type not in {"image", "video", "audio", "document"}:
        raise ValueError("Media type must be image, video, audio, or document.")
    mime_matches = (
        mime_type.startswith("application/")
        if media_type == "document"
        else mime_type.startswith(f"{media_type}/")
    )
    if not mime_matches:
        raise ValueError("Media MIME type does not match media type.")
    if not media_bytes:
        raise ValueError("Media file must not be empty.")
    _ensure_session_send_allowed(session_id, owner_user_id)
    result = execute_external_call(
        "whatsapp_web",
        "send_media",
        lambda: send_bridge_message(
            session_id,
            phone_number,
            caption or "",
            media_type=media_type,
            media_base64=base64.b64encode(media_bytes).decode("ascii"),
            mime_type=mime_type,
            caption=caption or "",
        ),
        account_or_session=session_id,
    )
    message_timestamp = datetime.now(timezone.utc).replace(tzinfo=None)
    text = (caption or "").strip()
    message, inserted = insert_message({
        **({"owner_user_id": owner_user_id} if owner_user_id is not None else {}),
        "channel_type": "whatsapp_web",
        "session_id": session_id,
        "phone_number": phone_number,
        "conversation_id": f"{phone_number}@s.whatsapp.net",
        "external_message_id": result.get("message_id"),
        "direction": "OUTBOUND",
        "text": text,
        "message_type": media_type,
        "media_filename": result.get("media_filename"),
        "media_mime": mime_type,
        "message_timestamp": message_timestamp,
    })
    if inserted:
        upsert_customer_profile(
            session_id,
            phone_number,
            {
                "last_channel_type": "whatsapp_web",
                "last_session_id": session_id,
                "last_message_at": message_timestamp,
                "last_message_preview": str(caption or text or "")[:500],
            },
            increment_messages=True,
        )
    return {
        "status": "sent",
        "message_id": result.get("message_id"),
        "stored": bool(message),
    }


def media(
    filename: str,
    owner_user_id: int | None = None,
    session_id: str | None = None,
) -> tuple[bytes, str]:
    if (
        not isinstance(filename, str)
        or Path(filename).name != filename
        or not _MEDIA_FILENAME_PATTERN.fullmatch(filename)
    ):
        raise ValueError("WhatsApp media was not found.")
    if owner_user_id is not None:
        media_owner = get_media_owner(filename)
        if media_owner is None or int(media_owner) != owner_user_id:
            raise ValueError("WhatsApp media was not found.")
    if session_id is not None:
        session_id = _validate_session_id(session_id)
        _assert_session_owner(session_id, owner_user_id)
        if owner_user_id is None:
            raise ValueError("WhatsApp media was not found.")
        record = get_media_record(filename, owner_user_id, session_id)
        if record is None:
            raise ValueError("WhatsApp media was not found.")
    return fetch_bridge_media(filename)


def approve_draft(
    draft_id: int,
    session_id: str,
    edited_text: str | None = None,
    owner_user_id: int | None = None,
) -> dict[str, Any]:
    session_id = _validate_session_id(session_id)
    _assert_session_owner(session_id, owner_user_id)
    draft = get_reply_draft(draft_id, session_id, owner_user_id)
    if draft is None:
        raise LookupError("Reply draft was not found.")
    if draft.get("status") not in {"PENDING_APPROVAL", "EDITED"}:
        raise ValueError("Reply draft is no longer awaiting approval.")

    text = edited_text if edited_text is not None else (
        draft.get("edited_draft") or draft["original_draft"]
    )
    _ensure_session_send_allowed(session_id, owner_user_id)
    if edited_text is not None:
        update_reply_draft(
            draft_id,
            session_id,
            status="EDITED",
            edited_draft=edited_text,
            owner_user_id=owner_user_id,
        )

    phone_number = str(draft["phone_number"])
    result = execute_external_call(
        "whatsapp_web",
        "send_draft",
        lambda: send_bridge_message(session_id, phone_number, text),
        account_or_session=session_id,
    )
    message_timestamp = datetime.now(timezone.utc).replace(tzinfo=None)
    trigger_message_id = draft.get("trigger_message_id")
    message, inserted = insert_message({
        **({"owner_user_id": owner_user_id} if owner_user_id is not None else {}),
        "channel_type": str(draft.get("channel_type") or "whatsapp_web"),
        "session_id": session_id,
        "phone_number": phone_number,
        "conversation_id": f"{phone_number.lstrip('+')}@s.whatsapp.net",
        "external_message_id": result.get("message_id"),
        "direction": "OUTBOUND",
        "text": text,
        "message_timestamp": message_timestamp,
    })
    if inserted:
        upsert_customer_profile(
            session_id,
            phone_number,
            {
                "last_channel_type": str(draft.get("channel_type") or "whatsapp_web"),
                "last_session_id": session_id,
                "last_message_at": message_timestamp,
                "last_message_preview": str(text or "")[:500],
            },
            increment_messages=True,
        )
    updated = update_reply_draft(
        draft_id,
        session_id,
        status="APPROVED_SENT",
        edited_draft=edited_text,
        final_sent=text,
        owner_user_id=owner_user_id,
    )
    return {
        "draft": updated,
        "message_id": message.get("id"),
        "external_message_id": result.get("message_id"),
        "trigger_message_id": trigger_message_id,
    }


def discard_draft(
    draft_id: int,
    session_id: str,
    owner_user_id: int | None = None,
) -> dict[str, Any]:
    session_id = _validate_session_id(session_id)
    _assert_session_owner(session_id, owner_user_id)
    draft = get_reply_draft(draft_id, session_id, owner_user_id)
    if draft is None:
        raise LookupError("Reply draft was not found.")
    if draft.get("status") not in {"PENDING_APPROVAL", "EDITED"}:
        raise ValueError("Reply draft is no longer awaiting approval.")
    updated = update_reply_draft(
        draft_id,
        session_id,
        status="DISCARDED",
        owner_user_id=owner_user_id,
    )
    return {"draft": updated}
