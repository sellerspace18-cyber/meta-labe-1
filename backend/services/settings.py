"""Combine environment configuration and database-backed operational settings."""

from typing import Any

import config
from database.repo import get_all_settings, set_setting

OPERATIONAL_DEFAULTS: dict[str, str | float | int] = {
    "DEFAULT_DATE_PRESET": config.DEFAULT_DATE_PRESET,
    "ALERT_MAX_CPA": config.ALERT_MAX_CPA,
    "ALERT_MIN_SPEND": config.ALERT_MIN_SPEND,
    "ALERT_MAX_FREQUENCY": config.ALERT_MAX_FREQUENCY,
    "LOW_DATA_CLICKS": config.LOW_DATA_CLICKS,
}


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
    return values


def update_operational_settings(values: dict[str, Any]) -> dict[str, str | float | int]:
    for key, value in values.items():
        if key not in OPERATIONAL_DEFAULTS:
            raise ValueError("Only non-secret operational settings may be updated.")
        set_setting(key, value)
    return operational_settings()
