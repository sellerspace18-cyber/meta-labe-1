"""Compatibility repository for feature-specific operations over generic DB helpers."""

import re
from datetime import datetime, timezone
from typing import Any

import config
from data.database import (
    MySQLError,
    fetch_all,
    insert_row,
    run_query,
    upsert_rows,
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def add_log(level: str, module: str, message: str) -> None:
    insert_row("logs", {
        "level": level.upper(),
        "module": module,
        "message": message,
        "created_at": _now_iso(),
    })


def get_logs(limit: int = 50) -> list[dict[str, Any]]:
    return fetch_all("logs", order_by="id DESC", limit=limit)


def upsert_ad_account_info(info: dict[str, Any]) -> None:
    row = dict(info)
    row["account_name"] = row.pop("account_name", row.pop("name", ""))
    row["updated_at"] = _now_iso()
    upsert_rows("ad_accounts_info", [row])


def get_ad_accounts_info() -> list[dict[str, Any]]:
    return fetch_all("ad_accounts_info", order_by="account_name ASC")


def _upsert_insights(table: str, rows: list[dict[str, Any]]) -> int:
    if not rows:
        return 0
    stamped = [{**row, "updated_at": row.get("updated_at", _now_iso())} for row in rows]
    return upsert_rows(table, stamped)


def upsert_campaigns(campaigns: list[dict[str, Any]]) -> int:
    return _upsert_insights("campaigns", campaigns)


def get_campaigns(account_id: str | None = None, status: str | None = None) -> list[dict[str, Any]]:
    filters = {}
    if account_id and account_id != "ALL":
        filters["account_id"] = account_id
    if status and status != "ALL":
        filters["effective_status"] = status
    return fetch_all("campaigns", filters, "spend DESC, name ASC")


def upsert_ad_sets(ad_sets: list[dict[str, Any]]) -> int:
    return _upsert_insights("ad_sets", ad_sets)


def upsert_ads_creatives(ads: list[dict[str, Any]]) -> int:
    return _upsert_insights("ads_creatives", ads)


def get_ad_sets(account_id: str | None = None) -> list[dict[str, Any]]:
    filters = {"account_id": account_id} if account_id and account_id != "ALL" else None
    return fetch_all("ad_sets", filters, "spend DESC, name ASC")


def get_ads_creatives(account_id: str | None = None) -> list[dict[str, Any]]:
    filters = {"account_id": account_id} if account_id and account_id != "ALL" else None
    return fetch_all("ads_creatives", filters, "spend DESC, name ASC")


def get_ai_usage(month_key: str) -> float:
    rows = fetch_all("ai_usage", {"month_key": month_key}, limit=1)
    return float(rows[0]["estimated_cost_usd"]) if rows else 0.0


def add_ai_usage(month_key: str, cost_usd: float) -> None:
    run_query(
        """
        INSERT INTO ai_usage (month_key, estimated_cost_usd, updated_at)
        VALUES (%s, %s, %s)
        ON DUPLICATE KEY UPDATE
            estimated_cost_usd = estimated_cost_usd + VALUES(estimated_cost_usd),
            updated_at = VALUES(updated_at)
        """,
        (month_key, max(0.0, cost_usd), _now_iso()),
        fetch=False,
    )


def get_setting(key: str, default: str = "") -> str:
    try:
        rows = fetch_all("app_settings", {"setting_key": key}, limit=1)
    except MySQLError:
        return default
    return str(rows[0]["setting_value"] or "") if rows else str(default)


def set_setting(key: str, value: Any) -> None:
    if re.search(r"(TOKEN|SECRET|PASSWORD|API.?KEY|ACCESS.?KEY|CREDENTIAL)", key.upper()):
        raise ValueError("Secret values must be stored in .env, not app_settings.")
    upsert_rows("app_settings", [{
        "setting_key": key,
        "setting_value": str(value),
        "updated_at": _now_iso(),
    }])


def get_all_settings() -> dict[str, str]:
    return {
        row["setting_key"]: str(row["setting_value"] or "")
        for row in fetch_all("app_settings", order_by="setting_key ASC")
    }


def log_ai_usage(
    provider: str,
    model: str,
    task_name: str,
    prompt_tokens: int,
    completion_tokens: int,
    estimated_cost_usd: float,
    status: str,
) -> None:
    now = datetime.now(timezone.utc)
    normalized_status = status.lower()
    summaries = {
        "success": "Request completed.",
        "failed": "Request failed.",
        "blocked": "Blocked by monthly spend cap.",
        "cap_exceeded": "Request exceeded the remaining monthly spend cap.",
    }
    provider_value = provider.lower() if provider.lower() in config.VALID_AI_PROVIDERS else "unknown"
    model_value = model if re.fullmatch(r"[A-Za-z0-9._-]{1,64}", model) else "unknown"
    if re.match(r"(?:sk-|EA[A-Za-z0-9]{24,}|AIza[A-Za-z0-9_-]{24,})", model_value):
        model_value = "unknown"
    task_value = task_name if task_name in {
        "assistant_request", "report_analysis", "connection_test",
    } else "assistant_request"
    status_value = normalized_status if normalized_status in summaries else "unknown"
    cost = max(0.0, float(estimated_cost_usd))
    if cost:
        add_ai_usage(now.strftime("%Y-%m"), cost)
    insert_row("ai_usage_logs", {
        "provider": provider_value,
        "model": model_value,
        "task_name": task_value,
        "prompt_tokens": max(0, int(prompt_tokens)),
        "completion_tokens": max(0, int(completion_tokens)),
        "estimated_cost_usd": cost,
        "status": status_value,
        "summary": summaries.get(status_value, "AI request recorded."),
        "created_at": now.strftime("%Y-%m-%d %H:%M:%S UTC"),
    })


def get_ai_usage_summary() -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    month_key = now.strftime("%Y-%m")
    rows = run_query(
        """
        SELECT COUNT(*) AS total_calls,
               COALESCE(SUM(prompt_tokens), 0) AS prompt_tokens,
               COALESCE(SUM(completion_tokens), 0) AS completion_tokens
        FROM ai_usage_logs WHERE created_at >= %s
        """,
        (now.strftime("%Y-%m-01 00:00:00 UTC"),),
    )
    usage = rows[0] if rows else {}
    prompt_tokens = int(usage.get("prompt_tokens") or 0)
    completion_tokens = int(usage.get("completion_tokens") or 0)
    return {
        "month_key": month_key,
        "monthly_spend_usd": get_ai_usage(month_key),
        "total_calls": int(usage.get("total_calls") or 0),
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": prompt_tokens + completion_tokens,
    }


def get_ai_usage_logs(limit: int = 100) -> list[dict[str, Any]]:
    return fetch_all("ai_usage_logs", order_by="id DESC", limit=max(1, min(limit, 500)))


def get_database_overview() -> dict[str, Any]:
    rows = run_query(
        """
        SELECT (SELECT COUNT(*) FROM campaigns) AS campaign_rows,
               (SELECT COUNT(*) FROM ad_sets) AS ad_set_rows,
               (SELECT COUNT(*) FROM ads_creatives) AS ad_rows,
               (SELECT COUNT(*) FROM logs) AS log_rows,
               (SELECT MAX(updated_at) FROM campaigns) AS last_sync
        """
    )
    return rows[0]
