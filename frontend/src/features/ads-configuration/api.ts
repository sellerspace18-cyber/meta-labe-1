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
