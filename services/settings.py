"""Combine environment configuration and database-backed operational settings."""

from typing import Any

import config
from database.repo import get_all_settings

OPERATIONAL_DEFAULTS: dict[str, Any] = {
    "DEFAULT_DATE_PRESET": "last_7d",
    "ALERT_MAX_CPA": 25.0,
    "ALERT_MIN_SPEND": 0.0,
    "ALERT_MAX_FREQUENCY": 3.0,
    "LOW_DATA_CLICKS": 20,
}


def operational_settings() -> dict[str, Any]:
    config.reload_config()
    values = {
        "DEFAULT_DATE_PRESET": config.DEFAULT_DATE_PRESET,
        "ALERT_MAX_CPA": config.ALERT_MAX_CPA,
        "ALERT_MIN_SPEND": config.ALERT_MIN_SPEND,
        "ALERT_MAX_FREQUENCY": config.ALERT_MAX_FREQUENCY,
        "LOW_DATA_CLICKS": config.LOW_DATA_CLICKS,
    }
    try:
        saved = get_all_settings()
    except Exception:
        return values
    for key in OPERATIONAL_DEFAULTS:
        if key not in saved:
            continue
        default = OPERATIONAL_DEFAULTS[key]
        try:
            values[key] = str(saved[key]) if isinstance(default, str) else type(default)(saved[key])
        except (TypeError, ValueError):
            continue
    return values
