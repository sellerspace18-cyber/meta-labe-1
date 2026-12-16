"""Safety checks and orchestration for explicit Sandbox ad creation."""

from backend.services.settings import control_settings
from backend.services.connections import (
    record_meta_error,
    resolve_sandbox_provider_options,
    sandbox_token_configured,
)
from backend.services.providers_registry import record_provider_api_error
from backend.services.sync_service import EmergencyStopError
from providers.meta.client import MetaAPIError, MetaProviderError
from providers.meta.sandbox import create_test_ad
from backend.services.gateway import execute_external_call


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
    options = resolve_sandbox_provider_options()
    try:
        if options is None:
            raise MetaAPIError(
                "The enabled Meta Sandbox provider is not configured in MySQL "
                "with an active sandbox ads token."
            )
        return execute_external_call(
            "meta_sandbox",
            "create_test_ad",
            lambda: create_test_ad(
                **options,
                before_request=_ensure_sandbox_creation_allowed,
            ),
            account_or_session=str(options.get("account_id") or ""),
        )
    except MetaProviderError as error:
        record_provider_api_error(
            "meta-sandbox",
            error,
            source_layer="backend.services.sandbox",
        )
        config_account = options.get("account_id") if options else None
        if config_account:
            record_meta_error(config_account, error, account_type="SANDBOX")
        raise
