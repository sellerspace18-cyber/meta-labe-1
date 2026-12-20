"""MySQL repository for Facebook Pages and linked Instagram data."""

import json
from datetime import datetime, timezone
from typing import Any

from database.crypto import decrypt_secret, encrypt_secret
from database.database import fetch_all, run_query, run_transaction, upsert_rows


_PAGE_FIELDS = (
    "name", "category", "about", "fan_count", "followers_count", "website",
    "ig_account_id", "ig_username", "ig_followers_count", "raw_json",
)
_POST_FIELDS = (
    "message", "media_type", "permalink_url", "created_time", "likes_count",
    "comments_count", "shares_count", "raw_json",
)
_COMMENT_FIELDS = (
    "author_name", "author_id", "message", "created_time",
    "parent_comment_id", "raw_json",
)


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _database_datetime(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is not None:
        return parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed


def _decode_json(value: Any) -> Any:
    return json.loads(value) if isinstance(value, str) else value


def _public_page(row: dict[str, Any]) -> dict[str, Any]:
    page = {
        key: value
        for key, value in row.items()
        if key != "page_token_encrypted"
    }
    if "raw_json" in page:
        page["raw_json"] = _decode_json(page["raw_json"])
    return page


def upsert_pages(
    provider_id: int,
    pages: list[dict[str, Any]],
    owner_user_id: int | None = None,
) -> int:
    synced_at = _now()
    rows = []
    for page in pages:
        page_id = str(page.get("page_id") or "").strip()
        if not page_id:
            continue
        row: dict[str, Any] = {
            "provider_id": provider_id,
            **(
                {"owner_user_id": owner_user_id}
                if owner_user_id is not None else {}
            ),
            "page_id": page_id,
            **{field: page.get(field) for field in _PAGE_FIELDS},
            "synced_at": synced_at,
            "updated_at": synced_at,
        }
        page_token = page.get("page_token")
        if page_token:
            row["page_token_encrypted"] = encrypt_secret(str(page_token))
        rows.append(row)
    if rows:
        upsert_rows("meta_pages", rows)
    return len(rows)


def list_pages(owner_user_id: int | None = None) -> list[dict[str, Any]]:
    return [
        _public_page(row)
        for row in fetch_all(
            "meta_pages",
            {"owner_user_id": owner_user_id} if owner_user_id is not None else None,
            order_by="name ASC, page_id ASC",
        )
    ]


def get_page(
    page_id: str,
    owner_user_id: int | None = None,
) -> dict[str, Any] | None:
    filters: dict[str, Any] = {"page_id": page_id}
    if owner_user_id is not None:
        filters["owner_user_id"] = owner_user_id
    rows = fetch_all("meta_pages", filters, limit=1)
    return _public_page(rows[0]) if rows else None


def get_page_token(
    page_id: str,
    owner_user_id: int | None = None,
) -> str | None:
    filters: dict[str, Any] = {"page_id": page_id}
    if owner_user_id is not None:
        filters["owner_user_id"] = owner_user_id
    rows = fetch_all("meta_pages", filters, limit=1)
    encrypted = rows[0].get("page_token_encrypted") if rows else None
    return decrypt_secret(str(encrypted)) if encrypted else None


def upsert_posts(
    posts: list[dict[str, Any]],
    owner_user_id: int | None = None,
) -> int:
    synced_at = _now()
    rows = []
    for post in posts:
        post_id = str(post.get("post_id") or "").strip()
        page_id = str(post.get("page_id") or "").strip()
        if not page_id or not post_id:
            continue
        rows.append({
            **(
                {"owner_user_id": owner_user_id}
                if owner_user_id is not None else {}
            ),
            "page_id": page_id,
            "post_id": post_id,
            "platform": post["platform"],
            **{
                field: (
                    _database_datetime(post.get(field))
                    if field == "created_time"
                    else post.get(field)
                )
                for field in _POST_FIELDS
            },
            "synced_at": synced_at,
        })
    if rows:
        upsert_rows("meta_page_posts", rows)
    return len(rows)


def list_posts(
    page_id: str,
    owner_user_id: int | None = None,
) -> list[dict[str, Any]]:
    filters: dict[str, Any] = {"page_id": page_id}
    if owner_user_id is not None:
        filters["owner_user_id"] = owner_user_id
    rows = fetch_all(
        "meta_page_posts",
        filters,
        order_by="created_time DESC, id DESC",
    )
    return [{**row, "raw_json": _decode_json(row.get("raw_json"))} for row in rows]


def upsert_comments(
    comments: list[dict[str, Any]],
    owner_user_id: int | None = None,
) -> int:
    synced_at = _now()
    rows = []
    for comment in comments:
        comment_id = str(comment.get("comment_id") or "").strip()
        page_id = str(comment.get("page_id") or "").strip()
        post_id = str(comment.get("post_id") or "").strip()
        if not page_id or not post_id or not comment_id:
            continue
        row = {
            **(
                {"owner_user_id": owner_user_id}
                if owner_user_id is not None else {}
            ),
            "page_id": page_id,
            "post_id": post_id,
            "comment_id": comment_id,
            "platform": comment["platform"],
            **{
                field: (
                    _database_datetime(comment.get(field))
                    if field == "created_time"
                    else comment.get(field)
                )
                for field in _COMMENT_FIELDS
            },
            "synced_at": synced_at,
        }
        if "is_replied" in comment:
            row["is_replied"] = bool(comment["is_replied"])
        rows.append(row)
    if rows:
        upsert_rows("meta_page_comments", rows)
    return len(rows)


def list_comments(
    page_id: str,
    owner_user_id: int | None = None,
) -> list[dict[str, Any]]:
    filters: dict[str, Any] = {"page_id": page_id}
    if owner_user_id is not None:
        filters["owner_user_id"] = owner_user_id
    rows = fetch_all(
        "meta_page_comments",
        filters,
        order_by="created_time DESC, id DESC",
    )
    return [{**row, "raw_json": _decode_json(row.get("raw_json"))} for row in rows]


def get_comment(
    comment_id: str,
    owner_user_id: int | None = None,
) -> dict[str, Any] | None:
    filters: dict[str, Any] = {"comment_id": comment_id}
    if owner_user_id is not None:
        filters["owner_user_id"] = owner_user_id
    rows = fetch_all("meta_page_comments", filters, limit=1)
    if not rows:
        return None
    comment = dict(rows[0])
    comment["raw_json"] = _decode_json(comment.get("raw_json"))
    return comment


def mark_comment_replied(
    comment_id: str,
    owner_user_id: int | None = None,
) -> None:
    query = "UPDATE meta_page_comments SET is_replied = TRUE WHERE comment_id = %s"
    parameters: tuple[Any, ...] = (comment_id,)
    if owner_user_id is not None:
        query += " AND owner_user_id = %s"
        parameters += (owner_user_id,)
    run_query(
        query,
        parameters,
        fetch=False,
    )


def upsert_insights(
    insights: list[dict[str, Any]],
    owner_user_id: int | None = None,
) -> int:
    synced_at = _now()

    def persist(cursor: Any) -> int:
        saved = 0
        for insight in insights:
            page_id = str(insight.get("page_id") or "").strip()
            metric_name = insight.get("metric_name")
            period = insight.get("period")
            if not page_id:
                continue
            identity = (
                page_id,
                insight["platform"],
                metric_name,
                period,
                _database_datetime(insight.get("end_time")),
            )
            cursor.execute(
                """
                SELECT id FROM meta_page_insights
                WHERE page_id = %s AND platform = %s AND metric_name <=> %s
                  AND period <=> %s AND end_time <=> %s
                LIMIT 1 FOR UPDATE
                """,
                identity,
            )
            existing = cursor.fetchone()
            value_json = insight.get("value_json")
            serialized_value = (
                json.dumps(value_json, separators=(",", ":"))
                if value_json is not None
                else None
            )
            if existing:
                cursor.execute(
                    """
                    UPDATE meta_page_insights
                    SET value_json = %s, synced_at = %s
                    WHERE id = %s
                    """,
                    (serialized_value, synced_at, existing["id"]),
                )
            else:
                cursor.execute(
                    """
                    INSERT INTO meta_page_insights
                        (page_id, platform, metric_name, period, value_json, end_time, synced_at)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    """,
                    (*identity[:4], serialized_value, identity[4], synced_at),
                )
            saved += 1
        return saved

    return run_transaction(persist) if insights else 0


def list_insights(
    page_id: str,
    owner_user_id: int | None = None,
) -> list[dict[str, Any]]:
    filters: dict[str, Any] = {"page_id": page_id}
    if owner_user_id is not None:
        filters["owner_user_id"] = owner_user_id
    rows = fetch_all(
        "meta_page_insights",
        filters,
        order_by="end_time DESC, platform ASC, metric_name ASC",
    )
    return [
        {**row, "value_json": _decode_json(row.get("value_json"))}
        for row in rows
    ]
