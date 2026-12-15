"""Database-controlled background auto-sync scheduler."""

import asyncio
from time import monotonic

import config
from backend.services.sync_service import EmergencyStopError, sync_enabled_accounts
from database import DatabaseError
from database.repo import get_system_state
from logger import ErrorCode, log_error
from providers.meta.client import MetaProviderError

_POLL_INTERVAL_SECONDS = 30


def _read_boolean_setting(key: str, default: bool) -> bool:
    value = get_system_state(key, str(default).lower())
    if value is None or value.lower() not in {"true", "false"}:
        raise ValueError("A persisted auto-sync setting is invalid.")
    return value.lower() == "true"


async def auto_sync_loop() -> None:
    next_run: float | None = None
    active_interval: int | None = None
    while True:
        await asyncio.sleep(_POLL_INTERVAL_SECONDS)
        try:
            config.reload_config()
            enabled = _read_boolean_setting("auto_sync_enabled", False)
            emergency_stop = (
                config.EMERGENCY_STOP
                or _read_boolean_setting("emergency_stop", False)
            )
            interval_value = get_system_state("auto_sync_interval_minutes", "30")
            interval = max(20, min(60, int(interval_value or "30")))
        except DatabaseError as error:
            log_error(ErrorCode(error.error_code), "backend.scheduler", error.message)
            continue
        except ValueError:
            log_error(
                ErrorCode.CONFIG_ERR,
                "backend.scheduler",
                "A persisted auto-sync setting is invalid; automatic sync is paused.",
            )
            continue

        if not enabled or emergency_stop:
            next_run = None
            active_interval = None
            continue
        if next_run is None or active_interval != interval:
            active_interval = interval
            next_run = monotonic() + interval * 60
            continue
        if monotonic() < next_run:
            continue

        try:
            await asyncio.to_thread(
                sync_enabled_accounts,
                "last_7d",
                source="auto",
            )
        except EmergencyStopError as error:
            log_error(ErrorCode.CONFIG_ERR, "backend.scheduler", error)
        except DatabaseError as error:
            log_error(ErrorCode(error.error_code), "backend.scheduler", error.message)
        except MetaProviderError as error:
            log_error(ErrorCode(error.error_code), "backend.scheduler", error)
        next_run = monotonic() + interval * 60
