export type DatePreset = "today" | "yesterday" | "last_7d" | "last_30d";
export type SafetyMode = "READ_ONLY" | "DRY_RUN" | "LIVE";

export interface Account {
  account_id: string;
  name: string;
  enabled: boolean;
  rate_limit_per_hour: number;
}

export interface SettingsData {
  safety_mode: SafetyMode;
  emergency_stop: boolean;
  auto_sync_enabled: boolean;
  auto_sync_interval_minutes: number;
  sandbox_ads_enabled: boolean;
  default_date_preset: DatePreset;
  alert_max_cpa: number;
  alert_min_spend: number;
  alert_max_frequency: number;
  low_data_clicks: number;
  secret_status: Record<string, boolean>;
}
