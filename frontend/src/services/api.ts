"use client";

export type DatePreset = "today" | "yesterday" | "last_7d" | "last_30d";
export type SafetyMode = "READ_ONLY" | "DRY_RUN" | "LIVE";

export interface SafetyStatus {
  safety_mode: SafetyMode;
  configured_safety_mode: SafetyMode;
  emergency_stop: boolean;
  database: { connected: boolean | null; campaign_rows: number | null };
  secrets: Record<string, boolean>;
}

export interface Summary {
  date_preset: DatePreset;
  campaigns: Record<string, number>;
  ad_sets: Record<string, number>;
  ads: Record<string, number>;
  campaign_count: number;
  ad_set_count: number;
  ad_count: number;
  campaign_rows: Array<Record<string, unknown>>;
  ad_set_rows: Array<Record<string, unknown>>;
  ad_rows: Array<Record<string, unknown>>;
}

export interface Overview {
  summary: Summary;
  alerts: Array<Record<string, unknown>>;
}

export interface AdsData {
  date_preset: DatePreset;
  campaigns: Array<Record<string, unknown>>;
  ad_sets: Array<Record<string, unknown>>;
  ads: Array<Record<string, unknown>>;
}

export interface CodWaste {
  date_preset: DatePreset;
  cod_tracking_available: boolean;
  cod_note: string;
  wasted_spend: number;
  waste_alerts: Array<Record<string, unknown>>;
  other_alerts: Array<Record<string, unknown>>;
}

export interface SettingsData {
  safety_mode: SafetyMode;
  emergency_stop: boolean;
  ai_provider: string;
  ai_monthly_cap_usd: number;
  alert_max_cpa: number;
  alert_min_spend: number;
  alert_max_frequency: number;
  low_data_clicks: number;
  secret_status: Record<string, boolean>;
  accounts: Array<{ id: string; name: string; enabled: boolean; rate_limit_per_hour: number }>;
  database_connected: boolean;
}

export interface AIAnalysis {
  analysis: string;
  provider: string;
  model: string;
  estimated_cost_usd: number;
  date_preset: DatePreset;
}

const apiBaseUrl = process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, "");

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  if (!apiBaseUrl) {
    throw new Error("Set NEXT_PUBLIC_API_URL in frontend/.env.local before using the dashboard.");
  }
  let response: Response;
  try {
    response = await fetch(`${apiBaseUrl}${path}`, {
      ...init,
      headers: { "Content-Type": "application/json", ...init?.headers },
    });
  } catch {
    throw new Error("The API could not be reached. Check the API server status.");
  }
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(typeof body.detail === "string" ? body.detail : "The request failed.");
  }
  return body as T;
}

function queryString(values: Record<string, string | undefined>): string {
  const params = new URLSearchParams();
  Object.entries(values).forEach(([key, value]) => {
    if (value) params.set(key, value);
  });
  const query = params.toString();
  return query ? `?${query}` : "";
}

export const api = {
  health: () => request<{ status: string; service: string }>("/api/health"),
  status: () => request<SafetyStatus>("/api/status"),
  emergencyStop: () => request<{ emergency_stop: boolean; safety_mode: SafetyMode }>(
    "/api/emergency-stop",
    { method: "POST" },
  ),
  overview: (datePreset: DatePreset, accountId?: string) => request<Overview>(
    `/api/overview${queryString({ date_preset: datePreset, account_id: accountId })}`,
  ),
  ads: (datePreset: DatePreset, accountId?: string, status?: string) => request<AdsData>(
    `/api/ads${queryString({ date_preset: datePreset, account_id: accountId, status })}`,
  ),
  discoverMeta: () => request<{ accounts: Array<Record<string, unknown>>; new_accounts: number }>(
    "/api/meta/discover",
    { method: "POST" },
  ),
  syncMeta: (datePreset: DatePreset) => request<{ accounts_synced: number; campaigns_saved: number; message: string }>(
    `/api/meta/sync${queryString({ date_preset: datePreset })}`,
    { method: "POST" },
  ),
  codWaste: (datePreset: DatePreset, accountId?: string) => request<CodWaste>(
    `/api/analysis/cod-waste${queryString({ date_preset: datePreset, account_id: accountId })}`,
  ),
  analyze: (datePreset: DatePreset, accountId?: string) => request<AIAnalysis>(
    "/api/ai/analyze",
    { method: "POST", body: JSON.stringify({ date_preset: datePreset, account_id: accountId || null }) },
  ),
  settings: () => request<SettingsData>("/api/settings"),
};
