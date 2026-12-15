import type { TraceRecord } from "@/services/api";

export interface NotificationItem extends TraceRecord {
  id: string;
  read: boolean;
}
