import { baseRequest } from "@/services/api";
import type { ConnectionDraft, MetaConnection, MetaEvent, EventSeverity } from "./types";

export const adsConfigurationApi = {
  connections: () =>
    baseRequest<{ connections: MetaConnection[] }>("/api/connections"),
  events: (accountId: string, severity: EventSeverity | "") => {
    const query = new URLSearchParams();
    if (accountId) query.set("account_id", accountId);
    if (severity) query.set("severity", severity);
    const suffix = query.size ? `?${query.toString()}` : "";
    return baseRequest<{ events: MetaEvent[] }>(`/api/connections/events${suffix}`);
  },
  create: (values: ConnectionDraft) =>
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
};
