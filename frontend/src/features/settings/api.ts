import { baseRequest } from "@/services/api";
import type { Account, SafetyStatus, SettingsData } from "./types";

export const settingsApi = {
  settings: () => baseRequest<SettingsData>("/api/settings"),
  status: () => baseRequest<SafetyStatus>("/api/status"),
  accounts: () => baseRequest<{ accounts: Account[] }>("/api/accounts"),
  toggleAccount: (accountId: string, enabled: boolean) =>
    baseRequest<{ account_id: string; enabled: boolean }>(`/api/accounts/${encodeURIComponent(accountId)}/toggle`, {
      method: "PATCH",
      body: JSON.stringify({ enabled }),
    }),
  emergencyStop: () =>
    baseRequest<{ emergency_stop: boolean; safety_mode: "READ_ONLY" }>("/api/emergency-stop", { method: "POST" }),
};
