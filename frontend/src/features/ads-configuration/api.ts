import { baseRequest } from "@/services/api";
import type {
  Provider,
  ProviderDraft,
  ProviderHistoryEntry,
  ProviderVariable,
  ProviderVariableDraft,
} from "./types";

export const providersApi = {
  list: () => baseRequest<{ providers: Provider[] }>("/api/providers"),
  importEnv: () =>
    baseRequest<{ providers: Provider[] }>("/api/providers/import-env", { method: "POST" }),
  create: (values: ProviderDraft & { slug: string }) =>
    baseRequest<Provider>("/api/providers", {
      method: "POST",
      body: JSON.stringify(values),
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
  removeVariable: (providerId: number, variableId: number) =>
    baseRequest<{ deleted: boolean }>(`/api/providers/${providerId}/variables/${variableId}`, {
      method: "DELETE",
    }),
  revealVariable: (providerId: number, variableId: number) =>
    baseRequest<{ provider_id: number; var_id: number; var_key: string; value: string }>(
      `/api/providers/${providerId}/variables/${variableId}/reveal`,
      { method: "POST" },
    ),
  history: (providerId: number) =>
    baseRequest<{ history: ProviderHistoryEntry[] }>(`/api/providers/${providerId}/history`),
};
