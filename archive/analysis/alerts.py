"""
analysis/alerts.py
Converts stored ad metrics into actionable, PII-free alerts.
"""

from typing import Any

def _number(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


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
    """Detect wasted spend, high CPA, high frequency, and low-data records."""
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
