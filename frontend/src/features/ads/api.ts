import { baseRequest } from "@/services/api";
import type { AccountsResponse, AdsStatus, DatePreset, SyncResponse } from "./types";

function queryString(values: Record<string, string | number | undefined>) {
  const params = new URLSearchParams();
  Object.entries(values).forEach(([key, value]) => {
    if (value !== undefined && value !== "") params.set(key, String(value));
  });
  const query = params.toString();
  return query ? `?${query}` : "";
}

export const adsApi = {
  accounts: () => baseRequest<AccountsResponse>("/api/accounts"),
  status: () => baseRequest<AdsStatus>("/api/status"),
  campaigns: (datePreset: DatePreset, accountId?: string, status?: string) =>
    baseRequest<Array<Record<string, unknown>>>(
      `/api/ads/campaigns${queryString({ date_preset: datePreset, account_id: accountId, status })}`,
    ),
  adSets: (datePreset: DatePreset, accountId?: string) =>
    baseRequest<Array<Record<string, unknown>>>(
      `/api/ads/adsets${queryString({ date_preset: datePreset, account_id: accountId })}`,
    ),
  insights: (datePreset: DatePreset, accountId?: string) =>
    baseRequest<Array<Record<string, unknown>>>(
      `/api/ads/insights${queryString({ date_preset: datePreset, account_id: accountId })}`,
    ),
  sync: (datePreset: DatePreset) =>
    baseRequest<SyncResponse>(`/api/ads/sync${queryString({ date_preset: datePreset })}`, { method: "POST" }),
};
