import { baseRequest } from "@/services/api";
import type {
  MetaDemoResetResponse,
  MetaDemoSeedResponse,
  MetaBreakdownExtractionResponse,
  MetaBreakdownGroup,
  MetaBreakdownRow,
  MetaCrudNodeType,
  MetaDiagnosticsResponse,
  MetaEnvironment,
  MetaEntityLevel,
  MetaExtractionResponse,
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
  }) =>
    baseRequest<MetaBreakdownRow[]>(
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
  }) =>
    baseRequest<MetaBreakdownRow[]>(
      `/api/meta-hierarchy/analytics/breakdowns${queryString(values)}`,
    ),
  extractBreakdowns: (values: {
    environment: MetaEnvironment;
    ad_account_id?: string;
    entity_id?: string;
    entity_level?: MetaEntityLevel;
    breakdown_groups: MetaBreakdownGroup[];
    provider_id?: number;
    date_preset: string;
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
  ) =>
    baseRequest<MetaPerformanceRow[]>(
      `/api/meta-hierarchy/analytics/performance${queryString({
        environment,
        entity_level: entityLevel,
        business_id: filters.business_id,
        ad_account_id: filters.ad_account_id,
      })}`,
    ),
  diagnostics: (environment: MetaEnvironment) =>
    baseRequest<MetaDiagnosticsResponse>(
      `/api/meta-hierarchy/analytics/diagnostics${queryString({ environment })}`,
    ),
  seedDemo: () =>
    baseRequest<MetaDemoSeedResponse>("/api/meta-hierarchy/demo/seed", { method: "POST" }),
  resetDemo: () =>
    baseRequest<MetaDemoResetResponse>("/api/meta-hierarchy/demo/reset", { method: "DELETE" }),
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

