import { baseRequest } from "@/services/api";
import type { Account, SettingsData } from "./types";

export const settingsApi = {
  settings: () => baseRequest<SettingsData>("/api/settings"),
  accounts: () => baseRequest<{ accounts: Account[] }>("/api/accounts"),
  save: (values: Pick<SettingsData, "auto_sync_enabled" | "auto_sync_interval_minutes" | "sandbox_ads_enabled" | "emergency_stop">) =>
    baseRequest<SettingsData>("/api/settings", {
      method: "PUT",
      body: JSON.stringify(values),
    }, { successMessage: "Project settings saved." }),
  toggleAccount: (accountId: string, enabled: boolean) =>
    baseRequest<{ account_id: string; enabled: boolean }>(`/api/accounts/${encodeURIComponent(accountId)}/toggle`, {
      method: "PATCH",
      body: JSON.stringify({ enabled }),
    }, { successMessage: `Account ${accountId} ${enabled ? "enabled" : "disabled"}.` }),
};
