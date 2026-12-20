"""MySQL repository for the unified external providers registry."""

import os
import re
from datetime import datetime, timezone
from typing import Any

import config
from database.crypto import decrypt_secret, encrypt_secret
from database.database import fetch_all, insert_row, run_query, run_transaction
from logger import redact


_CATEGORIES = {"META", "AI", "MESSAGING", "ANALYTICS", "CUSTOM"}
_AUTH_METHODS = {"BEARER_HEADER", "QUERY_PARAM", "CUSTOM_HEADER", "NONE"}
_STATUSES = {"ACTIVE", "UNTESTED", "FAILED", "RATE_LIMITED", "DISABLED"}
_VAR_TYPES = {"TOKEN", "API_KEY", "PASSWORD", "ID", "CONFIG"}
_VAR_STATUSES = {"ACTIVE", "FAILED", "ROTATED"}
_ROTATION_SECRET_ASSIGNMENT = re.compile(
    r"(?i)\b(?P<key>[A-Z0-9_]*(?:TOKEN|PASSWORD|SECRET|API[ _-]?KEY|"
    r"ACCESS[ _-]?KEY|CREDENTIAL|AUTHORIZATION)[A-Z0-9_]*)"
    r"(?P<separator>\s*[:=]\s*[\"']?)(?P<value>[^\"'\s,;&}]+)"
)
_ROTATION_BEARER = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]+=*")
_ROTATION_PLAINTEXT_CANDIDATE = re.compile(
    r"(?<![A-Za-z0-9])[A-Za-z0-9._~+/-]{24,}={0,2}(?![A-Za-z0-9])"
)
_PROVIDER_FIELDS = {
    "owner_user_id", "slug", "name", "category", "description", "job", "base_url",
    "test_endpoint", "auth_method", "auth_param_name", "auth_var_key",
    "status", "enabled", "last_tested_at", "last_test_status", "last_error",
}


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _mask(row: dict[str, Any]) -> dict[str, Any]:
    last4 = str(row.get("last4") or "")
    masked = f"\u2022\u2022\u2022\u2022{last4}" if last4 else "\u2022\u2022\u2022\u2022"
    return {
        key: value
        for key, value in {
            **row,
            "last4": last4,
            "masked_value": masked,
            "enabled": bool(row.get("enabled", True)),
            "is_secret": bool(row.get("is_secret", True)),
        }.items()
        if key != "encrypted_value"
    }


def _provider_public(row: dict[str, Any]) -> dict[str, Any]:
    provider = dict(row)
    provider["enabled"] = bool(provider.get("enabled"))
    provider["variables"] = list_provider_variables(
        int(provider["id"]),
        owner_user_id=provider.get("owner_user_id"),
    )
    return provider


def _history_public(row: dict[str, Any]) -> dict[str, Any]:
    return {
        key: value
        for key, value in row.items()
        if key != "previous_value_encrypted"
    }


def _safe_rotation_text(value: str, new_value: str) -> str:
    message = value.replace(new_value, "[REDACTED]")
    message = _ROTATION_BEARER.sub("Bearer [REDACTED]", message)
    message = _ROTATION_SECRET_ASSIGNMENT.sub(
        lambda match: (
            f"{match.group('key')}{match.group('separator')}[REDACTED]"
        ),
        message,
    )
    return _ROTATION_PLAINTEXT_CANDIDATE.sub("[REDACTED]", message)


def _validate_provider(values: dict[str, Any]) -> None:
    if not values.keys() <= _PROVIDER_FIELDS:
        raise ValueError("Provider contains an unsupported field.")
    if "category" in values and values["category"] not in _CATEGORIES:
        raise ValueError("Provider category is invalid.")
    if "auth_method" in values and values["auth_method"] not in _AUTH_METHODS:
        raise ValueError("Provider auth method is invalid.")
    if "status" in values and values["status"] not in _STATUSES:
        raise ValueError("Provider status is invalid.")
    auth_var_key = values.get("auth_var_key")
    if auth_var_key is not None:
        auth_var_key = str(auth_var_key)
        if (
            len(auth_var_key) > 64
            or any(character.isspace() for character in auth_var_key)
            or auth_var_key.lower().startswith(("sk-", "eaag"))
        ):
            raise ValueError(
                "auth_var_key must be the variable key name "
                "(e.g. DEEPSEEK_API_KEY), not the secret value itself."
            )


def _validate_variable(values: dict[str, Any]) -> None:
    allowed = {"var_key", "var_type", "description", "value", "is_secret", "status"}
    if not values.keys() <= allowed:
        raise ValueError("Provider variable contains an unsupported field.")
    if "var_type" in values and values["var_type"] not in _VAR_TYPES:
        raise ValueError("Provider variable type is invalid.")
    if "status" in values and values["status"] not in _VAR_STATUSES:
        raise ValueError("Provider variable status is invalid.")


def _history(
    provider_id: int,
    *,
    action: str,
    status: str | None = None,
    summary: str,
    var_key: str | None = None,
    error_detail: str | None = None,
    changed_by: str | None = None,
) -> None:
    insert_row("provider_history", {
        "provider_id": provider_id,
        "var_key": var_key,
        "action": action,
        "status": status,
        "summary": summary,
        "error_detail": error_detail,
        "changed_by": changed_by,
        "created_at": _now(),
    })


def _insert_noyau_event(
    cursor: Any,
    *,
    provider_id: int | None,
    provider_slug: str,
    var_key: str | None,
    source_layer: str,
    event_type: str,
    severity: str,
    error_code: str | None,
    message: str,
) -> None:
    cursor.execute(
        "INSERT INTO noyau_events "
        "(provider_id, provider_slug, var_key, source_layer, event_type, severity, "
        "error_code, message, created_at) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
        (
            provider_id,
            provider_slug,
            var_key,
            source_layer,
            event_type,
            severity,
            error_code,
            redact(message),
            _now(),
        ),
    )


def record_noyau_event(
    *,
    provider_id: int | None,
    provider_slug: str,
    var_key: str | None = None,
    source_layer: str,
    event_type: str,
    severity: str,
    error_code: str | None = None,
    message: str,
) -> None:
    if event_type not in {
        "ERROR", "RATE_LIMIT", "BAN_RISK", "ROTATED",
        "TEST_PASS", "TEST_FAIL", "INFO",
    }:
        raise ValueError("Noyau event type is invalid.")
    if severity not in {"INFO", "WARNING", "CRITICAL"}:
        raise ValueError("Noyau event severity is invalid.")
    insert_row("noyau_events", {
        "provider_id": provider_id,
        "provider_slug": provider_slug,
        "var_key": var_key,
        "source_layer": source_layer,
        "event_type": event_type,
        "severity": severity,
        "error_code": error_code,
        "message": redact(message),
        "created_at": _now(),
    })


def list_noyau_events(
    provider_id: int | None = None,
    severity: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    filters: dict[str, Any] = {}
    if provider_id is not None:
        filters["provider_id"] = provider_id
    if severity is not None:
        if severity not in {"INFO", "WARNING", "CRITICAL"}:
            raise ValueError("Noyau event severity is invalid.")
        filters["severity"] = severity
    return fetch_all(
        "noyau_events",
        filters or None,
        order_by="created_at DESC, id DESC",
        limit=max(1, min(int(limit), 500)),
    )


def list_all_provider_history(
    provider_id: int | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    filters = {"provider_id": provider_id} if provider_id is not None else None
    return [
        _history_public(row)
        for row in fetch_all(
            "provider_history",
            filters,
            order_by="created_at DESC, id DESC",
            limit=max(1, min(int(limit), 500)),
        )
    ]


def get_noyau_summary() -> dict[str, int]:
    provider_counts = run_query(
        """
        SELECT
            COUNT(*) AS total_providers,
            SUM(CASE WHEN status = 'ACTIVE' AND enabled = TRUE THEN 1 ELSE 0 END)
                AS active_providers,
            SUM(CASE WHEN status = 'FAILED' THEN 1 ELSE 0 END) AS failed_providers,
            SUM(CASE WHEN status = 'RATE_LIMITED' THEN 1 ELSE 0 END)
                AS rate_limited_providers,
            SUM(CASE WHEN status = 'DISABLED' OR enabled = FALSE THEN 1 ELSE 0 END)
                AS disabled_providers
        FROM external_providers
        """
    )
    event_counts = run_query(
        """
        SELECT
            SUM(CASE WHEN severity = 'CRITICAL' THEN 1 ELSE 0 END) AS critical_events,
            SUM(CASE WHEN severity = 'WARNING' THEN 1 ELSE 0 END) AS warning_events
        FROM noyau_events
        """
    )
    providers = provider_counts[0] if provider_counts else {}
    events = event_counts[0] if event_counts else {}
    return {
        key: int(providers.get(key) or 0)
        for key in (
            "total_providers", "active_providers", "failed_providers",
            "rate_limited_providers", "disabled_providers",
        )
    } | {
        key: int(events.get(key) or 0)
        for key in ("critical_events", "warning_events")
    }


def list_providers(owner_user_id: int | None = None) -> list[dict[str, Any]]:
    return [
        _provider_public(row)
        for row in fetch_all(
            "external_providers",
            {"owner_user_id": owner_user_id} if owner_user_id is not None else None,
            order_by="name ASC, id ASC",
        )
    ]


def get_provider(
    provider_id: int,
    owner_user_id: int | None = None,
) -> dict[str, Any] | None:
    filters: dict[str, Any] = {"id": provider_id}
    if owner_user_id is not None:
        filters["owner_user_id"] = owner_user_id
    rows = fetch_all("external_providers", filters, limit=1)
    return _provider_public(rows[0]) if rows else None


def get_provider_by_slug(
    slug: str,
    owner_user_id: int | None = None,
) -> dict[str, Any] | None:
    filters: dict[str, Any] = {"slug": slug.strip().lower()}
    if owner_user_id is not None:
        filters["owner_user_id"] = owner_user_id
    rows = fetch_all("external_providers", filters, limit=1)
    return _provider_public(rows[0]) if rows else None


def get_provider_presets() -> list[dict[str, Any]]:
    return [
        {
            "slug": "meta-production",
            "name": "Meta Ads Production",
            "category": "META",
            "base_url": "https://graph.facebook.com",
            "test_endpoint": "/me",
            "auth_method": "BEARER_HEADER",
            "auth_param_name": "Authorization",
            "auth_var_key": "META_ADS_TOKEN",
            "variables": [
                {
                    "key": "META_ADS_TOKEN",
                    "label": "Meta Ads access token",
                    "description": "Long-lived token for production ad accounts; create or manage it in Meta Business Settings under System Users.",
                    "is_secret": True,
                    "required": True,
                    "placeholder": "Paste the production access token",
                },
                {
                    "key": "META_APP_ID",
                    "label": "Meta App ID",
                    "description": "Numeric ID from your app's Meta for Developers dashboard.",
                    "is_secret": False,
                    "required": True,
                    "placeholder": "Your Meta App ID",
                },
                {
                    "key": "META_APP_SECRET",
                    "label": "Meta App Secret",
                    "description": "Secret from Meta for Developers under App Settings > Basic.",
                    "is_secret": True,
                    "required": True,
                    "placeholder": "Paste the Meta App Secret",
                },
                {
                    "key": "META_API_VERSION",
                    "label": "Meta API version",
                    "description": "Graph API version enabled for the app; see Meta for Developers > App Dashboard.",
                    "is_secret": False,
                    "required": True,
                    "default_value": "v21.0",
                    "placeholder": "v21.0",
                },
                {
                    "key": "META_BUSINESS_ID",
                    "label": "Meta Business ID",
                    "description": "Business portfolio ID shown in Meta Business Settings > Business Info.",
                    "is_secret": False,
                    "required": False,
                    "placeholder": "Your Business ID (optional)",
                },
            ],
        },
        {
            "slug": "meta-sandbox",
            "name": "Meta Sandbox",
            "category": "META",
            "base_url": "https://graph.facebook.com",
            "test_endpoint": "/me",
            "auth_method": "BEARER_HEADER",
            "auth_param_name": "Authorization",
            "auth_var_key": "META_SANDBOX_ADS_TOKEN",
            "variables": [
                {
                    "key": "META_SANDBOX_ADS_TOKEN",
                    "label": "Meta Sandbox access token",
                    "description": "Token reserved for the sandbox ad account; generate it in Meta Business Settings or the Graph API Explorer.",
                    "is_secret": True,
                    "required": True,
                    "placeholder": "Paste the sandbox access token",
                },
                {
                    "key": "META_SANDBOX_AD_ACCOUNT_ID",
                    "label": "Sandbox ad account ID",
                    "description": "Test ad account ID from Meta Business Settings > Accounts > Ad Accounts; include the act_ prefix.",
                    "is_secret": False,
                    "required": True,
                    "placeholder": "act_123456789",
                },
                {
                    "key": "META_PAGE_ID",
                    "label": "Meta Page ID",
                    "description": "Facebook Page ID shown in the Page's About section or Meta Business Suite.",
                    "is_secret": False,
                    "required": True,
                    "placeholder": "Your Page ID",
                },
                {
                    "key": "META_APP_ID",
                    "label": "Meta App ID",
                    "description": "Numeric ID from your app's Meta for Developers dashboard.",
                    "is_secret": False,
                    "required": True,
                    "placeholder": "Your Meta App ID",
                },
                {
                    "key": "META_APP_SECRET",
                    "label": "Meta App Secret",
                    "description": "Secret from Meta for Developers under App Settings > Basic.",
                    "is_secret": True,
                    "required": True,
                    "placeholder": "Paste the Meta App Secret",
                },
                {
                    "key": "META_API_VERSION",
                    "label": "Meta API version",
                    "description": "Graph API version enabled for the app; see Meta for Developers > App Dashboard.",
                    "is_secret": False,
                    "required": True,
                    "default_value": "v21.0",
                    "placeholder": "v21.0",
                },
            ],
        },
        {
            "slug": "meta-pages",
            "name": "Meta Pages FB/IG",
            "category": "META",
            "base_url": "https://graph.facebook.com",
            "test_endpoint": "/me",
            "auth_method": "BEARER_HEADER",
            "auth_param_name": "Authorization",
            "auth_var_key": "META_PAGE_TOKEN",
            "variables": [
                {
                    "key": "META_PAGE_TOKEN",
                    "label": "Meta Page access token",
                    "description": "Page access token from Meta Graph API Explorer or the connected Page in Meta Business Suite.",
                    "is_secret": True,
                    "required": True,
                    "placeholder": "Paste the Page access token",
                },
                {
                    "key": "META_PAGE_ID",
                    "label": "Meta Page ID",
                    "description": "Facebook Page ID shown in the Page's About section or Meta Business Suite.",
                    "is_secret": False,
                    "required": False,
                    "placeholder": "Your Page ID (optional)",
                },
                {
                    "key": "META_APP_ID",
                    "label": "Meta App ID",
                    "description": "Numeric ID from your app's Meta for Developers dashboard.",
                    "is_secret": False,
                    "required": True,
                    "placeholder": "Your Meta App ID",
                },
                {
                    "key": "META_APP_SECRET",
                    "label": "Meta App Secret",
                    "description": "Secret from Meta for Developers under App Settings > Basic.",
                    "is_secret": True,
                    "required": True,
                    "placeholder": "Paste the Meta App Secret",
                },
                {
                    "key": "META_API_VERSION",
                    "label": "Meta API version",
                    "description": "Graph API version enabled for the app; see Meta for Developers > App Dashboard.",
                    "is_secret": False,
                    "required": True,
                    "default_value": "v21.0",
                    "placeholder": "v21.0",
                },
            ],
        },
        {
            "slug": "meta-whatsapp",
            "name": "WhatsApp Cloud API",
            "category": "MESSAGING",
            "base_url": "https://graph.facebook.com",
            "test_endpoint": "/me",
            "auth_method": "BEARER_HEADER",
            "auth_param_name": "Authorization",
            "auth_var_key": "META_WHATSAPP_TOKEN",
            "variables": [
                {
                    "key": "META_WHATSAPP_TOKEN",
                    "label": "WhatsApp access token",
                    "description": "System user access token from Meta Business Settings with WhatsApp permissions.",
                    "is_secret": True,
                    "required": True,
                    "placeholder": "Paste the WhatsApp access token",
                },
                {
                    "key": "META_WHATSAPP_PHONE_ID_1",
                    "label": "WhatsApp Phone Number ID",
                    "description": "Phone Number ID shown in Meta for Developers > WhatsApp > API Setup.",
                    "is_secret": False,
                    "required": True,
                    "placeholder": "Your Phone Number ID",
                },
                {
                    "key": "META_WHATSAPP_VERIFY_TOKEN",
                    "label": "Webhook verify token",
                    "description": "Private verification phrase you choose when configuring the webhook in Meta for Developers.",
                    "is_secret": True,
                    "required": True,
                    "placeholder": "Choose a private verification phrase",
                },
                {
                    "key": "META_API_VERSION",
                    "label": "Meta API version",
                    "description": "Graph API version enabled for the app; see Meta for Developers > App Dashboard.",
                    "is_secret": False,
                    "required": True,
                    "default_value": "v21.0",
                    "placeholder": "v21.0",
                },
            ],
        },
        {
            "slug": "deepseek-ai",
            "name": "DeepSeek AI",
            "category": "AI",
            "base_url": "https://api.deepseek.com",
            "test_endpoint": "/models",
            "auth_method": "BEARER_HEADER",
            "auth_param_name": "Authorization",
            "auth_var_key": "DEEPSEEK_API_KEY",
            "variables": [
                {
                    "key": "DEEPSEEK_API_KEY",
                    "label": "DeepSeek API key",
                    "description": "Create or copy an API key from the DeepSeek Platform console under API Keys.",
                    "is_secret": True,
                    "required": True,
                    "placeholder": "Paste the DeepSeek API key",
                },
                {
                    "key": "DEEPSEEK_MODEL",
                    "label": "DeepSeek model",
                    "description": "Model name supported by your DeepSeek account; see the DeepSeek API documentation.",
                    "is_secret": False,
                    "required": True,
                    "default_value": "deepseek-chat",
                    "placeholder": "deepseek-chat",
                },
            ],
        },
    ]


def create_provider(
    values: dict[str, Any],
    *,
    changed_by: str | None = None,
    owner_user_id: int | None = None,
) -> dict[str, Any]:
    data = dict(values)
    slug = str(data.get("slug") or "").strip().lower()
    name = str(data.get("name") or "").strip()
    if not slug or not name:
        raise ValueError("Provider slug and name are required.")
    data["slug"] = slug
    data["name"] = name
    data.setdefault("category", "CUSTOM")
    data.setdefault("status", "UNTESTED")
    data.setdefault("enabled", True)
    data.setdefault("auth_method", "NONE")
    data["owner_user_id"] = owner_user_id
    _validate_provider(data)
    insert_row("external_providers", data)
    created = (
        get_provider_by_slug(slug)
        if owner_user_id is None
        else get_provider_by_slug(slug, owner_user_id)
    )
    if created is None:
        raise RuntimeError("The saved provider could not be loaded.")
    _history(
        int(created["id"]),
        action="CREATED",
        status=str(created["status"]),
        summary="External provider created.",
        changed_by=changed_by,
    )
    return created


def update_provider(
    provider_id: int,
    values: dict[str, Any],
    *,
    changed_by: str | None = None,
    owner_user_id: int | None = None,
) -> dict[str, Any] | None:
    data = dict(values)
    if "slug" in data:
        data["slug"] = str(data["slug"]).strip().lower()
    if "name" in data:
        data["name"] = str(data["name"]).strip()
    if "name" in data and not data["name"]:
        raise ValueError("Provider name must not be empty.")
    if "slug" in data and not data["slug"]:
        raise ValueError("Provider slug must not be empty.")
    _validate_provider(data)
    timestamp = _now()

    def persist(cursor: Any) -> dict[str, Any] | None:
        where = "id = %s"
        parameters: tuple[Any, ...] = (provider_id,)
        if owner_user_id is not None:
            where += " AND owner_user_id = %s"
            parameters += (owner_user_id,)
        cursor.execute(f"SELECT * FROM external_providers WHERE {where} FOR UPDATE", parameters)
        current = cursor.fetchone()
        if current is None:
            return None
        cursor.execute(
            "INSERT INTO provider_history "
            "(provider_id, var_key, action, status, summary, error_detail, changed_by, created_at) "
            "VALUES (%s, NULL, 'UPDATED', %s, %s, %s, %s, %s)",
            (
                provider_id,
                str(data.get("status", current["status"])),
                "External provider updated.",
                None,
                changed_by,
                timestamp,
            ),
        )
        if data:
            data["updated_at"] = timestamp
            assignments = ", ".join(f"`{key}` = %s" for key in data)
            cursor.execute(
                f"UPDATE external_providers SET {assignments} WHERE {where}",
                [*data.values(), *parameters],
            )
        cursor.execute(f"SELECT * FROM external_providers WHERE {where}", parameters)
        updated = cursor.fetchone()
        if updated is None:
            return None
        public = dict(updated)
        public["enabled"] = bool(public.get("enabled"))
        public["variables"] = list_provider_variables(
            provider_id,
            owner_user_id=owner_user_id,
        )
        return public

    return run_transaction(persist)


def delete_provider(
    provider_id: int,
    *,
    changed_by: str | None = None,
    owner_user_id: int | None = None,
) -> bool:
    timestamp = _now()

    def persist(cursor: Any) -> bool:
        where = "id = %s"
        parameters: tuple[Any, ...] = (provider_id,)
        if owner_user_id is not None:
            where += " AND owner_user_id = %s"
            parameters += (owner_user_id,)
        cursor.execute(f"SELECT * FROM external_providers WHERE {where} FOR UPDATE", parameters)
        current = cursor.fetchone()
        if current is None:
            return False
        cursor.execute(
            "INSERT INTO provider_history "
            "(provider_id, var_key, action, status, summary, error_detail, changed_by, created_at) "
            "VALUES (%s, NULL, 'DELETED', %s, %s, %s, %s, %s)",
            (
                provider_id,
                str(current["status"]),
                "External provider deleted.",
                None,
                changed_by,
                timestamp,
            ),
        )
        cursor.execute(
            "DELETE FROM provider_variables WHERE provider_id = %s",
            (provider_id,),
        )
        cursor.execute(f"DELETE FROM external_providers WHERE {where}", parameters)
        return True

    return run_transaction(persist)


def list_provider_variables(
    provider_id: int,
    owner_user_id: int | None = None,
) -> list[dict[str, Any]]:
    filters: dict[str, Any] = {"provider_id": provider_id}
    if owner_user_id is not None:
        filters["owner_user_id"] = owner_user_id
    return [
        _mask(row)
        for row in fetch_all(
            "provider_variables",
            filters,
            order_by="var_key ASC, id ASC",
        )
    ]


def get_provider_variable(
    provider_id: int,
    var_id: int,
    owner_user_id: int | None = None,
) -> dict[str, Any] | None:
    filters: dict[str, Any] = {"id": var_id, "provider_id": provider_id}
    if owner_user_id is not None:
        filters["owner_user_id"] = owner_user_id
    rows = fetch_all(
        "provider_variables",
        filters,
        limit=1,
    )
    return _mask(rows[0]) if rows else None


def upsert_provider_variable(
    provider_id: int,
    values: dict[str, Any],
    *,
    changed_by: str | None = None,
    owner_user_id: int | None = None,
) -> dict[str, Any]:
    data = dict(values)
    var_key = str(data.pop("var_key", "") or "").strip()
    var_type = str(data.pop("var_type", "CONFIG") or "CONFIG").upper()
    if not var_key:
        raise ValueError("Provider variable key is required.")
    _validate_variable({"var_key": var_key, "var_type": var_type, **data})
    value = str(data.pop("value", "") or "")
    description = str(data.pop("description", "") or "")
    is_secret = bool(data.pop("is_secret", True))
    status = str(data.pop("status", "ACTIVE")).upper()
    if data:
        raise ValueError("Provider variable contains an unsupported field.")
    if not value and is_secret:
        raise ValueError("A provider variable value is required.")
    timestamp = _now()
    variable_filters: dict[str, Any] = {
        "provider_id": provider_id,
        "var_key": var_key,
    }
    if owner_user_id is not None:
        variable_filters["owner_user_id"] = owner_user_id
    existing = fetch_all(
        "provider_variables",
        variable_filters,
        limit=1,
    )

    if existing:
        var_id = int(existing[0]["id"])
        updates: dict[str, Any] = {
            "var_type": var_type,
            "description": description,
            "is_secret": is_secret,
            "status": status,
            "updated_at": timestamp,
        }
        if value:
            updates["encrypted_value"] = encrypt_secret(value) if is_secret else value
            updates["last4"] = value[-4:] if is_secret else ""
        run_query(
            "UPDATE provider_variables SET "
            + ", ".join(f"`{key}` = %s" for key in updates)
            + " WHERE id = %s",
            [*updates.values(), var_id],
            fetch=False,
        )
        action = "UPDATED"
    else:
        insert_row("provider_variables", {
            "owner_user_id": owner_user_id,
            "provider_id": provider_id,
            "var_key": var_key,
            "var_type": var_type,
            "description": description,
            "encrypted_value": encrypt_secret(value) if is_secret and value else (value if value else None),
            "last4": value[-4:] if is_secret and value else "",
            "is_secret": is_secret,
            "status": status,
            "created_at": timestamp,
            "updated_at": timestamp,
        })
        created_rows = fetch_all(
            "provider_variables",
            variable_filters,
            limit=1,
        )
        if not created_rows:
            raise RuntimeError("The saved provider variable could not be loaded.")
        var_id = int(created_rows[0]["id"])
        action = "CREATED"

    _history(
        provider_id,
        action=action,
        status=status,
        summary=f"Provider variable {var_key} {action.lower()}.",
        var_key=var_key,
        changed_by=changed_by,
    )
    return get_provider_variable(provider_id, var_id, owner_user_id) or {}


def update_provider_variable(
    provider_id: int,
    var_id: int,
    values: dict[str, Any],
    *,
    changed_by: str | None = None,
    owner_user_id: int | None = None,
) -> dict[str, Any] | None:
    variable_filters: dict[str, Any] = {"id": var_id, "provider_id": provider_id}
    if owner_user_id is not None:
        variable_filters["owner_user_id"] = owner_user_id
    current_rows = fetch_all(
        "provider_variables",
        variable_filters,
        limit=1,
    )
    if not current_rows:
        return None
    current = current_rows[0]
    merged = {
        "var_key": str(values.get("var_key") or current["var_key"]),
        "var_type": str(values.get("var_type") or current["var_type"]),
        "description": str(values.get("description") or ""),
        "is_secret": bool(values.get("is_secret", current["is_secret"])),
        "status": str(values.get("status") or current["status"]),
        "value": str(values.get("value") or ""),
    }
    return upsert_provider_variable(
        provider_id,
        merged,
        changed_by=changed_by,
        owner_user_id=owner_user_id,
    )


def delete_provider_variable(
    provider_id: int,
    var_id: int,
    *,
    changed_by: str | None = None,
    owner_user_id: int | None = None,
) -> bool:
    variable_filters: dict[str, Any] = {"id": var_id, "provider_id": provider_id}
    if owner_user_id is not None:
        variable_filters["owner_user_id"] = owner_user_id
    rows = fetch_all(
        "provider_variables",
        variable_filters,
        limit=1,
    )
    if not rows:
        return False
    var_key = str(rows[0]["var_key"])
    statement = "DELETE FROM provider_variables WHERE id = %s AND provider_id = %s"
    parameters: tuple[Any, ...] = (var_id, provider_id)
    if owner_user_id is not None:
        statement += " AND owner_user_id = %s"
        parameters += (owner_user_id,)
    run_query(statement, parameters, fetch=False)
    _history(
        provider_id,
        action="DELETED",
        status="ACTIVE",
        summary="Provider variable deleted.",
        var_key=var_key,
        changed_by=changed_by,
    )
    return True


def reveal_variable(
    provider_id: int,
    var_id: int,
    owner_user_id: int | None = None,
) -> dict[str, str] | None:
    variable_filters: dict[str, Any] = {"id": var_id, "provider_id": provider_id}
    if owner_user_id is not None:
        variable_filters["owner_user_id"] = owner_user_id
    rows = fetch_all(
        "provider_variables",
        variable_filters,
        limit=1,
    )
    if not rows:
        return None
    row = rows[0]
    encrypted = row.get("encrypted_value")
    if not encrypted:
        return None
    value = (
        decrypt_secret(str(encrypted))
        if bool(row.get("is_secret"))
        else str(encrypted)
    )
    return {"var_key": str(row["var_key"]), "value": value}


def list_provider_history(provider_id: int) -> list[dict[str, Any]]:
    return [
        _history_public(row)
        for row in fetch_all(
            "provider_history",
            {"provider_id": provider_id},
            order_by="created_at DESC, id DESC",
        )
    ]


def rotate_provider_variable(
    provider_id: int,
    var_id: int,
    new_value: str,
    reason: str,
    mark_old_status: str = "ROTATED",
    error_detail: str | None = None,
    changed_by: str | None = None,
    owner_user_id: int | None = None,
) -> dict[str, Any] | None:
    raw_reason = reason.strip()
    if not new_value or not new_value.strip():
        raise ValueError("A new provider variable value is required.")
    if not raw_reason:
        raise ValueError("A rotation reason is required.")
    if mark_old_status not in _VAR_STATUSES:
        raise ValueError("Provider variable status is invalid.")

    timestamp = _now()

    def persist(cursor: Any) -> dict[str, Any] | None:
        where_provider = "id = %s"
        provider_parameters: tuple[Any, ...] = (provider_id,)
        if owner_user_id is not None:
            where_provider += " AND owner_user_id = %s"
            provider_parameters += (owner_user_id,)
        cursor.execute(
            f"SELECT slug FROM external_providers WHERE {where_provider} FOR UPDATE",
            provider_parameters,
        )
        provider = cursor.fetchone()
        if provider is None:
            return None
        where_variable = "id = %s AND provider_id = %s"
        variable_parameters: tuple[Any, ...] = (var_id, provider_id)
        if owner_user_id is not None:
            where_variable += " AND owner_user_id = %s"
            variable_parameters += (owner_user_id,)
        cursor.execute(
            f"SELECT * FROM provider_variables WHERE {where_variable} FOR UPDATE",
            variable_parameters,
        )
        current = cursor.fetchone()
        if current is None:
            return None

        var_key = str(current["var_key"])
        previous_value = current.get("encrypted_value")
        previous_is_secret = bool(current.get("is_secret"))
        if previous_value and not previous_is_secret:
            previous_value = encrypt_secret(str(previous_value))
        safe_reason = _safe_rotation_text(raw_reason, new_value)
        safe_error_detail = _safe_rotation_text(error_detail or "", new_value)
        cursor.execute(
            "INSERT INTO provider_history "
            "(provider_id, var_key, action, status, summary, error_detail, "
            "previous_value_encrypted, previous_last4, previous_var_type, "
            "previous_is_secret, previous_status, changed_by, created_at) "
            "VALUES (%s, %s, 'ROTATED', %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (
                provider_id,
                var_key,
                mark_old_status,
                safe_reason,
                safe_error_detail or None,
                previous_value,
                str(current.get("last4") or "") or None,
                str(current.get("var_type") or ""),
                previous_is_secret,
                str(current.get("status") or ""),
                changed_by,
                timestamp,
            ),
        )
        cursor.execute(
            "UPDATE provider_variables "
            "SET encrypted_value = %s, last4 = %s, is_secret = TRUE, status = 'ACTIVE', "
            "updated_at = %s WHERE id = %s AND provider_id = %s"
            + (" AND owner_user_id = %s" if owner_user_id is not None else ""),
            (
                encrypt_secret(new_value),
                new_value[-4:],
                timestamp,
                var_id,
                provider_id,
                *((owner_user_id,) if owner_user_id is not None else ()),
            ),
        )
        _insert_noyau_event(
            cursor,
            provider_id=provider_id,
            provider_slug=str(provider["slug"]),
            var_key=var_key,
            source_layer="database.providers_repo",
            event_type="ROTATED",
            severity="INFO",
            error_code=None,
            message=f"Provider variable {var_key} rotated.",
        )
        cursor.execute(
            f"SELECT * FROM provider_variables WHERE {where_variable}",
            variable_parameters,
        )
        updated = cursor.fetchone()
        return _mask(dict(updated)) if updated is not None else None

    return run_transaction(persist)


def update_provider_test_result(
    provider_id: int,
    *,
    status: str,
    last_test_status: str,
    last_error: str | None,
    owner_user_id: int | None = None,
) -> dict[str, Any] | None:
    timestamp = _now()
    statement = (
        "UPDATE external_providers "
        "SET status = %s, last_tested_at = %s, last_test_status = %s, "
        "last_error = %s, updated_at = %s WHERE id = %s"
    )
    parameters: tuple[Any, ...] = (
        status, timestamp, last_test_status, last_error, timestamp, provider_id,
    )
    if owner_user_id is not None:
        statement += " AND owner_user_id = %s"
        parameters += (owner_user_id,)
    run_query(
        statement,
        parameters,
        fetch=False,
    )
    provider = get_provider(provider_id, owner_user_id)
    if provider is None:
        return None
    _history(
        provider_id,
        action="TEST_PASS" if last_test_status == "PASS" else "TEST_FAIL",
        status=status,
        summary="Generic provider test passed." if last_test_status == "PASS"
        else "Generic provider test failed.",
        error_detail=last_error,
    )
    return provider


def get_provider_runtime_config(
    category_or_slug: str,
    owner_user_id: int | None = None,
) -> dict[str, Any] | None:
    key = str(category_or_slug).strip().lower()
    if key:
        provider = (
            get_provider_by_slug(key)
            if owner_user_id is None
            else get_provider_by_slug(key, owner_user_id)
        )
        if provider is None and key.upper() in _CATEGORIES:
            rows = fetch_all(
                "external_providers",
                {
                    "category": key.upper(),
                    "enabled": True,
                    **(
                        {"owner_user_id": owner_user_id}
                        if owner_user_id is not None else {}
                    ),
                },
                order_by="updated_at DESC, id DESC",
                limit=1,
            )
            provider = _provider_public(rows[0]) if rows else None
    else:
        provider = None
    if (
        provider is None
        or not provider.get("enabled")
        or provider.get("status") == "DISABLED"
    ):
        return None
    variables: dict[str, str] = {}
    for variable in (
        list_provider_variables(int(provider["id"]))
        if owner_user_id is None
        else list_provider_variables(int(provider["id"]), owner_user_id)
    ):
        if variable.get("status") != "ACTIVE":
            continue
        revealed = (
            reveal_variable(int(provider["id"]), int(variable["id"]))
            if owner_user_id is None
            else reveal_variable(
                int(provider["id"]),
                int(variable["id"]),
                owner_user_id,
            )
        )
        if revealed:
            variables[revealed["var_key"]] = revealed["value"]
    return {
        "provider": provider,
        "variables": variables,
        **provider,
        **variables,
    }


def import_env_providers(
    *,
    changed_by: str | None = None,
    owner_user_id: int | None = None,
) -> list[dict[str, Any]]:
    config.reload_config()
    provider_specs = (
        {
            "slug": "meta-production",
            "name": "Meta Production",
            "category": "META",
            "base_url": "https://graph.facebook.com",
            "test_endpoint": "/me",
            "auth_method": "BEARER_HEADER",
            "auth_param_name": "Authorization",
            "auth_var_key": "META_ADS_TOKEN",
            "vars": (
                ("META_ADS_TOKEN", "META_ADS_TOKEN", "TOKEN"),
                ("META_ACCESS_TOKEN", "META_ACCESS_TOKEN", "TOKEN"),
                ("META_AD_ACCOUNT_ID", "META_AD_ACCOUNT_ID", "ID"),
                ("META_BUSINESS_ID", "META_BUSINESS_ID", "ID"),
                ("META_APP_ID", "META_APP_ID", "ID"),
                ("META_APP_SECRET", "META_APP_SECRET", "PASSWORD"),
                ("META_API_VERSION", "META_API_VERSION", "CONFIG"),
            ),
        },
        {
            "slug": "meta-sandbox",
            "name": "Meta Sandbox",
            "category": "META",
            "base_url": "https://graph.facebook.com",
            "test_endpoint": "/me",
            "auth_method": "BEARER_HEADER",
            "auth_param_name": "Authorization",
            "auth_var_key": "META_SANDBOX_ADS_TOKEN",
            "vars": (
                ("META_SANDBOX_ADS_TOKEN", "META_SANDBOX_ADS_TOKEN", "TOKEN"),
                ("META_SANDBOX_AD_ACCOUNT_ID", "META_SANDBOX_AD_ACCOUNT_ID", "ID"),
                ("META_APP_ID", "META_APP_ID", "ID"),
                ("META_APP_SECRET", "META_APP_SECRET", "PASSWORD"),
                ("META_API_VERSION", "META_API_VERSION", "CONFIG"),
                ("META_PAGE_ID", "META_PAGE_ID", "ID"),
            ),
        },
        {
            "slug": "meta-pages",
            "name": "Meta Pages",
            "category": "META",
            "base_url": "https://graph.facebook.com",
            "test_endpoint": "/me",
            "auth_method": "BEARER_HEADER",
            "auth_param_name": "Authorization",
            "auth_var_key": "META_PAGE_TOKEN",
            "vars": (
                ("META_PAGE_TOKEN", "META_PAGE_TOKEN", "TOKEN"),
                ("META_PAGE_ID", "META_PAGE_ID", "ID"),
                ("META_IG_ACCOUNT_ID", "META_IG_ACCOUNT_ID", "ID"),
                ("META_APP_ID", "META_APP_ID", "ID"),
                ("META_APP_SECRET", "META_APP_SECRET", "PASSWORD"),
                ("META_API_VERSION", "META_API_VERSION", "CONFIG"),
            ),
        },
        {
            "slug": "meta-whatsapp",
            "name": "Meta WhatsApp",
            "category": "MESSAGING",
            "base_url": "https://graph.facebook.com",
            "test_endpoint": "/me",
            "auth_method": "BEARER_HEADER",
            "auth_param_name": "Authorization",
            "auth_var_key": "META_WHATSAPP_TOKEN",
            "vars": (
                ("META_WHATSAPP_TOKEN", "META_WHATSAPP_TOKEN", "TOKEN"),
                ("META_WHATSAPP_VERIFY_TOKEN", "META_WHATSAPP_VERIFY_TOKEN", "TOKEN"),
                ("META_WHATSAPP_PHONE_ID_1", "META_WHATSAPP_PHONE_ID_1", "ID"),
                ("META_WHATSAPP_PHONE_ID_2", "META_WHATSAPP_PHONE_ID_2", "ID"),
                ("META_WHATSAPP_PHONE_ID_3", "META_WHATSAPP_PHONE_ID_3", "ID"),
            ),
        },
        {
            "slug": "deepseek-ai",
            "name": "DeepSeek AI",
            "category": "AI",
            "base_url": "https://api.deepseek.com",
            "test_endpoint": "/models",
            "auth_method": "BEARER_HEADER",
            "auth_param_name": "Authorization",
            "auth_var_key": "DEEPSEEK_API_KEY",
            "vars": (
                ("DEEPSEEK_API_KEY", "DEEPSEEK_API_KEY", "API_KEY"),
                ("DEEPSEEK_API_URL", "DEEPSEEK_API_URL", "CONFIG"),
                ("DEEPSEEK_MODEL", "DEEPSEEK_MODEL", "CONFIG"),
            ),
        },
        {
            "slug": "ai-provider",
            "name": "AI Provider",
            "category": "AI",
            "base_url": "",
            "test_endpoint": "",
            "auth_method": "BEARER_HEADER",
            "auth_param_name": "Authorization",
            "auth_var_key": "AI_PROVIDER",
            "vars": (
                ("GEMINI_API_KEY", "GEMINI_API_KEY", "API_KEY"),
                ("OPENAI_API_KEY", "OPENAI_API_KEY", "API_KEY"),
                ("ANTHROPIC_API_KEY", "ANTHROPIC_API_KEY", "API_KEY"),
                ("AI_PROVIDER", "AI_PROVIDER", "CONFIG"),
                ("AI_MODEL", "AI_MODEL", "CONFIG"),
            ),
        },
    )
    imported: list[dict[str, Any]] = []
    for spec in provider_specs:
        existing = (
            get_provider_by_slug(str(spec["slug"]))
            if owner_user_id is None
            else get_provider_by_slug(str(spec["slug"]), owner_user_id)
        )
        if existing is None:
            provider = create_provider({
                "slug": spec["slug"],
                "name": spec["name"],
                "category": spec["category"],
                "base_url": spec["base_url"],
                "test_endpoint": spec["test_endpoint"],
                "auth_method": spec["auth_method"],
                "auth_param_name": spec["auth_param_name"],
                "auth_var_key": spec["auth_var_key"],
                "status": "UNTESTED",
                "enabled": True,
            }, changed_by=changed_by, owner_user_id=owner_user_id)
            provider_id = int(provider["id"])
        else:
            provider_id = int(existing["id"])

        existing_keys = {
            str(variable["var_key"])
            for variable in (
                list_provider_variables(provider_id)
                if owner_user_id is None
                else list_provider_variables(provider_id, owner_user_id)
            )
        }
        for env_key, var_key, var_type in spec["vars"]:
            value = os.getenv(env_key, "").strip()
            if env_key == "META_API_VERSION" and not value:
                value = "v21.0"
            if env_key == "DEEPSEEK_MODEL" and not value:
                value = "deepseek-chat"
            if not value:
                continue
            if var_key in existing_keys:
                continue
            upsert_provider_variable(
                provider_id,
                {
                    "var_key": var_key,
                    "var_type": var_type,
                    "description": f"Imported from {env_key}.",
                    "value": value,
                    "is_secret": var_type in {"TOKEN", "API_KEY", "PASSWORD"},
                },
                changed_by=changed_by,
                owner_user_id=owner_user_id,
            )
            existing_keys.add(var_key)
        imported.append(
            get_provider(provider_id)
            if owner_user_id is None
            else get_provider(provider_id, owner_user_id) or {}
        )
    return imported
