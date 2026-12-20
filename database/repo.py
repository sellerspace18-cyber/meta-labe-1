"""Compatibility repository for feature-specific operations over generic DB helpers."""

import re
from datetime import datetime, timezone
from typing import Any

from database.database import (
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


def upsert_ad_account_info(info: dict[str, Any]) -> None:
    row = dict(info)
    row["account_name"] = row.pop("account_name", row.pop("name", ""))
    row["updated_at"] = _now_iso()
    upsert_rows("ad_accounts_info", [row])


def get_accounts(
    *,
    enabled: bool | None = None,
    owner_user_id: int | None = None,
) -> list[dict[str, Any]]:
    filters: dict[str, Any] = {}
    if enabled is not None:
        filters["enabled"] = enabled
    if owner_user_id is not None:
        filters["owner_user_id"] = owner_user_id
    return fetch_all("accounts", filters, "name ASC, account_id ASC")


def set_account_enabled(
    account_id: str,
    enabled: bool,
    owner_user_id: int | None = None,
) -> bool:
    filters: dict[str, Any] = {"account_id": account_id}
    if owner_user_id is not None:
        filters["owner_user_id"] = owner_user_id
    if not fetch_all("accounts", filters, limit=1):
        return False
    updated_at = _now_iso()
    run_query(
        """
        UPDATE accounts SET enabled = %s, updated_at = %s
        WHERE account_id = %s
        """ + (
            " AND owner_user_id = %s"
            if owner_user_id is not None else ""
        ) + """
        """,
        (
            enabled,
            updated_at,
            account_id,
            *((owner_user_id,) if owner_user_id is not None else ()),
        ),
        fetch=False,
    )
    return True


def _upsert_insights(table: str, rows: list[dict[str, Any]]) -> int:
    if not rows:
        return 0
    stamped = [{**row, "updated_at": row.get("updated_at", _now_iso())} for row in rows]
    return upsert_rows(table, stamped)


def upsert_campaigns(campaigns: list[dict[str, Any]]) -> int:
    return _upsert_insights("campaigns", campaigns)


def get_campaigns(
    account_id: str | None = None,
    status: str | None = None,
    date_preset: str = "last_7d",
) -> list[dict[str, Any]]:
    filters = {}
    if account_id and account_id != "ALL":
        filters["account_id"] = account_id
    if status and status != "ALL":
        filters["effective_status"] = status
    filters["date_preset"] = date_preset
    return fetch_all("campaigns", filters, "spend DESC, name ASC")


def upsert_ad_sets(ad_sets: list[dict[str, Any]]) -> int:
    return _upsert_insights("ad_sets", ad_sets)


def upsert_ads_creatives(ads: list[dict[str, Any]]) -> int:
    return _upsert_insights("ads_creatives", ads)


def get_ad_sets(account_id: str | None = None, date_preset: str = "last_7d") -> list[dict[str, Any]]:
    filters = {"account_id": account_id} if account_id and account_id != "ALL" else None
    filters = {**(filters or {}), "date_preset": date_preset}
    return fetch_all("ad_sets", filters, "spend DESC, name ASC")


def get_daily_insights(
    account_id: str | None,
    date_start: str,
    date_stop: str,
) -> list[dict[str, Any]]:
    query = "SELECT * FROM daily_ad_insights WHERE date_start >= %s AND date_start <= %s"
    parameters: list[Any] = [date_start, date_stop]
    if account_id and account_id != "ALL":
        query += " AND account_id = %s"
        parameters.append(account_id)
    query += " ORDER BY date_start DESC, spend DESC"
    return run_query(query, parameters)


def get_ads_creatives(
    account_id: str | None = None,
    date_preset: str = "last_7d",
) -> list[dict[str, Any]]:
    filters = {"account_id": account_id} if account_id and account_id != "ALL" else {}
    filters["date_preset"] = date_preset
    return fetch_all("ads_creatives", filters, "spend DESC, name ASC")


def get_setting(key: str, default: str = "") -> str:
    rows = fetch_all("app_settings", {"setting_key": key}, limit=1)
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


def get_system_state(key: str, default: str | None = None) -> str | None:
    rows = fetch_all("system_state", {"key": key}, limit=1)
    return str(rows[0]["value"]) if rows else default


def set_system_state(key: str, value: str) -> None:
    upsert_rows("system_state", [{
        "key": key,
        "value": value,
        "updated_at": _now_iso(),
    }])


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


def get_info_table_counts() -> dict[str, int]:
    rows = run_query(
        """
        SELECT (SELECT COUNT(*) FROM accounts) AS accounts,
               (SELECT COUNT(*) FROM ads_creatives) AS ads,
               (SELECT COUNT(*) FROM daily_ad_insights) AS insights,
               (SELECT COUNT(*) FROM system_state) AS system_state
        """
    )
    return {
        name: int(rows[0][name])
        for name in ("accounts", "ads", "insights", "system_state")
    }
