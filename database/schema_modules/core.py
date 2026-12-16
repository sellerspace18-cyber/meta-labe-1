"""Schema definitions for the core domain."""

from typing import Any


TABLES: dict[str, dict[str, Any]] = {
    "users": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS users (
                id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                username VARCHAR(64) NOT NULL,
                password_hash VARCHAR(255) NOT NULL,
                role ENUM('ADMIN', 'USER') NOT NULL DEFAULT 'USER',
                permissions_json JSON NOT NULL DEFAULT (JSON_ARRAY('*')),
                is_active BOOLEAN NOT NULL DEFAULT TRUE,
                created_by BIGINT UNSIGNED NULL,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
                    ON UPDATE CURRENT_TIMESTAMP,
                UNIQUE KEY uq_users_username (username),
                INDEX idx_users_active_role (is_active, role)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "id", "username", "password_hash", "role", "permissions_json",
            "is_active", "created_by", "created_at", "updated_at",
        ),
        "primary_key": ("id",),
    },
    "logs": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS logs (
                id INT AUTO_INCREMENT PRIMARY KEY,
                level VARCHAR(32) NOT NULL,
                module VARCHAR(128) NOT NULL,
                message TEXT NOT NULL,
                created_at VARCHAR(64) NOT NULL
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": ("id", "level", "module", "message", "created_at"),
        "primary_key": ("id",),
    },
    "app_settings": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS app_settings (
                setting_key VARCHAR(100) PRIMARY KEY,
                setting_value TEXT,
                updated_at VARCHAR(64) NOT NULL
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": ("setting_key", "setting_value", "updated_at"),
        "primary_key": ("setting_key",),
    },
    "service_error_logs": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS service_error_logs (
                id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                request_id VARCHAR(64) NULL,
                service_name VARCHAR(128) NOT NULL,
                operation VARCHAR(128) NOT NULL,
                error_type VARCHAR(128) NOT NULL,
                error_message TEXT NOT NULL,
                severity VARCHAR(16) NOT NULL DEFAULT 'ERROR',
                resolved BOOLEAN NOT NULL DEFAULT FALSE,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                INDEX idx_service_error_service_created (service_name, created_at),
                INDEX idx_service_error_resolved_created (resolved, created_at)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "id", "request_id", "service_name", "operation", "error_type",
            "error_message", "severity", "resolved", "created_at",
        ),
        "primary_key": ("id",),
    },
    "system_state": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS system_state (
                `key` VARCHAR(100) PRIMARY KEY,
                `value` TEXT NOT NULL,
                updated_at VARCHAR(64) NOT NULL
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": ("key", "value", "updated_at"),
        "primary_key": ("key",),
    },
}
