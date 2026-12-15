"""Combine environment configuration and database-backed operational settings."""

from typing import Any

import config
from database.repo import (
    get_all_settings,
    get_system_state,
    set_setting,
    set_system_state,
)

OPERATIONAL_DEFAULTS: dict[str, str | float | int] = {
    "DEFAULT_DATE_PRESET": config.DEFAULT_DATE_PRESET,
    "ALERT_MAX_CPA": config.ALERT_MAX_CPA,
    "ALERT_MIN_SPEND": config.ALERT_MIN_SPEND,
    "ALERT_MAX_FREQUENCY": config.ALERT_MAX_FREQUENCY,
    "LOW_DATA_CLICKS": config.LOW_DATA_CLICKS,
}
CONTROL_DEFAULTS: dict[str, bool | int] = {
    "AUTO_SYNC_ENABLED": False,
    "AUTO_SYNC_INTERVAL_MINUTES": 30,
    "SANDBOX_ADS_ENABLED": False,
    "EMERGENCY_STOP": False,
}
_BOOLEAN_CONTROLS = {"AUTO_SYNC_ENABLED", "SANDBOX_ADS_ENABLED", "EMERGENCY_STOP"}


def control_settings() -> dict[str, bool | int]:
    config.reload_config()
    values: dict[str, bool | int] = {
        "AUTO_SYNC_ENABLED": False,
        "AUTO_SYNC_INTERVAL_MINUTES": 30,
        "SANDBOX_ADS_ENABLED": False,
        "EMERGENCY_STOP": config.EMERGENCY_STOP,
    }
    for key in ("AUTO_SYNC_ENABLED", "AUTO_SYNC_INTERVAL_MINUTES", "SANDBOX_ADS_ENABLED"):
        saved = get_system_state(key.lower())
        if saved is None:
            continue
        try:
            if key in _BOOLEAN_CONTROLS:
                if saved.lower() not in {"true", "false"}:
                    raise ValueError
                values[key] = saved.lower() == "true"
            else:
                values[key] = max(20, min(60, int(saved)))
        except ValueError as exc:
            raise ValueError("A persisted control setting is invalid.") from exc
    saved_emergency_stop = get_system_state(
        "emergency_stop",
        "true" if config.EMERGENCY_STOP else "false",
    )
    if saved_emergency_stop is not None:
        if saved_emergency_stop.lower() not in {"true", "false"}:
            raise ValueError("A persisted control setting is invalid.")
        values["EMERGENCY_STOP"] = (
            config.EMERGENCY_STOP or saved_emergency_stop.lower() == "true"
        )
    return values


def operational_settings() -> dict[str, str | float | int]:
    config.reload_config()
    values: dict[str, str | float | int] = {
        "DEFAULT_DATE_PRESET": config.DEFAULT_DATE_PRESET,
        "ALERT_MAX_CPA": config.ALERT_MAX_CPA,
        "ALERT_MIN_SPEND": config.ALERT_MIN_SPEND,
        "ALERT_MAX_FREQUENCY": config.ALERT_MAX_FREQUENCY,
        "LOW_DATA_CLICKS": config.LOW_DATA_CLICKS,
    }
    saved = get_all_settings()
    for key in OPERATIONAL_DEFAULTS:
        if key not in saved:
            continue
        default = OPERATIONAL_DEFAULTS[key]
        try:
            values[key] = str(saved[key]) if isinstance(default, str) else type(default)(saved[key])
        except (TypeError, ValueError) as exc:
            raise ValueError("A persisted operational setting is invalid.") from exc
    values.update(control_settings())
    return values


def update_operational_settings(values: dict[str, Any]) -> dict[str, str | float | int]:
    for key, value in values.items():
        if key in CONTROL_DEFAULTS:
            if key in _BOOLEAN_CONTROLS:
                if not isinstance(value, bool):
                    raise ValueError("Boolean control settings must be true or false.")
                stored_value = str(value).lower()
            else:
                try:
                    interval = int(value)
                except (TypeError, ValueError) as exc:
                    raise ValueError("Auto-sync interval must be an integer.") from exc
                stored_value = str(max(20, min(60, interval)))
            set_system_state(key.lower(), stored_value)
            continue
        if key not in OPERATIONAL_DEFAULTS:
            raise ValueError("Only non-secret operational settings may be updated.")
        set_setting(key, value)
    return operational_settings()
