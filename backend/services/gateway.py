from datetime import datetime, timezone
from time import perf_counter
from typing import Any, Callable, TypeVar

import config
from database.database import fetch_all
from database.repo import get_system_state
from database.traffic_repo import (
    count_traffic_window,
    record_traffic_event,
)


T = TypeVar("T")


class EmergencyStopError(RuntimeError):
    error_code = "CONFIG_ERR"

    def __init__(self, message: str = "External calls are blocked while emergency stop is active.") -> None:
        super().__init__(message)


class GatewayBlockedError(RuntimeError):
    status = 403
    error_code = "CONFIG_ERR"

    def __init__(self, message: str, status: int = 403) -> None:
        super().__init__(message)
        self.status = status


class GatewayRateLimitError(RuntimeError):
    status = 429
    error_code = "META_API_ERR"

    def __init__(self, message: str = "External provider rate limit reached.") -> None:
        super().__init__(message)


def _emergency_stopped() -> bool:
    config.reload_config()
    return bool(
        config.is_emergency_stopped()
        or get_system_state("emergency_stop", "false") == "true"
    )


def _error_details(error: BaseException) -> tuple[int | None, str, str]:
    status = getattr(error, "status_code", None)
    if status is None:
        status = getattr(error, "status", None)
    http_status = int(status) if isinstance(status, int) else None
    code = getattr(error, "error_code", None)
    error_code = str(code or error.__class__.__name__)[:64]
    summary = str(error).replace("\r", " ").replace("\n", " ").strip()
    return http_status, error_code, summary[:255]


def execute_external_call(
    provider_key: str,
    operation: str,
    fn: Callable[[], T],
    account_or_session: str | None = None,
    check_emergency_stop: bool = True,
) -> T:
    if check_emergency_stop and _emergency_stopped():
        raise EmergencyStopError()

    rules = fetch_all("external_traffic_rules", {"provider_key": provider_key}, limit=1)
    if not rules:
        normalized_key = provider_key.replace("_", "-")
        family_rules = [
            rule
            for rule in fetch_all("external_traffic_rules")
            if normalized_key.startswith(
                str(rule["provider_key"]).replace("_", "-") + "-",
            )
        ]
        if family_rules:
            rules = [
                max(
                    family_rules,
                    key=lambda rule: len(str(rule["provider_key"])),
                )
            ]
        else:
            raise GatewayBlockedError(
                f"Traffic rule for provider '{provider_key}' is not configured.",
            )
    rule = rules[0]
    if not bool(rule["enabled"]):
        raise GatewayBlockedError(f"Provider '{provider_key}' is disabled by Traffic & Shield.")
    if bool(rule["circuit_open"]):
        raise GatewayBlockedError(
            f"Circuit is open for provider '{provider_key}'.",
            503,
        )

    if count_traffic_window(provider_key, "OUTBOUND", 1, account_or_session) >= int(rule["max_per_minute"]):
        raise GatewayRateLimitError(
            f"Provider '{provider_key}' exceeded its per-minute limit.",
        )
    if count_traffic_window(provider_key, "OUTBOUND", 60, account_or_session) >= int(rule["max_per_hour"]):
        raise GatewayRateLimitError(
            f"Provider '{provider_key}' exceeded its hourly limit.",
        )

    started = perf_counter()
    try:
        result = fn()
        latency = max(0, int((perf_counter() - started) * 1000))
        record_traffic_event(
            provider_key,
            operation,
            direction="OUTBOUND",
            account_or_session=account_or_session,
            latency_ms=latency,
            success=True,
        )
        return result
    except BaseException as error:
        latency = max(0, int((perf_counter() - started) * 1000))
        http_status, error_code, summary = _error_details(error)
        record_traffic_event(
            provider_key,
            operation,
            direction="OUTBOUND",
            account_or_session=account_or_session,
            http_status=http_status,
            latency_ms=latency,
            success=False,
            error_code=error_code,
            error_summary=summary,
        )
        raise


def record_inbound_traffic(
    provider_key: str,
    operation: str,
    account_or_session: str | None = None,
    success: bool = True,
    error_code: str | None = None,
    error_summary: str | None = None,
) -> None:
    record_traffic_event(
        provider_key,
        operation,
        direction="INBOUND",
        account_or_session=account_or_session,
        success=success,
        error_code=error_code,
        error_summary=error_summary,
    )
