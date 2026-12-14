"""Archived COD and waste radar calculations."""

from typing import Any

from services.reporting import report_bundle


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
