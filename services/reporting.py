"""Load stored ads data and coordinate pure reporting calculations."""

from typing import Any

from database.database import fetch_all
from services.settings import operational_settings

DATE_PRESETS = {"today", "yesterday", "last_7d", "last_30d"}


def _number(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def build_summary(
    campaigns: list[dict[str, Any]],
    ad_sets: list[dict[str, Any]],
    ads: list[dict[str, Any]],
    date_preset: str = "last_7d",
) -> dict[str, Any]:
    def totals(rows: list[dict[str, Any]]) -> dict[str, float]:
        return {
            "spend": round(sum(_number(row.get("spend")) for row in rows), 2),
            "impressions": sum(int(_number(row.get("impressions"))) for row in rows),
            "reach": sum(int(_number(row.get("reach"))) for row in rows),
            "clicks": sum(int(_number(row.get("clicks"))) for row in rows),
        }

    return {
        "date_preset": date_preset,
        "campaigns": totals(campaigns),
        "ad_sets": totals(ad_sets),
        "ads": totals(ads),
        "campaign_count": len(campaigns),
        "ad_set_count": len(ad_sets),
        "ad_count": len(ads),
        "campaign_rows": campaigns,
        "ad_set_rows": ad_sets,
        "ad_rows": ads,
    }


def detect_alerts(
    campaigns: list[dict[str, Any]],
    ad_sets: list[dict[str, Any]],
    ads: list[dict[str, Any]],
    *,
    max_cpa: float = 25.0,
    min_spend: float = 0.0,
    max_frequency: float = 3.0,
    low_data_clicks: int = 20,
) -> list[dict[str, Any]]:
    alerts: list[dict[str, Any]] = []
    for level, rows in (("Ad", ads), ("Ad Set", ad_sets), ("Campaign", campaigns)):
        for row in rows:
            spend = _number(row.get("spend"))
            if spend < min_spend:
                continue
            clicks = int(_number(row.get("clicks")))
            results = int(_number(row.get("results")))
            cost_per_result = (
                _number(row.get("cost_per_result"))
                if level == "Campaign"
                else (spend / results if results else 0.0)
            )
            frequency = _number(row.get("frequency"))
            label = str(row.get("name", f"{level}"))

            if spend > 0 and (results == 0 or cost_per_result >= max_cpa):
                kind = "WASTED_SPEND" if results == 0 else "HIGH_CPA"
                alerts.append({
                    "level": level,
                    "name": label,
                    "kind": kind,
                    "message": (
                        f"{label}: no attributable results with spend."
                        if results == 0
                        else f"{label}: cost per result exceeds configured threshold."
                    ),
                    "spend": spend,
                    "cost_per_result": cost_per_result,
                })
            if frequency >= max_frequency and spend > 0:
                alerts.append({
                    "level": level,
                    "name": label,
                    "kind": "HIGH_FREQUENCY",
                    "message": f"{label}: frequency is at or above the configured threshold.",
                    "frequency": frequency,
                    "spend": spend,
                })
            if spend > 0 and clicks < low_data_clicks:
                alerts.append({
                    "level": level,
                    "name": label,
                    "kind": "LOW_DATA",
                    "message": f"{label}: low clicks; conclusions may be unreliable.",
                    "clicks": clicks,
                    "spend": spend,
                })
    return alerts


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
