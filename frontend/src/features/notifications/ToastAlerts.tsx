"use client";

import type { NotificationItem } from "./types";

export function ToastAlerts({ item, onClose }: { item: NotificationItem | null; onClose: () => void }) {
  if (!item) return null;
  return (
    <div className="toast-alert" role="alert">
      <div>
        <strong>{item.error_code}</strong>
        <p>{item.message}</p>
      </div>
      <button type="button" aria-label="Dismiss alert" onClick={onClose}>×</button>
    </div>
  );
}
