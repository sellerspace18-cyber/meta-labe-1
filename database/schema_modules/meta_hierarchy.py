"""Schema definitions for the isolated Meta hierarchy domain."""

from typing import Any


TABLES: dict[str, dict[str, Any]] = {
    "meta_extract_runs": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS meta_extract_runs (
                id VARCHAR(36) NOT NULL PRIMARY KEY,
                owner_user_id INT NOT NULL,
                environment ENUM('production', 'sandbox', 'demo') NOT NULL,
                provider_id BIGINT UNSIGNED NULL,
                node_type VARCHAR(32) NOT NULL,
                target_id VARCHAR(128) NULL,
                label VARCHAR(255) NULL,
                status VARCHAR(16) NOT NULL,
                summary_counts_json LONGTEXT NULL,
                snapshot_json LONGTEXT NULL,
                is_local_copy TINYINT(1) NOT NULL DEFAULT 0,
                source_run_id VARCHAR(36) NULL,
                started_at DATETIME NOT NULL,
                finished_at DATETIME NULL,
                INDEX idx_meta_extract_runs_owner_started
                    (owner_user_id, started_at),
                INDEX idx_meta_extract_runs_source (source_run_id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "id", "owner_user_id", "environment", "provider_id", "node_type", "target_id",
            "label",
            "status", "summary_counts_json", "snapshot_json", "is_local_copy",
            "source_run_id", "started_at", "finished_at",
        ),
        "primary_key": ("id",),
        "add_indexes": {
            "idx_meta_extract_runs_owner_started": (
                "ALTER TABLE meta_extract_runs ADD INDEX "
                "idx_meta_extract_runs_owner_started (owner_user_id, started_at)"
            ),
            "idx_meta_extract_runs_source": (
                "ALTER TABLE meta_extract_runs ADD INDEX "
                "idx_meta_extract_runs_source (source_run_id)"
            ),
        },
        "add_columns": {
            "is_local_copy": (
                "ALTER TABLE meta_extract_runs ADD COLUMN "
                "is_local_copy TINYINT(1) NOT NULL DEFAULT 0"
            ),
            "source_run_id": (
                "ALTER TABLE meta_extract_runs ADD COLUMN "
                "source_run_id VARCHAR(36) NULL"
            ),
            "label": (
                "ALTER TABLE meta_extract_runs ADD COLUMN "
                "label VARCHAR(255) NULL"
            ),
        },
    },
    "meta_businesses": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS meta_businesses (
                id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                owner_user_id INT NULL,
                extract_run_id VARCHAR(36) NULL,
                environment ENUM('production', 'sandbox', 'demo') NOT NULL,
                business_id VARCHAR(128) NOT NULL,
                name VARCHAR(255) NULL,
                status VARCHAR(64) NULL,
                provider_id BIGINT UNSIGNED NULL,
                raw_json LONGTEXT NOT NULL,
                synced_at DATETIME NOT NULL,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
                    ON UPDATE CURRENT_TIMESTAMP,
                UNIQUE KEY uq_meta_businesses_owner_identity
                    (owner_user_id, environment, business_id),
                INDEX idx_meta_businesses_owner (owner_user_id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "id", "owner_user_id", "extract_run_id", "environment", "business_id", "name", "status",
            "provider_id", "raw_json", "synced_at", "created_at", "updated_at",
        ),
        "primary_key": ("environment", "business_id"),
        "tenant_owned": True,
        "add_columns": {
            "owner_user_id": "ALTER TABLE meta_businesses ADD COLUMN owner_user_id INT NULL",
            "extract_run_id": "ALTER TABLE meta_businesses ADD COLUMN extract_run_id VARCHAR(36) NULL",
        },
        "add_indexes": {
            "idx_meta_businesses_owner": "ALTER TABLE meta_businesses ADD INDEX idx_meta_businesses_owner (owner_user_id)",
            "idx_meta_businesses_extract_run": "ALTER TABLE meta_businesses ADD INDEX idx_meta_businesses_extract_run (extract_run_id)",
        },
        "index_migrations": {
            "uq_meta_businesses_environment_id": (
                "uq_meta_businesses_owner_identity",
                "ALTER TABLE meta_businesses ADD UNIQUE KEY uq_meta_businesses_owner_identity (owner_user_id, environment, business_id)",
            ),
        },
    },
    "meta_ad_accounts": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS meta_ad_accounts (
                id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                owner_user_id INT NULL,
                extract_run_id VARCHAR(36) NULL,
                environment ENUM('production', 'sandbox', 'demo') NOT NULL,
                ad_account_id VARCHAR(128) NOT NULL,
                business_id VARCHAR(128) NOT NULL,
                name VARCHAR(255) NULL,
                currency VARCHAR(8) NULL,
                timezone_name VARCHAR(128) NULL,
                account_status VARCHAR(64) NULL,
                amount_spent DECIMAL(20,8) NULL,
                balance DECIMAL(20,8) NULL,
                raw_json LONGTEXT NOT NULL,
                synced_at DATETIME NOT NULL,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
                    ON UPDATE CURRENT_TIMESTAMP,
                UNIQUE KEY uq_meta_ad_accounts_owner_identity
                    (owner_user_id, environment, ad_account_id),
                INDEX idx_meta_ad_accounts_owner (owner_user_id),
                INDEX idx_meta_ad_accounts_business
                    (environment, business_id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "id", "owner_user_id", "extract_run_id", "environment", "ad_account_id", "business_id", "name",
            "currency", "timezone_name", "account_status", "amount_spent",
            "balance", "raw_json", "synced_at", "created_at", "updated_at",
        ),
        "primary_key": ("environment", "ad_account_id"),
        "tenant_owned": True,
        "add_columns": {
            "owner_user_id": "ALTER TABLE meta_ad_accounts ADD COLUMN owner_user_id INT NULL",
            "extract_run_id": "ALTER TABLE meta_ad_accounts ADD COLUMN extract_run_id VARCHAR(36) NULL",
        },
        "add_indexes": {
            "idx_meta_ad_accounts_owner": "ALTER TABLE meta_ad_accounts ADD INDEX idx_meta_ad_accounts_owner (owner_user_id)",
            "idx_meta_ad_accounts_extract_run": "ALTER TABLE meta_ad_accounts ADD INDEX idx_meta_ad_accounts_extract_run (extract_run_id)",
        },
        "index_migrations": {
            "uq_meta_ad_accounts_environment_id": (
                "uq_meta_ad_accounts_owner_identity",
                "ALTER TABLE meta_ad_accounts ADD UNIQUE KEY uq_meta_ad_accounts_owner_identity (owner_user_id, environment, ad_account_id)",
            ),
        },
        "modify_columns": {
            "amount_spent": (
                "decimal(20,8)",
                "ALTER TABLE meta_ad_accounts MODIFY COLUMN amount_spent DECIMAL(20,8) NULL",
            ),
            "balance": (
                "decimal(20,8)",
                "ALTER TABLE meta_ad_accounts MODIFY COLUMN balance DECIMAL(20,8) NULL",
            ),
        },
    },
    "meta_hierarchy_pages": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS meta_hierarchy_pages (
                id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                owner_user_id INT NULL,
                extract_run_id VARCHAR(36) NULL,
                environment ENUM('production', 'sandbox', 'demo') NOT NULL,
                page_id VARCHAR(128) NOT NULL,
                business_id VARCHAR(128) NOT NULL,
                name VARCHAR(255) NULL,
                category VARCHAR(255) NULL,
                fan_count BIGINT NULL,
                followers_count BIGINT NULL,
                raw_json LONGTEXT NOT NULL,
                synced_at DATETIME NOT NULL,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
                    ON UPDATE CURRENT_TIMESTAMP,
                UNIQUE KEY uq_meta_hierarchy_pages_owner_identity
                    (owner_user_id, environment, page_id),
                INDEX idx_meta_hierarchy_pages_owner (owner_user_id),
                INDEX idx_meta_hierarchy_pages_business
                    (environment, business_id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "id", "owner_user_id", "extract_run_id", "environment", "page_id", "business_id", "name", "category",
            "fan_count", "followers_count", "raw_json", "synced_at",
            "created_at", "updated_at",
        ),
        "primary_key": ("environment", "page_id"),
        "tenant_owned": True,
        "add_columns": {
            "owner_user_id": "ALTER TABLE meta_hierarchy_pages ADD COLUMN owner_user_id INT NULL",
            "extract_run_id": "ALTER TABLE meta_hierarchy_pages ADD COLUMN extract_run_id VARCHAR(36) NULL",
        },
        "add_indexes": {
            "idx_meta_hierarchy_pages_owner": "ALTER TABLE meta_hierarchy_pages ADD INDEX idx_meta_hierarchy_pages_owner (owner_user_id)",
            "idx_meta_hierarchy_pages_extract_run": "ALTER TABLE meta_hierarchy_pages ADD INDEX idx_meta_hierarchy_pages_extract_run (extract_run_id)",
        },
        "index_migrations": {
            "uq_meta_hierarchy_pages_environment_id": (
                "uq_meta_hierarchy_pages_owner_identity",
                "ALTER TABLE meta_hierarchy_pages ADD UNIQUE KEY uq_meta_hierarchy_pages_owner_identity (owner_user_id, environment, page_id)",
            ),
        },
    },
    "meta_campaigns": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS meta_campaigns (
                id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                owner_user_id INT NULL,
                extract_run_id VARCHAR(36) NULL,
                environment ENUM('production', 'sandbox', 'demo') NOT NULL,
                campaign_id VARCHAR(128) NOT NULL,
                ad_account_id VARCHAR(128) NOT NULL,
                business_id VARCHAR(128) NOT NULL,
                name VARCHAR(255) NULL,
                objective VARCHAR(64) NULL,
                status VARCHAR(64) NULL,
                effective_status VARCHAR(64) NULL,
                daily_budget DECIMAL(14,4) NULL,
                lifetime_budget DECIMAL(14,4) NULL,
                buying_type VARCHAR(64) NULL,
                raw_json LONGTEXT NOT NULL,
                synced_at DATETIME NOT NULL,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
                    ON UPDATE CURRENT_TIMESTAMP,
                UNIQUE KEY uq_meta_campaigns_owner_identity
                    (owner_user_id, environment, campaign_id),
                INDEX idx_meta_campaigns_owner (owner_user_id),
                INDEX idx_meta_campaigns_ad_account
                    (environment, ad_account_id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "id", "owner_user_id", "extract_run_id", "environment", "campaign_id", "ad_account_id", "business_id",
            "name", "objective", "status", "effective_status", "daily_budget",
            "lifetime_budget", "buying_type", "raw_json", "synced_at",
            "created_at", "updated_at",
        ),
        "primary_key": ("environment", "campaign_id"),
        "tenant_owned": True,
        "add_columns": {
            "owner_user_id": "ALTER TABLE meta_campaigns ADD COLUMN owner_user_id INT NULL",
            "extract_run_id": "ALTER TABLE meta_campaigns ADD COLUMN extract_run_id VARCHAR(36) NULL",
        },
        "add_indexes": {
            "idx_meta_campaigns_owner": "ALTER TABLE meta_campaigns ADD INDEX idx_meta_campaigns_owner (owner_user_id)",
            "idx_meta_campaigns_extract_run": "ALTER TABLE meta_campaigns ADD INDEX idx_meta_campaigns_extract_run (extract_run_id)",
        },
        "index_migrations": {
            "uq_meta_campaigns_environment_id": (
                "uq_meta_campaigns_owner_identity",
                "ALTER TABLE meta_campaigns ADD UNIQUE KEY uq_meta_campaigns_owner_identity (owner_user_id, environment, campaign_id)",
            ),
        },
        "modify_columns": {
            "daily_budget": (
                "decimal(20,8)",
                "ALTER TABLE meta_campaigns MODIFY COLUMN daily_budget DECIMAL(20,8) NULL",
            ),
            "lifetime_budget": (
                "decimal(20,8)",
                "ALTER TABLE meta_campaigns MODIFY COLUMN lifetime_budget DECIMAL(20,8) NULL",
            ),
        },
    },
    "meta_adsets": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS meta_adsets (
                id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                owner_user_id INT NULL,
                extract_run_id VARCHAR(36) NULL,
                environment ENUM('production', 'sandbox', 'demo') NOT NULL,
                adset_id VARCHAR(128) NOT NULL,
                campaign_id VARCHAR(128) NOT NULL,
                ad_account_id VARCHAR(128) NOT NULL,
                business_id VARCHAR(128) NOT NULL,
                name VARCHAR(255) NULL,
                status VARCHAR(64) NULL,
                effective_status VARCHAR(64) NULL,
                optimization_goal VARCHAR(64) NULL,
                billing_event VARCHAR(64) NULL,
                daily_budget DECIMAL(14,4) NULL,
                lifetime_budget DECIMAL(14,4) NULL,
                targeting_json LONGTEXT NULL,
                raw_json LONGTEXT NOT NULL,
                synced_at DATETIME NOT NULL,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
                    ON UPDATE CURRENT_TIMESTAMP,
                UNIQUE KEY uq_meta_adsets_owner_identity (owner_user_id, environment, adset_id),
                INDEX idx_meta_adsets_owner (owner_user_id),
                INDEX idx_meta_adsets_campaign (environment, campaign_id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "id", "owner_user_id", "extract_run_id", "environment", "adset_id", "campaign_id", "ad_account_id",
            "business_id", "name", "status", "effective_status",
            "optimization_goal", "billing_event", "daily_budget",
            "lifetime_budget", "targeting_json", "raw_json", "synced_at",
            "created_at", "updated_at",
        ),
        "primary_key": ("environment", "adset_id"),
        "tenant_owned": True,
        "add_columns": {
            "owner_user_id": "ALTER TABLE meta_adsets ADD COLUMN owner_user_id INT NULL",
            "extract_run_id": "ALTER TABLE meta_adsets ADD COLUMN extract_run_id VARCHAR(36) NULL",
        },
        "add_indexes": {
            "idx_meta_adsets_owner": "ALTER TABLE meta_adsets ADD INDEX idx_meta_adsets_owner (owner_user_id)",
            "idx_meta_adsets_extract_run": "ALTER TABLE meta_adsets ADD INDEX idx_meta_adsets_extract_run (extract_run_id)",
        },
        "index_migrations": {
            "uq_meta_adsets_environment_id": (
                "uq_meta_adsets_owner_identity",
                "ALTER TABLE meta_adsets ADD UNIQUE KEY uq_meta_adsets_owner_identity (owner_user_id, environment, adset_id)",
            ),
        },
        "modify_columns": {
            "daily_budget": (
                "decimal(20,8)",
                "ALTER TABLE meta_adsets MODIFY COLUMN daily_budget DECIMAL(20,8) NULL",
            ),
            "lifetime_budget": (
                "decimal(20,8)",
                "ALTER TABLE meta_adsets MODIFY COLUMN lifetime_budget DECIMAL(20,8) NULL",
            ),
        },
    },
    "meta_ads": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS meta_ads (
                id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                owner_user_id INT NULL,
                extract_run_id VARCHAR(36) NULL,
                environment ENUM('production', 'sandbox', 'demo') NOT NULL,
                ad_id VARCHAR(128) NOT NULL,
                adset_id VARCHAR(128) NOT NULL,
                campaign_id VARCHAR(128) NOT NULL,
                ad_account_id VARCHAR(128) NOT NULL,
                business_id VARCHAR(128) NOT NULL,
                creative_id VARCHAR(128) NULL,
                name VARCHAR(255) NULL,
                status VARCHAR(64) NULL,
                effective_status VARCHAR(64) NULL,
                creative_title VARCHAR(255) NULL,
                creative_body TEXT NULL,
                call_to_action_type VARCHAR(64) NULL,
                thumbnail_url TEXT NULL,
                raw_json LONGTEXT NOT NULL,
                synced_at DATETIME NOT NULL,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
                    ON UPDATE CURRENT_TIMESTAMP,
                UNIQUE KEY uq_meta_ads_owner_identity (owner_user_id, environment, ad_id),
                INDEX idx_meta_ads_owner (owner_user_id),
                INDEX idx_meta_ads_adset (environment, adset_id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "id", "owner_user_id", "extract_run_id", "environment", "ad_id", "adset_id", "campaign_id",
            "ad_account_id", "business_id", "creative_id", "name", "status",
            "effective_status", "creative_title", "creative_body",
            "call_to_action_type", "thumbnail_url", "raw_json", "synced_at",
            "created_at", "updated_at",
        ),
        "primary_key": ("environment", "ad_id"),
        "tenant_owned": True,
        "add_columns": {
            "owner_user_id": "ALTER TABLE meta_ads ADD COLUMN owner_user_id INT NULL",
            "extract_run_id": "ALTER TABLE meta_ads ADD COLUMN extract_run_id VARCHAR(36) NULL",
        },
        "add_indexes": {
            "idx_meta_ads_owner": "ALTER TABLE meta_ads ADD INDEX idx_meta_ads_owner (owner_user_id)",
            "idx_meta_ads_extract_run": "ALTER TABLE meta_ads ADD INDEX idx_meta_ads_extract_run (extract_run_id)",
        },
        "index_migrations": {
            "uq_meta_ads_environment_id": (
                "uq_meta_ads_owner_identity",
                "ALTER TABLE meta_ads ADD UNIQUE KEY uq_meta_ads_owner_identity (owner_user_id, environment, ad_id)",
            ),
        },
    },
    "meta_insights_daily": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS meta_insights_daily (
                id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                owner_user_id INT NULL,
                extract_run_id VARCHAR(36) NULL,
                environment ENUM('production', 'sandbox', 'demo') NOT NULL,
                entity_level ENUM('account', 'campaign', 'adset', 'ad') NOT NULL,
                entity_id VARCHAR(128) NOT NULL,
                business_id VARCHAR(128) NOT NULL,
                ad_account_id VARCHAR(128) NOT NULL,
                date_start DATE NOT NULL,
                date_stop DATE NOT NULL,
                currency VARCHAR(8) NULL,
                spend DECIMAL(20,8) NULL,
                impressions BIGINT NULL,
                reach BIGINT NULL,
                clicks BIGINT NULL,
                ctr DECIMAL(20,8) NULL,
                cpc DECIMAL(20,8) NULL,
                cpm DECIMAL(20,8) NULL,
                actions_json LONGTEXT NULL,
                action_values_json LONGTEXT NULL,
                cost_per_action_json LONGTEXT NULL,
                attribution_setting VARCHAR(128) NULL,
                raw_json LONGTEXT NOT NULL,
                synced_at DATETIME NOT NULL,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
                    ON UPDATE CURRENT_TIMESTAMP,
                UNIQUE KEY uq_meta_insights_daily_identity
                    (owner_user_id, environment, entity_level, entity_id, date_start, date_stop),
                INDEX idx_meta_insights_daily_owner (owner_user_id),
                INDEX idx_meta_insights_daily_business
                    (owner_user_id, environment, business_id, entity_level, date_start)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "id", "owner_user_id", "extract_run_id", "environment", "entity_level", "entity_id", "business_id",
            "ad_account_id", "date_start", "date_stop", "currency", "spend",
            "impressions", "reach", "clicks", "ctr", "cpc", "cpm",
            "actions_json", "action_values_json", "cost_per_action_json",
            "attribution_setting", "raw_json", "synced_at", "created_at",
            "updated_at",
        ),
        "add_columns": {
            "owner_user_id": (
                "ALTER TABLE `meta_insights_daily` "
                "ADD COLUMN `owner_user_id` INT NULL"
            ),
            "extract_run_id": (
                "ALTER TABLE `meta_insights_daily` "
                "ADD COLUMN `extract_run_id` VARCHAR(36) NULL"
            ),
            "action_values_json": (
                "ALTER TABLE `meta_insights_daily` "
                "ADD COLUMN `action_values_json` LONGTEXT NULL"
            ),
            "attribution_setting": (
                "ALTER TABLE `meta_insights_daily` "
                "ADD COLUMN `attribution_setting` VARCHAR(128) NULL"
            ),
        },
        "primary_key": (
            "environment", "entity_level", "entity_id",
            "date_start", "date_stop",
        ),
        "tenant_owned": True,
        "add_indexes": {
            "idx_meta_insights_daily_owner": (
                "ALTER TABLE meta_insights_daily ADD INDEX "
                "idx_meta_insights_daily_owner (owner_user_id)"
            ),
            "idx_meta_insights_daily_extract_run": (
                "ALTER TABLE meta_insights_daily ADD INDEX "
                "idx_meta_insights_daily_extract_run (extract_run_id)"
            ),
        },
        "index_migrations": {
            "uq_meta_insights_daily_identity": (
                "uq_meta_insights_daily_owner_identity",
                "ALTER TABLE meta_insights_daily ADD UNIQUE KEY "
                "uq_meta_insights_daily_owner_identity "
                "(owner_user_id, environment, entity_level, entity_id, date_start, date_stop)",
            ),
        },
        "modify_columns": {
            "spend": (
                "decimal(20,8)",
                "ALTER TABLE meta_insights_daily MODIFY COLUMN spend DECIMAL(20,8) NULL",
            ),
            "ctr": (
                "decimal(20,8)",
                "ALTER TABLE meta_insights_daily MODIFY COLUMN ctr DECIMAL(20,8) NULL",
            ),
            "cpc": (
                "decimal(20,8)",
                "ALTER TABLE meta_insights_daily MODIFY COLUMN cpc DECIMAL(20,8) NULL",
            ),
            "cpm": (
                "decimal(20,8)",
                "ALTER TABLE meta_insights_daily MODIFY COLUMN cpm DECIMAL(20,8) NULL",
            ),
        },
    },
    "meta_insights_breakdowns": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS meta_insights_breakdowns (
                id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                owner_user_id INT NULL,
                extract_run_id VARCHAR(36) NULL,
                environment ENUM('production', 'sandbox', 'demo') NOT NULL,
                breakdown_group ENUM(
                    'demographics', 'geo', 'placement', 'device', 'hourly'
                ) NOT NULL,
                entity_level ENUM('account', 'campaign', 'adset', 'ad') NOT NULL,
                entity_id VARCHAR(128) NOT NULL,
                business_id VARCHAR(128) NOT NULL,
                ad_account_id VARCHAR(128) NOT NULL,
                date_start DATE NOT NULL,
                date_stop DATE NOT NULL,
                currency VARCHAR(8) NULL,
                dimension_key VARCHAR(191) NOT NULL,
                dimensions_json LONGTEXT NOT NULL,
                spend DECIMAL(20,8) NULL,
                impressions BIGINT NULL,
                reach BIGINT NULL,
                clicks BIGINT NULL,
                ctr DECIMAL(20,8) NULL,
                cpc DECIMAL(20,8) NULL,
                cpm DECIMAL(20,8) NULL,
                messages DECIMAL(20,8) NULL,
                purchases DECIMAL(20,8) NULL,
                cost_per_result DECIMAL(20,8) NULL,
                frequency DECIMAL(20,8) NULL,
                actions_json LONGTEXT NULL,
                action_values_json LONGTEXT NULL,
                cost_per_action_json LONGTEXT NULL,
                attribution_setting VARCHAR(128) NULL,
                raw_json LONGTEXT NOT NULL,
                synced_at DATETIME NOT NULL,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
                    ON UPDATE CURRENT_TIMESTAMP,
                UNIQUE KEY uq_meta_insights_breakdown_identity (
                    owner_user_id, environment, breakdown_group, entity_level, entity_id,
                    date_start, date_stop, dimension_key
                ),
                INDEX idx_meta_insights_breakdowns_owner (owner_user_id),
                INDEX idx_meta_insights_breakdown_business (
                    owner_user_id, environment, business_id, breakdown_group, date_start
                ),
                INDEX idx_meta_insights_breakdown_entity (
                    owner_user_id, environment, entity_level, entity_id, breakdown_group
                )
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "id", "owner_user_id", "extract_run_id", "environment", "breakdown_group", "entity_level",
            "entity_id", "business_id", "ad_account_id", "date_start",
            "date_stop", "currency", "dimension_key", "dimensions_json",
            "spend", "impressions", "reach", "clicks", "ctr", "cpc", "cpm",
            "messages", "purchases", "cost_per_result", "frequency",
            "actions_json", "action_values_json", "cost_per_action_json",
            "attribution_setting", "raw_json", "synced_at", "created_at",
            "updated_at",
        ),
        "primary_key": (
            "environment", "breakdown_group", "entity_level", "entity_id",
            "date_start", "date_stop", "dimension_key",
        ),
        "tenant_owned": True,
        "add_columns": {
            "owner_user_id": (
                "ALTER TABLE meta_insights_breakdowns ADD COLUMN owner_user_id INT NULL"
            ),
            "extract_run_id": (
                "ALTER TABLE meta_insights_breakdowns ADD COLUMN extract_run_id VARCHAR(36) NULL"
            ),
            "messages": (
                "ALTER TABLE meta_insights_breakdowns ADD COLUMN messages DECIMAL(20,8) NULL"
            ),
            "purchases": (
                "ALTER TABLE meta_insights_breakdowns ADD COLUMN purchases DECIMAL(20,8) NULL"
            ),
            "cost_per_result": (
                "ALTER TABLE meta_insights_breakdowns ADD COLUMN cost_per_result DECIMAL(20,8) NULL"
            ),
            "frequency": (
                "ALTER TABLE meta_insights_breakdowns ADD COLUMN frequency DECIMAL(20,8) NULL"
            ),
        },
        "add_indexes": {
            "idx_meta_insights_breakdowns_owner": (
                "ALTER TABLE meta_insights_breakdowns ADD INDEX "
                "idx_meta_insights_breakdowns_owner (owner_user_id)"
            ),
            "idx_meta_insights_breakdowns_extract_run": (
                "ALTER TABLE meta_insights_breakdowns ADD INDEX "
                "idx_meta_insights_breakdowns_extract_run (extract_run_id)"
            ),
        },
        "index_migrations": {
            "uq_meta_insights_breakdown_identity": (
                "uq_meta_insights_breakdown_owner_identity",
                "ALTER TABLE meta_insights_breakdowns ADD UNIQUE KEY "
                "uq_meta_insights_breakdown_owner_identity "
                "(owner_user_id, environment, breakdown_group, entity_level, entity_id, date_start, date_stop, dimension_key)",
            ),
        },
    },
    "meta_extracted_nodes": {
        "create_sql": """
            CREATE TABLE IF NOT EXISTS meta_extracted_nodes (
                id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                owner_user_id INT NULL,
                extract_run_id VARCHAR(36) NULL,
                environment ENUM('production', 'sandbox', 'demo') NOT NULL,
                node_type ENUM(
                    'profile', 'business', 'ad_account', 'page',
                    'campaign', 'adset', 'ad', 'creative'
                ) NOT NULL,
                node_id VARCHAR(128) NOT NULL,
                provider_id BIGINT UNSIGNED NULL,
                raw_json LONGTEXT NOT NULL,
                synced_at DATETIME NOT NULL,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
                    ON UPDATE CURRENT_TIMESTAMP,
                UNIQUE KEY uq_meta_extracted_nodes_owner_identity
                    (owner_user_id, environment, node_type, node_id),
                INDEX idx_meta_extracted_nodes_owner (owner_user_id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        "columns": (
            "id", "owner_user_id", "extract_run_id", "environment", "node_type", "node_id", "provider_id",
            "raw_json", "synced_at", "created_at", "updated_at",
        ),
        "primary_key": ("environment", "node_type", "node_id"),
        "tenant_owned": True,
        "add_columns": {
            "owner_user_id": (
                "ALTER TABLE meta_extracted_nodes ADD COLUMN owner_user_id INT NULL"
            ),
            "extract_run_id": (
                "ALTER TABLE meta_extracted_nodes ADD COLUMN extract_run_id VARCHAR(36) NULL"
            ),
        },
        "add_indexes": {
            "idx_meta_extracted_nodes_owner": (
                "ALTER TABLE meta_extracted_nodes ADD INDEX "
                "idx_meta_extracted_nodes_owner (owner_user_id)"
            ),
            "idx_meta_extracted_nodes_extract_run": (
                "ALTER TABLE meta_extracted_nodes ADD INDEX "
                "idx_meta_extracted_nodes_extract_run (extract_run_id)"
            ),
        },
        "index_migrations": {
            "uq_meta_extracted_nodes_identity": (
                "uq_meta_extracted_nodes_owner_identity",
                "ALTER TABLE meta_extracted_nodes ADD UNIQUE KEY "
                "uq_meta_extracted_nodes_owner_identity "
                "(owner_user_id, environment, node_type, node_id)",
            ),
        },
    },
}
