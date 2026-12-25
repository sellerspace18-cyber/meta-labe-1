import { baseRequest } from "@/services/api";
import type {
  MetaBreakdownExtractionResponse,
  MetaBreakdownListResponse,
  MetaBreakdownGroup,
  MetaBreakdownRow,
  MetaCrudNodeType,
  MetaDiagnosticsResponse,
  MetaEnvironment,
  MetaEntityLevel,
  MetaExtractionResponse,
  MetaExtractRun,
  MetaHierarchyFilters,
  MetaHierarchySyncResponse,
  MetaLocalNodeDeleteResponse,
  MetaLocalNodeFields,
  MetaLocalNodeResponse,
  MetaNodeType,
  MetaPerformanceRow,
  MetaRequirementsResponse,
  MetaRecord,
  MetaSummaryRow,
  MetaSnapshotComparison,
  MetaTreeResponse,
} from "./types";

function queryString(values: Record<string, string | number | undefined>) {
  const params = new URLSearchParams();
  Object.entries(values).forEach(([key, value]) => {
    if (value !== undefined && value !== "") params.set(key, String(value));
  });
  const query = params.toString();
  return query ? `?${query}` : "";
}

function filtersQuery(environment: MetaEnvironment, filters: MetaHierarchyFilters = {}) {
  return queryString({
    environment,
    business_id: filters.business_id,
    ad_account_id: filters.ad_account_id,
    campaign_id: filters.campaign_id,
    adset_id: filters.adset_id,
  });
}

export const metaHierarchyApi = {
  requirements: (values: {
    environment: MetaEnvironment;
    node_type?: MetaNodeType;
    target_id?: string;
    provider_id?: number;
  }) =>
    baseRequest<MetaRequirementsResponse>(
      `/api/meta-hierarchy/requirements${queryString(values)}`,
    ),
  extract: (values: {
    environment: MetaEnvironment;
    node_type: MetaNodeType;
    label?: string;
    target_id?: string;
    provider_id?: number;
    include_children: boolean;
    include_insights: boolean;
    date_preset: string;
  }) =>
    baseRequest<MetaExtractionResponse>("/api/meta-hierarchy/extract", {
      method: "POST",
      body: JSON.stringify(values),
    }),
  tree: (values: {
    environment: MetaEnvironment;
    business_id?: string;
    ad_account_id?: string;
    extract_run_id?: string;
  }) =>
    baseRequest<MetaTreeResponse>(`/api/meta-hierarchy/tree${queryString(values)}`),
  breakdowns: (values: {
    environment: MetaEnvironment;
    breakdown_group?: MetaBreakdownGroup;
    entity_level?: MetaEntityLevel;
    entity_id?: string;
    business_id?: string;
    ad_account_id?: string;
    date_start?: string;
    date_stop?: string;
    time_window?: string;
    extract_run_id?: string;
  }) =>
    baseRequest<MetaBreakdownListResponse>(
      `/api/meta-hierarchy/breakdowns${queryString(values)}`,
    ),
  analyticsBreakdowns: (values: {
    environment: MetaEnvironment;
    breakdown_group: MetaBreakdownGroup;
    entity_level?: MetaEntityLevel;
    entity_id?: string;
    business_id?: string;
    ad_account_id?: string;
    date_start?: string;
    date_stop?: string;
    time_window?: string;
    extract_run_id?: string;
  }) =>
    baseRequest<MetaBreakdownRow[]>(
      `/api/meta-hierarchy/analytics/breakdowns${queryString(values)}`,
    ),
  extractBreakdowns: (values: {
    environment: MetaEnvironment;
    label?: string;
    extract_run_id?: string;
    ad_account_id?: string;
    entity_id?: string;
    entity_level?: MetaEntityLevel;
    breakdown_groups: MetaBreakdownGroup[];
    provider_id?: number;
    date_preset: string;
    since?: string;
    until?: string;
  }) =>
    baseRequest<MetaBreakdownExtractionResponse>(
      "/api/meta-hierarchy/extract-breakdowns",
      { method: "POST", body: JSON.stringify(values) },
    ),
  businesses: (environment: MetaEnvironment) =>
    baseRequest<MetaRecord[]>(`/api/meta-hierarchy/businesses${filtersQuery(environment)}`),
  adAccounts: (environment: MetaEnvironment, businessId?: string) =>
    baseRequest<MetaRecord[]>(
      `/api/meta-hierarchy/ad-accounts${queryString({ environment, business_id: businessId })}`,
    ),
  pages: (environment: MetaEnvironment, businessId?: string) =>
    baseRequest<MetaRecord[]>(
      `/api/meta-hierarchy/pages${queryString({ environment, business_id: businessId })}`,
    ),
  campaigns: (environment: MetaEnvironment, filters: MetaHierarchyFilters = {}) =>
    baseRequest<MetaRecord[]>(
      `/api/meta-hierarchy/campaigns${queryString({
        environment,
        business_id: filters.business_id,
        ad_account_id: filters.ad_account_id,
      })}`,
    ),
  adsets: (environment: MetaEnvironment, filters: MetaHierarchyFilters = {}) =>
    baseRequest<MetaRecord[]>(
      `/api/meta-hierarchy/adsets${queryString({
        environment,
        business_id: filters.business_id,
        ad_account_id: filters.ad_account_id,
        campaign_id: filters.campaign_id,
      })}`,
    ),
  ads: (environment: MetaEnvironment, filters: MetaHierarchyFilters = {}) =>
    baseRequest<MetaRecord[]>(
      `/api/meta-hierarchy/ads${filtersQuery(environment, filters)}`,
    ),
  insights: (environment: MetaEnvironment, filters: MetaHierarchyFilters = {}) =>
    baseRequest<MetaRecord[]>(
      `/api/meta-hierarchy/insights${queryString({
        environment,
        business_id: filters.business_id,
        ad_account_id: filters.ad_account_id,
        entity_level: filters.adset_id ? "adset" : filters.campaign_id ? "campaign" : undefined,
        entity_id: filters.adset_id ?? filters.campaign_id,
      })}`,
    ),
  summary: (environment: MetaEnvironment, businessId?: string, entityLevel: MetaEntityLevel = "campaign") =>
    baseRequest<MetaSummaryRow[]>(
      `/api/meta-hierarchy/summary${queryString({
        environment,
        business_id: businessId,
        entity_level: entityLevel,
      })}`,
    ),
  performance: (
    environment: MetaEnvironment,
    filters: MetaHierarchyFilters = {},
    entityLevel: MetaEntityLevel = "campaign",
    extractRunId?: string,
    timeWindow?: string,
    dateStart?: string,
    dateStop?: string,
  ) =>
    baseRequest<MetaPerformanceRow[]>(
      `/api/meta-hierarchy/analytics/performance${queryString({
        environment,
        entity_level: entityLevel,
        business_id: filters.business_id,
        ad_account_id: filters.ad_account_id,
        extract_run_id: extractRunId,
        time_window: timeWindow,
        date_start: dateStart,
        date_stop: dateStop,
      })}`,
    ),
  diagnostics: (environment: MetaEnvironment, extractRunId?: string) =>
    baseRequest<MetaDiagnosticsResponse>(
      `/api/meta-hierarchy/analytics/diagnostics${queryString({ environment, extract_run_id: extractRunId })}`,
    ),
  extractRuns: (environment: MetaEnvironment = "production") =>
    baseRequest<MetaExtractRun[]>(`/api/meta-hierarchy/extract-runs${queryString({ environment })}`),
  duplicateExtractRun: (runId: string, label?: string) =>
    baseRequest<{ extract_run_id: string; is_local_copy: boolean; source_run_id: string; label: string }>(
      `/api/meta-hierarchy/extract-runs/${encodeURIComponent(runId)}/duplicate`,
      { method: "POST", body: JSON.stringify(label ? { label } : {}) },
    ),
  renameExtractRun: (runId: string, label: string) =>
    baseRequest<{ id: string; label: string; is_local_copy: boolean }>(
      `/api/meta-hierarchy/extract-runs/${encodeURIComponent(runId)}`,
      { method: "PATCH", body: JSON.stringify({ label }) },
    ),
  compareExtractRuns: (baseRunId: string, targetRunId: string) =>
    baseRequest<MetaSnapshotComparison>(
      `/api/meta-hierarchy/extract-runs/compare${queryString({
        base_run_id: baseRunId,
        target_run_id: targetRunId,
      })}`,
    ),
  deleteExtractRun: (runId: string) =>
    baseRequest<{ deleted: boolean; extract_run_id: string }>(
      `/api/meta-hierarchy/extract-runs/${encodeURIComponent(runId)}`,
      { method: "DELETE" },
    ),
  updateMetrics: (
    entityLevel: MetaEntityLevel,
    entityId: string,
    values: {
      extract_run_id: string;
      spend?: string | null;
      impressions?: string | null;
      reach?: string | null;
      clicks?: string | null;
      ctr?: string | null;
      cpc?: string | null;
      cpm?: string | null;
      messaging_conversations?: string | null;
      purchases?: string | null;
      cost_per_result?: string | null;
    },
  ) =>
    baseRequest<{ storage: "local_mysql"; entity_level: MetaEntityLevel; entity_id: string }>(
      `/api/meta-hierarchy/metrics/${encodeURIComponent(entityLevel)}/${encodeURIComponent(entityId)}`,
      { method: "PATCH", body: JSON.stringify(values) },
    ),
  sync: (environment: MetaEnvironment) =>
    baseRequest<MetaHierarchySyncResponse>("/api/meta-hierarchy/sync", {
      method: "POST",
      body: JSON.stringify({ environment }),
    }),
  createLocalNode: (
    nodeType: MetaCrudNodeType,
    values: MetaLocalNodeFields & { environment: MetaEnvironment },
  ) =>
    baseRequest<MetaLocalNodeResponse>(
      `/api/meta-hierarchy/nodes/${encodeURIComponent(nodeType)}`,
      { method: "POST", body: JSON.stringify(values) },
    ),
  updateLocalNode: (
    nodeType: MetaCrudNodeType,
    nodeId: string,
    environment: MetaEnvironment,
    values: MetaLocalNodeFields,
  ) =>
    baseRequest<MetaLocalNodeResponse>(
      `/api/meta-hierarchy/nodes/${encodeURIComponent(nodeType)}/${encodeURIComponent(nodeId)}${queryString({ environment })}`,
      { method: "PATCH", body: JSON.stringify(values) },
    ),
  duplicateLocalNode: (
    nodeType: MetaCrudNodeType,
    nodeId: string,
    environment: MetaEnvironment,
    includeChildren: boolean,
  ) =>
    baseRequest<MetaLocalNodeResponse>(
      `/api/meta-hierarchy/nodes/${encodeURIComponent(nodeType)}/${encodeURIComponent(nodeId)}/duplicate${queryString({ environment })}`,
      {
        method: "POST",
        body: JSON.stringify({ include_children: includeChildren }),
      },
    ),
  deleteLocalNode: (
    nodeType: MetaCrudNodeType,
    nodeId: string,
    environment: MetaEnvironment,
  ) =>
    baseRequest<MetaLocalNodeDeleteResponse>(
      `/api/meta-hierarchy/nodes/${encodeURIComponent(nodeType)}/${encodeURIComponent(nodeId)}${queryString({ environment })}`,
      { method: "DELETE" },
    ),
};

