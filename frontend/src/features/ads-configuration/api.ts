import { baseRequest } from "@/services/api";
import type {
  Provider,
  ProviderDraft,
  ConnectionPreset,
  ProviderPreset,
  NoyauEvent,
  NoyauSeverity,
  NoyauSummary,
  ProviderHistoryEntry,
  ProviderVariable,
  ProviderVariableDraft,
  RotateVariableDraft,
  TrafficLogEntry,
  TrafficProviderSummary,
} from "./types";

interface ProviderListFilters {
  providerId?: number;
  severity?: NoyauSeverity;
  limit?: number;
}

export interface MetaAsset {
  id: string;
  name?: string;
  account_id?: string;
  currency?: string;
  account_status?: number;
  category?: string;
  business_id?: string;
}

export interface MetaDiscoveryResult {
  profile: { id: string; name?: string } | null;
  businesses: MetaAsset[];
  ad_accounts: MetaAsset[];
  pages: MetaAsset[];
  whatsapp_accounts: MetaAsset[];
  warnings: string[];
}

function queryString(filters: Record<string, string | number | boolean | undefined>) {
  const query = new URLSearchParams();
  Object.entries(filters).forEach(([key, value]) => {
    if (value !== undefined) query.set(key, String(value));
  });
  const value = query.toString();
  return value ? `?${value}` : "";
}

export const providersApi = {
  list: () => baseRequest<{ providers: Provider[] }>("/api/providers"),
  presets: () => baseRequest<{ presets: ProviderPreset[] }>("/api/providers/presets"),
  connectionPresets: () => baseRequest<{ presets: ConnectionPreset[] }>("/api/providers/connection-presets"),
  summary: () => baseRequest<NoyauSummary>("/api/providers/summary"),
  events: ({ providerId, severity, limit = 100 }: ProviderListFilters = {}) =>
    baseRequest<{ events: NoyauEvent[] }>(`/api/providers/events${queryString({
      provider_id: providerId,
      severity,
      limit,
    })}`),
  globalHistory: ({ providerId, limit = 100 }: ProviderListFilters = {}) =>
    baseRequest<{ history: ProviderHistoryEntry[] }>(`/api/providers/history${queryString({
      provider_id: providerId,
      limit,
    })}`),
  importEnv: () =>
    baseRequest<{ providers: Provider[] }>("/api/providers/import-env", { method: "POST" }),
  create: (values: ProviderDraft & { slug: string }) =>
    baseRequest<Provider>("/api/providers", {
      method: "POST",
      body: JSON.stringify(values),
    }),
  createGuided: (preset_id: string, values: Record<string, string>) =>
    baseRequest<Provider>("/api/providers/connection-wizard", {
      method: "POST",
      body: JSON.stringify({ preset_id, values }),
    }),
  update: (id: number, values: Partial<ProviderDraft> & { slug?: string }) =>
    baseRequest<Provider>(`/api/providers/${id}`, {
      method: "PATCH",
      body: JSON.stringify(values),
    }),
  remove: (id: number) =>
    baseRequest<{ deleted: boolean }>(`/api/providers/${id}`, { method: "DELETE" }),
  test: (id: number) =>
    baseRequest<Provider>(`/api/providers/${id}/test`, { method: "POST" }),
  variables: (id: number) =>
    baseRequest<{ variables: ProviderVariable[] }>(`/api/providers/${id}/variables`),
  createVariable: (providerId: number, values: ProviderVariableDraft) =>
    baseRequest<ProviderVariable>(`/api/providers/${providerId}/variables`, {
      method: "POST",
      body: JSON.stringify(values),
    }),
  updateVariable: (providerId: number, variableId: number, values: Partial<ProviderVariableDraft>) =>
    baseRequest<ProviderVariable>(`/api/providers/${providerId}/variables/${variableId}`, {
      method: "PATCH",
      body: JSON.stringify(values),
    }),
  rotateVariable: (providerId: number, variableId: number, values: RotateVariableDraft) =>
    baseRequest<ProviderVariable>(`/api/providers/${providerId}/variables/${variableId}/rotate`, {
      method: "POST",
      body: JSON.stringify(values),
    }),
  removeVariable: (providerId: number, variableId: number) =>
    baseRequest<{ deleted: boolean }>(`/api/providers/${providerId}/variables/${variableId}`, {
      method: "DELETE",
    }),
  revealVariable: (providerId: number, variableId: number) =>
    baseRequest<{ provider_id: number; var_id: number; var_key: string; value: string }>(
      `/api/providers/${providerId}/variables/${variableId}/reveal`,
      { method: "POST" },
    ),
};

export const gatewayApi = {
  summary: () => baseRequest<{ providers: TrafficProviderSummary[] }>("/api/gateway/summary"),
  logs: (filters: { providerKey?: string; direction?: "OUTBOUND" | "INBOUND"; success?: boolean; limit?: number }) =>
    baseRequest<{ logs: TrafficLogEntry[] }>(`/api/gateway/logs${queryString({
      provider_key: filters.providerKey,
      direction: filters.direction,
      success: filters.success,
      limit: filters.limit,
    })}`),
  updateRule: (providerKey: string, values: { enabled: boolean; max_per_minute: number; max_per_hour: number }) =>
    baseRequest<{ rule: unknown }>(`/api/gateway/rules/${encodeURIComponent(providerKey)}`, {
      method: "PATCH",
      body: JSON.stringify(values),
    }),
  resetCircuit: (providerKey: string) =>
    baseRequest<{ rule: unknown }>(`/api/gateway/circuits/${encodeURIComponent(providerKey)}/reset`, {
      method: "POST",
    }),
  pruneLogs: (days = 14) =>
    baseRequest<{ deleted: number }>("/api/gateway/logs/prune", {
      method: "POST",
      body: JSON.stringify({ days }),
    }),
};

export const metaConnectApi = {
  oauthStatus: () =>
    baseRequest<{ configured: boolean; missing: string[] }>("/api/meta-connect/oauth/status"),
  oauthStart: () =>
    baseRequest<{ auth_url: string; state_expires_in: number }>("/api/meta-connect/oauth/start"),
  discover: (access_token: string) =>
    baseRequest<MetaDiscoveryResult>("/api/meta-connect/discover", {
      method: "POST",
      body: JSON.stringify({ access_token }),
    }),
  save: (values: {
    connection_name: string;
    access_token: string;
    selected_business_ids: string[];
    selected_ad_account_ids: string[];
    selected_page_ids: string[];
    selected_waba_ids: string[];
  }) =>
    baseRequest<{
      provider_id: number;
      provider_name: string;
      capabilities: string[];
      selected_assets: Record<string, string[]>;
      warnings: string[];
    }>("/api/meta-connect/save", {
      method: "POST",
      body: JSON.stringify(values),
    }),
};
