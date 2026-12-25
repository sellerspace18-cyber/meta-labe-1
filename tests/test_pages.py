"""Focused tests for Meta Pages persistence and authenticated write routes."""

from typing import Any
from unittest.mock import Mock

from fastapi.testclient import TestClient

from backend.main import app
from backend.routers import pages as pages_router
from backend.services import pages as pages_service
from backend.services.sync_service import EmergencyStopError
from database import crypto, pages_repo
from providers.meta.client import MetaAPIError
from providers.meta import pages as meta_pages


def _configure_encryption(monkeypatch) -> None:
    monkeypatch.setattr(crypto.config, "reload_config", lambda: None)
    monkeypatch.setattr(crypto.config, "APP_ENCRYPTION_KEY", "synthetic-pages-key")
    monkeypatch.setattr(crypto.config, "MYSQL_PASSWORD", "synthetic-db-password")


def test_multi_page_upsert_keeps_missing_meta_values_null_and_encrypts_tokens(
    monkeypatch,
) -> None:
    _configure_encryption(monkeypatch)
    stored: list[dict[str, Any]] = []
    monkeypatch.setattr(
        pages_repo,
        "upsert_rows",
        lambda _table, rows: stored.extend(dict(row) for row in rows) or len(rows),
    )
    monkeypatch.setattr(
        pages_repo,
        "fetch_all",
        lambda _table, *_args, **_kwargs: [dict(stored[0])],
    )

    saved = pages_repo.upsert_pages(
        9,
        [
            {"page_id": "page-one", "name": "Page One", "page_token": "synthetic-page-token"},
            {"page_id": "page-two"},
        ],
    )

    assert saved == 2
    assert len(stored) == 2
    assert stored[0]["fan_count"] is None
    assert stored[0]["ig_username"] is None
    assert stored[0]["page_token_encrypted"] != "synthetic-page-token"
    assert stored[1]["name"] is None
    assert stored[1]["followers_count"] is None
    assert "page_token_encrypted" not in stored[1]

    public = pages_repo.list_pages()[0]
    assert "page_token_encrypted" not in public
    assert "page_token" not in public
    assert "synthetic-page-token" not in repr(public)


def test_posts_comments_and_insights_are_stored_without_filled_defaults(
    monkeypatch,
) -> None:
    writes: list[tuple[str, list[dict[str, Any]]]] = []
    monkeypatch.setattr(
        pages_repo,
        "upsert_rows",
        lambda table, rows: writes.append((table, rows)) or len(rows),
    )
    cursor = Mock()
    cursor.fetchone.return_value = None
    statements: list[tuple[str, tuple[Any, ...]]] = []
    cursor.execute.side_effect = lambda sql, params=(): statements.append(
        (" ".join(sql.split()), tuple(params))
    )
    monkeypatch.setattr(
        pages_repo,
        "run_transaction",
        lambda operation: operation(cursor),
    )

    assert pages_repo.upsert_posts([{
        "page_id": "page-one",
        "post_id": "post-one",
        "platform": "FACEBOOK",
        "raw_json": {"id": "post-one"},
    }]) == 1
    assert pages_repo.upsert_comments([{
        "page_id": "page-one",
        "post_id": "post-one",
        "comment_id": "comment-one",
        "platform": "FACEBOOK",
        "raw_json": {"id": "comment-one"},
    }]) == 1
    assert pages_repo.upsert_insights([{
        "page_id": "page-one",
        "platform": "FACEBOOK",
        "metric_name": "page_reach",
        "period": "day",
        "value_json": None,
        "end_time": None,
    }]) == 1

    post = writes[0][1][0]
    comment = writes[1][1][0]
    assert post["message"] is None
    assert post["likes_count"] is None
    assert comment["author_name"] is None
    assert comment["parent_comment_id"] is None
    assert "is_replied" not in comment
    insight_insert = next(params for sql, params in statements if sql.startswith("INSERT"))
    assert insight_insert[4] is None
    assert insight_insert[5] is None


def test_publish_and_reply_endpoints_return_non_secret_results(
    monkeypatch,
) -> None:
    monkeypatch.setattr(
        pages_router.pages_service,
        "publish_page_post",
        lambda page_id, message, _workspace_owner_id: {
            "page_id": page_id,
            "post_id": "published-post-id",
            "platform": "FACEBOOK",
        },
    )
    monkeypatch.setattr(
        pages_router.pages_service,
        "reply_to_page_comment",
        lambda comment_id, message, _workspace_owner_id: {
            "comment_id": comment_id,
            "replied": True,
        },
    )

    with TestClient(app) as client:
        publish = client.post(
            "/api/pages/page-one/posts",
            json={"message": "A test post"},
        )
        reply = client.post(
            "/api/pages/comments/comment-one/reply",
            json={"message": "A test reply"},
        )

    assert publish.status_code == 200
    assert publish.json() == {
        "page_id": "page-one",
        "post_id": "published-post-id",
        "platform": "FACEBOOK",
    }
    assert reply.status_code == 200
    assert reply.json() == {"comment_id": "comment-one", "replied": True}


def test_meta_pages_fallbacks_from_accounts_field_error(monkeypatch) -> None:
    def fake_get_all(endpoint, _token, **_kwargs):
        if endpoint == "me/accounts":
            raise MetaAPIError(
                "(#100) Tried accessing nonexisting field (accounts)",
                code=100,
            )
        if endpoint == "business-one/owned_pages":
            return [{
                "id": "page-owned",
                "name": "Owned Page",
                "access_token": "synthetic-owned-token",
            }]
        return []

    monkeypatch.setattr(meta_pages, "_get_all", fake_get_all)
    monkeypatch.setattr(
        meta_pages,
        "_get",
        lambda endpoint, _token, **_kwargs: {
            "id": endpoint,
            "name": "Direct Page",
        },
    )

    fetched = meta_pages.fetch_pages(
        "synthetic-business-token",
        business_ids=["business-one"],
    )

    assert [page["page_id"] for page in fetched["pages"]] == ["page-owned"]


def test_meta_pages_fetches_multiple_pages_and_preserves_omitted_fields(
    monkeypatch,
) -> None:
    def fake_get_all(endpoint, _token, **_kwargs):
        if endpoint == "me/accounts":
            return [
                {
                    "id": "page-one",
                    "name": "Page One",
                    "category": "Retail",
                    "access_token": "synthetic-page-token-one",
                },
                {
                    "id": "page-two",
                    "access_token": "synthetic-page-token-two",
                    "instagram_business_account": {"id": "ig-two"},
                },
            ]
        return []

    def fake_get(endpoint, _token, **_kwargs):
        if endpoint == "page-one":
            return {"id": "page-one", "name": "Page One"}
        if endpoint == "page-two":
            return {"id": "page-two"}
        return {"id": "ig-two"}

    monkeypatch.setattr(meta_pages, "_get_all", fake_get_all)
    monkeypatch.setattr(meta_pages, "_get", fake_get)

    fetched = meta_pages.fetch_pages("synthetic-user-token")

    assert len(fetched["pages"]) == 2
    assert fetched["pages"][0]["fan_count"] is None
    assert fetched["pages"][1]["name"] is None
    assert fetched["pages"][1]["ig_username"] is None
    assert fetched["pages"][1]["ig_account_id"] == "ig-two"
    assert "access_token" not in fetched["pages"][0]["raw_json"]
    assert fetched["posts"] == []


def test_pages_credentials_never_fall_back_to_environment(monkeypatch) -> None:
    monkeypatch.setenv("META_PAGE_TOKEN", "synthetic-environment-token")
    monkeypatch.setattr(
        pages_service,
        "get_provider_runtime_config",
        lambda _provider: None,
    )

    try:
        pages_service._resolve_pages_credentials()
    except MetaAPIError as error:
        assert "MySQL" in str(error)
    else:
        raise AssertionError("Missing MySQL credentials should fail.")


def test_pages_credentials_accept_real_list_variable_shape(monkeypatch) -> None:
    monkeypatch.setattr(
        pages_service,
        "get_provider_runtime_config",
        lambda provider_key: {
            "provider": {"id": 42},
            "variables": [
                {"var_key": "META_PAGE_TOKEN", "masked_value": "****token"},
                {"var_key": "META_API_VERSION", "masked_value": "****version"},
                {"var_key": "META_APP_ID", "masked_value": "****app"},
            ],
            "META_PAGE_TOKEN": "synthetic-page-token",
            "META_API_VERSION": "v22.0",
            "META_APP_ID": "synthetic-app-id",
        } if provider_key == "meta-pages" else None,
    )

    credentials = pages_service._resolve_pages_credentials()

    assert credentials["provider_id"] == 42
    assert credentials["access_token"] == "synthetic-page-token"
    assert credentials["api_version"] == "v22.0"
    assert credentials["app_id"] == "synthetic-app-id"


def test_pages_variables_map_uses_value_fallback_and_top_level_keys() -> None:
    variables = pages_service._variables_map({
        "variables": [
            {"var_key": "META_APP_ID", "value": "synthetic-item-app-id"},
            {"var_key": "META_API_VERSION", "masked_value": "****version"},
        ],
        "META_API_VERSION": "v22.0",
        "META_ACCESS_TOKEN": "synthetic-top-level-token",
    })

    assert variables == {
        "META_APP_ID": "synthetic-item-app-id",
        "META_API_VERSION": "v22.0",
        "META_ACCESS_TOKEN": "synthetic-top-level-token",
    }


def test_emergency_stop_and_read_only_mode_block_page_writes(monkeypatch) -> None:
    monkeypatch.setattr(pages_service.config, "reload_config", lambda: None)
    monkeypatch.setattr(pages_service.config, "EMERGENCY_STOP", False)
    monkeypatch.setattr(
        pages_service,
        "get_system_state",
        lambda _key, _default: "true",
    )

    try:
        pages_service._ensure_pages_allowed(write=True)
    except EmergencyStopError:
        pass
    else:
        raise AssertionError("Emergency stop should block page writes.")

    monkeypatch.setattr(
        pages_service,
        "get_system_state",
        lambda _key, _default: "false",
    )
    monkeypatch.setattr(pages_service.config, "SAFETY_MODE", "READ_ONLY")
    try:
        pages_service._ensure_pages_allowed(write=True)
    except pages_service.PageWriteDisabledError:
        pass
    else:
        raise AssertionError("READ_ONLY mode should block page writes.")
