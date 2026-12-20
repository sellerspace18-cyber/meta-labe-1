import { baseRequest } from "@/services/api";
import type { SettingsData } from "./types";

export const settingsApi = {
  settings: () => baseRequest<SettingsData>("/api/settings"),
  save: (values: Pick<SettingsData, "auto_sync_enabled" | "auto_sync_interval_minutes" | "sandbox_ads_enabled" | "emergency_stop">) =>
    baseRequest<SettingsData>("/api/settings", {
      method: "PUT",
      body: JSON.stringify(values),
    }, { successMessage: "Project settings saved." }),
};
