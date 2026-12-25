"""Official Graph API adapter for Facebook Pages and linked Instagram accounts."""

from collections.abc import Callable
from typing import Any

from providers.meta.client import (
    MetaAPIError,
    MetaProviderError,
    meta_get,
    meta_get_all,
    meta_post,
)


_PAGE_DISCOVERY_FIELDS = (
    "id,name,category,access_token,instagram_business_account"
)
_PAGE_DETAILS_FIELDS = (
    "id,name,about,category,fan_count,followers_count,website"
)
_FACEBOOK_INSIGHT_METRICS = (
    "page_impressions,page_engaged_users,page_post_engagements"
)
_INSTAGRAM_DAILY_METRICS = "reach,profile_views"


def _get(
    endpoint: str,
    token: str,
    *,
    params: dict[str, Any] | None = None,
    before_request: Callable[[], None] | None,
    api_version: str,
    app_id: str,
) -> dict[str, Any]:
    if before_request:
        before_request()
    return meta_get(
        endpoint,
        token,
        params=params,
        api_version=api_version,
        app_id=app_id,
    )


def _get_all(
    endpoint: str,
    token: str,
    *,
    params: dict[str, Any] | None = None,
    before_request: Callable[[], None] | None,
    api_version: str,
    app_id: str,
) -> list[dict[str, Any]]:
    return meta_get_all(
        endpoint,
        token,
        params=params,
        before_request=before_request,
        api_version=api_version,
        app_id=app_id,
    )


def _count(value: Any) -> int | None:
    if not isinstance(value, dict):
        return None
    summary = value.get("summary")
    total = summary.get("total_count") if isinstance(summary, dict) else None
    return total if isinstance(total, int) and not isinstance(total, bool) else None


def _comment_row(
    raw: dict[str, Any],
    *,
    page_id: str,
    post_id: str,
    platform: str,
) -> dict[str, Any] | None:
    comment_id = raw.get("id")
    if not comment_id:
        return None
    author = raw.get("from")
    parent = raw.get("parent")
    if not isinstance(parent, dict):
        parent = {}
    return {
        "page_id": page_id,
        "post_id": post_id,
        "comment_id": str(comment_id),
        "platform": platform,
        "author_name": (
            author.get("name") or author.get("username")
            if isinstance(author, dict)
            else raw.get("username")
        ),
        "author_id": author.get("id") if isinstance(author, dict) else None,
        "message": raw.get("message", raw.get("text")),
        "created_time": raw.get("created_time", raw.get("timestamp")),
        "parent_comment_id": parent.get("id"),
        "raw_json": raw,
    }


def _post_row(
    raw: dict[str, Any],
    *,
    page_id: str,
    platform: str,
) -> dict[str, Any] | None:
    post_id = raw.get("id")
    if not post_id:
        return None
    shares = raw.get("shares")
    return {
        "page_id": page_id,
        "post_id": str(post_id),
        "platform": platform,
        "message": raw.get("message", raw.get("caption")),
        "media_type": raw.get("media_type"),
        "permalink_url": raw.get("permalink_url"),
        "created_time": raw.get("created_time", raw.get("timestamp")),
        "likes_count": raw.get("like_count", _count(raw.get("likes"))),
        "comments_count": raw.get(
            "comments_count",
            _count(raw.get("comments")),
        ),
        "shares_count": (
            shares.get("count") if isinstance(shares, dict) else None
        ),
        "raw_json": raw,
    }


def _collect_facebook_comments(
    post_id: str,
    page_id: str,
    token: str,
    *,
    before_request: Callable[[], None] | None,
    api_version: str,
    app_id: str,
) -> list[dict[str, Any]]:
    comments: list[dict[str, Any]] = []
    rows = _get_all(
        f"{post_id}/comments",
        token,
        params={"fields": "id,from,message,created_time,parent"},
        before_request=before_request,
        api_version=api_version,
        app_id=app_id,
    )
    for raw in rows:
        row = _comment_row(
            raw,
            page_id=page_id,
            post_id=post_id,
            platform="FACEBOOK",
        )
        if row:
            comments.append(row)
        if row and not row["parent_comment_id"]:
            replies = _get_all(
                f"{row['comment_id']}/comments",
                token,
                params={"fields": "id,from,message,created_time,parent"},
                before_request=before_request,
                api_version=api_version,
                app_id=app_id,
            )
            for reply in replies:
                reply_row = _comment_row(
                    reply,
                    page_id=page_id,
                    post_id=post_id,
                    platform="FACEBOOK",
                )
                if reply_row:
                    comments.append(reply_row)
    return comments


def _collect_insights(
    object_id: str,
    token: str,
    *,
    platform: str,
    metrics: str,
    period: str,
    before_request: Callable[[], None] | None,
    api_version: str,
    app_id: str,
) -> list[dict[str, Any]]:
    rows = _get_all(
        f"{object_id}/insights",
        token,
        params={"metric": metrics, "period": period},
        before_request=before_request,
        api_version=api_version,
        app_id=app_id,
    )
    insights = []
    for metric in rows:
        metric_name = metric.get("name")
        metric_period = metric.get("period")
        for value in metric.get("values", []):
            if not isinstance(value, dict):
                continue
            insights.append({
                "platform": platform,
                "metric_name": metric_name,
                "period": metric_period,
                "value_json": value.get("value"),
                "end_time": value.get("end_time"),
            })
    return insights


def fetch_pages(
    access_token: str,
    *,
    api_version: str = "v21.0",
    app_id: str = "",
    before_request: Callable[[], None] | None = None,
    business_ids: list[str] | None = None,
    fallback_page_ids: list[str] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Discover Pages and fetch each available Facebook and Instagram edge."""
    discovery_error: MetaProviderError | None = None
    try:
        discovered = _get_all(
            "me/accounts",
            access_token,
            params={"fields": _PAGE_DISCOVERY_FIELDS},
            before_request=before_request,
            api_version=api_version,
            app_id=app_id,
        )
    except MetaProviderError as error:
        discovery_error = error
        discovered = []
        message = str(error).lower()
        if "nonexisting field" not in message and "accounts" not in message:
            raise

    if discovery_error is not None:
        for business_id in dict.fromkeys(str(value).strip() for value in (business_ids or []) if str(value).strip()):
            for edge in ("owned_pages", "client_pages"):
                try:
                    discovered.extend(_get_all(
                        f"{business_id}/{edge}",
                        access_token,
                        params={"fields": _PAGE_DISCOVERY_FIELDS},
                        before_request=before_request,
                        api_version=api_version,
                        app_id=app_id,
                    ))
                except MetaProviderError:
                    continue

        seen_ids = {str(row.get("id") or "").strip() for row in discovered}
        for page_id in dict.fromkeys(
            str(value).strip()
            for value in (fallback_page_ids or [])
            if str(value).strip()
        ):
            if page_id in seen_ids:
                continue
            try:
                direct = _get(
                    page_id,
                    access_token,
                    params={"fields": "id,name,category,access_token"},
                    before_request=before_request,
                    api_version=api_version,
                    app_id=app_id,
                )
            except MetaProviderError:
                continue
            if direct.get("id"):
                discovered.append(direct)

        if not discovered:
            raise MetaAPIError(
                "Meta Page discovery failed: the token cannot access Page assets. "
                "Reconnect with pages_show_list and pages_read_engagement permissions."
            ) from discovery_error
    pages: list[dict[str, Any]] = []
    posts: list[dict[str, Any]] = []
    comments: list[dict[str, Any]] = []
    insights: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []

    for discovery in discovered:
        raw_page_id = discovery.get("id")
        if not raw_page_id:
            continue
        page_id = str(raw_page_id)
        page_token = discovery.get("access_token")
        request_token = str(page_token or access_token)
        details = _get(
            page_id,
            request_token,
            params={"fields": _PAGE_DETAILS_FIELDS},
            before_request=before_request,
            api_version=api_version,
            app_id=app_id,
        )

        ig_link = discovery.get("instagram_business_account")
        if not isinstance(ig_link, dict):
            ig_link = {}
        ig_account_id = ig_link.get("id")
        ig_profile: dict[str, Any] = {}
        if ig_account_id:
            ig_profile = _get(
                str(ig_account_id),
                request_token,
                params={"fields": "id,username,followers_count"},
                before_request=before_request,
                api_version=api_version,
                app_id=app_id,
            )

        page = {
            "page_id": str(details.get("id", raw_page_id)),
            "name": details.get("name", discovery.get("name")),
            "category": details.get("category", discovery.get("category")),
            "about": details.get("about"),
            "fan_count": details.get("fan_count"),
            "followers_count": details.get("followers_count"),
            "website": details.get("website"),
            "ig_account_id": (
                str(ig_account_id) if ig_account_id is not None else None
            ),
            "ig_username": ig_profile.get("username"),
            "ig_followers_count": ig_profile.get("followers_count"),
            "page_token": page_token,
            "raw_json": details,
        }
        pages.append(page)

        facebook_posts = _get_all(
            f"{page_id}/posts",
            request_token,
            params={
                "fields": (
                    "id,message,created_time,permalink_url,shares,"
                    "likes.summary(true),comments.summary(true)"
                )
            },
            before_request=before_request,
            api_version=api_version,
            app_id=app_id,
        )
        for raw_post in facebook_posts:
            post = _post_row(raw_post, page_id=page_id, platform="FACEBOOK")
            if not post:
                continue
            posts.append(post)
            comments.extend(_collect_facebook_comments(
                post["post_id"],
                page_id,
                request_token,
                before_request=before_request,
                api_version=api_version,
                app_id=app_id,
            ))

        try:
            insights.extend({
                **item,
                "page_id": page_id,
            } for item in _collect_insights(
                page_id,
                request_token,
                platform="FACEBOOK",
                metrics=_FACEBOOK_INSIGHT_METRICS,
                period="day",
                before_request=before_request,
                api_version=api_version,
                app_id=app_id,
            ))
        except MetaProviderError as error:
            errors.append({
                "step": "fetch_page_insights",
                "entity_level": "page",
                "entity_id": page_id,
                "message": str(error),
            })

        if ig_account_id:
            ig_id = str(ig_account_id)
            media_rows = _get_all(
                f"{ig_id}/media",
                request_token,
                params={
                    "fields": (
                        "id,caption,media_type,permalink,timestamp,"
                        "like_count,comments_count"
                    )
                },
                before_request=before_request,
                api_version=api_version,
                app_id=app_id,
            )
            for raw_media in media_rows:
                instagram_post = _post_row(
                    {
                        **raw_media,
                        "permalink_url": raw_media.get("permalink"),
                    },
                    page_id=page_id,
                    platform="INSTAGRAM",
                )
                if not instagram_post:
                    continue
                posts.append(instagram_post)
                ig_comments = _get_all(
                    f"{instagram_post['post_id']}/comments",
                    request_token,
                    params={"fields": "id,username,text,timestamp,from,parent"},
                    before_request=before_request,
                    api_version=api_version,
                    app_id=app_id,
                )
                for raw_comment in ig_comments:
                    comment = _comment_row(
                        raw_comment,
                        page_id=page_id,
                        post_id=instagram_post["post_id"],
                        platform="INSTAGRAM",
                    )
                    if comment:
                        comments.append(comment)
            for metrics, period in (
                (_INSTAGRAM_DAILY_METRICS, "day"),
                ("follower_count", "lifetime"),
            ):
                try:
                    insights.extend({
                        **item,
                        "page_id": page_id,
                    } for item in _collect_insights(
                        ig_id,
                        request_token,
                        platform="INSTAGRAM",
                        metrics=metrics,
                        period=period,
                        before_request=before_request,
                        api_version=api_version,
                        app_id=app_id,
                    ))
                except MetaProviderError as error:
                    errors.append({
                        "step": "fetch_instagram_insights",
                        "entity_level": "page",
                        "entity_id": ig_id,
                        "message": str(error),
                    })

    return {
        "pages": pages,
        "posts": posts,
        "comments": comments,
        "insights": insights,
        "errors": errors,
    }


def publish_page_post(
    page_id: str,
    message: str,
    page_token: str,
    *,
    api_version: str = "v21.0",
    app_id: str = "",
    before_request: Callable[[], None] | None = None,
) -> dict[str, Any]:
    return meta_post(
        f"{page_id}/feed",
        page_token,
        {"message": message},
        before_request=before_request,
        api_version=api_version,
        app_id=app_id,
    )


def reply_to_comment(
    comment_id: str,
    message: str,
    platform: str,
    page_token: str,
    *,
    api_version: str = "v21.0",
    app_id: str = "",
    before_request: Callable[[], None] | None = None,
) -> dict[str, Any]:
    if platform not in {"FACEBOOK", "INSTAGRAM"}:
        raise ValueError("Comment platform is invalid.")
    edge = "comments" if platform == "FACEBOOK" else "replies"
    return meta_post(
        f"{comment_id}/{edge}",
        page_token,
        {"message": message},
        before_request=before_request,
        api_version=api_version,
        app_id=app_id,
    )
