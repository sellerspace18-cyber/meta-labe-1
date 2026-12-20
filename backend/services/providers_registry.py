"""Backend operations and generic test connections for external providers."""

import re
from copy import deepcopy
from typing import Any
from urllib.parse import urljoin

import httpx

from database.database import run_query
from database.providers_repo import (
    create_provider as create_provider_row,
    delete_provider as delete_provider_row,
    delete_provider_variable as delete_provider_variable_row,
    get_provider,
    get_provider_by_slug,
    get_provider_variable,
    get_noyau_summary as get_noyau_summary_row,
    list_all_provider_history,
    list_noyau_events as list_noyau_events_row,
    list_providers,
    list_provider_history,
    list_provider_variables,
    record_noyau_event,
    reveal_variable,
    rotate_provider_variable as rotate_provider_variable_row,
    update_provider as update_provider_row,
    update_provider_variable as update_provider_variable_row,
    update_provider_test_result,
    upsert_provider_variable as upsert_provider_variable_row,
)
from logger import redact
from backend.services.capability_hub import provider_capabilities


_QWEN_REGIONS = [
    {
        "value": "international",
        "label": "International / Singapore",
        "base_url": "https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
    },
    {
        "value": "china",
        "label": "China / Beijing",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
    },
    {
        "value": "us",
        "label": "US / Virginia",
        "base_url": "https://dashscope-us.aliyuncs.com/compatible-mode/v1",
    },
    {
        "value": "hong-kong",
        "label": "Hong Kong",
        "base_url": "https://cn-hongkong.dashscope.aliyuncs.com/compatible-mode/v1",
    },
]

_CONNECTION_PRESETS: list[dict[str, Any]] = [
    {
        "id": "meta-ads-business",
        "family": "META",
        "title": "Meta Ads & Business",
        "description": "Connect your Business Portfolio and ad accounts.",
        "icon": "bullhorn",
        "slug_prefix": "meta-ads",
        "category": "META",
        "base_url": "https://graph.facebook.com/v26.0",
        "test_endpoint": "/me",
        "auth_method": "BEARER_HEADER",
        "auth_param_name": "Authorization",
        "auth_var_key": "META_ACCESS_TOKEN",
        "fields": [
            {"key": "name", "label": "Connection Name", "required": True, "placeholder": "e.g., My Meta Ads", "description": "Choose a name you will recognize."},
            {"key": "access_token", "label": "Access Token", "required": True, "secret": True, "var_key": "META_ACCESS_TOKEN", "var_type": "TOKEN", "description": "Meta access token", "helper": "Best: System User Token (Employee role, Never expire) from Business Settings -> Users -> System Users. Required permissions: ads_read, business_management.", "placeholder": "Paste your Meta access token"},
            {"key": "business_id", "label": "Business ID (Optional)", "var_key": "META_BUSINESS_ID", "var_type": "ID", "description": "Meta Business ID", "helper": "Where do I find this? Business Settings -> Business Info. Needed to fetch a specific Business portfolio.", "placeholder": "Digits only"},
            {"key": "ad_account_id", "label": "Ad Account ID (Optional)", "var_key": "META_AD_ACCOUNT_ID", "var_type": "ID", "description": "Meta ad account ID", "helper": "Where do I find this? Ads Manager -> Account overview. Paste digits or act_123456; we will normalize it.", "placeholder": "e.g., 123456789"},
            {"key": "app_name", "label": "App Name", "advanced": True, "var_key": "META_APP_NAME", "var_type": "CONFIG", "description": "Meta app name", "default_value": "My Meta App", "placeholder": "My Meta App"},
            {"key": "app_id", "label": "App ID", "advanced": True, "var_key": "META_APP_ID", "var_type": "ID", "description": "Meta app ID", "helper": "Where do I find this? Meta for Developers -> App settings -> Basic."},
            {"key": "app_secret", "label": "App Secret", "advanced": True, "secret": True, "var_key": "META_APP_SECRET", "var_type": "PASSWORD", "description": "Meta app secret"},
            {"key": "api_version", "label": "API Version", "advanced": True, "var_key": "META_API_VERSION", "var_type": "CONFIG", "description": "Meta Graph API version", "default_value": "v26.0", "placeholder": "v26.0"},
        ],
    },
    {
        "id": "meta-page",
        "family": "META",
        "title": "Meta Page",
        "description": "Connect a Facebook Page.",
        "icon": "flag",
        "slug_prefix": "meta-page",
        "category": "META",
        "base_url": "https://graph.facebook.com/v26.0",
        "test_endpoint": "/{page_id}?fields=id,name",
        "auth_method": "BEARER_HEADER",
        "auth_param_name": "Authorization",
        "auth_var_key": "META_PAGE_TOKEN",
        "fields": [
            {"key": "name", "label": "Connection Name", "required": True, "placeholder": "e.g., My Facebook Page", "description": "Choose a name you will recognize."},
            {"key": "page_token", "label": "Access Token", "required": True, "secret": True, "var_key": "META_PAGE_TOKEN", "var_type": "TOKEN", "description": "Facebook Page access token", "helper": "Where do I find this? Use a Page Token or System User Token with pages_show_list and pages_read_engagement.", "placeholder": "Paste your Page access token"},
            {"key": "page_id", "label": "Page ID", "required": True, "var_key": "META_PAGE_ID", "var_type": "ID", "description": "Facebook Page ID", "helper": "Where do I find this? Open your Page's About/settings or Meta Business Suite. Enter the numeric Page ID.", "placeholder": "Digits only"},
            {"key": "api_version", "label": "API Version", "advanced": True, "var_key": "META_API_VERSION", "var_type": "CONFIG", "description": "Meta Graph API version", "default_value": "v26.0", "placeholder": "v26.0"},
        ],
    },
    {
        "id": "whatsapp-cloud-api",
        "family": "META",
        "title": "WhatsApp Cloud API",
        "description": "Connect an official WhatsApp Cloud API number.",
        "icon": "whatsapp",
        "icon_type": "brands",
        "slug_prefix": "meta-whatsapp",
        "category": "MESSAGING",
        "base_url": "https://graph.facebook.com/v26.0",
        "test_endpoint": "/{phone_number_id}?fields=id,display_phone_number,verified_name",
        "auth_method": "BEARER_HEADER",
        "auth_param_name": "Authorization",
        "auth_var_key": "WHATSAPP_ACCESS_TOKEN",
        "fields": [
            {"key": "name", "label": "Connection Name", "required": True, "placeholder": "e.g., Support WhatsApp", "description": "Choose a name you will recognize."},
            {"key": "access_token", "label": "Access Token", "required": True, "secret": True, "var_key": "WHATSAPP_ACCESS_TOKEN", "var_type": "TOKEN", "description": "WhatsApp Cloud API access token", "helper": "Where do I find this? Use a System User Token with business_management, whatsapp_business_messaging, and whatsapp_business_management.", "placeholder": "Paste your WhatsApp access token"},
            {"key": "phone_number_id", "label": "Phone Number ID", "required": True, "var_key": "WHATSAPP_PHONE_NUMBER_ID", "var_type": "ID", "description": "WhatsApp Phone Number ID", "helper": "Where do I find this? Meta App -> WhatsApp -> API Setup. This is NOT your phone number; copy the Phone Number ID.", "placeholder": "Digits only"},
            {"key": "waba_id", "label": "WhatsApp Business Account ID (WABA / Messaging Account ID)", "required": True, "var_key": "WHATSAPP_WABA_ID", "var_type": "ID", "description": "WhatsApp Business Account ID", "helper": "Where do I find this? Copy the WhatsApp Business Account ID from Meta App -> WhatsApp -> API Setup."},
            {"key": "webhook_verify_token", "label": "Webhook Verify Token", "advanced": True, "secret": True, "var_key": "WHATSAPP_WEBHOOK_VERIFY_TOKEN", "var_type": "TOKEN", "description": "WhatsApp webhook verify token"},
            {"key": "app_secret", "label": "App Secret", "advanced": True, "secret": True, "var_key": "WHATSAPP_APP_SECRET", "var_type": "PASSWORD", "description": "Meta app secret"},
            {"key": "api_version", "label": "API Version", "advanced": True, "var_key": "META_API_VERSION", "var_type": "CONFIG", "description": "Meta Graph API version", "default_value": "v26.0", "placeholder": "v26.0"},
        ],
    },
    {
        "id": "openai",
        "family": "AI",
        "title": "OpenAI",
        "description": "Connect OpenAI models.",
        "icon": "brain",
        "slug_prefix": "openai",
        "category": "AI",
        "base_url": "https://api.openai.com/v1",
        "test_endpoint": "/models",
        "auth_method": "BEARER_HEADER",
        "auth_param_name": "Authorization",
        "auth_var_key": "OPENAI_API_KEY",
        "default_model": "gpt-4o-mini",
        "fields": [
            {"key": "name", "label": "Connection Name", "required": True, "placeholder": "e.g., OpenAI Production", "description": "Choose a name you will recognize."},
            {"key": "api_key", "label": "API Key", "required": True, "secret": True, "var_key": "OPENAI_API_KEY", "var_type": "API_KEY", "description": "OpenAI API key", "helper": "Where do I find this? Create an API key in the OpenAI platform dashboard.", "placeholder": "sk-..."},
            {"key": "model_name", "label": "Default Model", "advanced": True, "var_key": "AI_MODEL_NAME", "var_type": "CONFIG", "description": "Default AI model", "default_value": "gpt-4o-mini"},
        ],
    },
    {
        "id": "deepseek",
        "family": "AI",
        "title": "DeepSeek",
        "description": "Connect DeepSeek models.",
        "icon": "brain",
        "slug_prefix": "deepseek",
        "category": "AI",
        "base_url": "https://api.deepseek.com",
        "test_endpoint": "/models",
        "auth_method": "BEARER_HEADER",
        "auth_param_name": "Authorization",
        "auth_var_key": "DEEPSEEK_API_KEY",
        "default_model": "deepseek-chat",
        "fields": [
            {"key": "name", "label": "Connection Name", "required": True, "placeholder": "e.g., DeepSeek Production", "description": "Choose a name you will recognize."},
            {"key": "api_key", "label": "API Key", "required": True, "secret": True, "var_key": "DEEPSEEK_API_KEY", "var_type": "API_KEY", "description": "DeepSeek API key", "helper": "Where do I find this? Create an API key in the DeepSeek platform account.", "placeholder": "Paste your DeepSeek API key"},
            {"key": "model_name", "label": "Default Model", "advanced": True, "var_key": "AI_MODEL_NAME", "var_type": "CONFIG", "description": "Default AI model", "default_value": "deepseek-chat"},
        ],
    },
    {
        "id": "anthropic-claude",
        "family": "AI",
        "title": "Anthropic Claude",
        "description": "Connect Claude models.",
        "icon": "brain",
        "slug_prefix": "anthropic-claude",
        "category": "AI",
        "base_url": "https://api.anthropic.com",
        "test_endpoint": "/v1/models",
        "auth_method": "CUSTOM_HEADER",
        "auth_param_name": "x-api-key",
        "auth_var_key": "ANTHROPIC_API_KEY",
        "default_model": "claude-3-5-sonnet-latest",
        "fields": [
            {"key": "name", "label": "Connection Name", "required": True, "placeholder": "e.g., Claude Production", "description": "Choose a name you will recognize."},
            {"key": "api_key", "label": "API Key", "required": True, "secret": True, "var_key": "ANTHROPIC_API_KEY", "var_type": "API_KEY", "description": "Anthropic API key", "helper": "Where do I find this? Create an API key in the Anthropic Console.", "placeholder": "Paste your Anthropic API key"},
            {"key": "anthropic_version", "label": "anthropic-version", "advanced": True, "var_key": "ANTHROPIC_VERSION", "var_type": "CONFIG", "description": "Anthropic API version", "default_value": "2026-10-21"},
            {"key": "anthropic_auth_method", "label": "API Key Authentication", "advanced": True, "input_type": "select", "default_value": "CUSTOM_HEADER", "options": [
                {"value": "CUSTOM_HEADER", "label": "x-api-key header"},
                {"value": "BEARER_HEADER", "label": "Bearer Authorization header"},
            ]},
            {"key": "anthropic_workspace_id", "label": "anthropic-workspace-id (Optional)", "advanced": True, "var_key": "ANTHROPIC_WORKSPACE_ID", "var_type": "ID", "description": "Anthropic workspace ID", "helper": "Where do I find this? Anthropic Console -> organization/workspace settings. Only needed for organization-scoped keys."},
            {"key": "model_name", "label": "Default Model", "advanced": True, "var_key": "AI_MODEL_NAME", "var_type": "CONFIG", "description": "Default AI model", "default_value": "claude-3-5-sonnet-latest"},
        ],
    },
    {
        "id": "google-gemini",
        "family": "AI",
        "title": "Google Gemini",
        "description": "Connect Gemini models.",
        "icon": "brain",
        "slug_prefix": "google-gemini",
        "category": "AI",
        "base_url": "https://generativelanguage.googleapis.com/v1beta",
        "test_endpoint": "/models",
        "auth_method": "CUSTOM_HEADER",
        "auth_param_name": "x-goog-api-key",
        "auth_var_key": "GEMINI_API_KEY",
        "default_model": "gemini-2.5-flash",
        "fields": [
            {"key": "name", "label": "Connection Name", "required": True, "placeholder": "e.g., Gemini Production", "description": "Choose a name you will recognize."},
            {"key": "api_key", "label": "API Key", "required": True, "secret": True, "var_key": "GEMINI_API_KEY", "var_type": "API_KEY", "description": "Google Gemini API key", "helper": "Where do I find this? Create a restricted API key in Google AI Studio. New keys may take ~1 minute to activate.", "placeholder": "Paste your Gemini API key"},
            {"key": "model_name", "label": "Default Model", "advanced": True, "var_key": "AI_MODEL_NAME", "var_type": "CONFIG", "description": "Default AI model", "default_value": "gemini-2.5-flash"},
        ],
    },
    {
        "id": "qwen-dashscope",
        "family": "AI",
        "title": "Qwen (Alibaba Model Studio / DashScope)",
        "description": "Connect Qwen models using your key's region.",
        "icon": "brain",
        "slug_prefix": "qwen-dashscope",
        "category": "AI",
        "base_url": _QWEN_REGIONS[0]["base_url"],
        "test_endpoint": "/models",
        "auth_method": "BEARER_HEADER",
        "auth_param_name": "Authorization",
        "auth_var_key": "QWEN_API_KEY",
        "default_model": "qwen-plus",
        "fields": [
            {"key": "name", "label": "Connection Name", "required": True, "placeholder": "e.g., Qwen Singapore", "description": "Choose a name you will recognize."},
            {"key": "region", "label": "Region", "required": True, "input_type": "select", "default_value": "international", "options": _QWEN_REGIONS, "description": "Select where your Qwen key was created."},
            {"key": "api_key", "label": "API Key", "required": True, "secret": True, "var_key": "QWEN_API_KEY", "var_type": "API_KEY", "description": "Qwen / DashScope API key", "helper": "Qwen keys are region-bound — picking the wrong region returns 401 invalid_api_key.", "placeholder": "Paste your DashScope API key"},
            {"key": "custom_base_url", "label": "Custom Workspace Base URL", "advanced": True, "input_type": "url", "placeholder": "https://{WorkspaceId}.{region}.maas.aliyuncs.com/compatible-mode/v1"},
            {"key": "model_name", "label": "Default Model", "advanced": True, "var_key": "AI_MODEL_NAME", "var_type": "CONFIG", "description": "Default AI model", "default_value": "qwen-plus"},
        ],
    },
    {
        "id": "custom-api",
        "family": "CUSTOM",
        "title": "Custom API",
        "description": "Connect any other API service.",
        "icon": "plug",
        "slug_prefix": "custom",
        "category": "CUSTOM",
        "base_url": "",
        "test_endpoint": "",
        "auth_method": "BEARER_HEADER",
        "auth_param_name": "Authorization",
        "auth_var_key": "API_KEY",
        "fields": [
            {"key": "name", "label": "Connection Name", "required": True, "placeholder": "e.g., My Service", "description": "Choose a name you will recognize."},
            {"key": "api_key", "label": "API Key / Token", "required": True, "secret": True, "var_key": "API_KEY", "var_type": "API_KEY", "description": "Service API key or token", "helper": "Where do I find this? Copy an API key or token from the service's account settings.", "placeholder": "Paste your API key or token"},
            {"key": "secret", "label": "Secret (Optional)", "advanced": True, "secret": True, "var_key": "API_SECRET", "var_type": "PASSWORD", "description": "Service API secret"},
            {"key": "base_url", "label": "Base URL", "advanced": True, "input_type": "url", "placeholder": "https://api.example.com"},
            {"key": "test_endpoint", "label": "Test Endpoint", "advanced": True, "input_type": "text", "placeholder": "/me"},
            {"key": "auth_method", "label": "Auth Method", "advanced": True, "input_type": "select", "default_value": "BEARER_HEADER", "options": [
                {"value": "BEARER_HEADER", "label": "Bearer Header"},
                {"value": "CUSTOM_HEADER", "label": "Custom Header"},
                {"value": "QUERY_PARAM", "label": "Query Parameter"},
                {"value": "NONE", "label": "No Authentication"},
            ]},
            {"key": "auth_param_name", "label": "Auth Header / Parameter Name", "advanced": True, "default_value": "Authorization", "placeholder": "Authorization"},
        ],
    },
]

_NUMERIC_ID_KEYS = {
    "META_BUSINESS_ID",
    "META_APP_ID",
    "META_PAGE_ID",
    "WHATSAPP_PHONE_NUMBER_ID",
    "WHATSAPP_WABA_ID",
    "META_WHATSAPP_PHONE_ID_1",
}
_AD_ACCOUNT_ID_KEYS = {"META_AD_ACCOUNT_ID", "META_SANDBOX_AD_ACCOUNT_ID"}


def get_connection_presets() -> list[dict[str, Any]]:
    return deepcopy(_CONNECTION_PRESETS)


def normalize_provider_value(var_key: str, value: str) -> str:
    cleaned = value.strip()
    cleaned = re.sub(r"^Bearer\s+", "", cleaned, count=1, flags=re.IGNORECASE).strip()
    if var_key in _NUMERIC_ID_KEYS | _AD_ACCOUNT_ID_KEYS:
        cleaned = re.sub(r"[\s-]+", "", cleaned)
    if var_key in {"META_AD_ACCOUNT_ID", "META_SANDBOX_AD_ACCOUNT_ID"}:
        if cleaned.startswith("act_"):
            digits = cleaned[4:]
        else:
            digits = cleaned
        if digits.isdigit():
            cleaned = f"act_{digits}"
    return cleaned


def build_connection_configuration(
    preset_id: str,
    values: dict[str, Any],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    preset = next((item for item in _CONNECTION_PRESETS if item["id"] == preset_id), None)
    if preset is None:
        raise ValueError("Choose a supported connection preset.")
    normalized = {
        str(key): str(value) if value is not None else ""
        for key, value in values.items()
    }
    for field in preset["fields"]:
        if field.get("required") and not normalized.get(field["key"], field.get("default_value", "")).strip():
            raise ValueError(f"{field['label']} is required.")
    name = normalized.get("name", "").strip()
    if not name:
        raise ValueError("Connection Name is required.")

    region = normalized.get("region", "international")
    region_config = next((item for item in _QWEN_REGIONS if item["value"] == region), None)
    if preset_id == "qwen-dashscope" and region_config is None:
        raise ValueError("Choose a supported Qwen region.")
    if preset_id == "custom-api" and not normalized.get("base_url", "").strip():
        raise ValueError("Base URL is required for Custom API. Enter it under Advanced (Optional).")

    api_version = normalized.get("api_version", "v26.0").strip() or "v26.0"
    api_version = api_version.lstrip("/")
    if not api_version.lower().startswith("v"):
        api_version = f"v{api_version}"
    base_url = str(preset["base_url"])
    if preset_id.startswith("meta-") or preset_id == "whatsapp-cloud-api":
        base_url = f"https://graph.facebook.com/{api_version.lstrip('/')}"
    elif preset_id == "qwen-dashscope":
        base_url = normalized.get("custom_base_url", "").strip() or str(region_config["base_url"])
    elif preset_id == "custom-api":
        base_url = normalized.get("base_url", "").strip()
    endpoint = str(preset["test_endpoint"])
    for key in ("page_id", "phone_number_id"):
        endpoint = endpoint.replace("{" + key + "}", normalize_provider_value(
            "META_PAGE_ID" if key == "page_id" else "WHATSAPP_PHONE_NUMBER_ID",
            normalized.get(key, ""),
        ))
    if preset_id == "custom-api":
        endpoint = normalized.get("test_endpoint", "").strip()
    if endpoint and not endpoint.startswith("/"):
        endpoint = f"/{endpoint}"

    slug_prefix = str(preset["slug_prefix"])
    slug_name = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "connection"
    slug = f"{slug_prefix}-{slug_name}"[:128].rstrip("-")
    suffix = 2
    while get_provider_by_slug(slug) is not None:
        suffix_text = f"-{suffix}"
        slug = f"{f'{slug_prefix}-{slug_name}'[:128 - len(suffix_text)]}{suffix_text}"
        suffix += 1

    auth_method = str(preset["auth_method"])
    auth_param_name = str(preset["auth_param_name"])
    if preset_id == "custom-api":
        auth_method = normalized.get("auth_method", auth_method)
        auth_param_name = normalized.get("auth_param_name", auth_param_name) or auth_param_name
    elif preset_id == "anthropic-claude":
        auth_method = normalized.get("anthropic_auth_method", auth_method)
        if auth_method == "BEARER_HEADER":
            auth_param_name = "Authorization"

    provider = {
        "slug": slug,
        "name": name,
        "category": preset["category"],
        "description": preset["title"],
        "job": "",
        "base_url": base_url,
        "test_endpoint": endpoint,
        "auth_method": auth_method,
        "auth_param_name": auth_param_name,
        "auth_var_key": preset["auth_var_key"],
        "enabled": True,
    }
    variables: list[dict[str, Any]] = []
    for field in preset["fields"]:
        var_key = field.get("var_key")
        if not var_key:
            continue
        value = normalized.get(field["key"], str(field.get("default_value") or "")).strip()
        if value:
            cleaned_value = normalize_provider_value(str(var_key), value)
            if var_key in _NUMERIC_ID_KEYS and not cleaned_value.isdigit():
                raise ValueError(f"{field['label']} must contain digits only.")
            if var_key in _AD_ACCOUNT_ID_KEYS and not re.fullmatch(r"act_\d+", cleaned_value):
                raise ValueError("Ad Account ID must contain digits, with or without the act_ prefix.")
            variables.append({
                "var_key": var_key,
                "var_type": field.get("var_type", "CONFIG"),
                "value": cleaned_value,
                "is_secret": bool(field.get("secret")),
                "description": field.get("description", field["label"]),
            })
    return provider, variables


def _connection_test_requests(
    provider: dict[str, Any],
    variables: dict[str, str],
    credential: str | None,
) -> list[tuple[str, dict[str, str], dict[str, str]]]:
    base_url = str(provider.get("base_url") or "").rstrip("/") + "/"
    endpoint = str(provider.get("test_endpoint") or "")
    url = urljoin(base_url, endpoint.lstrip("/"))
    headers: dict[str, str] = {}
    params: dict[str, str] = {}
    auth_method = str(provider.get("auth_method") or "NONE")
    auth_param_name = str(provider.get("auth_param_name") or "Authorization")
    cleaned_credential = normalize_provider_value(
        str(provider.get("auth_var_key") or ""),
        credential or "",
    )
    if auth_method == "BEARER_HEADER":
        headers["Authorization"] = f"Bearer {cleaned_credential}"
    elif auth_method == "QUERY_PARAM":
        params[auth_param_name] = cleaned_credential
    elif auth_method == "CUSTOM_HEADER":
        headers[auth_param_name] = cleaned_credential

    if "api.anthropic.com" in base_url:
        headers["anthropic-version"] = variables.get("ANTHROPIC_VERSION", "2026-10-21")
        workspace_id = variables.get("ANTHROPIC_WORKSPACE_ID")
        if workspace_id:
            headers["anthropic-workspace-id"] = workspace_id

    requests = [(url, headers, params)]
    if provider.get("category") == "META" and str(provider.get("slug", "")).startswith("meta-ads-"):
        version_root = base_url.rstrip("/")
        for key, path in (
            ("META_BUSINESS_ID", variables.get("META_BUSINESS_ID", "")),
            ("META_AD_ACCOUNT_ID", variables.get("META_AD_ACCOUNT_ID", "")),
        ):
            if path:
                requests.append((
                    f"{version_root}/{path}?fields=id,name",
                    dict(headers),
                    {},
                ))
    return requests


def _connection_test_error(provider: dict[str, Any], status_code: int) -> str:
    category = str(provider.get("category") or "")
    base_url = str(provider.get("base_url") or "")
    if status_code == 401:
        if "dashscope" in base_url or "maas.aliyuncs.com" in base_url:
            return "The API key is invalid or expired. Check that the selected Qwen region matches where the key was created."
        if "generativelanguage.googleapis.com" in base_url:
            return "The API key is invalid or expired. If you just created a Gemini key, wait about 1 minute and try again."
        return "The API key or access token is invalid or expired. Check the value and create a fresh credential if needed."
    if status_code == 403:
        if category in {"META", "MESSAGING"}:
            return "Meta denied access. Check the token permissions and assign the asset in Business Settings -> Users -> System Users -> Assign Assets (Ad Account, Page, or WABA)."
        return "The credential is valid, but this account is not allowed to use the requested API. Check its permissions or organization access."
    if status_code in {400, 404}:
        if category in {"META", "MESSAGING"}:
            return "Meta could not find this asset or endpoint. Check the ID format; for WhatsApp, use the Phone Number ID, not your actual phone number."
        return "The API could not find this endpoint. Check the Base URL and test endpoint in Advanced settings."
    if status_code == 429:
        return "The service is temporarily rate-limiting requests. Wait a little and try again."
    return f"The service returned HTTP {status_code}. Check the connection settings and the provider's status."


def create_guided_connection(
    preset_id: str,
    values: dict[str, Any],
    *,
    changed_by: str,
    owner_user_id: int | None = None,
) -> dict[str, Any]:
    provider_values, variables = build_connection_configuration(preset_id, values)
    provider = create_external_provider(
        provider_values,
        changed_by=changed_by,
        owner_user_id=owner_user_id,
    )
    try:
        for variable in variables:
            upsert_external_provider_variable(
                int(provider["id"]),
                variable,
                changed_by=changed_by,
                owner_user_id=owner_user_id,
            )
    except Exception as error:
        try:
            removed = delete_external_provider(
                int(provider["id"]),
                changed_by=changed_by,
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
    return provider


def list_external_providers(owner_user_id: int | None = None) -> list[dict[str, Any]]:
    return [
        {**provider, "capabilities": provider_capabilities(provider)}
        for provider in list_providers(owner_user_id)
    ]


def create_external_provider(
    values: dict[str, Any],
    *,
    changed_by: str,
    owner_user_id: int | None = None,
) -> dict[str, Any]:
    provider = create_provider_row(
        values,
        changed_by=changed_by,
        owner_user_id=owner_user_id,
    )
    _ensure_external_traffic_rule(provider)
    return provider


def _ensure_external_traffic_rule(provider: dict[str, Any]) -> None:
    capabilities = provider_capabilities(provider)
    is_ai = (
        "ai_chat" in capabilities
        or str(provider.get("category") or "").upper() == "AI"
    )
    limits = (15, 120) if is_ai else (20, 200)
    run_query(
        """
        INSERT IGNORE INTO external_traffic_rules
            (provider_key, enabled, max_per_minute, max_per_hour,
             circuit_open, consecutive_failures, updated_at)
        VALUES (%s, TRUE, %s, %s, FALSE, 0, UTC_TIMESTAMP())
        """,
        (provider["slug"], *limits),
        fetch=False,
    )


def update_external_provider(
    provider_id: int,
    values: dict[str, Any],
    *,
    changed_by: str,
    owner_user_id: int | None = None,
) -> dict[str, Any] | None:
    provider = update_provider_row(
        provider_id,
        values,
        changed_by=changed_by,
        owner_user_id=owner_user_id,
    )
    if provider and provider.get("enabled"):
        _ensure_external_traffic_rule(provider)
    return provider


def delete_external_provider(
    provider_id: int,
    *,
    changed_by: str,
    owner_user_id: int | None = None,
) -> bool:
    return delete_provider_row(
        provider_id,
        changed_by=changed_by,
        owner_user_id=owner_user_id,
    )


def get_external_provider(
    provider_id: int,
    owner_user_id: int | None = None,
) -> dict[str, Any] | None:
    return get_provider(provider_id, owner_user_id)


def list_external_provider_variables(
    provider_id: int,
    owner_user_id: int | None = None,
) -> list[dict[str, Any]]:
    return list_provider_variables(provider_id, owner_user_id)


def upsert_external_provider_variable(
    provider_id: int,
    values: dict[str, Any],
    *,
    changed_by: str,
    owner_user_id: int | None = None,
) -> dict[str, Any]:
    data = dict(values)
    if "var_key" in data and "value" in data:
        data["value"] = normalize_provider_value(
            str(data["var_key"]),
            str(data["value"] or ""),
        )
    return upsert_provider_variable_row(
        provider_id,
        data,
        changed_by=changed_by,
        owner_user_id=owner_user_id,
    )


def update_external_provider_variable(
    provider_id: int,
    var_id: int,
    values: dict[str, Any],
    *,
    changed_by: str,
    owner_user_id: int | None = None,
) -> dict[str, Any] | None:
    data = dict(values)
    if "value" in data:
        current = get_provider_variable(provider_id, var_id, owner_user_id)
        if current is not None:
            data["value"] = normalize_provider_value(
                str(data.get("var_key") or current["var_key"]),
                str(data["value"] or ""),
            )
    return update_provider_variable_row(
        provider_id,
        var_id,
        data,
        changed_by=changed_by,
        owner_user_id=owner_user_id,
    )


def delete_external_provider_variable(
    provider_id: int,
    var_id: int,
    *,
    changed_by: str,
    owner_user_id: int | None = None,
) -> bool:
    return delete_provider_variable_row(
        provider_id,
        var_id,
        changed_by=changed_by,
        owner_user_id=owner_user_id,
    )


def reveal_external_provider_variable(
    provider_id: int,
    var_id: int,
    owner_user_id: int | None = None,
) -> dict[str, str] | None:
    if get_provider_variable(provider_id, var_id, owner_user_id) is None:
        return None
    return reveal_variable(provider_id, var_id, owner_user_id)


def provider_history(
    provider_id: int,
    owner_user_id: int | None = None,
) -> list[dict[str, Any]] | None:
    if get_provider(provider_id, owner_user_id) is None:
        return None
    return list_provider_history(provider_id)


def rotate_external_provider_variable(
    provider_id: int,
    var_id: int,
    new_value: str,
    reason: str,
    *,
    mark_old_status: str = "ROTATED",
    error_detail: str | None = None,
    changed_by: str | None = None,
    owner_user_id: int | None = None,
) -> dict[str, Any] | None:
    current = get_provider_variable(provider_id, var_id, owner_user_id)
    if current is not None:
        new_value = normalize_provider_value(str(current["var_key"]), new_value)
    return rotate_provider_variable_row(
        provider_id,
        var_id,
        new_value,
        reason,
        mark_old_status=mark_old_status,
        error_detail=error_detail,
        changed_by=changed_by,
        owner_user_id=owner_user_id,
    )


def list_external_provider_events(
    *,
    provider_id: int | None = None,
    severity: str | None = None,
    limit: int = 100,
    owner_user_id: int | None = None,
) -> list[dict[str, Any]]:
    if owner_user_id is None:
        return list_noyau_events_row(
            provider_id=provider_id,
            severity=severity,
            limit=limit,
        )
    providers = (
        [get_provider(provider_id, owner_user_id)]
        if provider_id is not None
        else list_providers(owner_user_id)
    )
    provider_ids = [
        int(provider["id"])
        for provider in providers
        if provider is not None
    ]
    events = [
        event
        for owned_provider_id in provider_ids
        for event in list_noyau_events_row(
            provider_id=owned_provider_id,
            severity=severity,
            limit=500,
        )
    ]
    return sorted(
        events,
        key=lambda event: (str(event.get("created_at") or ""), int(event["id"])),
        reverse=True,
    )[: max(1, min(int(limit), 500))]


def list_external_provider_history(
    *,
    provider_id: int | None = None,
    limit: int = 100,
    owner_user_id: int | None = None,
) -> list[dict[str, Any]]:
    if owner_user_id is None:
        return list_all_provider_history(provider_id=provider_id, limit=limit)
    providers = (
        [get_provider(provider_id, owner_user_id)]
        if provider_id is not None
        else list_providers(owner_user_id)
    )
    history = [
        entry
        for provider in providers
        if provider is not None
        for entry in list_provider_history(int(provider["id"]))
    ]
    return sorted(
        history,
        key=lambda entry: (str(entry.get("created_at") or ""), int(entry["id"])),
        reverse=True,
    )[: max(1, min(int(limit), 500))]


def noyau_summary(owner_user_id: int | None = None) -> dict[str, int]:
    if owner_user_id is None:
        return get_noyau_summary_row()
    providers = list_providers(owner_user_id)
    events = list_external_provider_events(
        limit=500,
        owner_user_id=owner_user_id,
    )
    return {
        "total_providers": len(providers),
        "active_providers": sum(
            provider.get("status") == "ACTIVE" and provider.get("enabled")
            for provider in providers
        ),
        "failed_providers": sum(
            provider.get("status") == "FAILED" for provider in providers
        ),
        "rate_limited_providers": sum(
            provider.get("status") == "RATE_LIMITED" for provider in providers
        ),
        "disabled_providers": sum(
            provider.get("status") == "DISABLED" or not provider.get("enabled")
            for provider in providers
        ),
        "critical_events": sum(
            event.get("severity") == "CRITICAL" for event in events
        ),
        "warning_events": sum(
            event.get("severity") == "WARNING" for event in events
        ),
    }


def record_provider_api_error(
    provider_slug: str,
    error: Exception,
    *,
    source_layer: str,
    var_key: str | None = None,
) -> None:
    provider = get_provider_by_slug(provider_slug)
    provider_code = getattr(error, "code", None)
    status_code = getattr(error, "status_code", None)
    code = str(provider_code if provider_code is not None else status_code or "")
    error_code = str(getattr(error, "error_code", "") or "")
    if (
        code in {"190", "200", "401", "403"}
        or status_code in {401, 403}
        or error_code == "META_AUTH_200"
    ):
        event_type = "ERROR"
        severity = "CRITICAL"
        event_error_code = error_code or f"HTTP_{code}"
    elif code in {"80000", "4", "613", "429"} or status_code == 429:
        event_type = "RATE_LIMIT"
        severity = "WARNING"
        event_error_code = code or "HTTP_429"
    elif code in {"368", "459"}:
        event_type = "BAN_RISK"
        severity = "CRITICAL"
        event_error_code = code
    else:
        event_type = "ERROR"
        severity = "WARNING"
        event_error_code = error_code or code or "META_API_ERR"

    record_noyau_event(
        provider_id=int(provider["id"]) if provider else None,
        provider_slug=provider_slug,
        var_key=var_key,
        source_layer=source_layer,
        event_type=event_type,
        severity=severity,
        error_code=event_error_code,
        message=redact(str(error)),
    )


def test_external_provider(
    provider_id: int,
    owner_user_id: int | None = None,
) -> dict[str, Any]:
    provider = (
        get_provider(provider_id)
        if owner_user_id is None
        else get_provider(provider_id, owner_user_id)
    )
    if provider is None:
        raise LookupError("Provider was not found.")
    if not provider.get("enabled"):
        result = update_provider_test_result(
            provider_id,
            status="DISABLED",
            last_test_status="FAIL",
            last_error="Provider is disabled.",
            owner_user_id=owner_user_id,
        ) or provider
        record_noyau_event(
            provider_id=provider_id,
            provider_slug=str(provider["slug"]),
            source_layer="backend.services.providers_registry",
            event_type="TEST_FAIL",
            severity="WARNING",
            error_code="CONFIG_ERR",
            message="Provider is disabled.",
        )
        return result

    base_url = str(provider.get("base_url") or "").rstrip("/")
    endpoint = str(provider.get("test_endpoint") or "")
    url = f"{base_url}/{endpoint.lstrip('/')}" if endpoint else base_url
    if not url:
        result = update_provider_test_result(
            provider_id,
            status="FAILED",
            last_test_status="FAIL",
            last_error="Provider base URL is not configured.",
            owner_user_id=owner_user_id,
        ) or provider
        record_noyau_event(
            provider_id=provider_id,
            provider_slug=str(provider["slug"]),
            source_layer="backend.services.providers_registry",
            event_type="TEST_FAIL",
            severity="WARNING",
            error_code="CONFIG_ERR",
            message="Provider base URL is not configured.",
        )
        return result

    auth_method = str(provider.get("auth_method") or "NONE")
    auth_var_key = str(provider.get("auth_var_key") or "")
    credential: str | None = None
    variable_values: dict[str, str] = {}
    if auth_method != "NONE" and auth_var_key:
        variables = (
            list_provider_variables(provider_id)
            if owner_user_id is None
            else list_provider_variables(provider_id, owner_user_id)
        )
        for variable in variables:
            if str(variable["var_key"]) == auth_var_key:
                revealed = (
                    reveal_variable(provider_id, int(variable["id"]))
                    if owner_user_id is None
                    else reveal_variable(
                        provider_id,
                        int(variable["id"]),
                        owner_user_id,
                    )
                )
                if revealed:
                    credential = normalize_provider_value(
                        auth_var_key,
                        str(revealed["value"]),
                    )
                break
    variables = (
        list_provider_variables(provider_id)
        if owner_user_id is None
        else list_provider_variables(provider_id, owner_user_id)
    )
    for variable in variables:
        key = str(variable["var_key"])
        if key == auth_var_key:
            if credential:
                variable_values[key] = credential
            continue
        revealed = (
            reveal_variable(provider_id, int(variable["id"]))
            if owner_user_id is None
            else reveal_variable(provider_id, int(variable["id"]), owner_user_id)
        )
        if revealed:
            variable_values[key] = normalize_provider_value(
                key,
                str(revealed["value"]),
            )

    if auth_method != "NONE" and not credential:
        result = update_provider_test_result(
            provider_id,
            status="FAILED",
            last_test_status="FAIL",
            last_error=f"Auth variable {auth_var_key or 'N/A'} is not configured.",
            owner_user_id=owner_user_id,
        ) or provider
        record_noyau_event(
            provider_id=provider_id,
            provider_slug=str(provider["slug"]),
            var_key=auth_var_key or None,
            source_layer="backend.services.providers_registry",
            event_type="TEST_FAIL",
            severity="CRITICAL",
            error_code="META_AUTH_200",
            message="Provider authentication variable is not configured.",
        )
        return result

    requests = _connection_test_requests(provider, variable_values, credential)

    try:
        status_code = 200
        for request_url, headers, params in requests:
            response = httpx.get(
                request_url,
                headers=headers,
                params=params,
                timeout=10.0,
            )
            status_code = int(getattr(response, "status_code", 0))
            if not 200 <= status_code < 400:
                break
        if 200 <= status_code < 400:
            result = update_provider_test_result(
                provider_id,
                status="ACTIVE",
                last_test_status="PASS",
                last_error=None,
                owner_user_id=owner_user_id,
            ) or provider
            record_noyau_event(
                provider_id=provider_id,
                provider_slug=str(provider["slug"]),
                var_key=auth_var_key or None,
                source_layer="backend.services.providers_registry",
                event_type="TEST_PASS",
                severity="INFO",
                message="Provider connection test passed.",
            )
            return result
        if status_code == 429:
            status = "RATE_LIMITED"
            event_type = "RATE_LIMIT"
            severity = "WARNING"
            error_code = "HTTP_429"
        elif status_code in {401, 403}:
            status = "FAILED"
            event_type = "ERROR"
            severity = "CRITICAL"
            error_code = f"HTTP_{status_code}"
        else:
            status = "FAILED"
            event_type = "ERROR"
            severity = "WARNING"
            error_code = f"HTTP_{status_code}"
        detail = _connection_test_error(provider, status_code)
        result = update_provider_test_result(
            provider_id,
            status=status,
            last_test_status="FAIL",
            last_error=detail,
            owner_user_id=owner_user_id,
        ) or provider
        record_noyau_event(
            provider_id=provider_id,
            provider_slug=str(provider["slug"]),
            var_key=auth_var_key or None,
            source_layer="backend.services.providers_registry",
            event_type=event_type,
            severity=severity,
            error_code=error_code,
            message=redact(f"Provider connection test failed. {detail}"),
        )
        return result
    except httpx.HTTPError as error:
        detail = f"Could not reach the provider ({type(error).__name__}). Check the Base URL and network connection."
        result = update_provider_test_result(
            provider_id,
            status="FAILED",
            last_test_status="FAIL",
            last_error=detail,
            owner_user_id=owner_user_id,
        ) or provider
        record_noyau_event(
            provider_id=provider_id,
            provider_slug=str(provider["slug"]),
            var_key=auth_var_key or None,
            source_layer="backend.services.providers_registry",
            event_type="TEST_FAIL",
            severity="WARNING",
            error_code="META_API_ERR",
            message=redact(detail),
        )
        return result
    except Exception as error:
        detail = f"Could not complete the provider test ({type(error).__name__}). Check the connection configuration."
        result = update_provider_test_result(
            provider_id,
            status="FAILED",
            last_test_status="FAIL",
            last_error=detail,
            owner_user_id=owner_user_id,
        ) or provider
        record_noyau_event(
            provider_id=provider_id,
            provider_slug=str(provider["slug"]),
            var_key=auth_var_key or None,
            source_layer="backend.services.providers_registry",
            event_type="TEST_FAIL",
            severity="WARNING",
            error_code="META_API_ERR",
            message=redact(detail),
        )
        return result
