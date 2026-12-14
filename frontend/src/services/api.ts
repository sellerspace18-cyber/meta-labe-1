"use client";

export type DatePreset = "today" | "yesterday" | "last_7d" | "last_30d";
export type SafetyMode = "READ_ONLY" | "DRY_RUN" | "LIVE";

export interface ApiErrorBody {
  error_code: string;
  message: string;
}

export class ApiError extends Error {
  errorCode: string;

  constructor(errorCode: string, message: string) {
    super(message);
    this.name = "ApiError";
    this.errorCode = errorCode;
  }
}

export interface SafetyStatus {
  safety_mode: SafetyMode;
  configured_safety_mode: SafetyMode;
  emergency_stop: boolean;
  database: { connected: boolean | null; campaign_rows: number | null };
  secrets: Record<string, boolean>;
}

export interface EmergencyStopStatus {
  emergency_stop: boolean;
  safety_mode: "READ_ONLY";
}

export interface Account {
  account_id: string;
  name: string;
  enabled: boolean;
  rate_limit_per_hour: number;
  [key: string]: unknown;
}

export interface AccountsResponse {
  accounts: Account[];
}

export interface AccountToggleResponse {
  account_id: string;
  enabled: boolean;
}

export interface SyncResponse {
  accounts_synced: number;
  campaigns_saved: number;
  message: string;
}

export interface SettingsData {
  safety_mode: SafetyMode;
  emergency_stop: boolean;
  default_date_preset: DatePreset;
  alert_max_cpa: number;
  alert_min_spend: number;
  alert_max_frequency: number;
  low_data_clicks: number;
  secret_status: Record<string, boolean>;
}

export type SettingsUpdate = Partial<Pick<
  SettingsData,
  "default_date_preset" | "alert_max_cpa" | "alert_min_spend" | "alert_max_frequency" | "low_data_clicks"
>>;

const apiBaseUrl = (process.env.NEXT_PUBLIC_API_BASE_URL || "http://127.0.0.1:8001").replace(/\/$/, "");

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${apiBaseUrl}${path}`, {
      ...init,
      headers: { "Content-Type": "application/json", ...init?.headers },
    });
  } catch {
    throw new ApiError("INTERNAL_ERR", "The API could not be reached. Check the backend status.");
  }

  const body = await response.json().catch(() => ({})) as Partial<ApiErrorBody>;
  if (!response.ok) {
    throw new ApiError(
      body.error_code || "INTERNAL_ERR",
      body.message || "The request failed.",
    );
  }
  return body as T;
}

function queryString(values: Record<string, string | number | undefined>): string {
  const params = new URLSearchParams();
  Object.entries(values).forEach(([key, value]) => {
    if (value !== undefined && value !== "") params.set(key, String(value));
  });
  const query = params.toString();
  return query ? `?${query}` : "";
}

export const api = {
  health: () => request<{ status: string; service: string }>("/api/health"),
  status: () => request<SafetyStatus>("/api/status"),
  emergencyStop: () => request<EmergencyStopStatus>("/api/emergency-stop", { method: "POST" }),
  accounts: () => request<AccountsResponse>("/api/accounts"),
  toggleAccount: (accountId: string, enabled: boolean) =>
    request<AccountToggleResponse>(`/api/accounts/${encodeURIComponent(accountId)}/toggle`, {
      method: "PATCH",
      body: JSON.stringify({ enabled }),
    }),
  campaigns: (datePreset: DatePreset, accountId?: string, status?: string) =>
    request<Array<Record<string, unknown>>>(
      `/api/ads/campaigns${queryString({ date_preset: datePreset, account_id: accountId, status })}`,
    ),
  adSets: (datePreset: DatePreset, accountId?: string) =>
    request<Array<Record<string, unknown>>>(
      `/api/ads/adsets${queryString({ date_preset: datePreset, account_id: accountId })}`,
    ),
  insights: (datePreset: DatePreset, accountId?: string) =>
    request<Array<Record<string, unknown>>>(
      `/api/ads/insights${queryString({ date_preset: datePreset, account_id: accountId })}`,
    ),
  sync: (datePreset: DatePreset) =>
    request<SyncResponse>(`/api/ads/sync${queryString({ date_preset: datePreset })}`, { method: "POST" }),
  settings: () => request<SettingsData>("/api/settings"),
  updateSettings: (settings: SettingsUpdate) =>
    request<SettingsData>("/api/settings", { method: "PUT", body: JSON.stringify(settings) }),
};
