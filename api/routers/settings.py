"""Read-only configuration status route with masked secret availability."""

from fastapi import APIRouter, HTTPException

import config
from api.schemas import SettingsResponse
from services.accounts import load_accounts
from services.health import application_status
from services.settings import operational_settings

router = APIRouter(tags=["settings"])


@router.get("/settings", response_model=SettingsResponse)
def settings() -> SettingsResponse:
    config.reload_config()
    try:
        accounts = load_accounts()
        status = application_status(check_database=True)
        thresholds = operational_settings()
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Settings status could not be loaded.") from exc
    return SettingsResponse(
        safety_mode=status["safety_mode"],
        emergency_stop=status["emergency_stop"],
        ai_provider=config.AI_PROVIDER,
        ai_monthly_cap_usd=config.AI_MONTHLY_CAP_USD,
        alert_max_cpa=float(thresholds["ALERT_MAX_CPA"]),
        alert_min_spend=float(thresholds["ALERT_MIN_SPEND"]),
        alert_max_frequency=float(thresholds["ALERT_MAX_FREQUENCY"]),
        low_data_clicks=int(thresholds["LOW_DATA_CLICKS"]),
        secret_status=status["secrets"],
        accounts=[
            {
                "id": row.get("id", ""),
                "name": row.get("name", ""),
                "enabled": bool(row.get("enabled", False)),
                "rate_limit_per_hour": int(row.get("rate_limit_per_hour", 30)),
            }
            for row in accounts["ad_accounts"]
            if isinstance(row, dict)
        ],
        database_connected=bool(status["database"]["connected"]),
    )
