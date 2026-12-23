export type MetaEnvironment = "demo" | "production" | "sandbox";
export type MetaEntityLevel = "account" | "campaign" | "adset" | "ad";
export type MetaNodeType =
  | "profile"
  | "business"
  | "ad_account"
  | "page"
  | "campaign"
  | "adset"
  | "ad"
  | "creative";
export type MetaCrudNodeType = Extract<
  MetaNodeType,
  "business" | "ad_account" | "campaign" | "adset" | "ad"
>;
export type MetaBreakdownGroup = "demographics" | "geo" | "placement" | "device" | "hourly";
export type MetaRecord = Record<string, unknown>;

export interface MetaTreeNode extends MetaRecord {
  business_id?: string | null;
  ad_account_id?: string | null;
  campaign_id?: string | null;
  adset_id?: string | null;
  ad_id?: string | null;
  page_id?: string | null;
  creative_id?: string | null;
  businesses?: MetaTreeNode[];
  ad_accounts?: MetaTreeNode[];
  pages?: MetaTreeNode[];
  campaigns?: MetaTreeNode[];
  adsets?: MetaTreeNode[];
  ads?: MetaTreeNode[];
  creatives?: MetaTreeNode[];
}

export interface MetaTreeResponse {
  environment: MetaEnvironment;
  businesses: MetaTreeNode[];
  pages?: MetaTreeNode[];
}

export interface MetaReadinessIssue {
  code: string;
  message?: string;
  severity?: "INFO" | "WARNING" | "CRITICAL";
  step?: string;
  missing_item?: string | null;
  how_to_fix?: string[];
  fix_location?: { route?: string; section?: string };
}

export interface MetaReadiness {
  ready: boolean;
  requirements?: Record<string, unknown>;
  issues: MetaReadinessIssue[];
}

export interface MetaRequirementsResponse {
  requirements: Record<string, Record<string, unknown>>;
  readiness?: MetaReadiness;
}

export interface MetaExtractionResponse {
  status: "ok" | "partial" | "blocked" | "failed";
  counts: Record<string, number>;
  throttle_usage?: Record<string, unknown>;
  data?: MetaRecord | null;
  extracted_node?: MetaRecord | null;
  errors: MetaReadinessIssue[];
}

export interface MetaBreakdownRow extends MetaRecord {
  breakdown_group: MetaBreakdownGroup;
  dimension_key: string;
  currency: string | null;
  spend: string | number | null;
  impressions: number | string | null;
  reach: number | string | null;
  clicks: number | string | null;
  ctr: string | number | null;
  cpc: string | number | null;
  cpm: string | number | null;
  dimensions_json?: unknown;
  actions_json?: unknown;
  action_values_json?: unknown;
  cost_per_action_json?: unknown;
  attribution_setting?: unknown;
  raw_json?: unknown;
}

export interface MetaBreakdownExtractionResponse {
  status: "ok" | "partial" | "blocked" | "failed";
  counts: Record<string, number>;
  throttle_usage: Record<string, unknown>;
  errors: MetaReadinessIssue[];
}

export interface MetaSummaryRow extends MetaRecord {
  business_id: string;
  currency: string | null;
  spend: number | null;
  impressions: number | null;
  clicks: number | null;
}

export interface MetaPerformanceRow extends MetaRecord {
  business_id: string | null;
  ad_account_id: string | null;
  entity_level: MetaEntityLevel;
  entity_id: string;
  currency: string | null;
  date_start: string;
  date_stop: string;
  spend: number | null;
  impressions: number | null;
  reach: number | null;
  clicks: number | null;
  messaging_conversations_started: number | null;
  purchases: number | null;
  link_clicks: number | null;
  leads: number | null;
  cost_per_message: number | null;
  cost_per_purchase: number | null;
}

export interface MetaDiagnosticAlert extends MetaRecord {
  type: string;
  severity: string;
  message: string;
}

export interface MetaDiagnosticsResponse {
  environment: MetaEnvironment;
  alerts: MetaDiagnosticAlert[];
  alert_count: number;
}

export interface MetaDemoSeedResponse {
  environment: "demo";
  counts: Record<string, number>;
}

export interface MetaDemoResetResponse {
  environment: "demo";
  deleted_rows: number;
}

export interface MetaHierarchySyncResponse {
  environment: MetaEnvironment;
  businesses: Array<{
    business_id: string | null;
    status: "synced" | "failed" | "skipped";
    message?: string | null;
    counts: Record<string, number>;
  }>;
  synced: number;
  failed: number;
  skipped: number;
}

export interface MetaHierarchyFilters {
  business_id?: string;
  ad_account_id?: string;
  campaign_id?: string;
  adset_id?: string;
}

export interface MetaLocalNodeFields {
  name?: string;
  parent_id?: string;
  currency?: string;
  status?: string | null;
  effective_status?: string | null;
  objective?: string | null;
  daily_budget?: string | null;
  lifetime_budget?: string | null;
}

export interface MetaLocalNodeResponse {
  storage: "local_mysql";
  node: MetaTreeNode;
  include_children?: boolean;
  created_counts?: Record<MetaCrudNodeType, number>;
}

export interface MetaLocalNodeDeleteResponse {
  storage: "local_mysql";
  node_type: MetaCrudNodeType;
  node_id: string;
  deleted_counts: Record<MetaCrudNodeType, number>;
}

