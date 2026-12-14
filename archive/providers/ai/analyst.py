"""Builds an AI analysis request from anonymized advertising aggregates."""

import json
from typing import Any

from ai.client import AIResult, generate


def build_anonymized_payload(report: dict[str, Any], alerts: list[dict[str, Any]]) -> dict[str, Any]:
    """Remove names and identifiers; retain only analysis-safe numeric data."""
    alert_counts: dict[str, int] = {}
    alert_totals: dict[str, float] = {}
    for alert in alerts:
        kind = str(alert.get("kind", "UNKNOWN"))
        alert_counts[kind] = alert_counts.get(kind, 0) + 1
        alert_totals[kind] = round(
            alert_totals.get(kind, 0.0) + float(alert.get("spend", 0.0)),
            2,
        )
    return {
        "date_preset": str(report.get("date_preset", "")),
        "counts": {
            "campaigns": int(report.get("campaign_count", 0)),
            "ad_sets": int(report.get("ad_set_count", 0)),
            "ads": int(report.get("ad_count", 0)),
        },
        "totals": {
            "campaigns": report.get("campaigns", {}),
            "ad_sets": report.get("ad_sets", {}),
            "ads": report.get("ads", {}),
        },
        "alert_counts": alert_counts,
        "alert_spend": alert_totals,
    }


def build_analysis_prompt(report: dict[str, Any], alerts: list[dict[str, Any]]) -> str:
    """Create a provider prompt from anonymous totals and alert aggregates."""
    payload = build_anonymized_payload(report, alerts)
    return (
        "Analyze these anonymized advertising totals. Return a short summary, "
        "three priorities, and three cautions.\n"
        + json.dumps(payload, separators=(",", ":"), sort_keys=True)
    )


def analyze_report(report: dict[str, Any], alerts: list[dict[str, Any]]) -> AIResult:
    """Request an interpretation using aggregate numbers only."""
    prompt = build_analysis_prompt(report, alerts)
    return generate(prompt, aggregate_only=True)
