"""Persistence helpers for service error records."""

from typing import Any

from database.database import run_query, run_transaction


def insert_service_error(
    *,
    request_id: str | None,
    service_name: str,
    operation: str,
    error_type: str,
    error_message: str,
    severity: str,
) -> int:
    def insert_row(cursor: Any) -> int:
        cursor.execute(
            """
            INSERT INTO service_error_logs
                (request_id, service_name, operation, error_type, error_message, severity)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (request_id, service_name, operation, error_type, error_message, severity),
        )
        return int(cursor.lastrowid)

    return run_transaction(insert_row)


def list_service_errors(
    *,
    service_name: str | None = None,
    resolved: bool | None = None,
    limit: int = 100,
    error_id: int | None = None,
) -> list[dict[str, Any]]:
    conditions = []
    parameters: list[Any] = []
    if error_id is not None:
        conditions.append("id = %s")
        parameters.append(error_id)
    if service_name is not None:
        conditions.append("service_name = %s")
        parameters.append(service_name)
    if resolved is not None:
        conditions.append("resolved = %s")
        parameters.append(resolved)
    columns = (
        "id, service_name, operation, error_type, error_message, severity, "
        "request_id, created_at"
        if error_id is not None
        else "*"
    )
    query = f"SELECT {columns} FROM service_error_logs"
    if conditions:
        query += " WHERE " + " AND ".join(conditions)
    query += " ORDER BY created_at DESC, id DESC LIMIT %s"
    parameters.append(limit)
    return run_query(query, parameters)


def count_unresolved_by_service() -> dict[str, int]:
    rows = run_query(
        """
        SELECT service_name, COUNT(*) AS error_count
        FROM service_error_logs
        WHERE resolved = FALSE
        GROUP BY service_name
        ORDER BY service_name ASC
        """
    )
    return {str(row["service_name"]): int(row["error_count"]) for row in rows}


def resolve_service_error(error_id: int) -> bool:
    return run_query(
        "UPDATE service_error_logs SET resolved = TRUE WHERE id = %s AND resolved = FALSE",
        (error_id,),
        fetch=False,
    ) > 0


def prune_service_errors(days: int = 14) -> int:
    return int(run_query(
        """
        DELETE FROM service_error_logs
        WHERE resolved = TRUE
           OR created_at < DATE_SUB(UTC_TIMESTAMP(), INTERVAL %s DAY)
        """,
        (days,),
        fetch=False,
    ))
