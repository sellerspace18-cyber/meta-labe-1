"""Pure calculations for summaries built from already loaded data."""

from typing import Any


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
    """Build totals from the rows supplied by a coordinating service."""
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


def build_daily_report(
    campaigns: list[dict[str, Any]],
    ad_sets: list[dict[str, Any]],
    ads: list[dict[str, Any]],
    date_preset: str = "today",
) -> dict[str, Any]:
    """Build a summary for the selected daily date preset."""
    return build_summary(campaigns, ad_sets, ads, date_preset)
