"""Meta extraction requirements and Noyau remediation guidance."""

from copy import deepcopy
from typing import Any

from backend.services.error_tracker import sanitize_error_message
from backend.services.capability_hub import (
    CapabilityHubError,
    list_active_for_capability,
    resolve_provider_runtime,
)
from database.providers_repo import (
    get_provider,
    get_provider_runtime_config,
    list_provider_variables,
    reveal_variable,
)


_USER_TOKEN_KEYS = ("META_ACCESS_TOKEN", "META_ADS_TOKEN", "META_SANDBOX_ADS_TOKEN")
_NODE_CAPABILITIES: dict[str, dict[str, bool]] = {
    "profile": {"supports_discovery": True, "supports_ads_insights": False},
    "business": {"supports_discovery": True, "supports_ads_insights": False},
    "ad_account": {"supports_discovery": True, "supports_ads_insights": True},
    "page": {"supports_discovery": True, "supports_ads_insights": False},
    "campaign": {"supports_discovery": True, "supports_ads_insights": True},
    "adset": {"supports_discovery": True, "supports_ads_insights": True},
    "ad": {"supports_discovery": True, "supports_ads_insights": True},
    "creative": {"supports_discovery": False, "supports_ads_insights": False},
}
_NODE_REQUIREMENTS: dict[str, dict[str, Any]] = {
    "profile": {
        "required_id_field": None,
        "required_token_type": "user_or_system_user",
        "required_permissions": ["public_profile", "email"],
        "supported_children": ["businesses"],
        "noyau_provider_key": "meta-production",
        "noyau_variable_keys": ["META_ACCESS_TOKEN", "META_ADS_TOKEN", "META_API_VERSION"],
    },
    "business": {
        "required_id_field": "business_id",
        "required_token_type": "user_or_system_user",
        "required_permissions": ["business_management"],
        "supported_children": ["ad_accounts", "pages"],
        "noyau_provider_key": "meta-production",
        "noyau_variable_keys": [
            "META_ACCESS_TOKEN", "META_ADS_TOKEN", "META_BUSINESS_ID", "META_API_VERSION",
        ],
    },
    "ad_account": {
        "required_id_field": "ad_account_id",
        "required_token_type": "user_or_system_user",
        "required_permissions": ["ads_read", "business_management"],
        "supported_children": ["campaigns", "adsets", "ads"],
        "noyau_provider_key": "meta-production",
        "noyau_variable_keys": [
            "META_ACCESS_TOKEN", "META_ADS_TOKEN", "META_BUSINESS_ID",
            "META_AD_ACCOUNT_ID", "META_API_VERSION",
        ],
    },
    "page": {
        "required_id_field": "page_id",
        "required_token_type": "page",
        "required_permissions": ["pages_read_engagement", "pages_show_list"],
        "supported_children": [],
        "noyau_provider_key": "meta-pages",
        "noyau_variable_keys": [
            "META_PAGE_TOKEN", "META_PAGE_ID", "META_BUSINESS_ID", "META_API_VERSION",
        ],
    },
    "campaign": {
        "required_id_field": "campaign_id",
        "required_token_type": "user_or_system_user",
        "required_permissions": ["ads_read"],
        "supported_children": ["adsets", "ads"],
        "noyau_provider_key": "meta-production",
        "noyau_variable_keys": [
            "META_ACCESS_TOKEN", "META_ADS_TOKEN", "META_AD_ACCOUNT_ID", "META_API_VERSION",
        ],
    },
    "adset": {
        "required_id_field": "adset_id",
        "required_token_type": "user_or_system_user",
        "required_permissions": ["ads_read"],
        "supported_children": ["ads"],
        "noyau_provider_key": "meta-production",
        "noyau_variable_keys": [
            "META_ACCESS_TOKEN", "META_ADS_TOKEN", "META_AD_ACCOUNT_ID", "META_API_VERSION",
        ],
    },
    "ad": {
        "required_id_field": "ad_id",
        "required_token_type": "user_or_system_user",
        "required_permissions": ["ads_read"],
        "supported_children": ["creative"],
        "noyau_provider_key": "meta-production",
        "noyau_variable_keys": [
            "META_ACCESS_TOKEN", "META_ADS_TOKEN", "META_AD_ACCOUNT_ID", "META_API_VERSION",
        ],
    },
    "creative": {
        "required_id_field": "creative_id",
        "required_token_type": "user_or_system_user",
        "required_permissions": ["ads_read"],
        "supported_children": [],
        "noyau_provider_key": "meta-production",
        "noyau_variable_keys": ["META_ACCESS_TOKEN", "META_ADS_TOKEN", "META_API_VERSION"],
    },
}

_RATE_LIMIT_CODES = {"4", "17", "32", "429", "613", "80004"}
_DISCOVERY_ENDPOINTS = {
    "business": "/me/businesses",
    "ad_account": "/me/adaccounts",
    "page": "/me/accounts",
}
_TARGET_ID_KEYS = {
    "business": ("META_BUSINESS_ID", "BUSINESS_ID"),
    "ad_account": ("META_AD_ACCOUNT_ID", "AD_ACCOUNT_ID"),
    "page": ("META_PAGE_ID", "PAGE_ID"),
}


def _requirements(node_type: str) -> dict[str, Any]:
    try:
        return _NODE_REQUIREMENTS[node_type]
    except KeyError as error:
        raise ValueError(f"Unsupported Meta node_type: {node_type}") from error


def get_meta_requirements_catalog() -> dict[str, dict[str, Any]]:
    """Return a detached, serializable copy of every supported node contract."""
    return {
        node_type: {**deepcopy(spec), **_NODE_CAPABILITIES[node_type]}
        for node_type, spec in _NODE_REQUIREMENTS.items()
    }


def _fix_location(
    node_type: str,
    provider_id: int | None,
) -> dict[str, Any]:
    spec = _requirements(node_type)
    return {
        "section": "Noyau Connections",
        "route": "/ads-configuration",
        "provider_id": provider_id,
        "variable_keys": list(spec["noyau_variable_keys"]),
    }


def _error_code_and_status(exc_or_payload: Any) -> tuple[str | None, int | None, str]:
    code: Any = getattr(exc_or_payload, "meta_code", None)
    status: Any = getattr(exc_or_payload, "status_code", None)
    if status is None:
        status = getattr(exc_or_payload, "status", None)
    error_code = getattr(exc_or_payload, "error_code", None)
    message = str(exc_or_payload) if isinstance(exc_or_payload, BaseException) else ""
    payload = exc_or_payload
    if isinstance(payload, dict) and isinstance(payload.get("error"), dict):
        payload = payload["error"]
    if isinstance(payload, dict):
        code = payload.get("code", payload.get("error_code", code))
        status = payload.get("status", payload.get("status_code", status))
        error_code = payload.get("error_code", error_code)
        message = str(payload.get("message", payload.get("error_user_msg", "")))
    code_text = str(code) if code is not None else None
    try:
        status_number = int(status) if status is not None else None
    except (TypeError, ValueError):
        status_number = None
    return code_text, status_number, f"{error_code or ''} {message}".lower()


def classify_meta_error(
    exc_or_payload: Any,
    node_type: str,
    provider_id: int | None = None,
    *,
    step: str | None = None,
) -> dict[str, Any]:
    """Map Meta/gateway failures to safe, actionable Noyau guidance."""
    spec = _requirements(node_type)
    code, status, signal = _error_code_and_status(exc_or_payload)
    if isinstance(exc_or_payload, BaseException):
        error_type = type(exc_or_payload).__name__
        error_module = type(exc_or_payload).__module__.lower()
        error_code = str(getattr(exc_or_payload, "error_code", "") or "")
        is_persistence_error = (
            error_module.startswith(("mysql.", "pymysql", "mysqldb"))
            or error_code.startswith("DB_")
            or error_type == "DatabaseError"
        )
        is_local_error = isinstance(exc_or_payload, (TypeError, KeyError, ValueError))
        expected_missing_id = (
            isinstance(exc_or_payload, ValueError)
            and "id" in signal
            and any(phrase in signal for phrase in ("missing", "required", "empty"))
        )
        if is_persistence_error or is_local_error and not expected_missing_id:
            category = "persistence_error" if is_persistence_error else "internal_error"
            message = sanitize_error_message(
                f"{error_type}: {exc_or_payload}"
            )
            return {
                "code": category,
                "message": message,
                "missing_item": None,
                "how_to_fix": [
                    "Review the extraction error details and correct the local data or persistence issue.",
                    "Retry the extraction after the issue is resolved.",
                ],
                "fix_location": _fix_location(node_type, provider_id),
            }
    required_permission = (
        spec["required_permissions"][0] if spec["required_permissions"] else None
    )
    token_key = (
        "META_PAGE_TOKEN"
        if spec["required_token_type"] == "page"
        else "META_ACCESS_TOKEN"
    )

    if status == 503 or "circuit" in signal and "open" in signal:
        category = "circuit_open"
        message = "Meta extraction is temporarily blocked because the provider circuit is open."
        missing_item = None
        how_to_fix = [
            "Open Noyau Connections and review the Meta provider status.",
            "Wait for the circuit cooldown or resolve the provider issue, then retry.",
        ]
    elif code == "190":
        category = "expired_token"
        message = "The Meta token is expired, invalid, or revoked."
        missing_item = token_key
        how_to_fix = [
            "Generate or update the Meta token in Noyau Connections.",
            "Confirm the replacement token is active, then retry extraction.",
        ]
    elif code in _RATE_LIMIT_CODES or status == 429:
        category = "rate_limited"
        message = "Meta is rate-limiting this request."
        missing_item = None
        how_to_fix = [
            "Wait before retrying and reduce concurrent Meta extraction requests.",
            "If the issue persists, review the Meta app's rate-limit usage.",
        ]
    elif code in {"10", "200", "294"}:
        category = "missing_permission"
        message = "The Meta token is missing permission or the asset is not assigned."
        missing_item = required_permission
        how_to_fix = [
            "In Meta Business Settings, check System User → Assign Assets and assign this asset.",
            f"Grant the required read scope ({required_permission}) and retry.",
        ]
    elif code == "100":
        category = "invalid_parameter"
        message = (
            f"Meta rejected the {step or node_type} step for {node_type} because its ID format, "
            "parameters, or requested edge are invalid."
        )
        missing_item = spec["required_id_field"] or "supported ID"
        expected_id = (
            "a numeric account ID or act_<account_id>"
            if node_type == "ad_account"
            else "the exact Meta object ID for this node"
        )
        how_to_fix = [
            f"Check the {node_type} ID; expected {expected_id}.",
            "Confirm the selected node supports this request and retry.",
        ]
    elif "meta took too long to respond (timeout)" in signal:
        category = "meta_api_error"
        message = str(exc_or_payload)
        missing_item = None
        how_to_fix = [
            "Retry the request or select a shorter Date Preset (e.g., Last 7 days).",
        ]
    elif "token" in signal and any(
        phrase in signal for phrase in ("missing", "required", "not configured")
    ):
        category = "missing_token"
        message = "No active Meta access token is configured for this extraction."
        missing_item = token_key
        how_to_fix = [
            f"Add an active {token_key} variable in Noyau Connections.",
            "Confirm the provider is enabled, then retry extraction.",
        ]
    elif "id" in signal and any(
        phrase in signal for phrase in ("missing", "required", "empty")
    ):
        category = "missing_id"
        message = "A target ID required for this Meta node is missing."
        missing_item = spec["required_id_field"] or "id"
        how_to_fix = [
            f"Provide the {missing_item} for this node.",
            "Retry extraction after confirming the ID in Meta.",
        ]
    else:
        category = "meta_api_error"
        message = "Meta could not complete this extraction request."
        missing_item = None
        how_to_fix = [
            "Review the Meta provider connection and required permissions in Noyau Connections.",
            "Retry after correcting the connection or provider configuration.",
        ]

    return {
        "code": category,
        "message": message,
        "missing_item": missing_item,
        "how_to_fix": how_to_fix,
        "fix_location": _fix_location(node_type, provider_id),
    }


def _variable_map(registry: dict[str, Any]) -> dict[str, Any]:
    raw = registry.get("variables", {})
    if isinstance(raw, dict):
        return {str(key): value for key, value in raw.items()}
    if isinstance(raw, list):
        return {
            str(item.get("var_key")): item
            for item in raw
            if isinstance(item, dict) and item.get("var_key")
        }
    return {}


def _active_token_exists(
    node_type: str,
    provider_id: int | None,
    provider_slug: str,
    owner_user_id: int | None = None,
) -> tuple[bool, int | None]:
    spec = _requirements(node_type)
    token_keys = (
        (*_USER_TOKEN_KEYS, "META_PAGE_TOKEN")
        if spec["required_token_type"] == "page"
        else _USER_TOKEN_KEYS
    )
    if owner_user_id is not None and provider_id is None:
        capability = "meta_pages" if spec["required_token_type"] == "page" else "meta_ads_read"
        candidates = list_active_for_capability(owner_user_id, capability)
        candidate = next((item for item in candidates if item["ready"]), None)
        if candidate is None:
            return False, None
        resolved_id = int(candidate["provider_id"])
        try:
            runtime = resolve_provider_runtime(
                owner_user_id,
                capability,
                resolved_id,
            )
        except CapabilityHubError:
            return False, resolved_id
        values = runtime.get("decrypted_vars") or {}
        exists = any(
            str(values.get(key) or "").strip()
            for key in token_keys
        )
        return exists, resolved_id
    if provider_id is None:
        registry = (
            get_provider_runtime_config(provider_slug)
            if owner_user_id is None
            else get_provider_runtime_config(provider_slug, owner_user_id)
        )
        if not registry:
            return False, None
        provider = registry.get("provider", registry)
        resolved_id = provider.get("id") if isinstance(provider, dict) else None
        values = _variable_map(registry)
        exists = any(
            bool(
                item.get("value")
                if isinstance(item, dict)
                else item
            )
            for key, item in values.items()
            if key in token_keys
        )
        return exists, int(resolved_id) if resolved_id is not None else None

    provider = (
        get_provider(provider_id)
        if owner_user_id is None
        else get_provider(provider_id, owner_user_id)
    )
    if not provider or not provider.get("enabled") or provider.get("status") == "DISABLED":
        return False, provider_id
    variables = (
        list_provider_variables(provider_id)
        if owner_user_id is None
        else list_provider_variables(provider_id, owner_user_id)
    )
    for variable in variables:
        if variable.get("status") != "ACTIVE" or variable.get("var_key") not in token_keys:
            continue
        revealed = (
            reveal_variable(provider_id, int(variable["id"]))
            if owner_user_id is None
            else reveal_variable(
                provider_id,
                int(variable["id"]),
                owner_user_id,
            )
        )
        if revealed and str(revealed.get("value") or "").strip():
            return True, provider_id
    return False, provider_id


def _saved_target_id(
    node_type: str,
    provider_id: int | None,
    provider_slug: str,
    owner_user_id: int | None = None,
) -> bool:
    target_keys = _TARGET_ID_KEYS.get(node_type, ())
    if not target_keys:
        return False
    if provider_id is None:
        registry = (
            get_provider_runtime_config(provider_slug)
            if owner_user_id is None
            else get_provider_runtime_config(provider_slug, owner_user_id)
        )
        values = _variable_map(registry or {})
        return any(
            bool(item.get("value") if isinstance(item, dict) else item)
            for key, item in values.items()
            if key in target_keys
        )

    variables = (
        list_provider_variables(provider_id)
        if owner_user_id is None
        else list_provider_variables(provider_id, owner_user_id)
    )
    for variable in variables:
        if (
            variable.get("status") != "ACTIVE"
            or variable.get("var_key") not in target_keys
        ):
            continue
        revealed = (
            reveal_variable(provider_id, int(variable["id"]))
            if owner_user_id is None
            else reveal_variable(
                provider_id,
                int(variable["id"]),
                owner_user_id,
            )
        )
        if revealed and str(revealed.get("value") or "").strip():
            return True
    return False


def check_extraction_readiness(
    node_type: str,
    target_id: Any = None,
    provider_id: int | None = None,
    environment: str = "production",
    *,
    owner_user_id: int | None = None,
) -> dict[str, Any]:
    """Check ID and provider readiness without making an external Meta request."""
    spec = _requirements(node_type)
    if environment not in {"production", "sandbox", "demo"}:
        raise ValueError("environment must be production, sandbox, or demo")
    requirements = {**deepcopy(spec), **_NODE_CAPABILITIES[node_type]}
    issues: list[dict[str, Any]] = []

    provider_slug = spec["noyau_provider_key"]
    if environment == "sandbox" and spec["required_token_type"] != "page":
        provider_slug = "meta-sandbox"
    saved_target_id = _saved_target_id(
        node_type,
        provider_id,
        provider_slug,
        owner_user_id,
    )
    token_exists, resolved_provider_id = _active_token_exists(
        node_type,
        provider_id,
        provider_slug,
        owner_user_id,
    )
    target_missing = target_id is None or str(target_id).strip() == ""
    discovery_available = (
        _NODE_CAPABILITIES[node_type]["supports_discovery"]
        and target_missing
        and token_exists
    )
    if spec["required_id_field"] is not None and (
        target_missing and not saved_target_id and not discovery_available
    ):
        issue = classify_meta_error(
            ValueError("required id is missing"),
            node_type,
            provider_id,
        )
        issue["missing_item"] = spec["required_id_field"]
        issues.append(issue)

    if not token_exists:
        issue = classify_meta_error(
            RuntimeError("Meta access token is missing"),
            node_type,
            resolved_provider_id if resolved_provider_id is not None else provider_id,
        )
        issues.append(issue)

    requirements["noyau_provider_key"] = provider_slug
    return {
        "ready": not issues,
        "requirements": requirements,
        "issues": issues,
        "notes": (
            [
                (
                    f"Target discovery will run via {_DISCOVERY_ENDPOINTS[node_type]}."
                    if node_type in _DISCOVERY_ENDPOINTS
                    else "Target discovery will use owner-scoped stored hierarchy rows; "
                    "if none exist, ad accounts will be discovered first."
                )
            ]
            if discovery_available
            else []
        ),
    }
