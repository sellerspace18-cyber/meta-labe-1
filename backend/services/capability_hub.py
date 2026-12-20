"""Capability registry and isolated runtime credential resolution for Noyau."""

from typing import Any

from database.providers_repo import (
    get_provider,
    list_provider_variables,
    list_providers,
    reveal_variable,
)


class CapabilityHubError(RuntimeError):
    def __init__(
        self,
        error_code: str,
        message: str,
        *,
        capability: str,
        provider_id: int | None = None,
    ) -> None:
        self.error_code = error_code
        self.capability = capability
        self.provider_id = provider_id
        super().__init__(message)


_SOCKETS: list[dict[str, Any]] = [
    {"preset": "openai", "slug_prefixes": ("openai",), "capabilities": ["ai_chat"], "required_vars": ["OPENAI_API_KEY"]},
    {"preset": "deepseek", "slug_prefixes": ("deepseek",), "capabilities": ["ai_chat"], "required_vars": ["DEEPSEEK_API_KEY"]},
    {"preset": "anthropic-claude", "slug_prefixes": ("anthropic-claude", "claude"), "capabilities": ["ai_chat"], "required_vars": ["ANTHROPIC_API_KEY"]},
    {"preset": "google-gemini", "slug_prefixes": ("google-gemini", "gemini"), "capabilities": ["ai_chat"], "required_vars": ["GEMINI_API_KEY"]},
    {"preset": "qwen-dashscope", "slug_prefixes": ("qwen",), "capabilities": ["ai_chat"], "required_vars": ["QWEN_API_KEY"]},
    {"preset": "meta-ads-business", "slug_prefixes": ("meta-ads", "meta-production", "meta-sandbox"), "capabilities": ["meta_ads_read"], "any_of_vars": ["META_ACCESS_TOKEN", "META_ADS_TOKEN", "META_SANDBOX_ADS_TOKEN"]},
    {"preset": "meta-page", "slug_prefixes": ("meta-page", "meta-pages"), "capabilities": ["meta_pages"], "any_of_vars": ["META_PAGE_TOKEN", "META_ACCESS_TOKEN", "META_ADS_TOKEN"]},
    {"preset": "whatsapp-cloud-api", "slug_prefixes": ("meta-whatsapp", "whatsapp"), "capabilities": ["whatsapp_cloud"], "any_of_vars": ["WHATSAPP_ACCESS_TOKEN", "META_WHATSAPP_TOKEN"]},
    {"preset": "custom-api", "categories": ("CUSTOM",), "capabilities": ["custom_http"]},
]


def register_socket(socket_def: dict[str, Any]) -> None:
    """Register a preset/capability manifest; adapters can then resolve it without core edits."""
    capabilities = socket_def.get("capabilities")
    if not isinstance(capabilities, (list, tuple)) or not all(
        isinstance(item, str) and item.strip() for item in capabilities
    ):
        raise ValueError("A socket must declare one or more capability IDs.")
    if not any(
        socket_def.get(key)
        for key in ("preset", "presets", "slug_prefixes", "categories")
    ):
        raise ValueError("A socket must declare a preset, slug prefix, or category.")
    manifest = dict(socket_def)
    manifest["capabilities"] = list(dict.fromkeys(item.strip() for item in capabilities))
    _SOCKETS.append(manifest)


def _socket_for(provider: dict[str, Any]) -> dict[str, Any] | None:
    slug = str(provider.get("slug") or "").strip().lower()
    category = str(provider.get("category") or "").strip().upper()
    for socket in _SOCKETS:
        prefixes = socket.get("slug_prefixes", ())
        if any(slug == prefix or slug.startswith(f"{prefix}-") for prefix in prefixes):
            return socket
        presets = socket.get("presets", ())
        if socket.get("preset") and (
            slug == socket["preset"] or slug.startswith(f"{socket['preset']}-")
        ):
            return socket
    for socket in _SOCKETS:
        if category in socket.get("categories", ()):
            return socket
    if category == "AI":
        return {"preset": "ai-provider", "capabilities": ["ai_chat"]}
    if category == "META":
        return {"preset": "meta-provider", "capabilities": ["meta_ads_read"]}
    if category == "MESSAGING":
        return {"preset": "messaging-provider", "capabilities": ["whatsapp_cloud"]}
    return None


def provider_capabilities(provider: dict[str, Any]) -> list[str]:
    socket = _socket_for(provider)
    return list(socket.get("capabilities", [])) if socket else []


def provider_preset(provider: dict[str, Any]) -> str:
    socket = _socket_for(provider)
    if socket and socket.get("preset"):
        return str(socket["preset"])
    return str(provider.get("slug") or "custom")


def _readiness(provider: dict[str, Any], owner_user_id: int) -> tuple[str, str | None]:
    socket = _socket_for(provider) or {}
    required = list(socket.get("required_vars", []))
    any_of = list(socket.get("any_of_vars", []))
    auth_key = str(provider.get("auth_var_key") or "")
    if auth_key and str(provider.get("auth_method") or "NONE") != "NONE":
        required.insert(0, auth_key)
    if not required and not any_of:
        return "ready", None
    variables = list_provider_variables(int(provider["id"]), owner_user_id)
    usable = {
        str(variable.get("var_key"))
        for variable in variables
        if variable.get("status") == "ACTIVE"
        and (not variable.get("is_secret") or variable.get("last4"))
    }
    if all(key in usable for key in required) and (
        not any_of or any(key in usable for key in any_of)
    ):
        return "ready", None
    return "missing_secret", "Add or reactivate the required credential in Noyau Connections."


def _safe_model(provider_id: int, owner_user_id: int, preset: str) -> str:
    defaults = {
        "openai": "gpt-4o-mini",
        "deepseek": "deepseek-chat",
        "anthropic-claude": "claude-3-5-sonnet-latest",
        "google-gemini": "gemini-2.5-flash",
        "qwen-dashscope": "qwen-plus",
    }
    for variable in list_provider_variables(provider_id, owner_user_id):
        if (
            variable.get("status") == "ACTIVE"
            and not variable.get("is_secret")
            and variable.get("var_key") in {"AI_MODEL_NAME", "DEEPSEEK_MODEL"}
        ):
            revealed = reveal_variable(provider_id, int(variable["id"]), owner_user_id)
            if revealed and str(revealed.get("value") or "").strip():
                return str(revealed["value"]).strip()
    return defaults.get(preset, "")


def list_active_for_capability(
    owner_user_id: int,
    capability: str,
) -> list[dict[str, Any]]:
    """Return sanitized enabled providers and credential readiness for one capability."""
    if not capability.strip():
        raise ValueError("Capability ID must not be empty.")
    active: list[dict[str, Any]] = []
    for provider in list_providers(owner_user_id):
        capabilities = provider_capabilities(provider)
        if capability not in capabilities:
            continue
        if not provider.get("enabled") or provider.get("status") == "DISABLED":
            continue
        readiness, guidance = _readiness(provider, owner_user_id)
        active.append({
            "provider_id": int(provider["id"]),
            "slug": str(provider.get("slug") or ""),
            "name": str(provider.get("name") or ""),
            "preset": provider_preset(provider),
            "base_url": provider.get("base_url"),
            "auth_method": str(provider.get("auth_method") or "NONE"),
            "model": _safe_model(int(provider["id"]), owner_user_id, provider_preset(provider)),
            "status": str(provider.get("status") or "UNTESTED"),
            "enabled": True,
            "capabilities": capabilities,
            "readiness": readiness,
            "ready": readiness == "ready",
            "message": guidance,
        })
    return active


def resolve_provider_runtime(
    owner_user_id: int,
    capability: str,
    provider_id: int | None = None,
) -> dict[str, Any]:
    """Resolve owned Noyau credentials at request time; secrets stay backend-only."""
    if provider_id is None:
        candidates = list_active_for_capability(owner_user_id, capability)
        candidate = next((item for item in candidates if item["ready"]), None)
        if candidate is None:
            if candidates:
                raise CapabilityHubError(
                    "missing_secret",
                    str(candidates[0].get("message") or "Add the required credential in Noyau Connections."),
                    capability=capability,
                    provider_id=int(candidates[0]["provider_id"]),
                )
            raise CapabilityHubError(
                "capability_unavailable",
                f"No enabled provider is available for {capability}. Add one in Noyau Connections.",
                capability=capability,
            )
        provider_id = int(candidate["provider_id"])

    provider = get_provider(provider_id, owner_user_id)
    if provider is None or capability not in provider_capabilities(provider):
        raise CapabilityHubError(
            "capability_unavailable",
            f"The selected provider is not available for {capability}. Choose a provider in Noyau Connections.",
            capability=capability,
            provider_id=provider_id,
        )
    if not provider.get("enabled") or provider.get("status") == "DISABLED":
        raise CapabilityHubError(
            "provider_disabled",
            "This provider is disabled. Enable it in Noyau Connections.",
            capability=capability,
            provider_id=provider_id,
        )

    variables: dict[str, str] = {}
    public_variables = list_provider_variables(provider_id, owner_user_id)
    for variable in public_variables:
        if variable.get("status") != "ACTIVE":
            continue
        revealed = reveal_variable(provider_id, int(variable["id"]), owner_user_id)
        if revealed and revealed.get("value") is not None:
            variables[str(revealed["var_key"])] = str(revealed["value"])

    readiness, guidance = _readiness(provider, owner_user_id)
    socket = _socket_for(provider) or {}
    required = list(socket.get("required_vars", []))
    any_of = list(socket.get("any_of_vars", []))
    auth_var_key = str(provider.get("auth_var_key") or "")
    if auth_var_key and str(provider.get("auth_method") or "NONE") != "NONE":
        required.insert(0, auth_var_key)
    has_required = all(variables.get(key, "").strip() for key in required) and (
        not any_of or any(variables.get(key, "").strip() for key in any_of)
    )
    if readiness != "ready" or not has_required:
        raise CapabilityHubError(
            "missing_secret",
            guidance or "Add the required credential in Noyau Connections.",
            capability=capability,
            provider_id=provider_id,
        )

    auth_method = str(provider.get("auth_method") or "NONE")
    auth_name = str(provider.get("auth_param_name") or "Authorization")
    credential = variables.get(auth_var_key, "").strip()
    headers: dict[str, str] = {"Content-Type": "application/json"}
    params: dict[str, str] = {}
    if auth_method == "BEARER_HEADER" and credential:
        headers[auth_name] = f"Bearer {credential}"
    elif auth_method == "CUSTOM_HEADER" and credential:
        headers[auth_name] = credential
    elif auth_method == "QUERY_PARAM" and credential:
        params[auth_name] = credential
    if provider_preset(provider) == "anthropic-claude":
        if variables.get("ANTHROPIC_API_KEY"):
            headers["x-api-key"] = variables["ANTHROPIC_API_KEY"]
        headers["anthropic-version"] = variables.get("ANTHROPIC_VERSION", "2023-06-01")
        if variables.get("ANTHROPIC_WORKSPACE_ID"):
            headers["anthropic-workspace-id"] = variables["ANTHROPIC_WORKSPACE_ID"]
    if provider_preset(provider) == "google-gemini":
        gemini_key = variables.get(auth_var_key, "").strip()
        if gemini_key:
            headers["x-goog-api-key"] = gemini_key

    return {
        "provider_id": int(provider_id),
        "slug": str(provider.get("slug") or ""),
        "name": str(provider.get("name") or ""),
        "preset": provider_preset(provider),
        "base_url": str(provider.get("base_url") or "").rstrip("/"),
        "auth_method": auth_method,
        "headers": headers,
        "params": params,
        "decrypted_vars": variables,
        "capabilities": provider_capabilities(provider),
    }
