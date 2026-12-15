import { baseRequest } from "@/services/api";
import type {
  AccountsResponse,
  AdsStatus,
  Snapshot,
  SnapshotComparison,
  SnapshotItem,
  SyncResponse,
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
  snapshots: () => baseRequest<Snapshot[]>("/api/snapshots"),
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
  sync: () =>
    baseRequest<SyncResponse>("/api/ads/sync", { method: "POST" }, {
      successMessage: "Meta sync completed.",
    }),
};
