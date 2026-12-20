"""Validated MySQL connections and generic database operations."""

import json
import re
from datetime import datetime, timezone
from threading import Lock
from typing import Any, Callable, NoReturn, TypeVar

import mysql.connector
from mysql.connector import Error as MySQLError
from mysql.connector.pooling import MySQLConnectionPool

import config
from database import DatabaseError
from database.schema import TABLES
from logger import ErrorCode, log_error


_DB_INITIALIZED = False
_DB_INITIALIZATION_LOCK = Lock()
_CONNECTION_POOL: MySQLConnectionPool | None = None
_CONNECTION_POOL_LOCK = Lock()
_CONNECTION_POOL_SETTINGS: tuple[Any, ...] | None = None
T = TypeVar("T")


def _connect(*, use_database: bool = True):
    try:
        config.reload_config()
    except Exception:
        _raise_database_error(
            ErrorCode.CONFIG_ERR,
            "database",
            "Database configuration could not be loaded.",
        )
    try:
        options = _connection_options(use_database=use_database)
        if not use_database:
            return mysql.connector.connect(**options)

        pool = _connection_pool(options)
        for attempt in range(2):
            connection = pool.get_connection()
            try:
                connection.ping(reconnect=True, attempts=3, delay=1)
                return connection
            except MySQLError:
                try:
                    connection.close()
                except MySQLError:
                    log_error(
                        ErrorCode.DB_CONN_ERR,
                        "database",
                        "A failed pooled connection could not be returned cleanly.",
                    )
                if attempt == 1:
                    raise
    except MySQLError:
        _raise_database_error(
            ErrorCode.DB_CONN_ERR,
            "database",
            "MySQL connection failed.",
        )


def _connection_options(*, use_database: bool) -> dict[str, Any]:
    options: dict[str, Any] = {
        "host": config.MYSQL_HOST,
        "port": config.MYSQL_PORT,
        "user": config.MYSQL_USER,
        "password": config.MYSQL_PASSWORD,
        "charset": "utf8mb4",
    }
    if use_database:
        options["database"] = config.MYSQL_DATABASE
    return options


def _connection_pool(options: dict[str, Any]) -> MySQLConnectionPool:
    global _CONNECTION_POOL, _CONNECTION_POOL_SETTINGS
    settings = (
        options["host"],
        options["port"],
        options["user"],
        options["password"],
        options["database"],
        config.MYSQL_POOL_SIZE,
    )
    with _CONNECTION_POOL_LOCK:
        if _CONNECTION_POOL is None or _CONNECTION_POOL_SETTINGS != settings:
            _CONNECTION_POOL = MySQLConnectionPool(
                pool_name="meta_lab_pool",
                pool_size=config.MYSQL_POOL_SIZE,
                pool_reset_session=True,
                **options,
            )
            _CONNECTION_POOL_SETTINGS = settings
        return _CONNECTION_POOL


def check_database_connection() -> bool:
    """Return whether a pooled connection can execute a lightweight query."""
    rows = run_query("SELECT 1 AS connected")
    return bool(rows and rows[0].get("connected") == 1)


def init_db() -> None:
    """Create the configured database and registered tables when requested."""
    global _DB_INITIALIZED
    if _DB_INITIALIZED:
        return
    with _DB_INITIALIZATION_LOCK:
        if _DB_INITIALIZED:
            return
        _initialize_database()
        _DB_INITIALIZED = True


def _migrate_whatsapp_media_columns(cursor: Any) -> None:
    columns = (
        ("message_type", "VARCHAR(24) NOT NULL DEFAULT 'text'"),
        ("media_filename", "VARCHAR(255) NULL"),
        ("media_mime", "VARCHAR(128) NULL"),
    )
    for column, definition in columns:
        cursor.execute(
            """
            SELECT 1 FROM information_schema.columns
            WHERE table_schema = %s AND table_name = %s
              AND column_name = %s
            LIMIT 1
            """,
            (config.MYSQL_DATABASE, "wa_messages", column),
        )
        if cursor.fetchone() is None:
            cursor.execute(
                f"ALTER TABLE `wa_messages` ADD COLUMN `{column}` {definition}"
            )


def _column_exists(cursor: Any, table: str, column: str) -> bool:
    cursor.execute(
        """
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = %s AND table_name = %s
          AND column_name = %s
        LIMIT 1
        """,
        (config.MYSQL_DATABASE, table, column),
    )
    return cursor.fetchone() is not None


def _migrate_whatsapp_session_columns(cursor: Any) -> None:
    if not _column_exists(cursor, "wa_web_sessions", "display_name"):
        cursor.execute(
            "ALTER TABLE `wa_web_sessions` "
            "ADD COLUMN `display_name` VARCHAR(100) NULL"
        )

    if not _column_exists(cursor, "wa_customer_profiles", "session_id"):
        cursor.execute(
            "ALTER TABLE `wa_customer_profiles` "
            "ADD COLUMN `session_id` VARCHAR(64) NOT NULL DEFAULT 'wa_main'"
        )
        cursor.execute(
            """
            UPDATE wa_customer_profiles
            SET session_id = COALESCE(NULLIF(last_session_id, ''), 'wa_main')
            """
        )

    cursor.execute(
        """
        SELECT column_name
        FROM information_schema.statistics
        WHERE table_schema = %s AND table_name = %s AND index_name = 'PRIMARY'
        ORDER BY seq_in_index
        """,
        (config.MYSQL_DATABASE, "wa_customer_profiles"),
    )
    primary_key = [str(row[0]) for row in cursor.fetchall()]
    if primary_key == ["phone_number"] or not primary_key:
        cursor.execute(
            "ALTER TABLE `wa_customer_profiles` DROP PRIMARY KEY, "
            "ADD PRIMARY KEY (`session_id`, `phone_number`)"
            if primary_key
            else "ALTER TABLE `wa_customer_profiles` "
                 "ADD PRIMARY KEY (`session_id`, `phone_number`)"
        )


def _owner_unique_identity_columns(
    specification: dict[str, Any],
) -> list[tuple[str, ...]]:
    create_sql = str(specification.get("create_sql") or "")
    indexes = re.findall(
        r"\bUNIQUE\s+(?:KEY|INDEX)\s+`?[A-Za-z0-9_]+`?\s*\(([^)]*)\)",
        create_sql,
        flags=re.IGNORECASE | re.DOTALL,
    )
    identities: list[tuple[str, ...]] = []
    for index_columns in indexes:
        columns = tuple(
            column.strip().strip("`")
            for column in index_columns.split(",")
        )
        if "owner_user_id" in columns:
            identity = tuple(
                column for column in columns if column != "owner_user_id"
            )
            if identity and identity not in identities:
                identities.append(identity)
    return identities


def _deduplicate_legacy_tenant_rows(
    cursor: Any,
    table: str,
    specification: dict[str, Any],
    owner_user_id: int,
) -> None:
    if not _column_exists(cursor, table, "id"):
        return
    for identity_columns in _owner_unique_identity_columns(specification):
        non_null_columns = " AND ".join(
            f"legacy.`{column}` IS NOT NULL"
            for column in identity_columns
        )
        same_identity = " AND ".join(
            f"legacy.`{column}` <=> existing.`{column}`"
            for column in identity_columns
        )
        cursor.execute(
            f"""
            DELETE legacy
            FROM `{table}` AS legacy
            INNER JOIN `{table}` AS existing
                ON legacy.`id` < existing.`id`
               AND legacy.`owner_user_id` IS NULL
               AND existing.`owner_user_id` IS NULL
               AND {same_identity}
            WHERE {non_null_columns}
            """
        )
        cursor.execute(
            f"""
            DELETE legacy
            FROM `{table}` AS legacy
            INNER JOIN `{table}` AS existing
                ON existing.`owner_user_id` = %s
               AND legacy.`owner_user_id` IS NULL
               AND {same_identity}
            WHERE {non_null_columns}
            """,
            (owner_user_id,),
        )


def _initialize_database() -> None:
    try:
        config.reload_config()
    except Exception:
        _raise_database_error(
            ErrorCode.CONFIG_ERR,
            "database",
            "Database configuration could not be loaded.",
        )
    if not re.fullmatch(r"[A-Za-z0-9_-]+", config.MYSQL_DATABASE):
        _raise_database_error(
            ErrorCode.CONFIG_ERR,
            "database",
            "MYSQL_DATABASE must be a simple database identifier.",
        )

    connection = _connect(use_database=False)
    try:
        cursor = _cursor(connection)
        try:
            cursor.execute(
                f"CREATE DATABASE IF NOT EXISTS `{config.MYSQL_DATABASE}` "
                "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
            )
            connection.commit()
        finally:
            _close_cursor(cursor)
    except MySQLError:
        _raise_database_error(
            ErrorCode.DB_QUERY_ERR,
            "database",
            "MySQL database initialization failed.",
        )
    finally:
        _close_connection(connection)

    connection = _connect()
    try:
        cursor = _cursor(connection)
        try:
            legacy_owner_user_id: int | None = None
            for table, specification in TABLES.items():
                cursor.execute(specification["create_sql"])
                if table == "users":
                    cursor.execute(
                        """
                        SELECT `id` FROM `users`
                        WHERE LOWER(`username`) = 'bibich'
                          AND UPPER(`role`) = 'ADMIN'
                        ORDER BY `id` LIMIT 1
                        """
                    )
                    alpha_admin = cursor.fetchone()
                    legacy_owner_user_id = (
                        int(alpha_admin[0]) if alpha_admin else None
                    )
                if specification.get("tenant_owned"):
                    if not _column_exists(cursor, table, "owner_user_id"):
                        cursor.execute(
                            f"ALTER TABLE `{table}` "
                            "ADD COLUMN `owner_user_id` INT NULL"
                        )
                    if legacy_owner_user_id is not None:
                        _deduplicate_legacy_tenant_rows(
                            cursor,
                            table,
                            specification,
                            legacy_owner_user_id,
                        )
                        cursor.execute(
                            f"UPDATE `{table}` SET `owner_user_id` = %s "
                            "WHERE `owner_user_id` IS NULL",
                            (legacy_owner_user_id,),
                        )
                primary_key_migration = specification.get("primary_key_migrations")
                if primary_key_migration:
                    marker_column = str(primary_key_migration["marker_column"])
                    if not _column_exists(cursor, table, marker_column):
                        cursor.execute(
                            """
                            SELECT column_name
                            FROM information_schema.statistics
                            WHERE table_schema = %s AND table_name = %s
                              AND index_name = 'PRIMARY'
                            ORDER BY seq_in_index
                            """,
                            (config.MYSQL_DATABASE, table),
                        )
                        primary_key = tuple(
                            str(row[0]) for row in cursor.fetchall()
                        )
                        if primary_key == tuple(
                            primary_key_migration["old_columns"]
                        ):
                            cursor.execute(primary_key_migration["statement"])
                if table == "wa_messages":
                    _migrate_whatsapp_media_columns(cursor)
                if table == "wa_customer_profiles":
                    _migrate_whatsapp_session_columns(cursor)
                added_columns = specification.get("add_columns", {})
                modified_columns = specification.get("modify_columns", {})
                index_migrations = specification.get("index_migrations", {})
                add_indexes = specification.get("add_indexes", {})
                if (
                    not added_columns
                    and not modified_columns
                    and not index_migrations
                    and not add_indexes
                ):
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
                if index_migrations or add_indexes:
                    cursor.execute(f"SHOW INDEX FROM `{table}`")
                    existing_indexes = {str(row[2]) for row in cursor.fetchall()}
                    for index_name, statement in add_indexes.items():
                        if index_name not in existing_indexes:
                            cursor.execute(statement)
                            existing_indexes.add(index_name)
                    for old_name, (new_name, statement) in index_migrations.items():
                        if old_name in existing_indexes and old_name != new_name:
                            cursor.execute(
                                f"ALTER TABLE `{table}` DROP INDEX `{old_name}`"
                            )
                            existing_indexes.remove(old_name)
                        if new_name not in existing_indexes:
                            cursor.execute(statement)
                            existing_indexes.add(new_name)
            defaults = (
                ("whatsapp_web", 10, 30),
                ("meta_ads", 20, 200),
                ("meta_sandbox", 10, 60),
                ("meta_pages", 20, 200),
                ("deepseek", 15, 120),
                ("whatsapp_cloud", 20, 200),
            )
            cursor.executemany(
                """
                INSERT IGNORE INTO external_traffic_rules
                    (provider_key, enabled, max_per_minute, max_per_hour,
                     circuit_open, consecutive_failures, updated_at)
                VALUES (%s, TRUE, %s, %s, FALSE, 0,
                        UTC_TIMESTAMP())
                """,
                defaults,
            )
            connection.commit()
        finally:
            _close_cursor(cursor)
    except MySQLError:
        _raise_database_error(
            ErrorCode.DB_QUERY_ERR,
            "database",
            "MySQL schema initialization failed.",
        )
    finally:
        _close_connection(connection)

    _import_accounts_json_once()


def _import_accounts_json_once() -> None:
    if not config.ACCOUNTS_FILE.is_file():
        return

    connection = _connect()
    try:
        cursor = _cursor(connection, dictionary=True)
        try:
            now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
            cursor.execute(
                """
                INSERT INTO system_state (`key`, `value`, updated_at)
                VALUES (%s, %s, %s)
                ON DUPLICATE KEY UPDATE updated_at = VALUES(updated_at)
                """,
                ("accounts_json_imported", "pending", now),
            )
            cursor.execute(
                "SELECT `value` FROM system_state WHERE `key` = %s FOR UPDATE",
                ("accounts_json_imported",),
            )
            state = cursor.fetchone()
            if state and state["value"] == "imported":
                connection.commit()
                return

            with config.ACCOUNTS_FILE.open("r", encoding="utf-8") as account_file:
                data = json.load(account_file)
            if not isinstance(data, dict) or not isinstance(data.get("ad_accounts", []), list):
                raise ValueError("Account configuration must contain an ad_accounts list.")

            accounts = []
            for account in data.get("ad_accounts", []):
                if not isinstance(account, dict):
                    raise ValueError("Each imported account must be an object.")
                account_id = str(account.get("id") or "").strip()
                if not account_id:
                    continue
                enabled = account.get("enabled", False)
                rate_limit = account.get("rate_limit_per_hour", 30)
                if not isinstance(enabled, bool) or isinstance(rate_limit, bool):
                    raise ValueError("Imported account settings have invalid types.")
                rate_limit = int(rate_limit)
                if rate_limit < 1:
                    raise ValueError("Imported account rate limits must be positive.")
                accounts.append((
                    account_id,
                    str(account.get("name") or account_id),
                    enabled,
                    rate_limit,
                    now,
                ))

            if accounts:
                cursor.executemany(
                    """
                    INSERT IGNORE INTO accounts
                        (account_id, name, enabled, rate_limit_per_hour, updated_at)
                    VALUES (%s, %s, %s, %s, %s)
                    """,
                    accounts,
                )
            cursor.execute(
                """
                INSERT INTO system_state (`key`, `value`, updated_at)
                VALUES (%s, %s, %s)
                ON DUPLICATE KEY UPDATE
                    `value` = VALUES(`value`), updated_at = VALUES(updated_at)
                """,
                ("accounts_json_imported", "imported", now),
            )
            connection.commit()
        except MySQLError:
            _rollback(connection)
            _raise_database_error(
                ErrorCode.DB_QUERY_ERR,
                "database",
                "MySQL account import failed.",
            )
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            _rollback(connection)
            _raise_database_error(
                ErrorCode.CONFIG_ERR,
                "database",
                "The account configuration could not be imported.",
            )
        except Exception:
            _rollback(connection)
            _raise_database_error(
                ErrorCode.INTERNAL_ERR,
                "database",
                "An unexpected error occurred during account import.",
            )
        finally:
            _close_cursor(cursor)
    finally:
        _close_connection(connection)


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
        cursor = _cursor(connection)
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
        except MySQLError:
            _rollback(connection)
            _raise_database_error(
                ErrorCode.DB_QUERY_ERR,
                "database",
                "MySQL upsert failed.",
            )
        except Exception:
            _rollback(connection)
            _raise_database_error(
                ErrorCode.INTERNAL_ERR,
                "database",
                "An unexpected error occurred during MySQL upsert.",
            )
        finally:
            _close_cursor(cursor)
    finally:
        _close_connection(connection)


def run_transaction(operation: Callable[[Any], T]) -> T:
    """Run a repository operation with a single MySQL cursor and transaction."""
    init_db()
    connection = _connect()
    cursor = None
    try:
        cursor = _cursor(connection, dictionary=True)
        result = operation(cursor)
        connection.commit()
        return result
    except MySQLError:
        _rollback(connection)
        _raise_database_error(
            ErrorCode.DB_QUERY_ERR,
            "database",
            "MySQL transaction failed.",
        )
    except Exception:
        _rollback(connection)
        raise
    finally:
        if cursor is not None:
            _close_cursor(cursor)
        _close_connection(connection)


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
        cursor = _cursor(connection, dictionary=fetch)
        try:
            cursor.execute(sql, params or ())
            if fetch and cursor.with_rows:
                return cursor.fetchall()
            if not cursor.with_rows:
                connection.commit()
            return cursor.rowcount
        except MySQLError:
            _raise_database_error(
                ErrorCode.DB_QUERY_ERR,
                "database",
                "MySQL query failed.",
            )
        finally:
            _close_cursor(cursor)
    finally:
        _close_connection(connection)


def _database_value(value: Any) -> Any:
    if isinstance(value, (dict, list)):
        return json.dumps(value, separators=(",", ":"))
    return value


def _rollback(connection: Any) -> None:
    try:
        connection.rollback()
    except MySQLError:
        _raise_database_error(
            ErrorCode.DB_QUERY_ERR,
            "database",
            "MySQL transaction rollback failed.",
        )


def _cursor(connection: Any, **options: Any) -> Any:
    try:
        return connection.cursor(**options)
    except MySQLError:
        _raise_database_error(
            ErrorCode.DB_QUERY_ERR,
            "database",
            "MySQL cursor creation failed.",
        )


def _close_cursor(cursor: Any) -> None:
    try:
        cursor.close()
    except MySQLError:
        _raise_database_error(
            ErrorCode.DB_QUERY_ERR,
            "database",
            "MySQL cursor close failed.",
        )


def _close_connection(connection: Any) -> None:
    try:
        connection.close()
    except MySQLError:
        _raise_database_error(
            ErrorCode.DB_CONN_ERR,
            "database",
            "MySQL connection close failed.",
        )


def _raise_database_error(
    error_code: ErrorCode,
    module: str,
    message: str,
) -> NoReturn:
    log_error(error_code, module, message)
    raise DatabaseError(error_code, message) from None


if __name__ == "__main__":
    init_db()
    print("MySQL schema is ready.")
