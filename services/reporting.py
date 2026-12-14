"""Load stored ads data and coordinate pure reporting calculations."""

from typing import Any

from analysis.alerts import detect_alerts
from analysis.reports import build_summary
from data.database import fetch_all
from services.settings import operational_settings

DATE_PRESETS = {"today", "yesterday", "last_7d", "last_30d"}


def load_ads_data(
    *,
    date_preset: str,
    account_id: str | None = None,
    status: str | None = None,
) -> dict[str, list[dict[str, Any]]]:
    if date_preset not in DATE_PRESETS:
        raise ValueError("Unsupported date range.")
    data: dict[str, list[dict[str, Any]]] = {}
    for name, table in (("campaigns", "campaigns"), ("ad_sets", "ad_sets"), ("ads", "ads_creatives")):
        filters: dict[str, Any] = {"date_preset": date_preset}
        if account_id and account_id != "ALL":
            filters["account_id"] = account_id
        if status and status != "ALL" and name == "campaigns":
            filters["effective_status"] = status
        data[name] = fetch_all(table, filters=filters, order_by="spend DESC, name ASC")
    return data


def report_bundle(date_preset: str, account_id: str | None = None) -> dict[str, Any]:
    data = load_ads_data(date_preset=date_preset, account_id=account_id)
    report = build_summary(data["campaigns"], data["ad_sets"], data["ads"], date_preset)
    settings = operational_settings()
    alerts = detect_alerts(
        data["campaigns"],
        data["ad_sets"],
        data["ads"],
        max_cpa=float(settings["ALERT_MAX_CPA"]),
        min_spend=float(settings["ALERT_MIN_SPEND"]),
        max_frequency=float(settings["ALERT_MAX_FREQUENCY"]),
        low_data_clicks=int(settings["LOW_DATA_CLICKS"]),
    )
    return {"data": data, "summary": report, "alerts": alerts}


def cod_waste_radar(date_preset: str, account_id: str | None = None) -> dict[str, Any]:
    bundle = report_bundle(date_preset, account_id)
    waste_alerts = [alert for alert in bundle["alerts"] if alert["kind"] == "WASTED_SPEND"]
    return {
        "date_preset": date_preset,
        "cod_tracking_available": False,
        "cod_note": "No order or cash-on-delivery data source is configured yet.",
        "wasted_spend": round(sum(float(alert.get("spend") or 0) for alert in waste_alerts), 2),
        "waste_alerts": waste_alerts,
        "other_alerts": [alert for alert in bundle["alerts"] if alert["kind"] != "WASTED_SPEND"],
    }
