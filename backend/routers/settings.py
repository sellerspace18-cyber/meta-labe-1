"""Non-secret operational settings routes."""

from fastapi import APIRouter

from backend.schemas import SettingsResponse, SettingsUpdate
from backend.services.health import application_status
from backend.services.settings import operational_settings, update_operational_settings

router = APIRouter(tags=["settings"])


def _settings_response(values: dict[str, str | float | int]) -> SettingsResponse:
    status = application_status()
    return SettingsResponse(
        safety_mode=status["safety_mode"],
        emergency_stop=status["emergency_stop"],
        auto_sync_enabled=bool(values["AUTO_SYNC_ENABLED"]),
        auto_sync_interval_minutes=int(values["AUTO_SYNC_INTERVAL_MINUTES"]),
        sandbox_ads_enabled=bool(values["SANDBOX_ADS_ENABLED"]),
        default_date_preset=values["DEFAULT_DATE_PRESET"],
        alert_max_cpa=float(values["ALERT_MAX_CPA"]),
        alert_min_spend=float(values["ALERT_MIN_SPEND"]),
        alert_max_frequency=float(values["ALERT_MAX_FREQUENCY"]),
        low_data_clicks=int(values["LOW_DATA_CLICKS"]),
        secret_status=status["secrets"],
    )


@router.get("/settings", response_model=SettingsResponse)
def get_settings() -> SettingsResponse:
    return _settings_response(operational_settings())


@router.put("/settings", response_model=SettingsResponse)
def put_settings(settings: SettingsUpdate) -> SettingsResponse:
    values = {
        key.upper(): value
        for key, value in settings.model_dump(exclude_unset=True, exclude_none=True).items()
    }
    return _settings_response(update_operational_settings(values))
