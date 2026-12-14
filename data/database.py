"""Validated MySQL connections and generic database operations."""

import json
import re
from typing import Any

import mysql.connector
from mysql.connector import Error as MySQLError

import config
from data.schema import TABLES


def _connect(*, use_database: bool = True):
    config.reload_config()
    options: dict[str, Any] = {
        "host": config.MYSQL_HOST,
        "port": config.MYSQL_PORT,
        "user": config.MYSQL_USER,
        "password": config.MYSQL_PASSWORD,
        "charset": "utf8mb4",
    }
    if use_database:
        options["database"] = config.MYSQL_DATABASE
    return mysql.connector.connect(**options)


def init_db() -> None:
    """Create the configured database and registered tables when requested."""
    config.reload_config()
    if not re.fullmatch(r"[A-Za-z0-9_-]+", config.MYSQL_DATABASE):
        raise ValueError("MYSQL_DATABASE must be a simple database identifier.")

    connection = _connect(use_database=False)
    try:
        cursor = connection.cursor()
        try:
            cursor.execute(
                f"CREATE DATABASE IF NOT EXISTS `{config.MYSQL_DATABASE}` "
                "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
            )
            connection.commit()
        finally:
            cursor.close()
    finally:
        connection.close()

    connection = _connect()
    try:
        cursor = connection.cursor()
        try:
            for table, specification in TABLES.items():
                cursor.execute(specification["create_sql"])
                added_columns = specification.get("add_columns", {})
                modified_columns = specification.get("modify_columns", {})
                if not added_columns and not modified_columns:
                    continue

                cursor.execute(f"SHOW COLUMNS FROM `{table}`")
                existing_columns = {
                    str(row[0]): str(row[1]).lower()
                    for row in cursor.fetchall()
                }
                for column, statement in added_columns.items():
                    if column not in existing_columns:
                        cursor.execute(statement)
                for column, (expected_type, statement) in modified_columns.items():
                    if existing_columns.get(column) != expected_type:
                        cursor.execute(statement)
            connection.commit()
        finally:
            cursor.close()
    finally:
        connection.close()


def fetch_all(
    table: str,
    filters: dict[str, Any] | None = None,
    order_by: str | None = None,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    specification = TABLES.get(table)
    if specification is None:
        raise ValueError(f"Unknown table: {table}")
    allowed_columns = set(specification["columns"])
    row_filters = filters or {}
    if not row_filters.keys() <= allowed_columns:
        raise ValueError("Filter contains an unknown column.")

    query = f"SELECT * FROM `{table}`"
    parameters: list[Any] = []
    if row_filters:
        clauses = []
        for column, value in row_filters.items():
            if value is None:
                clauses.append(f"`{column}` IS NULL")
            else:
                clauses.append(f"`{column}` = %s")
                parameters.append(value)
        query += " WHERE " + " AND ".join(clauses)

    if order_by:
        order_terms = []
        for term in order_by.split(","):
            parts = term.strip().split()
            if not parts or parts[0] not in allowed_columns or len(parts) > 2:
                raise ValueError("Order contains an unknown column or direction.")
            direction = parts[1].upper() if len(parts) == 2 else "ASC"
            if direction not in {"ASC", "DESC"}:
                raise ValueError("Invalid order direction.")
            order_terms.append(f"`{parts[0]}` {direction}")
        query += " ORDER BY " + ", ".join(order_terms)

    if limit is not None:
        if isinstance(limit, bool) or int(limit) < 0:
            raise ValueError("Limit must be non-negative.")
        query += " LIMIT %s"
        parameters.append(int(limit))
    return run_query(query, parameters)


def insert_row(table: str, data: dict[str, Any]) -> int:
    specification = TABLES.get(table)
    if specification is None or not data or not data.keys() <= set(specification["columns"]):
        raise ValueError("Unknown table or invalid row columns.")
    columns = list(data)
    values = [_database_value(data[column]) for column in columns]
    placeholders = ", ".join(["%s"] * len(columns))
    column_names = ", ".join(f"`{column}`" for column in columns)
    query = f"INSERT INTO `{table}` ({column_names}) VALUES ({placeholders})"
    return run_query(query, values, fetch=False)


def upsert_rows(table: str, rows: list[dict[str, Any]]) -> int:
    specification = TABLES.get(table)
    if specification is None:
        raise ValueError(f"Unknown table: {table}")
    allowed_columns = set(specification["columns"])
    if any(not row or not row.keys() <= allowed_columns for row in rows):
        raise ValueError("Row contains an unknown column.")
    if not rows:
        return 0

    init_db()
    connection = _connect()
    try:
        cursor = connection.cursor()
        try:
            primary_key = specification.get("primary_key", ())
            for row in rows:
                columns = list(row)
                values = [_database_value(row[column]) for column in columns]
                column_names = ", ".join(f"`{column}`" for column in columns)
                placeholders = ", ".join(["%s"] * len(columns))
                query = f"INSERT INTO `{table}` ({column_names}) VALUES ({placeholders})"
                if primary_key and all(column in row for column in primary_key):
                    updates = [column for column in columns if column not in primary_key]
                    if not updates:
                        updates = list(primary_key)
                    query += " ON DUPLICATE KEY UPDATE " + ", ".join(
                        f"`{column}`=VALUES(`{column}`)" for column in updates
                    )
                cursor.execute(query, values)
            connection.commit()
            return len(rows)
        except Exception:
            connection.rollback()
            raise
        finally:
            cursor.close()
    finally:
        connection.close()


def run_query(
    sql: str,
    params: tuple[Any, ...] | list[Any] | None = None,
    *,
    fetch: bool = True,
) -> Any:
    """Execute a parameterized query against the configured MySQL database."""
    init_db()
    connection = _connect()
    try:
        cursor = connection.cursor(dictionary=fetch)
        try:
            cursor.execute(sql, params or ())
            if fetch and cursor.with_rows:
                return cursor.fetchall()
            if not cursor.with_rows:
                connection.commit()
            return cursor.rowcount
        finally:
            cursor.close()
    finally:
        connection.close()


def _database_value(value: Any) -> Any:
    if isinstance(value, (dict, list)):
        return json.dumps(value, separators=(",", ":"))
    return value


if __name__ == "__main__":
    init_db()
    print("MySQL schema is ready.")
