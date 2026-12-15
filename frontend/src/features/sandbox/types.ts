export interface SandboxStatus {
  token_configured: boolean;
  sandbox_ads_enabled: boolean;
}

export interface SafetyStatus {
  emergency_stop: boolean;
}

export interface SandboxAdResult {
  campaign_id: string;
  ad_set_id: string;
  creative_id: string;
  ad_id: string;
}
