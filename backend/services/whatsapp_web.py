"""Conversation storage and approved sending for the WhatsApp Web bridge."""

import base64
import re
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
)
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
    r"(?:jpg|jpeg|png|webp|gif|ogg|mp3|m4a|wav|aac|opus)$",
    re.IGNORECASE,
)


class WhatsAppSendRateLimitError(RuntimeError):
    """Raised when a session has reached its hourly outbound send limit."""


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
    if event_type != "inbound_message":
        raise ValueError("WhatsApp Web webhook event type is invalid.")

    phone_number = str(payload.get("phone_number") or "").strip()
    conversation_id = str(payload.get("conversation_id") or "").strip()
    text = str(payload.get("text") or "").strip() or _interactive_reply_text(payload)
    message_type = str(payload.get("message_type") or "text").strip().lower()
    if message_type not in {"text", "image", "audio"}:
        raise ValueError("WhatsApp Web message type is invalid.")
    if not text and message_type == "text":
        raise ValueError("WhatsApp Web inbound message is missing valid conversation data.")
    if (
        not phone_number
        or not _PHONE_NUMBER_PATTERN.fullmatch(phone_number)
        or not conversation_id
    ):
        raise ValueError("WhatsApp Web inbound message is missing valid conversation data.")
    phone_number = phone_number.lstrip("+")
    record_inbound_traffic("whatsapp_web", "inbound_message", session_id)

    message_timestamp = _timestamp(payload.get("timestamp"))
    extracted_fields = {
        "extracted_product": payload.get("extracted_product"),
        "extracted_intent": payload.get("extracted_intent"),
        "extracted_tone": payload.get("extracted_tone"),
        "anomaly_flag": bool(payload.get("anomaly_flag", False)),
        "anomaly_reason": payload.get("anomaly_reason"),
    }
    message, inserted = insert_message({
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
            "last_product": extracted_fields["extracted_product"],
            "last_intent": extracted_fields["extracted_intent"],
            "last_tone": extracted_fields["extracted_tone"],
            "anomaly_flag": extracted_fields["anomaly_flag"],
            "anomaly_reason": extracted_fields["anomaly_reason"],
        }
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
        if config.WA_AUTO_ANALYZE:
            try:
                draft = analyze_inbound_message(
                    phone_number,
                    session_id,
                    int(message["id"]),
                    channel_type="whatsapp_web",
                )
                if draft is not None:
                    publish_event("draft_update", {
                        "session_id": session_id,
                        "phone_number": phone_number,
                        "message_id": message.get("id"),
                        "draft_id": draft.get("id"),
                    })
            except Exception:
                pass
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
    return sorted(stored_sessions.values(), key=lambda session: str(session["session_id"]))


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
    return result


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
) -> dict[str, Any]:
    session_id = _validate_session_id(session_id)
    _assert_session_owner(session_id, owner_user_id)
    cleaned_name = display_name.strip() if display_name else None
    if cleaned_name is not None and len(cleaned_name) > 100:
        raise ValueError("Display name must be 100 characters or fewer.")
    session = (
        update_session_display_name(session_id, cleaned_name)
        if owner_user_id is None
        else update_session_display_name(session_id, cleaned_name, owner_user_id)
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
    return list_customer_profiles(
        session_id,
        limit=limit,
        owner_user_id=owner_user_id,
    )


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
    return {
        "customer": profile,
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


def send_message(
    values: dict[str, Any],
    owner_user_id: int | None = None,
) -> dict[str, Any]:
    session_id = _validate_session_id(str(values["session_id"]))
    _assert_session_owner(session_id, owner_user_id)
    phone_number = str(values["phone_number"]).strip()
    if not _PHONE_NUMBER_PATTERN.fullmatch(phone_number):
        raise ValueError("Phone number must contain 7 to 15 digits.")
    phone_number = phone_number.lstrip("+")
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
    phone_number = str(phone_number).strip()
    if not _PHONE_NUMBER_PATTERN.fullmatch(phone_number):
        raise ValueError("Phone number must contain 7 to 15 digits.")
    phone_number = phone_number.lstrip("+")
    if media_type not in {"image", "audio"}:
        raise ValueError("Media type must be image or audio.")
    if not mime_type.startswith(f"{media_type}/"):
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
        ),
        account_or_session=session_id,
    )
    message_timestamp = datetime.now(timezone.utc).replace(tzinfo=None)
    text = (caption or "").strip() or f"[{media_type.title()}]"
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
) -> tuple[bytes, str]:
    if owner_user_id is not None:
        media_owner = get_media_owner(filename)
        if media_owner is None or int(media_owner) != owner_user_id:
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
