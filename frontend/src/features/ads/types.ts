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
  date_preset?: DatePreset;
  total_campaigns: number;
  total_spend: number;
}

export interface SyncResponse {
  accounts_synced: number;
  campaigns_saved: number;
  message: string;
}

export interface SyncProgress {
  in_progress: boolean;
  step: number;
  total_steps: number;
  stage: string;
  detail: string;
  started_at: string | null;
  completed_at: string | null;
  error: string | null;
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

export type DatePreset = "today" | "yesterday" | "last_7d" | "last_30d";

export interface ClassifiedSnapshot {
  id: number;
  account_id: string;
  synced_at: string;
  source: string;
  date_preset: string;
  total_campaigns: number;
  total_spend: number;
  [key: string]: unknown;
}

export interface CreativeSummary {
  creative_type: "IMAGE" | "VIDEO" | "CAROUSEL";
  count?: number;
  spend: number;
  clicks: number;
  impressions: number;
  avg_ctr: number;
  avg_cpc: number;
  avg_cpm: number;
  conversions: number;
  roas: number;
}

export interface ClassifiedCampaign {
  id?: number;
  campaign_id: string;
  name?: string;
  status?: string;
  objective?: string;
  daily_budget?: number;
  lifetime_budget?: number;
  spend?: number;
  impressions?: number;
  clicks?: number;
  reach?: number;
  frequency?: number;
  cpc?: number;
  cpm?: number;
  ctr?: number;
  conversions?: number;
  roas?: number;
  user_note?: string;
}

export interface ClassifiedAdSet {
  id?: number;
  adset_id: string;
  campaign_id?: string;
  name?: string;
  status?: string;
  optimization_goal?: string;
  daily_budget?: number;
  age_min?: number;
  age_max?: number;
  genders?: string[];
  countries?: string[];
  platforms?: string[];
  targeting_summary?: string;
  spend?: number;
  impressions?: number;
  clicks?: number;
  reach?: number;
  frequency?: number;
  cpc?: number;
  cpm?: number;
  ctr?: number;
  conversions?: number;
  roas?: number;
}

export interface ClassifiedAd {
  id?: number;
  ad_id: string;
  adset_id?: string;
  campaign_id?: string;
  name?: string;
  status?: string;
  creative_id?: string;
  creative_type?: "IMAGE" | "VIDEO" | "CAROUSEL" | "LINK" | "OTHER";
  creative_title?: string;
  creative_body?: string;
  call_to_action?: string;
  image_url?: string;
  thumbnail_url?: string;
  video_id?: string;
  spend?: number;
  impressions?: number;
  clicks?: number;
  reach?: number;
  frequency?: number;
  cpc?: number;
  cpm?: number;
  ctr?: number;
  conversions?: number;
  roas?: number;
  video_p25?: number;
  video_p50?: number;
  video_p75?: number;
  user_note?: string;
}

export interface Breakdown {
  id?: number;
  campaign_id?: string;
  breakdown_type: "age_gender" | "platform_device";
  dimension_1?: string;
  dimension_2?: string;
  spend?: number;
  impressions?: number;
  clicks?: number;
  reach?: number;
  cpc?: number;
  cpm?: number;
  ctr?: number;
  conversions?: number;
  roas?: number;
}

export interface ClassifiedResponse {
  snapshot: ClassifiedSnapshot | null;
  compare_snapshot: ClassifiedSnapshot | null;
  creative_summary: CreativeSummary[];
  campaigns: ClassifiedCampaign[];
  adsets: ClassifiedAdSet[];
  ads: ClassifiedAd[];
  breakdowns: Breakdown[];
}
