"""Registry of MySQL tables owned by the application."""

from typing import Any


TABLES: dict[str, dict[str, Any]] = {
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
    "ai_usage": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS ai_usage (
                month_key VARCHAR(7) PRIMARY KEY,
                estimated_cost_usd DECIMAL(14, 8) NOT NULL DEFAULT 0,
                updated_at VARCHAR(64) NOT NULL
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": ("month_key", "estimated_cost_usd", "updated_at"),
        "primary_key": ("month_key",),
        "modify_columns": {
            "estimated_cost_usd": (
                "decimal(14,8)",
                "ALTER TABLE ai_usage MODIFY estimated_cost_usd DECIMAL(14,8) NOT NULL DEFAULT 0",
            ),
        },
    },
    "ai_usage_logs": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS ai_usage_logs (
                id BIGINT AUTO_INCREMENT PRIMARY KEY,
                provider VARCHAR(32) NOT NULL,
                model VARCHAR(128) NOT NULL,
                task_name VARCHAR(128) NOT NULL,
                prompt_tokens BIGINT UNSIGNED NOT NULL DEFAULT 0,
                completion_tokens BIGINT UNSIGNED NOT NULL DEFAULT 0,
                estimated_cost_usd DECIMAL(14, 8) NOT NULL DEFAULT 0,
                status VARCHAR(32) NOT NULL,
                summary VARCHAR(512) NOT NULL DEFAULT '',
                created_at VARCHAR(64) NOT NULL,
                INDEX idx_ai_usage_logs_created_at (created_at)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "id", "provider", "model", "task_name", "prompt_tokens",
            "completion_tokens", "estimated_cost_usd", "status", "summary",
            "created_at",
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
}
