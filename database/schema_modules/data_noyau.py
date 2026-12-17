"""Schema definitions for Data Noyau metric snapshots."""

from typing import Any


TABLES: dict[str, dict[str, Any]] = {
    "meta_metric_snapshots": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS meta_metric_snapshots (
                id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                environment ENUM('production', 'sandbox', 'demo') NOT NULL,
                entity_level ENUM('business', 'account', 'campaign', 'adset', 'ad')
                    NOT NULL,
                entity_id VARCHAR(128) NOT NULL,
                business_id VARCHAR(128) NULL,
                ad_account_id VARCHAR(128) NULL,
                currency VARCHAR(8) NULL,
                bucket_label VARCHAR(32) NOT NULL,
                captured_at DATETIME NOT NULL,
                window_start DATE NULL,
                window_stop DATE NULL,
                spend DECIMAL(14,4) NULL,
                impressions BIGINT NULL,
                reach BIGINT NULL,
                clicks BIGINT NULL,
                link_clicks BIGINT NULL,
                ctr DECIMAL(10,6) NULL,
                cpc DECIMAL(14,4) NULL,
                cpm DECIMAL(14,4) NULL,
                frequency DECIMAL(10,4) NULL,
                messaging_conversations BIGINT NULL,
                purchases BIGINT NULL,
                leads BIGINT NULL,
                cost_per_result DECIMAL(14,4) NULL,
                actions_json LONGTEXT NULL,
                raw_json LONGTEXT NULL,
                source VARCHAR(32) NOT NULL,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                INDEX idx_metric_snapshots_entity_captured
                    (environment, entity_level, entity_id, captured_at),
                INDEX idx_metric_snapshots_bucket_captured
                    (environment, bucket_label, captured_at),
                INDEX idx_metric_snapshots_business_account_captured
                    (environment, business_id, ad_account_id, captured_at)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "id", "environment", "entity_level", "entity_id", "business_id",
            "ad_account_id", "currency", "bucket_label", "captured_at",
            "window_start", "window_stop", "spend", "impressions", "reach",
            "clicks", "link_clicks", "ctr", "cpc", "cpm", "frequency",
            "messaging_conversations", "purchases", "leads",
            "cost_per_result", "actions_json", "raw_json", "source", "created_at",
        ),
    },
}
