import re
from datetime import datetime, timezone
from typing import Any

from database.database import fetch_all, run_query


_SENSITIVE_PATTERN = re.compile(
    r"(?i)(authorization|bearer|token|password|secret|api[_ -]?key)\s*[:=]?\s*[^\s,;]+"
)


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def sanitize_error_summary(value: Any) -> str | None:
    if value is None:
        return None
    text = " ".join(str(value).replace("\r", " ").replace("\n", " ").split())
    text = _SENSITIVE_PATTERN.sub("[REDACTED]", text)
    return text[:255] if text else None


def record_traffic_event(
    provider_key: str,
    operation: str,
    direction: str = "OUTBOUND",
    account_or_session: str | None = None,
    http_status: int | None = None,
    latency_ms: int | None = None,
    success: bool = True,
    error_code: str | None = None,
    error_summary: str | None = None,
) -> None:
    direction = direction.upper()
    if direction not in {"INBOUND", "OUTBOUND"}:
        raise ValueError("Traffic direction must be INBOUND or OUTBOUND.")
    now = _now()
    run_query(
        """
        INSERT INTO external_traffic_logs
            (provider_key, account_or_session, direction, operation, http_status,
             latency_ms, success, error_code, error_summary, created_at)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (
            provider_key, account_or_session, direction, operation[:128],
            http_status, latency_ms, bool(success), error_code, 
            sanitize_error_summary(error_summary), now,
        ),
        fetch=False,
    )

    if success:
        run_query(
            """
            UPDATE external_traffic_rules
            SET consecutive_failures = 0, updated_at = %s
            WHERE provider_key = %s
            """,
            (now, provider_key),
            fetch=False,
        )
        return

    status = int(http_status or 0)
    code = str(error_code or "").upper()
    should_trip = (
        status in {403, 429} or 500 <= status <= 599
        or code in {"CONNECTION_ERROR", "CONNECTION_FAILURE", "TIMEOUT"}
    )
    if direction == "OUTBOUND" and should_trip:
        run_query(
            """
            UPDATE external_traffic_rules
            SET consecutive_failures = consecutive_failures + 1,
                circuit_open = CASE WHEN consecutive_failures + 1 >= 3
                                    THEN TRUE ELSE circuit_open END,
                circuit_opened_at = CASE WHEN consecutive_failures + 1 >= 3
                                         AND circuit_open = FALSE
                                         THEN %s ELSE circuit_opened_at END,
                last_error_code = %s,
                updated_at = %s
            WHERE provider_key = %s
            """,
            (now, error_code, now, provider_key),
            fetch=False,
        )
    else:
        run_query(
            """
            UPDATE external_traffic_rules
            SET last_error_code = %s, updated_at = %s
            WHERE provider_key = %s
            """,
            (error_code, now, provider_key),
            fetch=False,
        )


def count_traffic_window(
    provider_key: str,
    direction: str = "OUTBOUND",
    minutes: int = 60,
    account_or_session: str | None = None,
) -> int:
    minutes = max(1, int(minutes))
    sql = (
        "SELECT COUNT(*) AS count FROM external_traffic_logs "
        "WHERE provider_key = %s AND direction = %s "
        "AND created_at >= UTC_TIMESTAMP() - INTERVAL %s MINUTE"
    )
    params: list[Any] = [provider_key, direction.upper(), minutes]
    if account_or_session:
        sql += " AND account_or_session = %s"
        params.append(account_or_session)
    rows = run_query(sql, params)
    return int(rows[0]["count"] if rows else 0)


def get_traffic_summary() -> list[dict[str, Any]]:
    rules = fetch_all("external_traffic_rules", order_by="provider_key ASC")
    summary: list[dict[str, Any]] = []
    for rule in rules:
        provider = str(rule["provider_key"])
        rows = run_query(
            """
            SELECT
              SUM(CASE WHEN direction = 'OUTBOUND' THEN 1 ELSE 0 END) AS outbound_today,
              SUM(CASE WHEN direction = 'INBOUND' THEN 1 ELSE 0 END) AS inbound_today,
              SUM(CASE WHEN success = FALSE THEN 1 ELSE 0 END) AS errors_today,
              AVG(CASE WHEN direction = 'OUTBOUND' THEN latency_ms ELSE NULL END) AS avg_latency_ms
            FROM external_traffic_logs
            WHERE provider_key = %s
              AND created_at >= UTC_DATE()
            """,
            (provider,),
        )
        metrics = rows[0] if rows else {}
        summary.append({
            "provider_key": provider,
            "enabled": bool(rule["enabled"]),
            "outbound_today": int(metrics.get("outbound_today") or 0),
            "inbound_today": int(metrics.get("inbound_today") or 0),
            "last_hour_outbound": count_traffic_window(provider, "OUTBOUND", 60),
            "errors_today": int(metrics.get("errors_today") or 0),
            "avg_latency_ms": int(float(metrics.get("avg_latency_ms") or 0)),
            "max_per_minute": int(rule["max_per_minute"]),
            "max_per_hour": int(rule["max_per_hour"]),
            "circuit_open": bool(rule["circuit_open"]),
            "consecutive_failures": int(rule["consecutive_failures"]),
        })
    return summary


def list_traffic_logs(
    provider_key: str | None = None,
    direction: str | None = None,
    success: bool | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    sql = "SELECT * FROM external_traffic_logs WHERE 1 = 1"
    params: list[Any] = []
    if provider_key:
        sql += " AND provider_key = %s"
        params.append(provider_key)
    if direction:
        sql += " AND direction = %s"
        params.append(direction.upper())
    if success is not None:
        sql += " AND success = %s"
        params.append(bool(success))
    sql += " ORDER BY created_at DESC, id DESC LIMIT %s"
    params.append(max(1, min(int(limit), 1000)))
    return run_query(sql, params)


def update_traffic_rule(
    provider_key: str,
    enabled: bool | None = None,
    max_per_minute: int | None = None,
    max_per_hour: int | None = None,
) -> dict[str, Any]:
    rule_rows = fetch_all("external_traffic_rules", {"provider_key": provider_key}, limit=1)
    if not rule_rows:
        raise ValueError("Unknown traffic provider.")
    rule = rule_rows[0]
    updates = {
        "enabled": rule["enabled"] if enabled is None else bool(enabled),
        "max_per_minute": rule["max_per_minute"] if max_per_minute is None else int(max_per_minute),
        "max_per_hour": rule["max_per_hour"] if max_per_hour is None else int(max_per_hour),
    }
    if updates["max_per_minute"] < 1 or updates["max_per_hour"] < 1:
        raise ValueError("Traffic limits must be positive.")
    run_query(
        """
        UPDATE external_traffic_rules
        SET enabled = %s, max_per_minute = %s, max_per_hour = %s, updated_at = %s
        WHERE provider_key = %s
        """,
        (
            updates["enabled"], updates["max_per_minute"], updates["max_per_hour"],
            _now(), provider_key,
        ),
        fetch=False,
    )
    rows = fetch_all("external_traffic_rules", {"provider_key": provider_key}, limit=1)
    return rows[0]


def reset_circuit(provider_key: str) -> dict[str, Any]:
    run_query(
        """
        UPDATE external_traffic_rules
        SET circuit_open = FALSE, consecutive_failures = 0,
            circuit_opened_at = NULL, last_error_code = NULL, updated_at = %s
        WHERE provider_key = %s
        """,
        (_now(), provider_key),
        fetch=False,
    )
    rows = fetch_all("external_traffic_rules", {"provider_key": provider_key}, limit=1)
    if not rows:
        raise ValueError("Unknown traffic provider.")
    return rows[0]


def prune_old_traffic_logs(days: int = 14) -> int:
    days = max(1, int(days))
    return int(run_query(
        """
        DELETE FROM external_traffic_logs
        WHERE created_at < UTC_TIMESTAMP() - INTERVAL %s DAY
        """,
        (days,),
        fetch=False,
    ))
