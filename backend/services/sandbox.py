"""Safety checks and orchestration for explicit Sandbox ad creation."""

from backend.services.settings import control_settings
from backend.services.connections import (
    record_meta_error,
    resolve_sandbox_provider_options,
    sandbox_token_configured,
)
from backend.services.sync_service import EmergencyStopError
from providers.meta.client import MetaProviderError
from providers.meta.sandbox import create_test_ad


class SandboxAdsDisabledError(RuntimeError):
    error_code = "CONFIG_ERR"

    def __init__(self) -> None:
        super().__init__("Sandbox ad creation is disabled in operational settings.")


def _ensure_sandbox_creation_allowed() -> None:
    controls = control_settings()
    if controls["EMERGENCY_STOP"]:
        raise EmergencyStopError(
            "Sandbox ad creation is blocked while emergency stop is active."
        )
    if not controls["SANDBOX_ADS_ENABLED"]:
        raise SandboxAdsDisabledError()


def sandbox_status() -> dict[str, bool]:
    controls = control_settings()
    return {
        "token_configured": sandbox_token_configured(),
        "sandbox_ads_enabled": bool(controls["SANDBOX_ADS_ENABLED"]),
    }


def create_sandbox_ad() -> dict[str, str]:
    _ensure_sandbox_creation_allowed()
    options = None
    try:
        options = resolve_sandbox_provider_options()
        return create_test_ad(
            **(options or {}),
            before_request=_ensure_sandbox_creation_allowed,
        )
    except MetaProviderError as error:
        config_account = options.get("account_id") if options else None
        if config_account:
            record_meta_error(config_account, error, account_type="SANDBOX")
        raise
