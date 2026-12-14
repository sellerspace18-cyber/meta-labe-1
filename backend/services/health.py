"""Application status assembly for API responses."""

from typing import Any

import config
from database.repo import get_database_overview, get_system_state, set_system_state


def application_status(*, check_database: bool = False) -> dict[str, Any]:
    config.reload_config()
    database_status: dict[str, Any] = {"connected": None, "campaign_rows": None}
    if check_database:
        database = get_database_overview()
        database_status = {"connected": True, "campaign_rows": int(database.get("campaign_rows", 0))}
    emergency_stop = (
        config.EMERGENCY_STOP
        or get_system_state("emergency_stop", "false") == "true"
    )
    return {
        "safety_mode": "READ_ONLY" if emergency_stop else config.SAFETY_MODE,
        "configured_safety_mode": config.SAFETY_MODE,
        "emergency_stop": emergency_stop,
        "database": database_status,
        "secrets": {
            "meta_ads_token": bool(config.META_ADS_TOKEN),
            "meta_whatsapp_token": bool(config.META_WHATSAPP_TOKEN),
            "meta_page_token": bool(config.META_PAGE_TOKEN),
            "ai_provider_key": bool(config.get_ai_key()),
        },
    }


def activate_emergency_stop() -> dict[str, Any]:
    set_system_state("emergency_stop", "true")
    return {
        "emergency_stop": True,
        "safety_mode": "READ_ONLY",
    }
