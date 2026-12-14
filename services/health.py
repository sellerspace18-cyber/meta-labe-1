"""Application status assembly for API responses."""

from typing import Any

import config
from database.repo import get_database_overview


def application_status(*, check_database: bool = False) -> dict[str, Any]:
    config.reload_config()
    database_status: dict[str, Any] = {"connected": None, "campaign_rows": None}
    if check_database:
        try:
            database = get_database_overview()
            database_status = {"connected": True, "campaign_rows": int(database.get("campaign_rows", 0))}
        except Exception:
            database_status = {"connected": False, "campaign_rows": None}
    return {
        "safety_mode": config.get_effective_mode(),
        "configured_safety_mode": config.SAFETY_MODE,
        "emergency_stop": config.is_emergency_stopped(),
        "database": database_status,
        "secrets": {
            "meta_ads_token": bool(config.META_ADS_TOKEN),
            "meta_whatsapp_token": bool(config.META_WHATSAPP_TOKEN),
            "meta_page_token": bool(config.META_PAGE_TOKEN),
            "ai_provider_key": bool(config.get_ai_key()),
        },
    }


def activate_emergency_stop() -> dict[str, Any]:
    config.set_emergency_stop(True)
    return {
        "emergency_stop": config.is_emergency_stopped(),
        "safety_mode": config.get_effective_mode(),
    }
