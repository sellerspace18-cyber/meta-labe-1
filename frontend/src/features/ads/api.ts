import { baseRequest } from "@/services/api";
import type {
  AccountsResponse,
  AdsStatus,
  Snapshot,
  SnapshotComparison,
  SnapshotItem,
  SyncResponse,
  SyncProgress,
  ClassifiedResponse,
  DatePreset,
  ClassifiedCampaign,
  ClassifiedAd,
} from "./types";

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
  snapshots: (accountId?: string) =>
    baseRequest<Snapshot[]>(
      `/api/snapshots${queryString({ account_id: accountId })}`,
    ),
  classified: (options: {
    snapshotId?: number;
    compareSnapshotId?: number;
    campaignId?: string;
    datePreset?: DatePreset;
  }) =>
    baseRequest<ClassifiedResponse>(
      `/api/snapshots/classified${queryString({
        snapshot_id: options.snapshotId,
        compare_snapshot_id: options.compareSnapshotId,
        campaign_id: options.campaignId,
        date_preset: options.datePreset,
      })}`,
    ),
  compare: (oldSnapshotId: number | undefined, newSnapshotId: number, accountId?: string) =>
    baseRequest<SnapshotComparison>(
      `/api/snapshots/compare${queryString({
        old_snapshot_id: oldSnapshotId,
        new_snapshot_id: newSnapshotId,
        account_id: accountId,
      })}`,
    ),
  updateItem: (itemId: number, update: Partial<SnapshotItem>) =>
    baseRequest<SnapshotItem>(`/api/snapshots/items/${itemId}`, {
      method: "PATCH",
      body: JSON.stringify(update),
    }, { successMessage: "Stored ad item updated." }),
  deleteItem: (itemId: number) =>
    baseRequest<{ deleted: boolean }>(`/api/snapshots/items/${itemId}`, {
      method: "DELETE",
    }, { successMessage: "Stored ad item deleted." }),
  sync: (datePreset: DatePreset) =>
    baseRequest<SyncResponse>(`/api/ads/sync${queryString({ date_preset: datePreset })}`, { method: "POST" }, {
      successMessage: "Meta sync completed.",
    }),
  syncStatus: () => baseRequest<SyncProgress>("/api/ads/sync/status"),
  updateCampaign: (snapshotId: number, campaignId: string, update: Partial<ClassifiedCampaign>) =>
    baseRequest<ClassifiedCampaign>(
      `/api/snapshots/classified/campaigns/${snapshotId}/${encodeURIComponent(campaignId)}`,
      { method: "PATCH", body: JSON.stringify(update) },
      { successMessage: "Campaign updated." },
    ),
  deleteCampaign: (snapshotId: number, campaignId: string) =>
    baseRequest<{ deleted: boolean }>(
      `/api/snapshots/classified/campaigns/${snapshotId}/${encodeURIComponent(campaignId)}`,
      { method: "DELETE" },
      { successMessage: "Campaign deleted." },
    ),
  updateAd: (snapshotId: number, adId: string, update: Partial<ClassifiedAd>) =>
    baseRequest<ClassifiedAd>(
      `/api/snapshots/classified/ads/${snapshotId}/${encodeURIComponent(adId)}`,
      { method: "PATCH", body: JSON.stringify(update) },
      { successMessage: "Ad updated." },
    ),
  deleteAd: (snapshotId: number, adId: string) =>
    baseRequest<{ deleted: boolean }>(
      `/api/snapshots/classified/ads/${snapshotId}/${encodeURIComponent(adId)}`,
      { method: "DELETE" },
      { successMessage: "Ad deleted." },
    ),
};
