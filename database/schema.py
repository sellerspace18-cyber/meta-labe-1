"""Registry of MySQL tables owned by the application."""

from typing import Any


TABLES: dict[str, dict[str, Any]] = {
    "external_providers": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS external_providers (
                id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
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
                UNIQUE KEY uq_external_providers_slug (slug),
                INDEX idx_external_providers_category_enabled (category, enabled)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "id", "slug", "name", "category", "description", "job", "base_url",
            "test_endpoint", "auth_method", "auth_param_name", "auth_var_key",
            "status", "enabled", "last_tested_at", "last_test_status",
            "last_error", "created_at", "updated_at",
        ),
        "primary_key": ("id",),
    },
    "provider_variables": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS provider_variables (
                id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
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
                UNIQUE KEY uq_provider_variables_provider_key (provider_id, var_key),
                INDEX idx_provider_variables_provider_status (provider_id, status)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "id", "provider_id", "var_key", "var_type", "description",
            "encrypted_value", "last4", "is_secret", "status",
            "created_at", "updated_at",
        ),
        "primary_key": ("id",),
    },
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
    "meta_connections": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS meta_connections (
                id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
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
                UNIQUE KEY uq_meta_connections_account_type (account_id, account_type),
                INDEX idx_meta_connections_type_enabled (account_type, enabled)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "id", "token_name", "business_name", "account_id", "account_type",
            "app_id", "api_version", "page_id", "access_token_encrypted", "app_secret_encrypted",
            "token_last4", "permissions_json", "token_expires_at", "status",
            "rate_limit_per_hour", "enabled", "last_verified_at", "created_at",
            "updated_at",
        ),
        "add_columns": {
            "token_name": (
                "ALTER TABLE meta_connections ADD COLUMN token_name "
                "VARCHAR(255) NOT NULL DEFAULT ''"
            ),
            "api_version": (
                "ALTER TABLE meta_connections ADD COLUMN api_version "
                "VARCHAR(16) NOT NULL DEFAULT 'v21.0'"
            ),
        },
        "index_migrations": {
            "uq_meta_connections_account": (
                "uq_meta_connections_account_type",
                "ALTER TABLE meta_connections ADD UNIQUE KEY "
                "uq_meta_connections_account_type (account_id, account_type)",
            ),
        },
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
    "ai_connections": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS ai_connections (
                id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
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
                    (enabled, status, is_default)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "id", "provider_name", "token_name", "model_name", "base_url",
            "api_key_encrypted", "key_last4", "status", "enabled", "is_default",
            "last_verified_at", "created_at", "updated_at",
        ),
        "primary_key": ("id",),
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
    "accounts": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS accounts (
                account_id VARCHAR(64) PRIMARY KEY,
                name VARCHAR(255) NOT NULL,
                enabled BOOLEAN NOT NULL DEFAULT FALSE,
                rate_limit_per_hour INT UNSIGNED NOT NULL DEFAULT 30,
                updated_at VARCHAR(64) NOT NULL
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": ("account_id", "name", "enabled", "rate_limit_per_hour", "updated_at"),
        "primary_key": ("account_id",),
    },
    "meta_pages": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS meta_pages (
                id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                provider_id BIGINT UNSIGNED NOT NULL,
                page_id VARCHAR(128) NOT NULL,
                name VARCHAR(255) NULL,
                category VARCHAR(255) NULL,
                about TEXT NULL,
                fan_count BIGINT NULL,
                followers_count BIGINT NULL,
                website TEXT NULL,
                ig_account_id VARCHAR(128) NULL,
                ig_username VARCHAR(255) NULL,
                ig_followers_count BIGINT NULL,
                page_token_encrypted TEXT NULL,
                raw_json JSON NULL,
                synced_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
                    ON UPDATE CURRENT_TIMESTAMP,
                UNIQUE KEY uq_meta_pages_page_id (page_id),
                INDEX idx_meta_pages_provider (provider_id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "id", "provider_id", "page_id", "name", "category", "about",
            "fan_count", "followers_count", "website", "ig_account_id",
            "ig_username", "ig_followers_count", "page_token_encrypted",
            "raw_json", "synced_at", "updated_at",
        ),
        "primary_key": ("page_id",),
    },
    "messaging_channels": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS messaging_channels (
                id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                provider_id BIGINT UNSIGNED NULL,
                platform ENUM('WHATSAPP', 'FACEBOOK', 'INSTAGRAM') NOT NULL,
                external_account_id VARCHAR(128) NULL,
                phone_number_id VARCHAR(128) NULL,
                display_name VARCHAR(255) NULL,
                status ENUM('ACTIVE', 'UNTESTED', 'FAILED') NOT NULL DEFAULT 'UNTESTED',
                raw_json JSON NULL,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
                    ON UPDATE CURRENT_TIMESTAMP,
                UNIQUE KEY uq_messaging_channels_account
                    (platform, external_account_id),
                INDEX idx_messaging_channels_provider (provider_id),
                INDEX idx_messaging_channels_status (status)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "id", "provider_id", "platform", "external_account_id",
            "phone_number_id", "display_name", "status", "raw_json",
            "created_at", "updated_at",
        ),
        "primary_key": ("id",),
    },
    "messaging_messages": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS messaging_messages (
                id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                channel_id BIGINT UNSIGNED NULL,
                platform ENUM('WHATSAPP', 'FACEBOOK', 'INSTAGRAM') NOT NULL,
                direction ENUM('INBOUND', 'OUTBOUND') NOT NULL,
                external_message_id VARCHAR(128) NULL,
                sender_id VARCHAR(128) NULL,
                recipient_id VARCHAR(128) NULL,
                message_type VARCHAR(64) NULL,
                body TEXT NULL,
                status ENUM('RECEIVED', 'SENT', 'FAILED') NOT NULL,
                raw_json JSON NULL,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE KEY uq_messaging_messages_external (external_message_id),
                INDEX idx_messaging_messages_channel_created (channel_id, created_at),
                INDEX idx_messaging_messages_platform_created (platform, created_at)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "id", "channel_id", "platform", "direction", "external_message_id",
            "sender_id", "recipient_id", "message_type", "body", "status",
            "raw_json", "created_at",
        ),
        "primary_key": ("id",),
    },
    "wa_web_sessions": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS wa_web_sessions (
                session_id VARCHAR(64) NOT NULL PRIMARY KEY,
                status VARCHAR(32) NOT NULL,
                phone_number VARCHAR(32) NULL,
                display_name VARCHAR(100) NULL,
                last_error TEXT NULL,
                updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
                    ON UPDATE CURRENT_TIMESTAMP
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "session_id", "status", "phone_number", "display_name",
            "last_error", "updated_at",
        ),
        "primary_key": ("session_id",),
    },
    "wa_customer_profiles": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS wa_customer_profiles (
                session_id VARCHAR(64) NOT NULL,
                phone_number VARCHAR(32) NOT NULL,
                extracted_name VARCHAR(255) NULL,
                last_channel_type VARCHAR(32) NOT NULL DEFAULT 'whatsapp_web',
                last_session_id VARCHAR(64) NULL,
                last_product VARCHAR(255) NULL,
                last_intent VARCHAR(255) NULL,
                last_tone VARCHAR(64) NULL,
                anomaly_flag BOOLEAN NOT NULL DEFAULT FALSE,
                anomaly_reason TEXT NULL,
                total_messages INT NOT NULL DEFAULT 0,
                last_message_at DATETIME NULL,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
                    ON UPDATE CURRENT_TIMESTAMP,
                PRIMARY KEY (session_id, phone_number),
                INDEX idx_wa_customer_profiles_updated (updated_at)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "session_id", "phone_number", "extracted_name", "last_channel_type",
            "last_session_id", "last_product", "last_intent", "last_tone",
            "anomaly_flag", "anomaly_reason", "total_messages",
            "last_message_at", "created_at", "updated_at",
        ),
        "primary_key": ("session_id", "phone_number"),
    },
    "wa_messages": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS wa_messages (
                id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                channel_type VARCHAR(32) NOT NULL DEFAULT 'whatsapp_web',
                session_id VARCHAR(64) NOT NULL,
                phone_number VARCHAR(32) NOT NULL,
                conversation_id VARCHAR(128) NOT NULL,
                external_message_id VARCHAR(128) NULL,
                direction ENUM('INBOUND', 'OUTBOUND') NOT NULL,
                text TEXT NOT NULL,
                message_type VARCHAR(24) NOT NULL DEFAULT 'text',
                media_filename VARCHAR(255) NULL,
                media_mime VARCHAR(128) NULL,
                extracted_product VARCHAR(255) NULL,
                extracted_intent VARCHAR(255) NULL,
                extracted_tone VARCHAR(64) NULL,
                anomaly_flag BOOLEAN NOT NULL DEFAULT FALSE,
                anomaly_reason TEXT NULL,
                message_timestamp DATETIME NOT NULL,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE KEY uq_wa_messages_session_external
                    (session_id, external_message_id),
                INDEX idx_wa_messages_phone_timestamp
                    (phone_number, message_timestamp)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "id", "channel_type", "session_id", "phone_number",
            "conversation_id", "external_message_id", "direction", "text",
            "message_type", "media_filename", "media_mime",
            "extracted_product", "extracted_intent", "extracted_tone",
            "anomaly_flag", "anomaly_reason", "message_timestamp", "created_at",
        ),
        "primary_key": ("id",),
        "add_indexes": {
            "idx_wa_messages_session_phone_created": (
                "ALTER TABLE `wa_messages` ADD INDEX "
                "`idx_wa_messages_session_phone_created` "
                "(`session_id`, `phone_number`, `created_at`)"
            ),
        },
    },
    "wa_reply_drafts": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS wa_reply_drafts (
                id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                channel_type VARCHAR(32) NOT NULL DEFAULT 'whatsapp_web',
                session_id VARCHAR(64) NOT NULL,
                phone_number VARCHAR(32) NOT NULL,
                trigger_message_id BIGINT UNSIGNED NULL,
                original_draft TEXT NOT NULL,
                edited_draft TEXT NULL,
                final_sent TEXT NULL,
                status ENUM(
                    'PENDING_APPROVAL', 'EDITED', 'APPROVED_SENT', 'DISCARDED'
                ) NOT NULL DEFAULT 'PENDING_APPROVAL',
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
                    ON UPDATE CURRENT_TIMESTAMP,
                INDEX idx_wa_reply_drafts_customer_status
                    (phone_number, status, created_at)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "id", "channel_type", "session_id", "phone_number",
            "trigger_message_id", "original_draft", "edited_draft",
            "final_sent", "status", "created_at", "updated_at",
        ),
        "primary_key": ("id",),
        "add_indexes": {
            "idx_wa_reply_drafts_session_phone_status": (
                "ALTER TABLE `wa_reply_drafts` ADD INDEX "
                "`idx_wa_reply_drafts_session_phone_status` "
                "(`session_id`, `phone_number`, `status`)"
            ),
        },
    },
    "meta_page_posts": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS meta_page_posts (
                id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                page_id VARCHAR(128) NOT NULL,
                post_id VARCHAR(128) NOT NULL,
                platform ENUM('FACEBOOK', 'INSTAGRAM') NOT NULL,
                message TEXT NULL,
                media_type VARCHAR(64) NULL,
                permalink_url TEXT NULL,
                created_time DATETIME NULL,
                likes_count BIGINT NULL,
                comments_count BIGINT NULL,
                shares_count BIGINT NULL,
                raw_json JSON NULL,
                synced_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE KEY uq_meta_page_posts_post_id (post_id),
                INDEX idx_meta_page_posts_page_created (page_id, created_time)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "id", "page_id", "post_id", "platform", "message", "media_type",
            "permalink_url", "created_time", "likes_count", "comments_count",
            "shares_count", "raw_json", "synced_at",
        ),
        "primary_key": ("post_id",),
    },
    "meta_page_comments": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS meta_page_comments (
                id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                page_id VARCHAR(128) NOT NULL,
                post_id VARCHAR(128) NOT NULL,
                comment_id VARCHAR(128) NOT NULL,
                platform ENUM('FACEBOOK', 'INSTAGRAM') NOT NULL,
                author_name VARCHAR(255) NULL,
                author_id VARCHAR(128) NULL,
                message TEXT NULL,
                created_time DATETIME NULL,
                parent_comment_id VARCHAR(128) NULL,
                is_replied BOOLEAN NOT NULL DEFAULT FALSE,
                raw_json JSON NULL,
                synced_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE KEY uq_meta_page_comments_comment_id (comment_id),
                INDEX idx_meta_page_comments_post_created (post_id, created_time)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "id", "page_id", "post_id", "comment_id", "platform",
            "author_name", "author_id", "message", "created_time",
            "parent_comment_id", "is_replied", "raw_json", "synced_at",
        ),
        "primary_key": ("comment_id",),
    },
    "meta_page_insights": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS meta_page_insights (
                id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                page_id VARCHAR(128) NOT NULL,
                platform ENUM('FACEBOOK', 'INSTAGRAM') NOT NULL,
                metric_name VARCHAR(128) NULL,
                period VARCHAR(32) NULL,
                value_json JSON NULL,
                end_time DATETIME NULL,
                synced_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                INDEX idx_meta_page_insights_identity
                    (page_id, platform, metric_name, period, end_time)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "id", "page_id", "platform", "metric_name", "period",
            "value_json", "end_time", "synced_at",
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
    "sync_snapshots": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS sync_snapshots (
                id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                account_id VARCHAR(64) NOT NULL,
                synced_at VARCHAR(64) NOT NULL,
                source VARCHAR(64) NOT NULL DEFAULT 'manual',
                date_preset VARCHAR(32) NOT NULL DEFAULT 'last_30d',
                total_campaigns INT UNSIGNED NOT NULL DEFAULT 0,
                total_spend DECIMAL(16, 2) NOT NULL DEFAULT 0.00,
                notes TEXT,
                INDEX idx_sync_snapshots_account_synced (account_id, synced_at, id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "id", "account_id", "synced_at", "source", "date_preset",
            "total_campaigns", "total_spend", "notes",
        ),
        "primary_key": ("id",),
        "add_columns": {
            "date_preset": (
                "ALTER TABLE sync_snapshots ADD COLUMN "
                "date_preset VARCHAR(32) NOT NULL DEFAULT 'last_30d'"
            ),
        },
    },
    "snapshot_campaigns": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS snapshot_campaigns (
                id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                snapshot_id BIGINT UNSIGNED NOT NULL,
                account_id VARCHAR(64) NOT NULL,
                campaign_id VARCHAR(64) NOT NULL,
                name VARCHAR(255) NOT NULL DEFAULT '',
                status VARCHAR(64) NOT NULL DEFAULT '',
                objective VARCHAR(128) NOT NULL DEFAULT '',
                daily_budget DECIMAL(16, 2) DEFAULT 0.00,
                lifetime_budget DECIMAL(16, 2) DEFAULT 0.00,
                spend DECIMAL(16, 2) DEFAULT 0.00,
                impressions BIGINT UNSIGNED DEFAULT 0,
                clicks BIGINT UNSIGNED DEFAULT 0,
                reach BIGINT UNSIGNED DEFAULT 0,
                frequency DECIMAL(14, 4) DEFAULT 0.0000,
                cpc DECIMAL(14, 4) DEFAULT 0.0000,
                cpm DECIMAL(14, 4) DEFAULT 0.0000,
                ctr DECIMAL(14, 4) DEFAULT 0.0000,
                conversions DECIMAL(16, 4) DEFAULT 0.0000,
                roas DECIMAL(14, 4) DEFAULT 0.0000,
                user_note TEXT,
                UNIQUE KEY uq_snapshot_campaign (snapshot_id, campaign_id),
                INDEX idx_snapshot_campaigns_account (account_id),
                CONSTRAINT fk_snapshot_campaign_snapshot
                    FOREIGN KEY (snapshot_id) REFERENCES sync_snapshots (id)
                    ON DELETE CASCADE
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "id", "snapshot_id", "account_id", "campaign_id", "name", "status",
            "objective", "daily_budget", "lifetime_budget", "spend", "impressions",
            "clicks", "reach", "frequency", "cpc", "cpm", "ctr", "conversions",
            "roas", "user_note",
        ),
        "primary_key": ("id",),
    },
    "snapshot_adsets": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS snapshot_adsets (
                id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                snapshot_id BIGINT UNSIGNED NOT NULL,
                account_id VARCHAR(64) NOT NULL,
                adset_id VARCHAR(64) NOT NULL,
                campaign_id VARCHAR(64) NOT NULL DEFAULT '',
                name VARCHAR(255) NOT NULL DEFAULT '',
                status VARCHAR(64) NOT NULL DEFAULT '',
                optimization_goal VARCHAR(128) NOT NULL DEFAULT '',
                daily_budget DECIMAL(16, 2) DEFAULT 0.00,
                age_min INT UNSIGNED DEFAULT NULL,
                age_max INT UNSIGNED DEFAULT NULL,
                genders JSON,
                countries JSON,
                platforms JSON,
                targeting_summary TEXT,
                spend DECIMAL(16, 2) DEFAULT 0.00,
                impressions BIGINT UNSIGNED DEFAULT 0,
                clicks BIGINT UNSIGNED DEFAULT 0,
                reach BIGINT UNSIGNED DEFAULT 0,
                frequency DECIMAL(14, 4) DEFAULT 0.0000,
                cpc DECIMAL(14, 4) DEFAULT 0.0000,
                cpm DECIMAL(14, 4) DEFAULT 0.0000,
                ctr DECIMAL(14, 4) DEFAULT 0.0000,
                conversions DECIMAL(16, 4) DEFAULT 0.0000,
                roas DECIMAL(14, 4) DEFAULT 0.0000,
                UNIQUE KEY uq_snapshot_adset (snapshot_id, adset_id),
                INDEX idx_snapshot_adsets_account (account_id),
                INDEX idx_snapshot_adsets_campaign (snapshot_id, campaign_id),
                CONSTRAINT fk_snapshot_adset_snapshot
                    FOREIGN KEY (snapshot_id) REFERENCES sync_snapshots (id)
                    ON DELETE CASCADE
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "id", "snapshot_id", "account_id", "adset_id", "campaign_id", "name",
            "status", "optimization_goal", "daily_budget", "age_min", "age_max",
            "genders", "countries", "platforms", "targeting_summary", "spend",
            "impressions", "clicks", "reach", "frequency", "cpc", "cpm", "ctr",
            "conversions", "roas",
        ),
        "primary_key": ("id",),
    },
    "snapshot_ads": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS snapshot_ads (
                id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                snapshot_id BIGINT UNSIGNED NOT NULL,
                account_id VARCHAR(64) NOT NULL,
                ad_id VARCHAR(64) NOT NULL,
                adset_id VARCHAR(64) NOT NULL DEFAULT '',
                campaign_id VARCHAR(64) NOT NULL DEFAULT '',
                name VARCHAR(255) NOT NULL DEFAULT '',
                status VARCHAR(64) NOT NULL DEFAULT '',
                creative_id VARCHAR(64) NOT NULL DEFAULT '',
                creative_type ENUM('IMAGE', 'VIDEO', 'CAROUSEL', 'LINK', 'OTHER')
                    NOT NULL DEFAULT 'OTHER',
                creative_title TEXT,
                creative_body TEXT,
                call_to_action VARCHAR(128) NOT NULL DEFAULT '',
                image_url TEXT,
                thumbnail_url TEXT,
                video_id VARCHAR(128) NOT NULL DEFAULT '',
                spend DECIMAL(16, 2) DEFAULT 0.00,
                impressions BIGINT UNSIGNED DEFAULT 0,
                clicks BIGINT UNSIGNED DEFAULT 0,
                reach BIGINT UNSIGNED DEFAULT 0,
                frequency DECIMAL(14, 4) DEFAULT 0.0000,
                cpc DECIMAL(14, 4) DEFAULT 0.0000,
                cpm DECIMAL(14, 4) DEFAULT 0.0000,
                ctr DECIMAL(14, 4) DEFAULT 0.0000,
                conversions DECIMAL(16, 4) DEFAULT 0.0000,
                roas DECIMAL(14, 4) DEFAULT 0.0000,
                video_p25 BIGINT UNSIGNED DEFAULT 0,
                video_p50 BIGINT UNSIGNED DEFAULT 0,
                video_p75 BIGINT UNSIGNED DEFAULT 0,
                user_note TEXT,
                UNIQUE KEY uq_snapshot_ad (snapshot_id, ad_id),
                INDEX idx_snapshot_ads_account (account_id),
                INDEX idx_snapshot_ads_campaign (snapshot_id, campaign_id),
                CONSTRAINT fk_snapshot_ad_snapshot
                    FOREIGN KEY (snapshot_id) REFERENCES sync_snapshots (id)
                    ON DELETE CASCADE
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "id", "snapshot_id", "account_id", "ad_id", "adset_id", "campaign_id",
            "name", "status", "creative_id", "creative_type", "creative_title",
            "creative_body", "call_to_action", "image_url", "thumbnail_url",
            "video_id", "spend", "impressions", "clicks", "reach", "frequency",
            "cpc", "cpm", "ctr", "conversions", "roas", "video_p25", "video_p50",
            "video_p75", "user_note",
        ),
        "primary_key": ("id",),
    },
    "snapshot_breakdowns": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS snapshot_breakdowns (
                id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                snapshot_id BIGINT UNSIGNED NOT NULL,
                account_id VARCHAR(64) NOT NULL,
                campaign_id VARCHAR(64) NOT NULL DEFAULT '',
                breakdown_type ENUM('age_gender', 'platform_device') NOT NULL,
                dimension_1 VARCHAR(128) NOT NULL DEFAULT '',
                dimension_2 VARCHAR(128) NOT NULL DEFAULT '',
                spend DECIMAL(16, 2) DEFAULT 0.00,
                impressions BIGINT UNSIGNED DEFAULT 0,
                clicks BIGINT UNSIGNED DEFAULT 0,
                reach BIGINT UNSIGNED DEFAULT 0,
                cpc DECIMAL(14, 4) DEFAULT 0.0000,
                cpm DECIMAL(14, 4) DEFAULT 0.0000,
                ctr DECIMAL(14, 4) DEFAULT 0.0000,
                conversions DECIMAL(16, 4) DEFAULT 0.0000,
                roas DECIMAL(14, 4) DEFAULT 0.0000,
                INDEX idx_snapshot_breakdowns_snapshot (snapshot_id, breakdown_type),
                INDEX idx_snapshot_breakdowns_account (account_id),
                INDEX idx_snapshot_breakdowns_campaign (snapshot_id, campaign_id),
                CONSTRAINT fk_snapshot_breakdown_snapshot
                    FOREIGN KEY (snapshot_id) REFERENCES sync_snapshots (id)
                    ON DELETE CASCADE
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "id", "snapshot_id", "account_id", "campaign_id", "breakdown_type",
            "dimension_1", "dimension_2", "spend", "impressions", "clicks", "reach",
            "cpc", "cpm", "ctr", "conversions", "roas",
        ),
        "primary_key": ("id",),
    },
    "ads_snapshot_items": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS ads_snapshot_items (
                id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                snapshot_id BIGINT UNSIGNED NOT NULL,
                account_id VARCHAR(64) NOT NULL,
                campaign_id VARCHAR(64) NOT NULL DEFAULT '',
                campaign_name VARCHAR(255) NOT NULL DEFAULT '',
                adset_id VARCHAR(64) NOT NULL DEFAULT '',
                ad_id VARCHAR(64) NOT NULL DEFAULT '',
                ad_name VARCHAR(255) NOT NULL DEFAULT '',
                status VARCHAR(64) NOT NULL DEFAULT '',
                objective VARCHAR(128) NOT NULL DEFAULT '',
                daily_budget DECIMAL(16, 2) DEFAULT 0.00,
                spend DECIMAL(16, 2) DEFAULT 0.00,
                impressions BIGINT UNSIGNED DEFAULT 0,
                clicks BIGINT UNSIGNED DEFAULT 0,
                reach BIGINT UNSIGNED DEFAULT 0,
                frequency DECIMAL(14, 4) DEFAULT 0.0000,
                cpc DECIMAL(14, 4) DEFAULT 0.0000,
                cpm DECIMAL(14, 4) DEFAULT 0.0000,
                ctr DECIMAL(14, 4) DEFAULT 0.0000,
                conversions DECIMAL(16, 4) DEFAULT 0.0000,
                roas DECIMAL(14, 4) DEFAULT 0.0000,
                user_note TEXT,
                updated_at VARCHAR(64) NOT NULL,
                INDEX idx_ads_snapshot_items_snapshot (snapshot_id, id),
                INDEX idx_ads_snapshot_items_account (account_id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "id", "snapshot_id", "account_id", "campaign_id", "campaign_name",
            "adset_id", "ad_id", "ad_name", "status", "objective", "daily_budget",
            "spend", "impressions", "clicks", "reach", "frequency", "cpc", "cpm",
            "ctr", "conversions", "roas", "user_note", "updated_at",
        ),
        "primary_key": ("id",),
    },
    "ad_accounts_info": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS ad_accounts_info (
                account_id VARCHAR(64) PRIMARY KEY,
                account_name VARCHAR(255) NOT NULL,
                account_status VARCHAR(64) DEFAULT '',
                currency VARCHAR(16) DEFAULT '',
                amount_spent DECIMAL(14, 2) DEFAULT 0.00,
                balance DECIMAL(14, 2) DEFAULT 0.00,
                spend_cap DECIMAL(14, 2) DEFAULT 0.00,
                timezone_name VARCHAR(128) DEFAULT '',
                business_name VARCHAR(255) DEFAULT '',
                updated_at VARCHAR(64) NOT NULL
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "account_id", "account_name", "account_status", "currency",
            "amount_spent", "balance", "spend_cap", "timezone_name",
            "business_name", "updated_at",
        ),
        "primary_key": ("account_id",),
    },
    "campaigns": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS campaigns (
                campaign_id VARCHAR(64) NOT NULL,
                date_preset VARCHAR(32) NOT NULL DEFAULT 'last_7d',
                account_id VARCHAR(64) NOT NULL,
                account_name VARCHAR(255) NOT NULL,
                name VARCHAR(255) NOT NULL,
                status VARCHAR(64) NOT NULL,
                effective_status VARCHAR(64) DEFAULT '',
                objective VARCHAR(128) DEFAULT '',
                buying_type VARCHAR(64) DEFAULT '',
                start_time VARCHAR(64) DEFAULT '',
                stop_time VARCHAR(64) DEFAULT '',
                currency VARCHAR(16) DEFAULT '',
                daily_budget DECIMAL(12, 2) DEFAULT 0.00,
                lifetime_budget DECIMAL(12, 2) DEFAULT 0.00,
                budget_remaining DECIMAL(12, 2) DEFAULT 0.00,
                spend DECIMAL(12, 2) DEFAULT 0.00,
                impressions INT DEFAULT 0,
                reach INT DEFAULT 0,
                clicks INT DEFAULT 0,
                inline_link_clicks INT DEFAULT 0,
                ctr DECIMAL(8, 4) DEFAULT 0.0000,
                cpc DECIMAL(12, 4) DEFAULT 0.0000,
                cpm DECIMAL(12, 4) DEFAULT 0.0000,
                frequency DECIMAL(12, 4) DEFAULT 0.0000,
                actions JSON,
                action_values JSON,
                cost_per_action_type JSON,
                results INT DEFAULT 0,
                cost_per_result DECIMAL(12, 2) DEFAULT 0.00,
                roas DECIMAL(10, 2) DEFAULT 0.00,
                updated_at VARCHAR(64) NOT NULL,
                PRIMARY KEY (campaign_id, date_preset)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "campaign_id", "date_preset", "account_id", "account_name", "name",
            "status", "effective_status", "objective", "buying_type", "currency",
            "start_time", "stop_time",
            "daily_budget", "lifetime_budget", "budget_remaining", "spend",
            "impressions", "reach", "clicks", "inline_link_clicks", "ctr", "cpc", "cpm", "frequency",
            "actions", "action_values", "cost_per_action_type", "results", "cost_per_result", "roas",
            "updated_at",
        ),
        "primary_key": ("campaign_id", "date_preset"),
        "add_columns": {
            "frequency": "ALTER TABLE campaigns ADD COLUMN frequency DECIMAL(12,4) DEFAULT 0.0000",
            "actions": "ALTER TABLE campaigns ADD COLUMN actions JSON",
            "action_values": "ALTER TABLE campaigns ADD COLUMN action_values JSON",
            "start_time": "ALTER TABLE campaigns ADD COLUMN start_time VARCHAR(64) DEFAULT ''",
            "stop_time": "ALTER TABLE campaigns ADD COLUMN stop_time VARCHAR(64) DEFAULT ''",
            "inline_link_clicks": "ALTER TABLE campaigns ADD COLUMN inline_link_clicks INT DEFAULT 0",
            "cost_per_action_type": "ALTER TABLE campaigns ADD COLUMN cost_per_action_type JSON",
        },
    },
    "ad_sets": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS ad_sets (
                ad_set_id VARCHAR(64) NOT NULL,
                date_preset VARCHAR(32) NOT NULL DEFAULT 'last_7d',
                campaign_id VARCHAR(64) NOT NULL,
                account_id VARCHAR(64) NOT NULL,
                name VARCHAR(255) NOT NULL,
                status VARCHAR(64) DEFAULT '',
                effective_status VARCHAR(64) DEFAULT '',
                optimization_goal VARCHAR(128) DEFAULT '',
                billing_event VARCHAR(128) DEFAULT '',
                daily_budget DECIMAL(12, 2) DEFAULT 0.00,
                lifetime_budget DECIMAL(12, 2) DEFAULT 0.00,
                budget_remaining DECIMAL(12, 2) DEFAULT 0.00,
                currency VARCHAR(16) DEFAULT '',
                spend DECIMAL(12, 2) DEFAULT 0.00,
                impressions INT DEFAULT 0,
                reach INT DEFAULT 0,
                clicks INT DEFAULT 0,
                ctr DECIMAL(8, 4) DEFAULT 0.0000,
                cpc DECIMAL(12, 4) DEFAULT 0.0000,
                cpm DECIMAL(12, 4) DEFAULT 0.0000,
                frequency DECIMAL(12, 4) DEFAULT 0.0000,
                actions JSON,
                action_values JSON,
                targeting_summary TEXT,
                roas DECIMAL(10, 4) DEFAULT 0.0000,
                updated_at VARCHAR(64) NOT NULL,
                PRIMARY KEY (ad_set_id, date_preset)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "ad_set_id", "date_preset", "campaign_id", "account_id", "name",
            "status", "effective_status", "optimization_goal", "billing_event",
            "daily_budget", "lifetime_budget", "budget_remaining", "currency",
            "spend", "impressions", "reach", "clicks", "ctr", "cpc", "cpm",
            "frequency", "actions", "action_values", "targeting_summary", "roas", "updated_at",
        ),
        "primary_key": ("ad_set_id", "date_preset"),
        "add_columns": {
            "targeting_summary": "ALTER TABLE ad_sets ADD COLUMN targeting_summary TEXT",
        },
    },
    "ads_creatives": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS ads_creatives (
                ad_id VARCHAR(64) NOT NULL,
                date_preset VARCHAR(32) NOT NULL DEFAULT 'last_7d',
                ad_set_id VARCHAR(64) NOT NULL,
                campaign_id VARCHAR(64) NOT NULL,
                account_id VARCHAR(64) NOT NULL,
                name VARCHAR(255) NOT NULL,
                status VARCHAR(64) DEFAULT '',
                effective_status VARCHAR(64) DEFAULT '',
                creative_id VARCHAR(64) DEFAULT '',
                creative_title TEXT,
                creative_body TEXT,
                creative_video_id VARCHAR(128) DEFAULT '',
                thumbnail_url TEXT,
                currency VARCHAR(16) DEFAULT '',
                spend DECIMAL(12, 2) DEFAULT 0.00,
                impressions INT DEFAULT 0,
                reach INT DEFAULT 0,
                clicks INT DEFAULT 0,
                ctr DECIMAL(8, 4) DEFAULT 0.0000,
                cpc DECIMAL(12, 4) DEFAULT 0.0000,
                cpm DECIMAL(12, 4) DEFAULT 0.0000,
                frequency DECIMAL(12, 4) DEFAULT 0.0000,
                actions JSON,
                action_values JSON,
                roas DECIMAL(10, 4) DEFAULT 0.0000,
                updated_at VARCHAR(64) NOT NULL,
                PRIMARY KEY (ad_id, date_preset)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "ad_id", "date_preset", "ad_set_id", "campaign_id", "account_id",
            "name", "status", "effective_status", "creative_id", "creative_title",
            "creative_body", "creative_video_id", "thumbnail_url", "currency",
            "spend", "impressions", "reach", "clicks", "ctr", "cpc", "cpm",
            "frequency", "actions", "action_values", "roas", "updated_at",
        ),
        "primary_key": ("ad_id", "date_preset"),
        "add_columns": {
            "creative_title": "ALTER TABLE ads_creatives ADD COLUMN creative_title TEXT",
            "creative_body": "ALTER TABLE ads_creatives ADD COLUMN creative_body TEXT",
            "creative_video_id": "ALTER TABLE ads_creatives ADD COLUMN creative_video_id VARCHAR(128) DEFAULT ''",
            "thumbnail_url": "ALTER TABLE ads_creatives ADD COLUMN thumbnail_url TEXT",
        },
    },
    "daily_ad_insights": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS daily_ad_insights (
                ad_id VARCHAR(64) NOT NULL,
                date_start DATE NOT NULL,
                campaign_id VARCHAR(64) NOT NULL DEFAULT '',
                account_id VARCHAR(64) NOT NULL,
                ad_name VARCHAR(255) NOT NULL DEFAULT '',
                spend DECIMAL(14, 2) DEFAULT 0.00,
                impressions BIGINT DEFAULT 0,
                reach BIGINT DEFAULT 0,
                clicks BIGINT DEFAULT 0,
                ctr DECIMAL(10, 4) DEFAULT 0.0000,
                cpc DECIMAL(14, 4) DEFAULT 0.0000,
                cpm DECIMAL(14, 4) DEFAULT 0.0000,
                frequency DECIMAL(12, 4) DEFAULT 0.0000,
                results DECIMAL(14, 2) DEFAULT 0.00,
                cost_per_result DECIMAL(14, 4) DEFAULT 0.0000,
                roas DECIMAL(12, 4) DEFAULT 0.0000,
                video_3s_views BIGINT DEFAULT 0,
                video_p50 BIGINT DEFAULT 0,
                video_p100 BIGINT DEFAULT 0,
                updated_at VARCHAR(64) NOT NULL,
                PRIMARY KEY (ad_id, date_start),
                INDEX idx_daily_ad_insights_account_date (account_id, date_start)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "ad_id", "date_start", "campaign_id", "account_id", "ad_name",
            "spend", "impressions", "reach", "clicks", "ctr", "cpc", "cpm",
            "frequency", "results", "cost_per_result", "roas", "video_3s_views",
            "video_p50", "video_p100", "updated_at",
        ),
        "primary_key": ("ad_id", "date_start"),
    },
    "platform_insights": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS platform_insights (
                account_id VARCHAR(64) NOT NULL,
                campaign_id VARCHAR(64) NOT NULL,
                date_preset VARCHAR(32) NOT NULL,
                publisher_platform VARCHAR(64) NOT NULL DEFAULT '',
                platform_position VARCHAR(64) NOT NULL DEFAULT '',
                spend DECIMAL(14, 2) DEFAULT 0.00,
                impressions BIGINT DEFAULT 0,
                clicks BIGINT DEFAULT 0,
                ctr DECIMAL(10, 4) DEFAULT 0.0000,
                results DECIMAL(14, 2) DEFAULT 0.00,
                cost_per_result DECIMAL(14, 4) DEFAULT 0.0000,
                updated_at VARCHAR(64) NOT NULL,
                PRIMARY KEY (account_id, campaign_id, date_preset, publisher_platform, platform_position)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "account_id", "campaign_id", "date_preset", "publisher_platform",
            "platform_position", "spend", "impressions", "clicks", "ctr",
            "results", "cost_per_result", "updated_at",
        ),
        "primary_key": (
            "account_id", "campaign_id", "date_preset", "publisher_platform",
            "platform_position",
        ),
    },
    "audience_insights": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS audience_insights (
                account_id VARCHAR(64) NOT NULL,
                campaign_id VARCHAR(64) NOT NULL,
                date_preset VARCHAR(32) NOT NULL,
                age VARCHAR(16) NOT NULL DEFAULT '',
                gender VARCHAR(16) NOT NULL DEFAULT '',
                spend DECIMAL(14, 2) DEFAULT 0.00,
                impressions BIGINT DEFAULT 0,
                clicks BIGINT DEFAULT 0,
                results DECIMAL(14, 2) DEFAULT 0.00,
                cost_per_result DECIMAL(14, 4) DEFAULT 0.0000,
                updated_at VARCHAR(64) NOT NULL,
                PRIMARY KEY (account_id, campaign_id, date_preset, age, gender)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "account_id", "campaign_id", "date_preset", "age", "gender",
            "spend", "impressions", "clicks", "results", "cost_per_result",
            "updated_at",
        ),
        "primary_key": ("account_id", "campaign_id", "date_preset", "age", "gender"),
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
    "external_traffic_rules": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS external_traffic_rules (
                provider_key VARCHAR(64) PRIMARY KEY,
                enabled BOOLEAN NOT NULL DEFAULT TRUE,
                max_per_minute INT NOT NULL DEFAULT 20,
                max_per_hour INT NOT NULL DEFAULT 200,
                circuit_open BOOLEAN NOT NULL DEFAULT FALSE,
                consecutive_failures INT NOT NULL DEFAULT 0,
                circuit_opened_at DATETIME NULL,
                last_error_code VARCHAR(64) NULL,
                updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
                    ON UPDATE CURRENT_TIMESTAMP
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "provider_key", "enabled", "max_per_minute", "max_per_hour",
            "circuit_open", "consecutive_failures", "circuit_opened_at",
            "last_error_code", "updated_at",
        ),
        "primary_key": ("provider_key",),
    },
    "external_traffic_logs": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS external_traffic_logs (
                id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                provider_key VARCHAR(64) NOT NULL,
                account_or_session VARCHAR(128) NULL,
                direction VARCHAR(16) NOT NULL,
                operation VARCHAR(128) NOT NULL,
                http_status INT NULL,
                latency_ms INT NULL,
                success BOOLEAN NOT NULL DEFAULT TRUE,
                error_code VARCHAR(64) NULL,
                error_summary VARCHAR(255) NULL,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                INDEX idx_external_traffic_provider_created (provider_key, created_at),
                INDEX idx_external_traffic_direction_created (direction, created_at)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "id", "provider_key", "account_or_session", "direction", "operation",
            "http_status", "latency_ms", "success", "error_code",
            "error_summary", "created_at",
        ),
        "primary_key": ("id",),
    },
}
