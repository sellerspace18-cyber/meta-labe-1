"""Safe application and database diagnostics."""

from typing import Any

import config
from database import DatabaseError
from database.repo import get_info_table_counts, get_system_state


def app_info() -> dict[str, Any]:
    config.reload_config()
    emergency_stop = config.is_emergency_stopped()
    table_counts: dict[str, int | None] = {
        "accounts": None,
        "ads": None,
        "insights": None,
        "system_state": None,
    }
    mysql_connected = False

    try:
        emergency_stop = (
            emergency_stop or get_system_state("emergency_stop", "false") == "true"
        )
        table_counts = get_info_table_counts()
        mysql_connected = True
    except DatabaseError:
        mysql_connected = False

    has_external_llm = bool(config.get_ai_key())
    active_providers = []
    if config.META_ADS_TOKEN:
        active_providers.append("meta")

    return {
        "safety_mode": "READ_ONLY" if emergency_stop else config.SAFETY_MODE,
        "emergency_stop": emergency_stop,
        "mysql": {
            "connected": mysql_connected,
            "table_counts": table_counts,
        },
        "active_providers": active_providers,
        "ai_agent": {
            "available": False,
            "external_llm": "configured" if has_external_llm else "unconfigured",
        },
    }
