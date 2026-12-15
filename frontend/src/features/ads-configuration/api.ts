import { baseRequest } from "@/services/api";
import type {
  AIConnection,
  AIConnectionDraft,
  AIConnectionHistory,
  ConnectionDraft,
  EventSeverity,
  MetaConnection,
  MetaConnectionHistory,
  MetaEvent,
  VaultDraft,
  VaultHistoryItem,
  VaultItem,
} from "./types";

export const adsConfigurationApi = {
  connections: () =>
    baseRequest<{ connections: MetaConnection[] }>("/api/connections"),
  importConnections: () =>
    baseRequest<{ connections: MetaConnection[] }>("/api/connections/import-env", {
      method: "POST",
    }),
  events: (accountId: string, severity: EventSeverity | "") => {
    const query = new URLSearchParams();
    if (accountId) query.set("account_id", accountId);
    if (severity) query.set("severity", severity);
    const suffix = query.size ? `?${query.toString()}` : "";
    return baseRequest<{ events: MetaEvent[] }>(`/api/connections/events${suffix}`);
  },
  create: (values: Omit<ConnectionDraft, "change_reason" | "app_secret"> & { app_secret?: string }) =>
    baseRequest<MetaConnection>("/api/connections", {
      method: "POST",
      body: JSON.stringify(values),
    }, { successMessage: "Meta connection saved." }),
  update: (id: number, values: Partial<ConnectionDraft>) =>
    baseRequest<MetaConnection>(`/api/connections/${id}`, {
      method: "PATCH",
      body: JSON.stringify(values),
    }, { successMessage: "Meta connection updated." }),
  remove: (id: number) =>
    baseRequest<{ deleted: boolean }>(`/api/connections/${id}`, {
      method: "DELETE",
    }, { successMessage: "Meta connection deleted." }),
  verify: (id: number) =>
    baseRequest<{ connection: MetaConnection; profile: { id?: string; name?: string } }>(
      `/api/connections/${id}/verify`,
      { method: "POST" },
      { successMessage: "Meta connection verified." },
    ),
  revealToken: (id: number) =>
    baseRequest<{ connection_id: number; access_token: string; app_secret: string }>(
      `/api/connections/${id}/reveal`,
      { method: "POST" },
    ),
  history: (id: number) =>
    baseRequest<{ history: MetaConnectionHistory[] }>(`/api/connections/${id}/history`),
  aiConnections: () =>
    baseRequest<{ connections: AIConnection[] }>("/api/ai-connections"),
  importAIConnections: () =>
    baseRequest<{ connections: AIConnection[] }>("/api/ai-connections/import-env", {
      method: "POST",
    }),
  createAI: (values: Omit<AIConnectionDraft, "change_reason">) =>
    baseRequest<AIConnection>("/api/ai-connections", {
      method: "POST",
      body: JSON.stringify(values),
    }, { successMessage: "AI connection saved." }),
  updateAI: (id: number, values: Partial<AIConnectionDraft>) =>
    baseRequest<AIConnection>(`/api/ai-connections/${id}`, {
      method: "PATCH",
      body: JSON.stringify(values),
    }, { successMessage: "AI connection updated." }),
  removeAI: (id: number) =>
    baseRequest<{ deleted: boolean }>(`/api/ai-connections/${id}`, {
      method: "DELETE",
    }, { successMessage: "AI connection deleted." }),
  revealAI: (id: number) =>
    baseRequest<{ connection_id: number; api_key: string }>(
      `/api/ai-connections/${id}/reveal`,
      { method: "POST" },
    ),
  historyAI: (id: number) =>
    baseRequest<{ history: AIConnectionHistory[] }>(`/api/ai-connections/${id}/history`),
  vaultItems: () =>
    baseRequest<{ items: VaultItem[] }>("/api/vault"),
  saveVaultItem: (values: VaultDraft) =>
    baseRequest<VaultItem>("/api/vault", {
      method: "POST",
      body: JSON.stringify(values),
    }),
  revealVaultItem: (configKey: string) =>
    baseRequest<{ config_key: string; value: string }>(
      `/api/vault/${encodeURIComponent(configKey)}/reveal`,
      { method: "POST" },
    ),
  vaultHistory: (configKey: string) =>
    baseRequest<{ history: VaultHistoryItem[] }>(
      `/api/vault/${encodeURIComponent(configKey)}/history`,
    ),
};
