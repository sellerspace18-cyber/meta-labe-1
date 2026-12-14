"""Load ads data stored in MySQL."""

from typing import Any

from database.repo import get_ad_sets, get_ads_creatives, get_campaigns

DATE_PRESETS = {"today", "yesterday", "last_7d", "last_30d"}


def load_ads_data(
    *,
    date_preset: str,
    account_id: str | None = None,
    status: str | None = None,
) -> dict[str, list[dict[str, Any]]]:
    if date_preset not in DATE_PRESETS:
        raise ValueError("Unsupported date range.")
    return {
        "campaigns": get_campaigns(account_id, status, date_preset),
        "ad_sets": get_ad_sets(account_id, date_preset),
        "ads": get_ads_creatives(account_id, date_preset),
    }
