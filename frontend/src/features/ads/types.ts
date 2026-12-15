export type DatePreset = "today" | "yesterday" | "last_7d" | "last_30d";

export interface Account {
  account_id: string;
  name: string;
  enabled: boolean;
  rate_limit_per_hour: number;
  [key: string]: unknown;
}

export interface AccountsResponse {
  accounts: Account[];
}

export interface AdsStatus {
  emergency_stop: boolean;
  safety_mode: string;
  database: { connected: boolean | null; campaign_rows: number | null };
}

export interface SyncResponse {
  accounts_synced: number;
  campaigns_saved: number;
  message: string;
}
