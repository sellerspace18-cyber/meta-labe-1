import type { ReactNode } from "react";
import { DataCard, EmptyState as UIEmptyState, PageHeader, StatCard } from "./ui/index";

export * from "./ui/index";

export function PageHeading({ eyebrow, title, description }: { eyebrow: string; title: string; description: string }) {
  return <PageHeader eyebrow={eyebrow} title={title} subtitle={description} />;
}

export function Panel({ title, description, action, children }: { title: string; description?: string; action?: ReactNode; children: ReactNode }) {
  return <DataCard title={title} description={description} action={action}>{children}</DataCard>;
}

export function MetricCard({ label, value, note }: { label: string; value: string; note?: string }) {
  return <StatCard label={label} value={value} note={note} />;
}

export function ErrorMessage({ children }: { children: ReactNode }) {
  return <div className="error-message" role="alert">{children}</div>;
}

export function EmptyState({ children }: { children: ReactNode }) {
  return <UIEmptyState>{children}</UIEmptyState>;
}

export function DatePresetField({ value, onChange }: { value: string; onChange: (value: "today" | "yesterday" | "last_7d" | "last_30d") => void }) {
  return <label className="field"><span>Date range</span><select value={value} onChange={(event) => onChange(event.target.value as "today" | "yesterday" | "last_7d" | "last_30d")}>
    <option value="today">Today</option><option value="yesterday">Yesterday</option><option value="last_7d">Last 7 days</option><option value="last_30d">Last 30 days</option>
  </select></label>;
}

export function formatMoney(value: unknown, currency = "USD"): string {
  if (value === null || value === undefined || value === "") return "—";
  const amount = Number(value ?? 0);
  if (!Number.isFinite(amount)) return "—";
  return new Intl.NumberFormat("en", { style: "currency", currency, maximumFractionDigits: 2 }).format(amount);
}
