"""Meta onboarding flows backed by the owner-scoped Noyau provider vault."""

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import time
from typing import Any
from urllib.parse import urlencode, urlsplit

import requests

from backend.services.capability_hub import register_socket
from backend.services.providers_registry import (
    create_external_provider,
    delete_external_provider,
    delete_external_provider_variable,
    list_external_providers,
    list_external_provider_variables,
    reveal_variable,
    update_external_provider,
    upsert_external_provider_variable,
)
from database.providers_repo import get_provider_by_slug
from providers.meta.client import MetaProviderError, meta_get, meta_get_all


_OAUTH_ENV = ("META_APP_ID", "META_APP_SECRET", "META_REDIRECT_URI")
_OAUTH_VARIABLE_KEYS = {
    "META_APP_ID": ("META_APP_ID", "APP_ID"),
    "META_APP_SECRET": ("META_APP_SECRET", "APP_SECRET"),
    "META_REDIRECT_URI": ("META_REDIRECT_URI", "REDIRECT_URI"),
    "PUBLIC_APP_URL": ("PUBLIC_APP_URL",),
}
_OAUTH_CALLBACK_PATH = "/api/meta-connect/oauth/callback"
_OAUTH_STATE_TTL_SECONDS = 600
_GRAPH_BASE_URL = "https://graph.facebook.com"
_OAUTH_DIALOG_URL = "https://www.facebook.com"
_SOCKET_SCOPES = (
    (
        "meta-connect-ads-pages-whatsapp",
        ("meta_ads_read", "meta_pages", "whatsapp_cloud"),
    ),
    ("meta-connect-ads-pages", ("meta_ads_read", "meta_pages")),
    ("meta-connect-ads-whatsapp", ("meta_ads_read", "whatsapp_cloud")),
    ("meta-connect-ads", ("meta_ads_read",)),
)

for _socket_prefix, _socket_capabilities in _SOCKET_SCOPES:
    register_socket({
        "preset": _socket_prefix,
        "slug_prefixes": (_socket_prefix,),
        "capabilities": list(_socket_capabilities),
        "required_vars": ["META_ACCESS_TOKEN"],
    })


class OAuthStateError(ValueError):
    """Raised when an OAuth state value is invalid, expired, or mis-bound."""


class OAuthConfigurationError(ValueError):
    """Raised when required Meta OAuth application settings are absent."""

    def __init__(self, missing: list[str]) -> None:
        self.missing = missing
        super().__init__(
            "Meta OAuth is not configured. Add these Noyau or environment settings: "
            + ", ".join(missing)
        )


def _noyau_oauth_configuration(owner_user_id: int | None) -> dict[str, str]:
    values: dict[str, str] = {}
    if owner_user_id is None:
        return values

    candidates: dict[str, list[tuple[int, str]]] = {
        key: [] for key in _OAUTH_VARIABLE_KEYS
    }
    for provider in list_external_providers(owner_user_id):
        category = str(provider.get("category") or "").upper()
        slug = str(provider.get("slug") or "").casefold()
        if (
            (category != "META" and not slug.startswith("meta"))
            or not provider.get("enabled")
            or str(provider.get("status") or "").upper() == "DISABLED"
        ):
            continue
        provider_id = int(provider["id"])
        for variable in list_external_provider_variables(provider_id, owner_user_id):
            if (
                str(variable.get("status") or "").upper() != "ACTIVE"
                or not variable.get("enabled", True)
            ):
                continue
            variable_key = str(variable.get("var_key") or "").upper()
            for config_key, aliases in _OAUTH_VARIABLE_KEYS.items():
                if variable_key in aliases:
                    candidates[config_key].append((provider_id, variable))

    for config_key, aliases in _OAUTH_VARIABLE_KEYS.items():
        for alias in aliases:
            for provider_id, variable in candidates[config_key]:
                if str(variable.get("var_key") or "").upper() != alias:
                    continue
                revealed = reveal_variable(
                    provider_id,
                    int(variable["id"]),
                    owner_user_id,
                )
                value = str((revealed or {}).get("value") or "").strip()
                if value:
                    values[config_key] = value
                    break
            if config_key in values:
                break
    return values


def _oauth_configuration(
    owner_user_id: int | None = None,
    request_origin: str | None = None,
) -> tuple[dict[str, str], list[str], str]:
    noyau_values = _noyau_oauth_configuration(owner_user_id)
    values = {
        key: noyau_values.get(key) or os.getenv(key, "").strip()
        for key in _OAUTH_ENV
    }
    values["PUBLIC_APP_URL"] = (
        noyau_values.get("PUBLIC_APP_URL")
        or os.getenv("PUBLIC_APP_URL", "").strip()
    )
    if not values["META_REDIRECT_URI"]:
        public_api_base_url = os.getenv("PUBLIC_API_BASE_URL", "").strip()
        if public_api_base_url:
            values["META_REDIRECT_URI"] = (
                f"{public_api_base_url.rstrip('/')}{_OAUTH_CALLBACK_PATH}"
            )
        elif request_origin:
            values["META_REDIRECT_URI"] = (
                f"{request_origin.rstrip('/')}{_OAUTH_CALLBACK_PATH}"
            )
    missing = [
        key for key in ("META_APP_ID", "META_APP_SECRET") if not values[key]
    ]
    source = (
        "noyau"
        if all(noyau_values.get(key) for key in ("META_APP_ID", "META_APP_SECRET"))
        else "env"
    )
    return values, missing, source


def oauth_status(owner_user_id: int | None = None) -> dict[str, Any]:
    _, missing, source = _oauth_configuration(owner_user_id)
    return {"configured": not missing, "missing": missing, "source": source}


def _state_secret(owner_user_id: int) -> str:
    values, _, _ = _oauth_configuration(owner_user_id)
    if not values["META_APP_SECRET"]:
        raise OAuthConfigurationError(["META_APP_SECRET"])
    return values["META_APP_SECRET"]


def _b64url(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")


def _b64url_decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def clean_oauth_return_origin(value: str | None) -> str | None:
    if (
        not isinstance(value, str)
        or not value
        or value != value.strip()
        or any(char.isspace() for char in value)
    ):
        return None
    if "\\" in value:
        return None
    try:
        parsed = urlsplit(value)
        hostname = parsed.hostname
        parsed.port
    except ValueError:
        return None
    if (
        parsed.scheme.lower() not in ("http", "https")
        or not parsed.netloc
        or not hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.path not in ("", "/")
        or parsed.query
        or parsed.fragment
    ):
        return None
    return f"{parsed.scheme.lower()}://{parsed.netloc}"


def create_oauth_state(
    owner_user_id: int,
    return_origin: str | None = None,
) -> str:
    if owner_user_id < 1:
        raise ValueError("A valid owner user ID is required.")
    if return_origin is not None:
        return_origin = clean_oauth_return_origin(return_origin)
        if return_origin is None:
            raise ValueError("A valid HTTP or HTTPS return origin is required.")
    secret = _state_secret(owner_user_id)
    state_payload: dict[str, Any] = {
        "owner_user_id": owner_user_id,
        "issued_at": int(time.time()),
        "nonce": secrets.token_urlsafe(32),
    }
    if return_origin:
        state_payload["return_origin"] = return_origin
    payload = json.dumps(state_payload, separators=(",", ":")).encode("utf-8")
    encoded = _b64url(payload)
    signature = hmac.new(
        secret.encode("utf-8"),
        encoded.encode("ascii"),
        hashlib.sha256,
    ).digest()
    return f"{encoded}.{_b64url(signature)}"


def _verify_oauth_state(
    state: str,
    owner_user_id: int | None = None,
) -> tuple[int, str | None]:
    try:
        encoded, supplied_signature = state.split(".", 1)
        payload = json.loads(_b64url_decode(encoded))
        signed_owner = int(payload["owner_user_id"])
        expected_signature = hmac.new(
            _state_secret(signed_owner).encode("utf-8"),
            encoded.encode("ascii"),
            hashlib.sha256,
        ).digest()
        if not hmac.compare_digest(
            expected_signature,
            _b64url_decode(supplied_signature),
        ):
            raise OAuthStateError("OAuth state is invalid.")
        issued_at = int(payload["issued_at"])
        nonce = str(payload["nonce"])
        age = int(time.time()) - issued_at
        if (
            signed_owner < 1
            or not nonce
            or age < -30
            or age > _OAUTH_STATE_TTL_SECONDS
            or (owner_user_id is not None and signed_owner != owner_user_id)
        ):
            raise OAuthStateError("OAuth state is invalid or expired.")
        return (
            signed_owner,
            clean_oauth_return_origin(payload.get("return_origin")),
        )
    except OAuthStateError:
        raise
    except OAuthConfigurationError:
        raise
    except (KeyError, TypeError, ValueError, UnicodeDecodeError, json.JSONDecodeError):
        raise OAuthStateError("OAuth state is invalid.") from None


def verify_oauth_state(state: str, owner_user_id: int | None = None) -> int:
    return _verify_oauth_state(state, owner_user_id)[0]


def verify_oauth_state_details(state: str) -> tuple[int, str | None]:
    return _verify_oauth_state(state)


def build_oauth_url(
    owner_user_id: int,
    include_whatsapp: bool = False,
    *,
    request_origin: str | None = None,
    return_origin: str | None = None,
) -> dict[str, Any]:
    values, missing, _ = _oauth_configuration(owner_user_id, request_origin)
    if not values["META_REDIRECT_URI"]:
        missing.append("META_REDIRECT_URI")
    if missing:
        return {"auth_url": None, "configured": False, "missing": missing}
    scopes = [
        "ads_read",
        "business_management",
        "pages_show_list",
        "pages_read_engagement",
    ]
    if include_whatsapp:
        scopes.append("whatsapp_business_management")
    state = create_oauth_state(owner_user_id, return_origin)
    query = urlencode(
        {
            "client_id": values["META_APP_ID"],
            "redirect_uri": values["META_REDIRECT_URI"],
            "response_type": "code",
            "scope": ",".join(scopes),
            "state": state,
        }
    )
    return {
        "auth_url": f"{_OAUTH_DIALOG_URL}/v26.0/dialog/oauth?{query}",
        "state": state,
        "configured": True,
        "missing": [],
    }


def _clean_id(value: Any) -> str:
    return str(value or "").strip()


def _limited_rows(rows: list[dict[str, Any]], fields: tuple[str, ...]) -> list[dict[str, Any]]:
    return [
        {key: row[key] for key in fields if row.get(key) is not None}
        for row in rows
        if isinstance(row, dict) and row.get("id") is not None
    ]


def _branch_warning(branch: str, *, whatsapp: bool = False) -> str:
    if whatsapp:
        return (
            f"{branch}: WhatsApp permission was not granted; Meta Ads and Pages "
            "can still be connected."
        )
    return f"{branch}: Meta could not load this asset list; check the related permission."


def discover_assets_from_token(
    access_token: str,
    api_version: str = "v26.0",
) -> dict[str, Any]:
    token = re.sub(
        r"^Bearer\s+",
        "",
        str(access_token or "").strip(),
        count=1,
        flags=re.IGNORECASE,
    ).strip()
    if not token:
        raise ValueError("A Meta access token is required.")

    warnings: list[str] = []
    profile: dict[str, Any] | None = None
    businesses: list[dict[str, Any]] = []
    ad_accounts: list[dict[str, Any]] = []
    pages: list[dict[str, Any]] = []
    whatsapp_accounts: list[dict[str, Any]] = []
    business_list_failed = False

    try:
        raw_profile = meta_get(
            "me",
            token,
            params={"fields": "id,name"},
            api_version=api_version,
        )
        profiles = _limited_rows([raw_profile], ("id", "name"))
        profile = profiles[0] if profiles else None
        if profile is None:
            warnings.append(_branch_warning("Profile"))
    except MetaProviderError:
        warnings.append(_branch_warning("Profile"))

    try:
        businesses = _limited_rows(
            meta_get_all(
                "me/businesses",
                token,
                params={"fields": "id,name"},
                api_version=api_version,
            ),
            ("id", "name"),
        )
    except MetaProviderError:
        business_list_failed = True

    try:
        raw_accounts = meta_get_all(
            "me/adaccounts",
            token,
            params={
                "fields": (
                    "id,account_id,name,currency,account_status,business{id,name}"
                ),
            },
            api_version=api_version,
        )
        ad_accounts = _limited_rows(
            raw_accounts,
            (
                "id", "account_id", "name", "currency", "account_status",
                "business",
            ),
        )
        for account in ad_accounts:
            business = account.get("business")
            if isinstance(business, dict):
                account["business"] = {
                    key: business[key]
                    for key in ("id", "name")
                    if business.get(key) is not None
                }
    except MetaProviderError:
        warnings.append(_branch_warning("Ad Accounts"))

    if not businesses:
        discovered_businesses: dict[str, dict[str, Any]] = {}
        for account in ad_accounts:
            business = account.get("business")
            if not isinstance(business, dict):
                continue
            business_id = _clean_id(business.get("id"))
            if business_id:
                discovered_businesses.setdefault(
                    business_id,
                    {
                        "id": business_id,
                        **(
                            {"name": business["name"]}
                            if business.get("name") is not None
                            else {}
                        ),
                    },
                )
        businesses = list(discovered_businesses.values())
        if not businesses and business_list_failed:
            warnings.append(_branch_warning("Businesses"))

    try:
        raw_pages = meta_get_all(
            "me/accounts",
            token,
            params={"fields": "id,name,category,access_token"},
            api_version=api_version,
        )
        pages = _limited_rows(raw_pages, ("id", "name", "category"))
    except MetaProviderError:
        warnings.append(_branch_warning("Pages"))

    for business in businesses:
        business_id = _clean_id(business.get("id"))
        try:
            found = meta_get_all(
                f"{business_id}/owned_whatsapp_business_accounts",
                token,
                params={"fields": "id,name"},
                api_version=api_version,
            )
            whatsapp_accounts.extend(
                {
                    **asset,
                    "business_id": business_id,
                }
                for asset in _limited_rows(found, ("id", "name"))
            )
        except MetaProviderError:
            warnings.append(
                _branch_warning(
                    f"WhatsApp Business Accounts for {business.get('name') or business_id}",
                    whatsapp=True,
                )
            )

    return {
        "profile": profile,
        "businesses": businesses,
        "ad_accounts": ad_accounts,
        "pages": pages,
        "whatsapp_accounts": whatsapp_accounts,
        "warnings": warnings,
    }


def _selected_ids(selected_assets: dict[str, Any], key: str) -> list[str]:
    values = selected_assets.get(key, [])
    if not isinstance(values, (list, tuple, set)):
        raise ValueError(f"{key} must be a list of asset IDs.")
    cleaned = list(dict.fromkeys(_clean_id(value) for value in values if _clean_id(value)))
    if len(cleaned) > 500:
        raise ValueError(f"{key} contains too many asset IDs.")
    return cleaned


def _normalize_ad_account_id(value: str) -> str:
    cleaned = re.sub(r"[\s-]+", "", value)
    if cleaned.isdigit():
        return f"act_{cleaned}"
    return cleaned


def _provider_slug(connection_name: str, capabilities: list[str]) -> str:
    name_part = re.sub(r"[^a-z0-9]+", "-", connection_name.lower()).strip("-") or "connection"
    cap_part = "-".join(
        short for capability, short in (
            ("meta_ads_read", "ads"),
            ("meta_pages", "pages"),
            ("whatsapp_cloud", "whatsapp"),
        )
        if capability in capabilities
    )
    prefix = f"meta-connect-{cap_part or 'ads'}"
    name_hash = hashlib.sha256(
        connection_name.casefold().encode("utf-8")
    ).hexdigest()[:8]
    name_part = name_part[: 128 - len(prefix) - len(name_hash) - 2].rstrip("-")
    return f"{prefix}-{name_part}-{name_hash}"


def _save_variable(
    provider_id: int,
    *,
    var_key: str,
    value: str,
    var_type: str,
    is_secret: bool = False,
    description: str,
    owner_user_id: int,
) -> None:
    upsert_external_provider_variable(
        provider_id,
        {
            "var_key": var_key,
            "var_type": var_type,
            "value": value,
            "is_secret": is_secret,
            "description": description,
        },
        changed_by="Meta onboarding",
        owner_user_id=owner_user_id,
    )


def save_discovered_connection(
    owner_user_id: int,
    connection_name: str,
    access_token: str,
    selected_assets: dict[str, Any],
) -> dict[str, Any]:
    if owner_user_id < 1:
        raise ValueError("A valid owner user ID is required.")
    name = str(connection_name or "").strip() or "My Meta App"
    if len(name) > 120:
        raise ValueError("Connection name must be 120 characters or fewer.")
    token = re.sub(
        r"^Bearer\s+",
        "",
        str(access_token or "").strip(),
        count=1,
        flags=re.IGNORECASE,
    ).strip()
    if not token:
        raise ValueError("A Meta access token is required.")

    discovered = discover_assets_from_token(token)
    if discovered["profile"] is None:
        raise ValueError("Meta could not verify this access token. Check it and try again.")
    businesses_by_id = {
        _clean_id(row.get("id")): row for row in discovered["businesses"]
    }
    ad_accounts_by_id: dict[str, dict[str, Any]] = {}
    for row in discovered["ad_accounts"]:
        graph_id = _clean_id(row.get("id"))
        account_id = _clean_id(row.get("account_id"))
        ad_accounts_by_id[graph_id] = row
        if account_id:
            ad_accounts_by_id[_normalize_ad_account_id(account_id)] = row
    pages_by_id = {_clean_id(row.get("id")): row for row in discovered["pages"]}
    wabas_by_id = {
        _clean_id(row.get("id")): row for row in discovered["whatsapp_accounts"]
    }

    selected_businesses = _selected_ids(selected_assets, "selected_business_ids")
    selected_ad_accounts = _selected_ids(selected_assets, "selected_ad_account_ids")
    selected_pages = _selected_ids(selected_assets, "selected_page_ids")
    selected_wabas = _selected_ids(selected_assets, "selected_waba_ids")
    selected_businesses = list(selected_businesses)
    for selected_account in selected_ad_accounts:
        account = ad_accounts_by_id.get(
            selected_account,
            ad_accounts_by_id.get(_normalize_ad_account_id(selected_account), {}),
        )
        business = account.get("business")
        business_id = _clean_id(
            business.get("id") if isinstance(business, dict) else None
        )
        if business_id and business_id not in selected_businesses:
            selected_businesses.append(business_id)

    unknown_businesses = set(selected_businesses) - businesses_by_id.keys()
    unknown_ad_accounts = {
        value for value in selected_ad_accounts
        if value not in ad_accounts_by_id
        and _normalize_ad_account_id(value) not in ad_accounts_by_id
    }
    unknown_pages = set(selected_pages) - pages_by_id.keys()
    unknown_wabas = set(selected_wabas) - wabas_by_id.keys()
    if unknown_businesses or unknown_ad_accounts or unknown_pages or unknown_wabas:
        raise ValueError("One or more selected Meta assets are no longer available.")

    raw_pages = meta_get_all(
        "me/accounts",
        token,
        params={"fields": "id,name,category,access_token"},
        api_version="v26.0",
    ) if selected_pages else []
    page_tokens = {
        _clean_id(page.get("id")): _clean_id(page.get("access_token"))
        for page in raw_pages
        if isinstance(page, dict) and page.get("id") is not None
    }
    if any(not page_tokens.get(page_id) for page_id in selected_pages):
        raise ValueError("Meta did not return a Page access token for a selected Page.")

    capabilities = ["meta_ads_read"]
    if selected_pages:
        capabilities.append("meta_pages")
    if selected_wabas:
        capabilities.append("whatsapp_cloud")
    slug = _provider_slug(name, capabilities)

    provider = get_provider_by_slug(slug, owner_user_id)
    if provider is None:
        provider = next(
            (
                item for item in list_external_providers(owner_user_id)
                if str(item.get("slug") or "").startswith("meta-connect-")
                and str(item.get("name") or "").casefold() == name.casefold()
            ),
            None,
        )
    provider_values = {
        "slug": slug,
        "name": name,
        "category": "META",
        "description": "Meta assets connected through OAuth or token discovery.",
        "job": "",
        "base_url": f"{_GRAPH_BASE_URL}/v26.0",
        "test_endpoint": "/me",
        "auth_method": "BEARER_HEADER",
        "auth_param_name": "Authorization",
        "auth_var_key": "META_ACCESS_TOKEN",
        "enabled": True,
    }
    created_new_provider = provider is None
    if created_new_provider:
        provider = create_external_provider(
            provider_values,
            changed_by="Meta onboarding",
            owner_user_id=owner_user_id,
        )
    else:
        provider = update_external_provider(
            int(provider["id"]),
            provider_values,
            changed_by="Meta onboarding",
            owner_user_id=owner_user_id,
        ) or provider
    provider_id = int(provider["id"])

    expected: dict[str, tuple[str, str, bool, str]] = {
        "META_ACCESS_TOKEN": (
            token, "TOKEN", True, "Meta user access token",
        ),
        "META_API_VERSION": (
            "v26.0", "CONFIG", False, "Meta Graph API version",
        ),
    }
    if discovered["profile"]:
        expected["META_PROFILE_ID"] = (
            _clean_id(discovered["profile"].get("id")),
            "ID",
            False,
            "Connected Meta profile ID",
        )
    if selected_businesses:
        expected["META_BUSINESS_IDS"] = (
            ",".join(selected_businesses),
            "CONFIG",
            False,
            "Selected Meta Business IDs",
        )
        expected["META_BUSINESS_ID"] = (
            selected_businesses[0],
            "ID",
            False,
            "Selected Meta Business ID",
        )
    if selected_ad_accounts:
        normalized_accounts = list(dict.fromkeys(
            _normalize_ad_account_id(value) for value in selected_ad_accounts
        ))
        expected["META_AD_ACCOUNT_IDS"] = (
            ",".join(normalized_accounts),
            "CONFIG",
            False,
            "Selected Meta Ad Account IDs",
        )
        expected["META_AD_ACCOUNT_ID"] = (
            normalized_accounts[0],
            "ID",
            False,
            "Selected Meta Ad Account ID",
        )
    if selected_pages:
        expected["META_PAGE_IDS"] = (
            ",".join(selected_pages),
            "CONFIG",
            False,
            "Selected Meta Page IDs",
        )
        expected["META_PAGE_ID"] = (
            selected_pages[0],
            "ID",
            False,
            "Selected Meta Page ID",
        )
        expected["META_PAGE_TOKEN"] = (
            page_tokens[selected_pages[0]],
            "TOKEN",
            True,
            "Primary selected Meta Page access token",
        )
        for page_id in selected_pages:
            key_suffix = re.sub(r"[^A-Za-z0-9_]", "_", page_id)[:40]
            expected[f"META_PAGE_TOKEN_{key_suffix}"] = (
                page_tokens[page_id],
                "TOKEN",
                True,
                f"Meta Page access token for Page {page_id}",
            )
    if selected_wabas:
        expected["META_WABA_IDS"] = (
            ",".join(selected_wabas),
            "CONFIG",
            False,
            "Selected WhatsApp Business Account IDs",
        )
        expected["META_WABA_ID"] = (
            selected_wabas[0],
            "ID",
            False,
            "Selected WhatsApp Business Account ID",
        )
        expected["META_WHATSAPP_TOKEN"] = (
            token,
            "TOKEN",
            True,
            "Meta token for the selected WhatsApp Business Account",
        )
    app_id = os.getenv("META_APP_ID", "").strip()
    if app_id:
        expected["META_APP_ID"] = (
            app_id, "ID", False, "Meta application ID",
        )

    owned_keys = {
        key for key in (
            "META_ACCESS_TOKEN", "META_API_VERSION", "META_PROFILE_ID",
            "META_BUSINESS_ID", "META_BUSINESS_IDS", "META_AD_ACCOUNT_ID",
            "META_AD_ACCOUNT_IDS", "META_PAGE_ID", "META_PAGE_IDS",
            "META_PAGE_TOKEN", "META_WABA_ID", "META_WABA_IDS",
            "META_WHATSAPP_TOKEN", "META_APP_ID",
        )
    }
    try:
        existing_variables = list_external_provider_variables(provider_id, owner_user_id)
        for variable in existing_variables:
            key = str(variable.get("var_key") or "")
            is_onboarding_asset = key in owned_keys or key.startswith("META_PAGE_TOKEN_")
            if is_onboarding_asset and key not in expected:
                delete_external_provider_variable(
                    provider_id,
                    int(variable["id"]),
                    changed_by="Meta onboarding",
                    owner_user_id=owner_user_id,
                )

        for var_key, (value, var_type, is_secret, description) in expected.items():
            _save_variable(
                provider_id,
                var_key=var_key,
                value=value,
                var_type=var_type,
                is_secret=is_secret,
                description=description,
                owner_user_id=owner_user_id,
            )
    except Exception as error:
        if created_new_provider:
            try:
                removed = delete_external_provider(
                    provider_id,
                    changed_by="Meta onboarding",
                    owner_user_id=owner_user_id,
                )
            except Exception as rollback_error:
                raise RuntimeError(
                    "Credential saving failed and the new connection could not be rolled back."
                ) from rollback_error
            if not removed:
                raise RuntimeError(
                    "Credential saving failed and the new connection could not be rolled back."
                ) from error
            raise RuntimeError(
                "Credential saving failed. The incomplete connection was removed."
            ) from error
        raise

    return {
        "provider_id": provider_id,
        "provider_name": name,
        "capabilities": capabilities,
        "selected_assets": {
            "business_ids": selected_businesses,
            "ad_account_ids": list(dict.fromkeys(
                _normalize_ad_account_id(value) for value in selected_ad_accounts
            )),
            "page_ids": selected_pages,
            "waba_ids": selected_wabas,
        },
        "warnings": discovered["warnings"],
    }


def _exchange_oauth_code(
    code: str,
    *,
    owner_user_id: int,
    request_origin: str | None = None,
    api_version: str = "v26.0",
) -> str:
    values, missing, _ = _oauth_configuration(owner_user_id, request_origin)
    if not values["META_REDIRECT_URI"]:
        missing.append("META_REDIRECT_URI")
    if missing:
        raise OAuthConfigurationError(missing)
    common = {
        "client_id": values["META_APP_ID"],
        "client_secret": values["META_APP_SECRET"],
        "redirect_uri": values["META_REDIRECT_URI"],
    }
    endpoint = f"{_GRAPH_BASE_URL}/{api_version}/oauth/access_token"
    try:
        response = requests.get(
            endpoint,
            params={**common, "code": code},
            timeout=15,
        )
        response.raise_for_status()
        short_lived = response.json().get("access_token")
        if not isinstance(short_lived, str) or not short_lived:
            raise ValueError("Meta did not return an access token.")
    except (requests.RequestException, ValueError, AttributeError):
        raise ValueError("Meta OAuth code exchange failed.") from None

    try:
        long_response = requests.get(
            endpoint,
            params={
                **common,
                "grant_type": "fb_exchange_token",
                "fb_exchange_token": short_lived,
            },
            timeout=15,
        )
        long_response.raise_for_status()
        long_lived = long_response.json().get("access_token")
        if isinstance(long_lived, str) and long_lived:
            return long_lived
    except (requests.RequestException, ValueError, AttributeError):
        pass
    return short_lived


def frontend_return_base_url(
    owner_user_id: int | None,
    request_origin: str,
    return_origin: str | None = None,
) -> str:
    values, _, _ = _oauth_configuration(owner_user_id)
    return (
        values["PUBLIC_APP_URL"]
        or clean_oauth_return_origin(return_origin)
        or clean_oauth_return_origin(request_origin)
        or request_origin
    ).rstrip("/")


def handle_oauth_callback(
    code: str,
    state: str,
    *,
    request_origin: str | None = None,
) -> dict[str, Any]:
    owner_user_id = verify_oauth_state(state)
    token = _exchange_oauth_code(
        code,
        owner_user_id=owner_user_id,
        request_origin=request_origin,
    )
    assets = discover_assets_from_token(token)
    saved = save_discovered_connection(
        owner_user_id,
        "My Meta App",
        token,
        {
            "selected_business_ids": [
                row["id"] for row in assets["businesses"]
            ],
            "selected_ad_account_ids": [
                row.get("id") or row.get("account_id")
                for row in assets["ad_accounts"]
            ],
            "selected_page_ids": [row["id"] for row in assets["pages"]],
            "selected_waba_ids": [
                row["id"] for row in assets["whatsapp_accounts"]
            ],
        },
    )
    return {
        "owner_user_id": owner_user_id,
        "provider_id": saved["provider_id"],
        "warnings": saved["warnings"],
    }
