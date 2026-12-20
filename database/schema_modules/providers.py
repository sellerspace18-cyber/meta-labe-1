"""Schema definitions for the providers domain."""

from typing import Any


TABLES: dict[str, dict[str, Any]] = {
    "provider_history": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS provider_history (
                id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                provider_id BIGINT UNSIGNED NOT NULL,
                var_key VARCHAR(128) NULL,
                action VARCHAR(32) NOT NULL,
                status VARCHAR(32) NULL,
                summary TEXT,
                error_detail TEXT,
                previous_value_encrypted TEXT NULL,
                previous_last4 CHAR(4) NULL,
                previous_var_type VARCHAR(32) NULL,
                previous_is_secret BOOLEAN NULL,
                previous_status VARCHAR(32) NULL,
                changed_by VARCHAR(128) NULL,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                INDEX idx_provider_history_provider_created (provider_id, created_at, id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "id", "provider_id", "var_key", "action", "status", "summary",
            "error_detail", "previous_value_encrypted", "previous_last4",
            "previous_var_type", "previous_is_secret", "previous_status",
            "changed_by", "created_at",
        ),
        "primary_key": ("id",),
        "add_columns": {
            "previous_value_encrypted": (
                "ALTER TABLE provider_history ADD COLUMN "
                "previous_value_encrypted TEXT NULL"
            ),
            "previous_last4": (
                "ALTER TABLE provider_history ADD COLUMN previous_last4 CHAR(4) NULL"
            ),
            "previous_var_type": (
                "ALTER TABLE provider_history ADD COLUMN previous_var_type VARCHAR(32) NULL"
            ),
            "previous_is_secret": (
                "ALTER TABLE provider_history ADD COLUMN previous_is_secret BOOLEAN NULL"
            ),
            "previous_status": (
                "ALTER TABLE provider_history ADD COLUMN previous_status VARCHAR(32) NULL"
            ),
        },
        "modify_columns": {
            "action": (
                "varchar(32)",
                "ALTER TABLE provider_history MODIFY COLUMN action VARCHAR(32) NOT NULL",
            ),
        },
    },
    "ai_chat_messages": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS ai_chat_messages (
                id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                provider_slug VARCHAR(128) NOT NULL,
                model_name VARCHAR(255) NOT NULL,
                role ENUM('user', 'assistant', 'system') NOT NULL,
                content TEXT NOT NULL,
                status ENUM('SENT', 'RECEIVED', 'EDITED', 'FAILED') NOT NULL,
                error_detail TEXT NULL,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
                    ON UPDATE CURRENT_TIMESTAMP,
                INDEX idx_ai_chat_messages_created (created_at, id),
                INDEX idx_ai_chat_messages_provider (provider_slug)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "id", "provider_slug", "model_name", "role", "content", "status",
            "error_detail", "created_at", "updated_at",
        ),
        "primary_key": ("id",),
    },
    "provider_variables": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS provider_variables (
                id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                owner_user_id INT NULL,
                provider_id BIGINT UNSIGNED NOT NULL,
                var_key VARCHAR(128) NOT NULL,
                var_type ENUM('TOKEN', 'API_KEY', 'PASSWORD', 'ID', 'CONFIG') NOT NULL,
                description TEXT,
                encrypted_value TEXT,
                last4 CHAR(4) NOT NULL DEFAULT '',
                is_secret BOOLEAN NOT NULL DEFAULT TRUE,
                status ENUM('ACTIVE', 'FAILED', 'ROTATED') NOT NULL DEFAULT 'ACTIVE',
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
                    ON UPDATE CURRENT_TIMESTAMP,
                UNIQUE KEY uq_provider_variables_owner_provider_key
                    (owner_user_id, provider_id, var_key),
                INDEX idx_provider_variables_owner (owner_user_id),
                INDEX idx_provider_variables_provider_status (provider_id, status)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "id", "owner_user_id", "provider_id", "var_key", "var_type", "description",
            "encrypted_value", "last4", "is_secret", "status",
            "created_at", "updated_at",
        ),
        "primary_key": ("id",),
        "tenant_owned": True,
        "add_columns": {
            "owner_user_id": (
                "ALTER TABLE provider_variables ADD COLUMN owner_user_id INT NULL"
            ),
        },
        "add_indexes": {
            "idx_provider_variables_owner": (
                "ALTER TABLE provider_variables ADD INDEX "
                "idx_provider_variables_owner (owner_user_id)"
            ),
        },
        "index_migrations": {
            "uq_provider_variables_provider_key": (
                "uq_provider_variables_owner_provider_key",
                "ALTER TABLE provider_variables ADD UNIQUE KEY "
                "uq_provider_variables_owner_provider_key "
                "(owner_user_id, provider_id, var_key)",
            ),
        },
    },
    "ai_connection_history": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS ai_connection_history (
                id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                connection_id BIGINT UNSIGNED NOT NULL,
                provider_name ENUM(
                    'GEMINI', 'OPENAI', 'ANTHROPIC', 'OPENROUTER', 'CUSTOM'
                ) NOT NULL,
                token_name VARCHAR(255) NOT NULL,
                model_name VARCHAR(255) NOT NULL DEFAULT '',
                base_url TEXT,
                api_key_encrypted TEXT NOT NULL,
                key_last4 CHAR(4) NOT NULL DEFAULT '',
                status ENUM('ACTIVE', 'FAILED', 'RATE_LIMITED', 'PAUSED')
                    NOT NULL DEFAULT 'ACTIVE',
                change_reason TEXT,
                last_error TEXT,
                changed_by VARCHAR(128) NULL,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                INDEX idx_ai_connection_history_connection_created
                    (connection_id, created_at, id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "id", "connection_id", "provider_name", "token_name", "model_name",
            "base_url", "api_key_encrypted", "key_last4", "status",
            "change_reason", "last_error", "changed_by", "created_at",
        ),
        "primary_key": ("id",),
    },
    "meta_connection_history": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS meta_connection_history (
                id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                connection_id BIGINT UNSIGNED NOT NULL,
                token_name VARCHAR(255) NOT NULL DEFAULT '',
                business_name VARCHAR(255) NOT NULL,
                account_id VARCHAR(128) NOT NULL,
                account_type ENUM('PRODUCTION', 'SANDBOX') NOT NULL,
                app_id VARCHAR(128) NOT NULL DEFAULT '',
                api_version VARCHAR(16) NOT NULL DEFAULT 'v21.0',
                access_token_encrypted TEXT NOT NULL,
                app_secret_encrypted TEXT NULL,
                token_last4 CHAR(4) NOT NULL DEFAULT '',
                status ENUM(
                    'ACTIVE', 'TOKEN_EXPIRED', 'PERMISSION_MISSING',
                    'RATE_LIMITED', 'BANNED_RISK', 'PAUSED'
                ) NOT NULL DEFAULT 'PAUSED',
                change_reason TEXT,
                last_error TEXT,
                changed_by VARCHAR(128) NULL,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                INDEX idx_meta_connection_history_connection_created
                    (connection_id, created_at, id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "id", "connection_id", "token_name", "business_name", "account_id",
            "account_type", "app_id", "api_version", "access_token_encrypted",
            "app_secret_encrypted", "token_last4", "status", "change_reason",
            "last_error", "changed_by", "created_at",
        ),
        "primary_key": ("id",),
    },
    "config_vault_history": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS config_vault_history (
                id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                config_key VARCHAR(128) NOT NULL,
                category ENUM('META', 'AI', 'APP') NOT NULL,
                encrypted_value TEXT NOT NULL,
                last4 CHAR(4) NOT NULL DEFAULT '',
                status ENUM('ACTIVE', 'FAILED', 'ROTATED', 'REVOKED')
                    NOT NULL DEFAULT 'ACTIVE',
                change_reason TEXT,
                last_error TEXT,
                changed_by VARCHAR(128) NULL,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                INDEX idx_config_vault_history_key_created (config_key, created_at, id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "id", "config_key", "category", "encrypted_value", "last4",
            "status", "change_reason", "last_error", "changed_by", "created_at",
        ),
        "primary_key": ("id",),
    },
    "external_providers": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS external_providers (
                id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                owner_user_id INT NULL,
                slug VARCHAR(128) NOT NULL,
                name VARCHAR(255) NOT NULL,
                category ENUM('META', 'AI', 'MESSAGING', 'ANALYTICS', 'CUSTOM') NOT NULL,
                description TEXT,
                job VARCHAR(255),
                base_url TEXT,
                test_endpoint VARCHAR(255),
                auth_method ENUM('BEARER_HEADER', 'QUERY_PARAM', 'CUSTOM_HEADER', 'NONE')
                    NOT NULL DEFAULT 'NONE',
                auth_param_name VARCHAR(128),
                auth_var_key VARCHAR(128),
                status ENUM('ACTIVE', 'UNTESTED', 'FAILED', 'RATE_LIMITED', 'DISABLED')
                    NOT NULL DEFAULT 'UNTESTED',
                enabled BOOLEAN NOT NULL DEFAULT TRUE,
                last_tested_at DATETIME NULL,
                last_test_status VARCHAR(16) NULL,
                last_error TEXT,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
                    ON UPDATE CURRENT_TIMESTAMP,
                UNIQUE KEY uq_external_providers_owner_slug (owner_user_id, slug),
                INDEX idx_external_providers_owner (owner_user_id),
                INDEX idx_external_providers_category_enabled (category, enabled)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "id", "owner_user_id", "slug", "name", "category", "description", "job", "base_url",
            "test_endpoint", "auth_method", "auth_param_name", "auth_var_key",
            "status", "enabled", "last_tested_at", "last_test_status",
            "last_error", "created_at", "updated_at",
        ),
        "primary_key": ("id",),
        "tenant_owned": True,
        "add_columns": {
            "owner_user_id": (
                "ALTER TABLE external_providers ADD COLUMN owner_user_id INT NULL"
            ),
        },
        "add_indexes": {
            "idx_external_providers_owner": (
                "ALTER TABLE external_providers ADD INDEX "
                "idx_external_providers_owner (owner_user_id)"
            ),
        },
        "index_migrations": {
            "uq_external_providers_slug": (
                "uq_external_providers_owner_slug",
                "ALTER TABLE external_providers ADD UNIQUE KEY "
                "uq_external_providers_owner_slug (owner_user_id, slug)",
            ),
        },
    },
    "meta_events_log": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS meta_events_log (
                id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                account_id VARCHAR(128) NOT NULL,
                event_type VARCHAR(64) NOT NULL,
                severity ENUM('INFO', 'WARNING', 'CRITICAL') NOT NULL,
                meta_error_code VARCHAR(32) NULL,
                message TEXT NOT NULL,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                INDEX idx_meta_events_account_created (account_id, created_at),
                INDEX idx_meta_events_severity_created (severity, created_at)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "id", "account_id", "event_type", "severity", "meta_error_code",
            "message", "created_at",
        ),
        "primary_key": ("id",),
    },
    "ai_connections": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS ai_connections (
                id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                owner_user_id INT NULL,
                provider_name ENUM(
                    'GEMINI', 'OPENAI', 'ANTHROPIC', 'OPENROUTER', 'CUSTOM'
                ) NOT NULL,
                token_name VARCHAR(255) NOT NULL,
                model_name VARCHAR(255) NOT NULL DEFAULT '',
                base_url TEXT,
                api_key_encrypted TEXT NOT NULL,
                key_last4 CHAR(4) NOT NULL DEFAULT '',
                status ENUM('ACTIVE', 'FAILED', 'RATE_LIMITED', 'PAUSED')
                    NOT NULL DEFAULT 'ACTIVE',
                enabled BOOLEAN NOT NULL DEFAULT TRUE,
                is_default BOOLEAN NOT NULL DEFAULT FALSE,
                last_verified_at DATETIME NULL,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
                    ON UPDATE CURRENT_TIMESTAMP,
                INDEX idx_ai_connections_enabled_default
                    (enabled, status, is_default),
                INDEX idx_ai_connections_owner (owner_user_id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "id", "owner_user_id", "provider_name", "token_name", "model_name", "base_url",
            "api_key_encrypted", "key_last4", "status", "enabled", "is_default",
            "last_verified_at", "created_at", "updated_at",
        ),
        "primary_key": ("id",),
        "tenant_owned": True,
        "add_columns": {
            "owner_user_id": (
                "ALTER TABLE ai_connections ADD COLUMN owner_user_id INT NULL"
            ),
        },
        "add_indexes": {
            "idx_ai_connections_owner": (
                "ALTER TABLE ai_connections ADD INDEX "
                "idx_ai_connections_owner (owner_user_id)"
            ),
        },
    },
    "config_vault": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS config_vault (
                id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                config_key VARCHAR(128) NOT NULL,
                category ENUM('META', 'AI', 'APP') NOT NULL,
                encrypted_value TEXT NOT NULL,
                last4 CHAR(4) NOT NULL DEFAULT '',
                is_secret BOOLEAN NOT NULL DEFAULT TRUE,
                status ENUM('ACTIVE', 'FAILED', 'ROTATED', 'REVOKED')
                    NOT NULL DEFAULT 'ACTIVE',
                note TEXT,
                updated_by VARCHAR(128) NULL,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
                    ON UPDATE CURRENT_TIMESTAMP,
                UNIQUE KEY uq_config_vault_key (config_key),
                INDEX idx_config_vault_category_status (category, status)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "id", "config_key", "category", "encrypted_value", "last4",
            "is_secret", "status", "note", "updated_by", "created_at",
            "updated_at",
        ),
        "primary_key": ("id",),
    },
    "meta_connections": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS meta_connections (
                id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                owner_user_id INT NULL,
                token_name VARCHAR(255) NOT NULL DEFAULT '',
                business_name VARCHAR(255) NOT NULL,
                account_id VARCHAR(128) NOT NULL,
                account_type ENUM('PRODUCTION', 'SANDBOX') NOT NULL,
                app_id VARCHAR(128) NOT NULL DEFAULT '',
                api_version VARCHAR(16) NOT NULL DEFAULT 'v21.0',
                page_id VARCHAR(128) NOT NULL DEFAULT '',
                access_token_encrypted TEXT NOT NULL,
                app_secret_encrypted TEXT,
                token_last4 CHAR(4) NOT NULL DEFAULT '',
                permissions_json JSON,
                token_expires_at DATETIME NULL,
                status ENUM(
                    'ACTIVE', 'TOKEN_EXPIRED', 'PERMISSION_MISSING',
                    'RATE_LIMITED', 'BANNED_RISK', 'PAUSED'
                ) NOT NULL DEFAULT 'PAUSED',
                rate_limit_per_hour INT UNSIGNED NOT NULL DEFAULT 30,
                enabled BOOLEAN NOT NULL DEFAULT TRUE,
                last_verified_at DATETIME NULL,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
                    ON UPDATE CURRENT_TIMESTAMP,
                UNIQUE KEY uq_meta_connections_owner_account_type
                    (owner_user_id, account_id, account_type),
                INDEX idx_meta_connections_owner (owner_user_id),
                INDEX idx_meta_connections_type_enabled (account_type, enabled)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "id", "owner_user_id", "token_name", "business_name", "account_id", "account_type",
            "app_id", "api_version", "page_id", "access_token_encrypted", "app_secret_encrypted",
            "token_last4", "permissions_json", "token_expires_at", "status",
            "rate_limit_per_hour", "enabled", "last_verified_at", "created_at",
            "updated_at",
        ),
        "index_migrations": {
            "uq_meta_connections_account_type": (
                "uq_meta_connections_owner_account_type",
                "ALTER TABLE meta_connections ADD UNIQUE KEY "
                "uq_meta_connections_owner_account_type "
                "(owner_user_id, account_id, account_type)",
            ),
            "uq_meta_connections_account": (
                "uq_meta_connections_owner_account_type",
                "ALTER TABLE meta_connections ADD UNIQUE KEY "
                "uq_meta_connections_owner_account_type "
                "(owner_user_id, account_id, account_type)",
            ),
        },
        "primary_key": ("id",),
        "tenant_owned": True,
        "add_columns": {
            "token_name": (
                "ALTER TABLE meta_connections ADD COLUMN token_name "
                "VARCHAR(255) NOT NULL DEFAULT ''"
            ),
            "api_version": (
                "ALTER TABLE meta_connections ADD COLUMN api_version "
                "VARCHAR(16) NOT NULL DEFAULT 'v21.0'"
            ),
            "owner_user_id": (
                "ALTER TABLE meta_connections ADD COLUMN owner_user_id INT NULL"
            ),
        },
        "add_indexes": {
            "idx_meta_connections_owner": (
                "ALTER TABLE meta_connections ADD INDEX "
                "idx_meta_connections_owner (owner_user_id)"
            ),
        },
    },
    "noyau_events": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS noyau_events (
                id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                provider_id BIGINT UNSIGNED NULL,
                provider_slug VARCHAR(128) NOT NULL,
                var_key VARCHAR(128) NULL,
                source_layer VARCHAR(64) NOT NULL,
                event_type ENUM(
                    'ERROR', 'RATE_LIMIT', 'BAN_RISK', 'ROTATED',
                    'TEST_PASS', 'TEST_FAIL', 'INFO'
                ) NOT NULL,
                severity ENUM('INFO', 'WARNING', 'CRITICAL') NOT NULL,
                error_code VARCHAR(64) NULL,
                message TEXT NOT NULL,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                INDEX idx_noyau_events_provider_created (provider_id, created_at, id),
                INDEX idx_noyau_events_severity_created (severity, created_at, id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "id", "provider_id", "provider_slug", "var_key", "source_layer",
            "event_type", "severity", "error_code", "message", "created_at",
        ),
        "primary_key": ("id",),
    },
}
