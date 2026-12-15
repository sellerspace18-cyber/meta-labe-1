export interface Account {
  account_id: string;
  name: string;
  enabled: boolean;
}

export interface AccountsResponse {
  accounts: Account[];
}

export interface AdsStatus {
  emergency_stop: boolean;
}

export interface Snapshot {
  id: number;
  account_id: string;
  synced_at: string;
  source: string;
  total_campaigns: number;
  total_spend: number;
}

export interface SyncResponse {
  accounts_synced: number;
  campaigns_saved: number;
  message: string;
}

export interface SnapshotItem {
  id: number;
  account_id: string;
  campaign_id?: string | null;
  ad_id?: string | null;
  campaign_name?: string | null;
  ad_name?: string | null;
  status?: string | null;
  objective?: string | null;
  daily_budget?: number | null;
  spend?: number | null;
  impressions?: number | null;
  clicks?: number | null;
  reach?: number | null;
  frequency?: number | null;
  cpc?: number | null;
  cpm?: number | null;
  ctr?: number | null;
  conversions?: number | null;
  roas?: number | null;
  user_note?: string | null;
}

export interface SnapshotComparison {
  old_snapshot_id: number | null;
  new_snapshot_id: number | null;
  items: Array<{
    key: string;
    old: SnapshotItem | null;
    new: SnapshotItem | null;
    delta: Record<string, number>;
  }>;
  old_items: SnapshotItem[];
  new_items: SnapshotItem[];
}
