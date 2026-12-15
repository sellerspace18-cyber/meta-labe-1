export type DatePreset = "today" | "yesterday" | "last_7d" | "last_30d";
export type SafetyMode = "READ_ONLY" | "DRY_RUN" | "LIVE";

export interface Account {
  account_id: string;
  name: string;
  enabled: boolean;
  rate_limit_per_hour: number;
  [key: string]: unknown;
}

export interface SettingsData {
  safety_mode: SafetyMode;
  emergency_stop: boolean;
  default_date_preset: DatePreset;
  alert_max_cpa: number;
  alert_min_spend: number;
  alert_max_frequency: number;
  low_data_clicks: number;
  secret_status: Record<string, boolean>;
}

export interface SafetyStatus {
  safety_mode: SafetyMode;
  configured_safety_mode: SafetyMode;
  emergency_stop: boolean;
  database: { connected: boolean | null; campaign_rows: number | null };
  secrets: Record<string, boolean>;
}
