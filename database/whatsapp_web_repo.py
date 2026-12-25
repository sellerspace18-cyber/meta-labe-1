"""MySQL repository for channel-agnostic WhatsApp Web conversations."""

from datetime import datetime, timedelta, timezone
import json
from typing import Any

from database.database import run_query, run_transaction
from database import DatabaseError
from logger import ErrorCode, log_error


_PROFILE_FIELDS = {
    "session_id", "extracted_name", "ai_paused",
    "display_name", "avatar_url", "last_message_preview", "unread_count",
    "last_channel_type",
    "last_session_id",
    "last_product",
    "last_intent",
    "last_tone",
    "anomaly_flag",
    "anomaly_reason",
    "last_message_at",
}
_MESSAGE_FIELDS = {
    "owner_user_id", "channel_type", "session_id", "phone_number", "conversation_id",
    "external_message_id", "direction", "text", "extracted_product",
    "extracted_intent", "extracted_tone", "anomaly_flag", "anomaly_reason",
    "message_timestamp", "created_at", "message_type", "media_filename",
    "media_mime",
}
_DRAFT_FIELDS = {
    "owner_user_id", "channel_type", "session_id", "phone_number", "trigger_message_id",
    "original_draft", "edited_draft", "final_sent", "status",
    "created_at", "updated_at",
}

def set_session_auto_reply_enabled(
    owner_user_id: int,
    session_id: str,
    enabled: bool,
) -> dict[str, Any] | None:
    run_query(
        """
        UPDATE wa_web_sessions
        SET auto_reply_enabled = %s, updated_at = %s
        WHERE owner_user_id = %s AND session_id = %s
        """,
        (enabled, _now(), owner_user_id, session_id),
        fetch=False,
    )
    return get_session(session_id, owner_user_id)


def set_customer_ai_paused(
    owner_user_id: int,
    session_id: str,
    phone_number: str,
    paused: bool,
) -> dict[str, Any] | None:
    run_query(
        """
        UPDATE wa_customer_profiles
        SET ai_paused = %s, updated_at = %s
        WHERE session_id = %s AND phone_number = %s
          AND EXISTS (
              SELECT 1 FROM wa_web_sessions AS sessions
              WHERE sessions.session_id = wa_customer_profiles.session_id
                AND sessions.owner_user_id = %s
          )
        """,
        (paused, _now(), session_id, phone_number, owner_user_id),
        fetch=False,
    )
    return get_customer_profile(session_id, phone_number, owner_user_id)


def is_customer_ai_paused(
    owner_user_id: int,
    session_id: str,
    phone_number: str,
) -> bool:
    rows = run_query(
        """
        SELECT profiles.ai_paused
        FROM wa_customer_profiles AS profiles
        INNER JOIN wa_web_sessions AS sessions
                ON sessions.session_id = profiles.session_id
        WHERE sessions.owner_user_id = %s
          AND profiles.session_id = %s
          AND profiles.phone_number = %s
        LIMIT 1
        """,
        (owner_user_id, session_id, phone_number),
    )
    return bool(rows and bool(rows[0].get("ai_paused")))


def set_auto_reply_trace(
    owner_user_id: int,
    session_id: str,
    *,
    phone_number: str | None = None,
    incoming_timestamp: datetime | None = None,
    step: str,
    status: str,
    reason: str | None = None,
) -> dict[str, Any]:
    run_query(
        """
        INSERT INTO wa_auto_reply_traces
            (owner_user_id, session_id, phone_number, incoming_timestamp,
             step, status, reason, updated_at)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (
            owner_user_id,
            session_id,
            phone_number,
            incoming_timestamp,
            step,
            status,
            reason,
            _now(),
        ),
        fetch=False,
    )
    return get_auto_reply_trace(owner_user_id, session_id)


def get_auto_reply_trace(
    owner_user_id: int,
    session_id: str,
) -> dict[str, Any]:
    rows = run_query(
        """
        SELECT phone_number, incoming_timestamp, step, status, reason, updated_at
        FROM wa_auto_reply_traces
        WHERE owner_user_id = %s AND session_id = %s
        ORDER BY updated_at DESC, id DESC
        LIMIT 20
        """,
        (owner_user_id, session_id),
    )
    if not rows:
        return {
            "incoming_timestamp": None,
            "step": "idle",
            "status": "idle",
            "reason": None,
            "updated_at": None,
            "steps": [],
        }
    latest = rows[0]
    return {
        "incoming_timestamp": (
            latest["incoming_timestamp"].isoformat()
            if latest.get("incoming_timestamp") is not None
            else None
        ),
        "step": latest.get("step"),
        "status": latest.get("status"),
        "reason": latest.get("reason"),
        "updated_at": (
            latest["updated_at"].isoformat()
            if latest.get("updated_at") is not None
            else None
        ),
        "steps": [
            {
                "step": row.get("step"),
                "status": row.get("status"),
                "reason": row.get("reason"),
                "updated_at": (
                    row["updated_at"].isoformat()
                    if row.get("updated_at") is not None
                    else None
                ),
            }
            for row in reversed(rows)
        ],
    }


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def upsert_session(
    session_id: str,
    status: str,
    *,
    phone_number: str | None = None,
    display_name: str | None = None,
    last_error: str | None = None,
    owner_user_id: int | None = None,
) -> dict[str, Any]:
    updated_at = _now()
    run_query(
        """
        INSERT INTO wa_web_sessions
            (session_id, owner_user_id, status, phone_number, display_name, last_error, updated_at)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        ON DUPLICATE KEY UPDATE
            owner_user_id = COALESCE(VALUES(owner_user_id), owner_user_id),
            status = VALUES(status),
            phone_number = COALESCE(VALUES(phone_number), phone_number),
            display_name = COALESCE(VALUES(display_name), display_name),
            last_error = VALUES(last_error),
            updated_at = VALUES(updated_at)
        """,
        (
            session_id,
            owner_user_id,
            status,
            phone_number,
            display_name,
            last_error,
            updated_at,
        ),
        fetch=False,
    )
    rows = run_query(
        "SELECT * FROM wa_web_sessions WHERE session_id = %s LIMIT 1",
        (session_id,),
    )
    return rows[0] if rows else {
        "session_id": session_id,
        "status": status,
        "phone_number": phone_number,
        "display_name": display_name,
        "last_error": last_error,
        "updated_at": updated_at,
    }


def list_sessions(owner_user_id: int | None = None) -> list[dict[str, Any]]:
    query = "SELECT * FROM wa_web_sessions"
    parameters: tuple[Any, ...] = ()
    if owner_user_id is not None:
        query += " WHERE owner_user_id = %s"
        parameters = (owner_user_id,)
    return run_query(query + " ORDER BY updated_at DESC, session_id ASC", parameters)


def get_session(
    session_id: str,
    owner_user_id: int | None = None,
) -> dict[str, Any] | None:
    query = "SELECT * FROM wa_web_sessions WHERE session_id = %s"
    parameters: tuple[Any, ...] = (session_id,)
    if owner_user_id is not None:
        query += " AND owner_user_id = %s"
        parameters += (owner_user_id,)
    rows = run_query(query + " LIMIT 1", parameters)
    return rows[0] if rows else None


def update_session_display_name(
    session_id: str,
    display_name: str | None,
    owner_user_id: int | None = None,
) -> dict[str, Any] | None:
    where = "session_id = %s"
    parameters: tuple[Any, ...] = (display_name, _now(), session_id)
    if owner_user_id is not None:
        where += " AND owner_user_id = %s"
        parameters += (owner_user_id,)
    run_query(
        """
        UPDATE wa_web_sessions
        SET display_name = %s, updated_at = %s
        WHERE """ + where,
        parameters,
        fetch=False,
    )
    return get_session(session_id, owner_user_id)


def update_session_settings(
    session_id: str,
    *,
    display_name: str | None = None,
    admin_phone: str | None = None,
    auto_reply_enabled: bool | None = None,
    ai_system_prompt: str | None = None,
    debounce_seconds: int | None = None,
    owner_user_id: int | None = None,
) -> dict[str, Any] | None:
    assignments = ["updated_at = %s"]
    parameters: list[Any] = [_now()]
    if display_name is not None:
        assignments.append("display_name = %s")
        parameters.append(display_name)
    if admin_phone is not None:
        assignments.append("admin_phone = %s")
        parameters.append(admin_phone)
    if auto_reply_enabled is not None:
        assignments.append("auto_reply_enabled = %s")
        parameters.append(auto_reply_enabled)
    if ai_system_prompt is not None:
        assignments.append("ai_system_prompt = %s")
        parameters.append(ai_system_prompt)
    if debounce_seconds is not None:
        assignments.append("debounce_seconds = %s")
        parameters.append(debounce_seconds)
    where = "session_id = %s"
    parameters.append(session_id)
    if owner_user_id is not None:
        where += " AND owner_user_id = %s"
        parameters.append(owner_user_id)
    run_query(
        "UPDATE wa_web_sessions SET " + ", ".join(assignments) + " WHERE " + where,
        tuple(parameters),
        fetch=False,
    )
    return get_session(session_id, owner_user_id)


def delete_session(
    session_id: str,
    owner_user_id: int,
    *,
    delete_messages: bool = False,
) -> dict[str, int] | None:
    def operation(cursor: Any) -> dict[str, int] | None:
        cursor.execute(
            """
            SELECT session_id FROM wa_web_sessions
            WHERE owner_user_id = %s AND session_id = %s
            LIMIT 1 FOR UPDATE
            """,
            (owner_user_id, session_id),
        )
        if cursor.fetchone() is None:
            return None

        deleted_messages = 0
        deleted_drafts = 0
        if delete_messages:
            cursor.execute(
                """
                DELETE FROM wa_reply_drafts
                WHERE owner_user_id = %s AND session_id = %s
                """,
                (owner_user_id, session_id),
            )
            deleted_drafts = cursor.rowcount
            cursor.execute(
                """
                DELETE FROM wa_messages
                WHERE owner_user_id = %s AND session_id = %s
                """,
                (owner_user_id, session_id),
            )
            deleted_messages = cursor.rowcount

        cursor.execute(
            """
            DELETE FROM wa_web_sessions
            WHERE owner_user_id = %s AND session_id = %s
            """,
            (owner_user_id, session_id),
        )
        if cursor.rowcount != 1:
            raise RuntimeError("WhatsApp session changed during deletion.")
        return {
            "deleted_messages": deleted_messages,
            "deleted_drafts": deleted_drafts,
        }

    return run_transaction(operation)


def upsert_customer_profile(
    session_id: str,
    phone_number: str,
    values: dict[str, Any] | None = None,
    *,
    increment_messages: bool = False,
) -> dict[str, Any] | None:
    supplied = values or {}
    unknown = supplied.keys() - _PROFILE_FIELDS
    if unknown:
        raise ValueError("Customer profile contains an unsupported field.")

    fields = {
        "session_id": session_id,
        "phone_number": phone_number,
        "last_channel_type": supplied.get("last_channel_type", "whatsapp_web"),
        "total_messages": 1 if increment_messages else 0,
        "created_at": _now(),
        "updated_at": _now(),
    }
    fields.update(supplied)
    fields["session_id"] = session_id
    fields["phone_number"] = phone_number
    columns = list(fields)
    placeholders = ", ".join(["%s"] * len(columns))
    column_sql = ", ".join(f"`{column}`" for column in columns)
    updates = [
        "`total_messages` = `total_messages` + VALUES(`total_messages`)",
        "`updated_at` = VALUES(`updated_at`)",
    ]
    for column in columns:
        if column in {"session_id", "phone_number", "created_at", "total_messages"}:
            continue
        if column in {"last_message_at", "last_session_id", "extracted_name",
                      "display_name", "avatar_url", "last_product", "last_intent",
                      "last_tone", "anomaly_reason"}:
            updates.append(
                f"`{column}` = COALESCE(VALUES(`{column}`), `{column}`)"
            )
        else:
            updates.append(f"`{column}` = VALUES(`{column}`)")

    run_query(
        f"""
        INSERT INTO wa_customer_profiles ({column_sql})
        VALUES ({placeholders})
        ON DUPLICATE KEY UPDATE {", ".join(updates)}
        """,
        tuple(fields[column] for column in columns),
        fetch=False,
    )
    rows = run_query(
        """
        SELECT * FROM wa_customer_profiles
        WHERE session_id = %s AND phone_number = %s LIMIT 1
        """,
        (session_id, phone_number),
    )
    return rows[0] if rows else None


def list_customer_profiles(
    session_id: str | None = None,
    *,
    limit: int = 200,
    owner_user_id: int | None = None,
) -> list[dict[str, Any]]:
    filters = []
    parameters: tuple[Any, ...] = (owner_user_id,) if owner_user_id is not None else ()
    if session_id is not None:
        filters.append("profiles.session_id = %s")
        parameters += (session_id,)
    if owner_user_id is not None:
        filters.append("sessions.owner_user_id = %s")
        parameters += (owner_user_id,)
    where_clause = f"WHERE {' AND '.join(filters)}" if filters else ""
    pending_owner_filter = "AND owner_user_id = %s" if owner_user_id is not None else ""
    parameters += (max(1, min(int(limit), 1000)),)
    return run_query(
        f"""
        SELECT profiles.*,
               COALESCE(pending.pending_drafts_count, 0) AS pending_drafts_count
        FROM wa_customer_profiles AS profiles
        INNER JOIN wa_web_sessions AS sessions
                ON sessions.session_id = profiles.session_id
        LEFT JOIN (
            SELECT session_id, phone_number, COUNT(*) AS pending_drafts_count
            FROM wa_reply_drafts
            WHERE status IN ('PENDING_APPROVAL', 'EDITED')
              {pending_owner_filter}
            GROUP BY session_id, phone_number
        ) AS pending ON pending.session_id = profiles.session_id
                    AND pending.phone_number = profiles.phone_number
        {where_clause}
        ORDER BY profiles.last_message_at DESC, profiles.phone_number ASC
        LIMIT %s
        """,
        parameters,
    )


def get_customer_profile(
    session_id: str,
    phone_number: str,
    owner_user_id: int | None = None,
) -> dict[str, Any] | None:
    owner_filter = " AND sessions.owner_user_id = %s" if owner_user_id is not None else ""
    parameters: tuple[Any, ...] = (session_id, phone_number)
    if owner_user_id is not None:
        parameters += (owner_user_id,)
    rows = run_query(
        f"""
        SELECT profiles.* FROM wa_customer_profiles AS profiles
        INNER JOIN wa_web_sessions AS sessions
                ON sessions.session_id = profiles.session_id
        WHERE profiles.session_id = %s AND profiles.phone_number = %s
        {owner_filter}
        LIMIT 1
        """,
        parameters,
    )
    return rows[0] if rows else None


def update_customer_profile_manual(
    session_id: str,
    phone_number: str,
    fields: dict[str, Any],
    owner_user_id: int | None = None,
) -> dict[str, Any] | None:
    allowed_fields = {
        "extracted_name",
        "last_product",
        "last_intent",
        "last_tone",
        "anomaly_flag",
        "anomaly_reason",
        "ai_paused",
    }
    if not fields or not fields.keys() <= allowed_fields:
        raise ValueError("Customer profile contains an unsupported field.")

    assignments = ", ".join(f"`{field}` = %s" for field in fields)
    owner_filter = (
        " AND EXISTS (SELECT 1 FROM wa_web_sessions AS sessions "
        "WHERE sessions.session_id = wa_customer_profiles.session_id "
        "AND sessions.owner_user_id = %s)"
        if owner_user_id is not None
        else ""
    )
    parameters: tuple[Any, ...] = (*fields.values(), _now(), session_id, phone_number)
    if owner_user_id is not None:
        parameters += (owner_user_id,)
    run_query(
        f"""
        UPDATE wa_customer_profiles
        SET {assignments}, updated_at = %s
        WHERE session_id = %s AND phone_number = %s
        {owner_filter}
        """,
        parameters,
        fetch=False,
    )
    return get_customer_profile(session_id, phone_number, owner_user_id)


def delete_customer_thread_with_media(
    session_id: str,
    phone_number: str,
    owner_user_id: int | None = None,
) -> tuple[bool, list[str]]:
    def operation(cursor: Any) -> tuple[bool, list[str]]:
        owner_filter = " AND owner_user_id = %s" if owner_user_id is not None else ""
        owner_params: tuple[Any, ...] = (owner_user_id,) if owner_user_id is not None else ()
        cursor.execute(
            f"""
            SELECT DISTINCT media_filename FROM wa_messages
            WHERE session_id = %s AND phone_number = %s
              AND media_filename IS NOT NULL{owner_filter}
            """,
            (session_id, phone_number, *owner_params),
        )
        filenames = [str(row["media_filename"]) for row in cursor.fetchall()]
        deleted = False
        for table in ("wa_reply_drafts", "wa_messages", "wa_customer_profiles"):
            if table == "wa_customer_profiles" and owner_user_id is not None:
                cursor.execute(
                    """
                    DELETE FROM wa_customer_profiles
                    WHERE session_id = %s AND phone_number = %s
                      AND EXISTS (
                          SELECT 1 FROM wa_web_sessions AS sessions
                          WHERE sessions.session_id = wa_customer_profiles.session_id
                            AND sessions.owner_user_id = %s
                      )
                    """,
                    (session_id, phone_number, owner_user_id),
                )
            else:
                cursor.execute(
                    f"DELETE FROM {table} WHERE session_id = %s AND phone_number = %s"
                    + owner_filter,
                    (session_id, phone_number, *owner_params),
                )
            deleted = deleted or cursor.rowcount > 0
        orphaned = []
        for filename in filenames:
            cursor.execute(
                "SELECT 1 FROM wa_messages WHERE media_filename = %s LIMIT 1",
                (filename,),
            )
            if cursor.fetchone() is None:
                orphaned.append(filename)
        return deleted, orphaned

    return run_transaction(operation)


def delete_customer_thread(
    session_id: str,
    phone_number: str,
    owner_user_id: int | None = None,
) -> bool:
    deleted, _ = delete_customer_thread_with_media(
        session_id,
        phone_number,
        owner_user_id,
    )
    return deleted


def delete_message_with_media(
    session_id: str,
    message_id: int,
    owner_user_id: int | None = None,
) -> tuple[bool, list[str]]:
    def operation(cursor: Any) -> tuple[bool, list[str]]:
        owner_filter = " AND owner_user_id = %s" if owner_user_id is not None else ""
        owner_params: tuple[Any, ...] = (owner_user_id,) if owner_user_id is not None else ()
        cursor.execute(
            f"""
            SELECT media_filename FROM wa_messages
            WHERE session_id = %s AND id = %s AND media_filename IS NOT NULL
            {owner_filter} LIMIT 1
            """,
            (session_id, message_id, *owner_params),
        )
        row = cursor.fetchone()
        filename = str(row["media_filename"]) if row else None
        cursor.execute(
            f"""
            DELETE FROM wa_reply_drafts
            WHERE session_id = %s AND trigger_message_id = %s
            {owner_filter}
            """,
            (session_id, message_id, *owner_params),
        )
        cursor.execute(
            "DELETE FROM wa_messages WHERE session_id = %s AND id = %s" + owner_filter,
            (session_id, message_id, *owner_params),
        )
        deleted = cursor.rowcount > 0
        if not deleted or filename is None:
            return deleted, []
        cursor.execute(
            "SELECT 1 FROM wa_messages WHERE media_filename = %s LIMIT 1",
            (filename,),
        )
        return deleted, [] if cursor.fetchone() else [filename]

    return run_transaction(operation)


def delete_message(
    session_id: str,
    message_id: int,
    owner_user_id: int | None = None,
) -> bool:
    deleted, _ = delete_message_with_media(session_id, message_id, owner_user_id)
    return deleted


def media_filename_is_referenced(filename: str) -> bool:
    rows = run_query(
        "SELECT 1 FROM wa_messages WHERE media_filename = %s LIMIT 1",
        (filename,),
    )
    return bool(rows)


def get_media_owner(filename: str) -> int | None:
    rows = run_query(
        """
        SELECT owner_user_id FROM wa_messages
        WHERE media_filename = %s
        ORDER BY id DESC LIMIT 1
        """,
        (filename,),
    )
    if not rows or rows[0].get("owner_user_id") is None:
        return None
    return int(rows[0]["owner_user_id"])


def get_media_record(
    filename: str,
    owner_user_id: int,
    session_id: str,
) -> dict[str, Any] | None:
    rows = run_query(
        """
        SELECT owner_user_id, session_id, media_filename, media_mime
        FROM wa_messages
        WHERE media_filename = %s
          AND owner_user_id = %s
          AND session_id = %s
        ORDER BY id DESC
        LIMIT 1
        """,
        (filename, owner_user_id, session_id),
    )
    return rows[0] if rows else None


def insert_message(message: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    row = dict(message)
    row.setdefault("channel_type", "whatsapp_web")
    row.setdefault("created_at", _now())
    if "owner_user_id" not in row:
        session_rows = run_query(
            "SELECT owner_user_id FROM wa_web_sessions WHERE session_id = %s LIMIT 1",
            (row.get("session_id"),),
        )
        if session_rows and session_rows[0].get("owner_user_id") is not None:
            row["owner_user_id"] = int(session_rows[0]["owner_user_id"])
    if not row or not row.keys() <= _MESSAGE_FIELDS:
        raise ValueError("WhatsApp Web message contains an unsupported field.")
    external_message_id = str(row.get("external_message_id") or "").strip() or None
    row["external_message_id"] = external_message_id
    duplicate_owner_filter = " AND owner_user_id = %s" if row.get("owner_user_id") is not None else ""
    duplicate_owner_params: tuple[Any, ...] = (
        (row["owner_user_id"],) if row.get("owner_user_id") is not None else ()
    )
    columns = list(row)
    column_sql = ", ".join(f"`{column}`" for column in columns)
    placeholders = ", ".join(["%s"] * len(columns))
    values = tuple(row[column] for column in columns)

    def operation(cursor: Any) -> dict[str, Any]:
        if external_message_id:
            cursor.execute(
                f"""
                SELECT * FROM wa_messages
                WHERE session_id = %s AND external_message_id = %s
                {duplicate_owner_filter}
                LIMIT 1
                """,
                (row["session_id"], external_message_id, *duplicate_owner_params),
            )
            existing = cursor.fetchone()
            if existing:
                return existing, False
        cursor.execute(
            f"""
            INSERT IGNORE INTO wa_messages ({column_sql})
            VALUES ({placeholders})
            """,
            values,
        )
        if cursor.rowcount == 0 and external_message_id:
            cursor.execute(
                f"""
                SELECT * FROM wa_messages
                WHERE session_id = %s AND external_message_id = %s
                {duplicate_owner_filter}
                LIMIT 1
                """,
                (row["session_id"], external_message_id, *duplicate_owner_params),
            )
            existing = cursor.fetchone()
            if existing:
                return existing, False
            message = "WhatsApp Web message insert was ignored without a matching duplicate."
            log_error(ErrorCode.DB_QUERY_ERR, "database.whatsapp_web", message)
            raise DatabaseError(ErrorCode.DB_QUERY_ERR, message)
        message_id = cursor.lastrowid
        return {**row, "id": message_id}, True

    return run_transaction(operation)


def list_customer_messages(
    session_id: str,
    phone_number: str,
    *,
    limit: int = 500,
    owner_user_id: int | None = None,
) -> list[dict[str, Any]]:
    owner_filter = " AND owner_user_id = %s" if owner_user_id is not None else ""
    parameters: tuple[Any, ...] = (session_id, phone_number)
    if owner_user_id is not None:
        parameters += (owner_user_id,)
    parameters += (max(1, min(int(limit), 2000)),)
    rows = run_query(
        f"""
        SELECT * FROM wa_messages
        WHERE session_id = %s AND phone_number = %s
          {owner_filter}
        ORDER BY message_timestamp DESC, id DESC
        LIMIT %s
        """,
        parameters,
    )
    return list(reversed(rows))


def get_latest_inbound_message(
    session_id: str,
    phone_number: str,
    owner_user_id: int | None = None,
) -> dict[str, Any] | None:
    owner_filter = " AND owner_user_id = %s" if owner_user_id is not None else ""
    parameters: tuple[Any, ...] = (session_id, phone_number)
    if owner_user_id is not None:
        parameters += (owner_user_id,)
    rows = run_query(
        f"""
        SELECT * FROM wa_messages
        WHERE session_id = %s AND phone_number = %s AND direction = 'INBOUND'
          {owner_filter}
        ORDER BY message_timestamp DESC, id DESC
        LIMIT 1
        """,
        parameters,
    )
    return rows[0] if rows else None


def update_message_analysis(
    session_id: str,
    message_id: int,
    product: str | None,
    intent: str | None,
    tone: str | None,
    anomaly_flag: bool,
    anomaly_reason: str | None,
) -> dict[str, Any] | None:
    run_query(
        """
        UPDATE wa_messages
        SET extracted_product = %s,
            extracted_intent = %s,
            extracted_tone = %s,
            anomaly_flag = %s,
            anomaly_reason = %s
        WHERE session_id = %s AND id = %s
        """,
        (
            product,
            intent,
            tone,
            bool(anomaly_flag),
            anomaly_reason,
            session_id,
            message_id,
        ),
        fetch=False,
    )
    rows = run_query(
        "SELECT * FROM wa_messages WHERE session_id = %s AND id = %s LIMIT 1",
        (session_id, message_id),
    )
    return rows[0] if rows else None


def update_customer_analysis(
    session_id: str,
    phone_number: str,
    extracted_name: str | None,
    product: str | None,
    intent: str | None,
    tone: str | None,
    anomaly_flag: bool,
    anomaly_reason: str | None,
) -> dict[str, Any] | None:
    run_query(
        """
        UPDATE wa_customer_profiles
        SET extracted_name = CASE
                WHEN %s IS NOT NULL AND TRIM(%s) <> '' THEN %s
                ELSE extracted_name
            END,
            last_product = %s,
            last_intent = %s,
            last_tone = %s,
            anomaly_flag = %s,
            anomaly_reason = %s,
            updated_at = %s
        WHERE session_id = %s AND phone_number = %s
        """,
        (
            extracted_name,
            extracted_name,
            extracted_name,
            product,
            intent,
            tone,
            bool(anomaly_flag),
            anomaly_reason,
            _now(),
            session_id,
            phone_number,
        ),
        fetch=False,
    )
    if get_customer_profile(session_id, phone_number) is None:
        upsert_customer_profile(
            session_id,
            phone_number,
            {
                "extracted_name": extracted_name,
                "last_product": product,
                "last_intent": intent,
                "last_tone": tone,
                "anomaly_flag": bool(anomaly_flag),
                "anomaly_reason": anomaly_reason,
            },
        )
    return get_customer_profile(session_id, phone_number)


def list_recent_style_examples(
    session_id: str,
    limit: int = 5,
    owner_user_id: int | None = None,
) -> list[dict[str, Any]]:
    owner_filter = " AND owner_user_id = %s" if owner_user_id is not None else ""
    parameters: tuple[Any, ...] = (session_id,)
    if owner_user_id is not None:
        parameters += (owner_user_id,)
    parameters += (max(1, min(int(limit), 20)),)
    rows = run_query(
        f"""
        SELECT original_draft, final_sent
        FROM wa_reply_drafts
        WHERE session_id = %s AND status = 'APPROVED_SENT'
          AND final_sent IS NOT NULL
          {owner_filter}
        ORDER BY CASE WHEN edited_draft IS NOT NULL THEN 0 ELSE 1 END,
                 created_at DESC,
                 id DESC
        LIMIT %s
        """,
        parameters,
    )
    return [
        {
            "original_draft": row.get("original_draft"),
            "final_sent": row.get("final_sent"),
        }
        for row in rows
    ]


def create_reply_draft(draft: dict[str, Any]) -> dict[str, Any]:
    if not draft or not draft.keys() <= _DRAFT_FIELDS:
        raise ValueError("WhatsApp Web draft contains an unsupported field.")
    row = {
        **draft,
        "channel_type": draft.get("channel_type", "whatsapp_web"),
        "status": draft.get("status", "PENDING_APPROVAL"),
        "created_at": draft.get("created_at", _now()),
        "updated_at": draft.get("updated_at", _now()),
    }
    if "owner_user_id" not in row:
        session_rows = run_query(
            "SELECT owner_user_id FROM wa_web_sessions WHERE session_id = %s LIMIT 1",
            (row.get("session_id"),),
        )
        if session_rows and session_rows[0].get("owner_user_id") is not None:
            row["owner_user_id"] = int(session_rows[0]["owner_user_id"])
    columns = list(row)
    placeholders = ", ".join(["%s"] * len(columns))
    column_sql = ", ".join(f"`{column}`" for column in columns)

    def operation(cursor: Any) -> dict[str, Any]:
        cursor.execute(
            f"INSERT INTO wa_reply_drafts ({column_sql}) VALUES ({placeholders})",
            tuple(row[column] for column in columns),
        )
        return {**row, "id": cursor.lastrowid}

    return run_transaction(operation)


def get_reply_draft(
    draft_id: int,
    session_id: str,
    owner_user_id: int | None = None,
) -> dict[str, Any] | None:
    owner_filter = " AND owner_user_id = %s" if owner_user_id is not None else ""
    parameters: tuple[Any, ...] = (session_id, draft_id)
    if owner_user_id is not None:
        parameters += (owner_user_id,)
    rows = run_query(
        "SELECT * FROM wa_reply_drafts WHERE session_id = %s AND id = %s"
        + owner_filter + " LIMIT 1",
        parameters,
    )
    return rows[0] if rows else None


def update_reply_draft(
    draft_id: int,
    session_id: str,
    *,
    status: str,
    edited_draft: str | None = None,
    final_sent: str | None = None,
    owner_user_id: int | None = None,
) -> dict[str, Any] | None:
    owner_filter = " AND owner_user_id = %s" if owner_user_id is not None else ""
    parameters: tuple[Any, ...] = (
        status, edited_draft, final_sent, _now(), session_id, draft_id
    )
    if owner_user_id is not None:
        parameters += (owner_user_id,)
    run_query(
        f"""
        UPDATE wa_reply_drafts
        SET status = %s,
            edited_draft = COALESCE(%s, edited_draft),
            final_sent = COALESCE(%s, final_sent),
            updated_at = %s
        WHERE session_id = %s AND id = %s
        {owner_filter}
        """,
        parameters,
        fetch=False,
    )
    return get_reply_draft(draft_id, session_id, owner_user_id)


def list_customer_drafts(
    session_id: str,
    phone_number: str,
    *,
    limit: int = 100,
    owner_user_id: int | None = None,
) -> list[dict[str, Any]]:
    owner_filter = " AND owner_user_id = %s" if owner_user_id is not None else ""
    parameters: tuple[Any, ...] = (session_id, phone_number)
    if owner_user_id is not None:
        parameters += (owner_user_id,)
    parameters += (max(1, min(int(limit), 500)),)
    return run_query(
        f"""
        SELECT * FROM wa_reply_drafts
        WHERE session_id = %s AND phone_number = %s
          {owner_filter}
        ORDER BY created_at DESC, id DESC
        LIMIT %s
        """,
        parameters,
    )

def count_recent_outbound_messages(
    session_id: str,
    minutes: int = 60,
    owner_user_id: int | None = None,
) -> int:
    since = _now() - timedelta(minutes=max(1, int(minutes)))
    owner_filter = " AND owner_user_id = %s" if owner_user_id is not None else ""
    parameters: tuple[Any, ...] = (session_id, since)
    if owner_user_id is not None:
        parameters += (owner_user_id,)
    rows = run_query(
        f"""
        SELECT COUNT(*) AS message_count
        FROM wa_messages
        WHERE session_id = %s AND direction = 'OUTBOUND'
          AND message_timestamp >= %s
          {owner_filter}
        """,
        parameters,
    )
    return int(rows[0]["message_count"]) if rows else 0


def list_quick_replies(owner_user_id: int) -> list[dict[str, Any]]:
    return run_query(
        """
        SELECT * FROM wa_quick_replies
        WHERE owner_user_id = %s
        ORDER BY updated_at DESC, id DESC
        """,
        (owner_user_id,),
    )


def create_quick_reply(owner_user_id: int, title: str, body: str) -> dict[str, Any]:
    run_query(
        """
        INSERT INTO wa_quick_replies (owner_user_id, title, body)
        VALUES (%s, %s, %s)
        """,
        (owner_user_id, title, body),
        fetch=False,
    )
    rows = run_query(
        """
        SELECT * FROM wa_quick_replies
        WHERE owner_user_id = %s
        ORDER BY id DESC LIMIT 1
        """,
        (owner_user_id,),
    )
    return rows[0]


def delete_quick_reply(owner_user_id: int, reply_id: int) -> bool:
    rows = run_query(
        "SELECT id FROM wa_quick_replies WHERE owner_user_id = %s AND id = %s LIMIT 1",
        (owner_user_id, reply_id),
    )
    if not rows:
        return False
    run_query(
        "DELETE FROM wa_quick_replies WHERE owner_user_id = %s AND id = %s",
        (owner_user_id, reply_id),
        fetch=False,
    )
    return True


def update_quick_reply(
    owner_user_id: int,
    reply_id: int,
    title: str,
    body: str,
) -> dict[str, Any] | None:
    run_query(
        """
        UPDATE wa_quick_replies
        SET title = %s, body = %s, updated_at = %s
        WHERE owner_user_id = %s AND id = %s
        """,
        (title, body, _now(), owner_user_id, reply_id),
        fetch=False,
    )
    rows = run_query(
        """
        SELECT * FROM wa_quick_replies
        WHERE owner_user_id = %s AND id = %s
        LIMIT 1
        """,
        (owner_user_id, reply_id),
    )
    return rows[0] if rows else None


def create_bulk_job(
    job_id: str,
    owner_user_id: int,
    session_id: str,
    text: str | None,
    media_filename: str | None,
    media_mime: str | None,
    delay_min: int,
    delay_max: int,
    recipients: list[dict[str, Any]],
) -> dict[str, Any]:
    run_query(
        """
        INSERT INTO wa_bulk_jobs
            (id, owner_user_id, session_id, status, text, media_filename, media_mime,
             delay_min, delay_max, recipients)
        VALUES (%s, %s, %s, 'PENDING', %s, %s, %s, %s, %s, %s)
        """,
        (
            job_id, owner_user_id, session_id, text, media_filename, media_mime,
            delay_min, delay_max, json.dumps(recipients, ensure_ascii=True),
        ),
        fetch=False,
    )
    return get_bulk_job(job_id, owner_user_id)


def get_bulk_job(job_id: str, owner_user_id: int) -> dict[str, Any] | None:
    rows = run_query(
        "SELECT * FROM wa_bulk_jobs WHERE id = %s AND owner_user_id = %s LIMIT 1",
        (job_id, owner_user_id),
    )
    if not rows:
        return None
    job = dict(rows[0])
    if isinstance(job.get("recipients"), str):
        try:
            job["recipients"] = json.loads(job["recipients"])
        except json.JSONDecodeError:
            job["recipients"] = []
    return job


def update_bulk_job(
    job_id: str,
    owner_user_id: int,
    *,
    status: str | None = None,
    recipients: list[dict[str, Any]] | None = None,
    cancel_requested: bool | None = None,
) -> dict[str, Any] | None:
    assignments: list[str] = ["updated_at = %s"]
    parameters: list[Any] = [_now()]
    if status is not None:
        assignments.append("status = %s")
        parameters.append(status)
    if recipients is not None:
        assignments.append("recipients = %s")
        parameters.append(json.dumps(recipients, ensure_ascii=True))
    if cancel_requested is not None:
        assignments.append("cancel_requested = %s")
        parameters.append(cancel_requested)
    parameters.extend((job_id, owner_user_id))
    run_query(
        "UPDATE wa_bulk_jobs SET " + ", ".join(assignments)
        + " WHERE id = %s AND owner_user_id = %s",
        tuple(parameters),
        fetch=False,
    )
    return get_bulk_job(job_id, owner_user_id)
