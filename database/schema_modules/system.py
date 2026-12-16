"""Schema definitions for the system domain."""

from typing import Any


TABLES: dict[str, dict[str, Any]] = {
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
