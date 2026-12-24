"""Schema definitions for the whatsapp_web domain."""

from typing import Any


TABLES: dict[str, dict[str, Any]] = {
    "wa_ai_handoff": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS wa_ai_handoff (
                owner_user_id INT NOT NULL,
                session_id VARCHAR(64) NOT NULL,
                phone_number VARCHAR(32) NOT NULL,
                paused BOOLEAN NOT NULL DEFAULT TRUE,
                paused_at DATETIME NULL,
                resumed_at DATETIME NULL,
                updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
                    ON UPDATE CURRENT_TIMESTAMP,
                PRIMARY KEY (owner_user_id, session_id, phone_number),
                INDEX idx_wa_ai_handoff_session_phone (session_id, phone_number)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "owner_user_id", "session_id", "phone_number", "paused",
            "paused_at", "resumed_at", "updated_at",
        ),
        "primary_key": ("owner_user_id", "session_id", "phone_number"),
        "tenant_owned": True,
    },
    "wa_messages": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS wa_messages (
                id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                owner_user_id INT NULL,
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
                UNIQUE KEY uq_wa_messages_owner_session_external
                    (owner_user_id, session_id, external_message_id),
                INDEX idx_wa_messages_owner (owner_user_id),
                INDEX idx_wa_messages_phone_timestamp
                    (phone_number, message_timestamp)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "id", "owner_user_id", "channel_type", "session_id", "phone_number",
            "conversation_id", "external_message_id", "direction", "text",
            "message_type", "media_filename", "media_mime",
            "extracted_product", "extracted_intent", "extracted_tone",
            "anomaly_flag", "anomaly_reason", "message_timestamp", "created_at",
        ),
        "primary_key": ("id",),
        "tenant_owned": True,
        "add_columns": {
            "owner_user_id": "ALTER TABLE wa_messages ADD COLUMN owner_user_id INT NULL",
        },
        "add_indexes": {
            "idx_wa_messages_owner": (
                "ALTER TABLE wa_messages ADD INDEX idx_wa_messages_owner (owner_user_id)"
            ),
            "idx_wa_messages_session_phone_created": (
                "ALTER TABLE `wa_messages` ADD INDEX "
                "`idx_wa_messages_session_phone_created` "
                "(`session_id`, `phone_number`, `created_at`)"
            ),
        },
        "index_migrations": {
            "uq_wa_messages_session_external": (
                "uq_wa_messages_owner_session_external",
                "ALTER TABLE wa_messages ADD UNIQUE KEY "
                "uq_wa_messages_owner_session_external "
                "(owner_user_id, session_id, external_message_id)",
            ),
        },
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
    "wa_reply_drafts": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS wa_reply_drafts (
                id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                owner_user_id INT NULL,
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
                    (owner_user_id, phone_number, status, created_at),
                INDEX idx_wa_reply_drafts_owner (owner_user_id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "id", "owner_user_id", "channel_type", "session_id", "phone_number",
            "trigger_message_id", "original_draft", "edited_draft",
            "final_sent", "status", "created_at", "updated_at",
        ),
        "primary_key": ("id",),
        "tenant_owned": True,
        "add_columns": {
            "owner_user_id": (
                "ALTER TABLE wa_reply_drafts ADD COLUMN owner_user_id INT NULL"
            ),
        },
        "add_indexes": {
            "idx_wa_reply_drafts_owner": (
                "ALTER TABLE wa_reply_drafts ADD INDEX "
                "idx_wa_reply_drafts_owner (owner_user_id)"
            ),
            "idx_wa_reply_drafts_session_phone_status": (
                "ALTER TABLE `wa_reply_drafts` ADD INDEX "
                "`idx_wa_reply_drafts_session_phone_status` "
                "(`session_id`, `phone_number`, `status`)"
            ),
        },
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
                owner_user_id INT NULL,
                status VARCHAR(32) NOT NULL,
                phone_number VARCHAR(32) NULL,
                display_name VARCHAR(100) NULL,
                last_error TEXT NULL,
                updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
                    ON UPDATE CURRENT_TIMESTAMP,
                INDEX idx_wa_web_sessions_owner (owner_user_id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "session_id", "owner_user_id", "status", "phone_number", "display_name",
            "last_error", "updated_at",
        ),
        "primary_key": ("session_id",),
        "tenant_owned": True,
        "add_columns": {
            "owner_user_id": (
                "ALTER TABLE wa_web_sessions ADD COLUMN owner_user_id INT NULL"
            ),
        },
        "add_indexes": {
            "idx_wa_web_sessions_owner": (
                "ALTER TABLE wa_web_sessions ADD INDEX "
                "idx_wa_web_sessions_owner (owner_user_id)"
            ),
        },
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
}
